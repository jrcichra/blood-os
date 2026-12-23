#!/usr/bin/env python3
"""Generates kernel/tls12_vectors_tests.blood: the known-answer material for the TLS 1.2
client tests in kernel/tls12_tests.blood.

Everything here mirrors kernel/tls12.blood exactly:

  * the ClientHello is rebuilt with the same builder the Blood code uses,
  * the seed stretching is HKDF-Expand (RFC 5869 §2.3) with the PRK taken directly,
  * the P-256 scalar is drawn with the same rejection sampling over "tls12 p256 <i>",
  * the PRF, master secret (classic and extended) and key block follow RFC 5246 §5,
    §6.3, §8.1 and RFC 7627 §4,
  * the records follow RFC 5288 §3-§4: nonce = salt(4) || sequence(8), AAD =
    sequence || type || version || length, and the sequence is the explicit nonce.

The script also mints the test PKI it needs: an RSA-2048 root CA valid 2020..2035 and
two leaves for test.example signed by it, one RSA and one ECDSA P-256. Only public
material (the CA PEM, the leaf DER, the signature vectors) reaches the Blood file.

Run from the repository root:  python3 test/tls12_vectors.py
"""
import datetime
import hashlib
import hmac
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa, padding, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand
from cryptography.x509.oid import NameOID

SEED = bytes([0xC7]) * 32
HOST = "test.example"

# The P-256 group order, for mirroring tls.p256_scalar_valid (1 <= d < n).
N_P256 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E83F1B4B29EFFFFFC2F


def hkdf32(prk: bytes, info: bytes) -> bytes:
    """HKDF-Expand alone, exactly as tls.hkdf_expand does with the seed as PRK."""
    return HKDFExpand(algorithm=hashes.SHA256(), length=32, info=info).derive(prk)


def prf(alg: str, secret: bytes, label: bytes, seed: bytes, n: int) -> bytes:
    """The TLS 1.2 PRF (RFC 5246 §5) over SHA-256 or SHA-384: P_hash(secret, seed) =
    HMAC(secret, A(1) + seed) + HMAC(secret, A(2) + seed) + ... with A(0) = seed and
    A(i) = HMAC(secret, A(i-1)); the "seed" here is label + seed, so the A chain never
    re-concatenates the label."""
    h = hashlib.sha256 if alg == "sha256" else hashlib.sha384
    combined = label + seed
    a = combined
    out = b""
    while len(out) < n:
        a = hmac.new(secret, a, h).digest()
        out += hmac.new(secret, a + combined, h).digest()
    return out[:n]


def p256_scalar(seed: bytes) -> bytes:
    """The same rejection sampling as tls12.p256_scalar_of."""
    i = 0
    while True:
        d = hkdf32(seed, f"tls12 p256 {i}".encode())
        if 1 <= int.from_bytes(d, "big") < N_P256:
            return d
        i += 1


def p256_public(d: bytes) -> bytes:
    key = ec.derive_private_key(int.from_bytes(d, "big"), ec.SECP256R1())
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def p256_shared(d: bytes, peer: bytes) -> bytes:
    key = ec.derive_private_key(int.from_bytes(d, "big"), ec.SECP256R1())
    peer_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), peer)
    return key.exchange(ec.ECDH(), peer_key)


def x25519_public(k: bytes) -> bytes:
    return x25519.X25519PrivateKey.from_private_bytes(k).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def x25519_shared(k: bytes, peer: bytes) -> bytes:
    return x25519.X25519PrivateKey.from_private_bytes(k).exchange(
        x25519.X25519PublicKey.from_public_bytes(peer))


def hs(typ: int, body: bytes) -> bytes:
    """A handshake message with its type and 24-bit length."""
    return bytes([typ]) + len(body).to_bytes(3, "big") + body


def rec_plain(typ: int, body: bytes) -> bytes:
    """A plaintext record with the version the client puts on the wire."""
    return bytes([typ]) + b"\x03\x03" + len(body).to_bytes(2, "big") + body


def rec_sealed(key: bytes, salt: bytes, seq: int, typ: int, plain: bytes) -> bytes:
    """A sealed AES-GCM record in the TLS 1.2 shape (RFC 5246 §6.2.3.3, RFC 5288 §3):
    the 5-byte header, the 8-byte explicit nonce part (this generator uses the sequence
    number, which the RFC allows), then ciphertext and tag. The AEAD nonce is salt ||
    explicit; the AAD binds seq || type || version || the plaintext's length."""
    ne = seq.to_bytes(8, "big")
    aad = seq.to_bytes(8, "big") + bytes([typ]) + b"\x03\x03" + len(plain).to_bytes(2, "big")
    nonce = salt + ne
    ct = AESGCM(key).encrypt(nonce, plain, aad)
    return bytes([typ]) + b"\x03\x03" + (8 + len(plain) + 16).to_bytes(2, "big") + ne + ct


def client_hello(host: str, cr: bytes) -> bytes:
    """The exact bytes tls12.client_hello produces for this host and random."""
    body = b"\x03\x03" + cr + b"\x00"
    suites = [0xC02B, 0xC02F, 0xC02C, 0xC030]
    body += (len(suites) * 2).to_bytes(2, "big")
    for s in suites:
        body += s.to_bytes(2, "big")
    body += b"\x01\x00"
    exts = b""
    # server_name: DNS names only (RFC 6066 §3); an IPv4-style literal takes none
    is_ip = len(host) > 0 and all((48 <= c <= 57) or c == 46 for c in host.encode())
    if not is_ip:
        sni = b"\x00" + len(host).to_bytes(2, "big") + host.encode()
        sni_list = len(sni).to_bytes(2, "big") + sni
        exts += (0).to_bytes(2, "big") + len(sni_list).to_bytes(2, "big") + sni_list
    # elliptic_curves: secp256r1 then x25519; the list length is in bytes (4)
    curves = (4).to_bytes(2, "big") + (23).to_bytes(2, "big") + (29).to_bytes(2, "big")
    exts += (10).to_bytes(2, "big") + len(curves).to_bytes(2, "big") + curves
    # ec_point_formats: uncompressed only
    epf = b"\x01\x00"
    exts += (11).to_bytes(2, "big") + len(epf).to_bytes(2, "big") + epf
    # signature_algorithms: the nine the handshake verifies plus rsa_pkcs1 over
    # the suite hashes; 16 bytes of list
    sa = (16).to_bytes(2, "big")
    for s in [0x0403, 0x0503, 0x0804, 0x0805, 0x0806, 0x0401, 0x0501, 0x0601]:
        sa += s.to_bytes(2, "big")
    exts += (13).to_bytes(2, "big") + len(sa).to_bytes(2, "big") + sa
    # extended_master_secret (RFC 7627 §5.1)
    exts += (23).to_bytes(2, "big") + (0).to_bytes(2, "big")
    # session_ticket (RFC 5077) and renegotiation_info (RFC 5746 §3.4), in the
    # one-zero-byte form OpenSSL's own client uses: without the ticket, OpenSSL's
    # s_server answers with a session id of its own, and the handshake then fails
    # on its side.
    exts += (35).to_bytes(2, "big") + (0).to_bytes(2, "big")
    exts += (0xFF01).to_bytes(2, "big") + (1).to_bytes(2, "big") + b"\x00"
    body += len(exts).to_bytes(2, "big") + exts
    return hs(1, body)


def mint_pki():
    """The test CA and the two leaves, valid 2020..2035 like the other test PKI."""
    not_before = datetime.datetime(2020, 1, 1)
    not_after = datetime.datetime(2035, 1, 1)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BloodOS TLS12 Test Root")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name).issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(1)
        .not_valid_before(not_before).not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True,
                crl_sign=True, encipher_only=False, decipher_only=False),
            critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    leaf_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])

    def leaf(key, serial: int):
        return (
            x509.CertificateBuilder()
            .subject_name(leaf_name).issuer_name(ca_name)
            .public_key(key.public_key())
            .serial_number(serial)
            .not_valid_before(not_before).not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True, content_commitment=False,
                    key_encipherment=not isinstance(key, ec.EllipticCurvePrivateKey),
                    data_encipherment=False, key_agreement=False, key_cert_sign=False,
                    crl_sign=False, encipher_only=False, decipher_only=False),
                critical=True)
            .add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
            .sign(ca_key, hashes.SHA256())
        )

    leaf_rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_ec_key = ec.generate_private_key(ec.SECP256R1())

    def leaf_dates(key, serial: int, not_after, san: str):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, san)])
        return (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(ca_name)
            .public_key(key.public_key())
            .serial_number(serial)
            .not_valid_before(not_before).not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True, content_commitment=False,
                    key_encipherment=not isinstance(key, ec.EllipticCurvePrivateKey),
                    data_encipherment=False, key_agreement=False, key_cert_sign=False,
                    crl_sign=False, encipher_only=False, decipher_only=False),
                critical=True)
            .add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
            .sign(ca_key, hashes.SHA256())
        )

    leaf_expired = leaf_dates(leaf_ec_key, 4, datetime.datetime(2021, 1, 1), HOST)
    leaf_wronghost = leaf_dates(leaf_ec_key, 5, not_after, "wronghost.example")
    ca_pem = ca_cert.public_bytes(serialization.Encoding.PEM).decode()
    return (ca_pem, leaf_rsa_key, leaf(leaf_rsa_key, 2), leaf_ec_key, leaf(leaf_ec_key, 3),
            leaf_expired, leaf_wronghost)


def emit_scenario(w, tag, ch, cr, suite_code, sr, cert_der, params, client_point,
                  sig, scheme_code, ems, alg, z):
    """One scenario: the server's flight records, the keys they imply, the client
    flight the Blood client must produce byte for byte, and the open-phase vectors."""
    h = hashlib.sha256 if alg == "sha256" else hashlib.sha384
    klen = 16 if alg == "sha256" else 32
    exts = (23).to_bytes(2, "big") + (0).to_bytes(2, "big") if ems else b""
    sh_body = b"\x03\x03" + sr + b"\x00" + suite_code.to_bytes(2, "big") + b"\x00"
    sh_body += len(exts).to_bytes(2, "big") + exts
    sh = hs(2, sh_body)
    # RFC 5246 §7.4.2: the body is a 24-bit list total, then each certificate as a
    # 24-bit length and its DER. Servers really send the total; the vectors must too.
    cert_list = len(cert_der).to_bytes(3, "big") + cert_der
    cert = hs(11, len(cert_list).to_bytes(3, "big") + cert_list)
    ske = hs(12, params + scheme_code.to_bytes(2, "big") + len(sig).to_bytes(2, "big") + sig)
    shd = hs(14, b"")
    transcript = ch + sh + cert + ske + shd
    # The client's flight: the key exchange, the change_cipher_spec, the sealed Finished.
    cke_msg = hs(16, bytes([len(client_point)]) + client_point)
    # The master secret: extended when negotiated — and the extended one's session
    # hash covers every message through the ClientKeyExchange (RFC 7627 §3) — classic
    # otherwise (RFC 5246 §8.1).
    if ems:
        master = prf(alg, z, b"extended master secret", h(transcript + cke_msg).digest(), 48)
    else:
        master = prf(alg, z, b"master secret", cr + sr, 48)
    # RFC 5246 §6.3: the label is "key expansion" and the seed is server_random +
    # client_random, the reverse of the master secret's seed.
    kb = prf(alg, master, b"key expansion", sr + cr, 2 * klen + 8)
    ckey, skey = kb[0:klen], kb[klen:2 * klen]
    civ, siv = kb[2 * klen:2 * klen + 4], kb[2 * klen + 4:]
    vd_c = prf(alg, master, b"client finished", h(transcript + cke_msg).digest(), 12)
    fin_c = hs(20, vd_c)
    flight = (rec_plain(22, cke_msg) + rec_plain(20, b"\x01")
              + rec_sealed(ckey, civ, 0, 22, fin_c))
    # The server's change_cipher_spec and Finished.
    vd_s = prf(alg, master, b"server finished", h(transcript + cke_msg + fin_c).digest(), 12)
    fin_s = hs(20, vd_s)
    sfin = rec_plain(20, b"\x01") + rec_sealed(skey, siv, 0, 22, fin_s)
    # The open phase: one application record out and one in, then the polite close.
    app_out = b"GET / HTTP/1.1\r\nHost: test.example\r\nConnection: close\r\n\r\n"
    app_in = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"
    w("/// Scenario %s." % tag)
    w('pub const V_SH_%s: str = "%s"' % (tag, rec_plain(22, sh).hex()))
    w('pub const V_CERT_%s: str = "%s"' % (tag, rec_plain(22, cert).hex()))
    w('pub const V_SKE_%s: str = "%s"' % (tag, rec_plain(22, ske).hex()))
    w('pub const V_FLIGHT_%s: str = "%s"' % (tag, flight.hex()))
    w('pub const V_SFIN_%s: str = "%s"' % (tag, sfin.hex()))
    w('pub const V_APP_OUT_%s: str = "%s"' % (tag, rec_sealed(ckey, civ, 1, 23, app_out).hex()))
    w('pub const V_APP_IN_%s: str = "%s"' % (tag, rec_sealed(skey, siv, 1, 23, app_in).hex()))
    w('pub const V_APP_IN_PLAIN_%s: str = "%s"' % (tag, app_in.hex()))
    w('pub const V_CLOSE_%s: str = "%s"' % (tag, rec_sealed(ckey, civ, 2, 21, b"\x01\x00").hex()))
    w("")


def export_server_pki(outdir, ca_pem, leaf_rsa_key, leaf_rsa, leaf_ec_key, leaf_ec,
                      leaf_expired, leaf_wronghost):
    """Writes the PEMs test/tls12_e2e.sh feeds to openssl s_server and gnutls-serv:
    the good leaves (RSA and ECDSA, for test.example), the expired and wrong-host
    leaves, and a rogue CA with a leaf of its own for the unknown-issuer refusal."""
    os.makedirs(outdir, exist_ok=True)

    def pem(cert):
        return cert.public_bytes(serialization.Encoding.PEM).decode()

    def key_pem(key):
        return key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption()).decode()

    def write(name, text):
        with open(os.path.join(outdir, name), "w") as f:
            f.write(text)

    write("ca.pem", ca_pem)
    write("leaf-rsa.key", key_pem(leaf_rsa_key))
    write("leaf-rsa.crt", pem(leaf_rsa))
    write("leaf-ec.key", key_pem(leaf_ec_key))
    write("leaf-ec.crt", pem(leaf_ec))
    # the expired and wrong-host leaves share the EC key
    write("leaf-expired.crt", pem(leaf_expired))
    write("leaf-wronghost.crt", pem(leaf_wronghost))

    not_before = datetime.datetime(2020, 1, 1)
    not_after = datetime.datetime(2035, 1, 1)
    rogue_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rogue_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BloodOS TLS12 Rogue Root")])
    rogue_ca = (
        x509.CertificateBuilder()
        .subject_name(rogue_name).issuer_name(rogue_name)
        .public_key(rogue_key.public_key())
        .serial_number(1)
        .not_valid_before(not_before).not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(rogue_key, hashes.SHA256())
    )
    rogue_leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)]))
        .issuer_name(rogue_name)
        .public_key(rogue_key.public_key())
        .serial_number(2)
        .not_valid_before(not_before).not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
                       critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
        .sign(rogue_key, hashes.SHA256())
    )
    write("rogue-ca.pem", rogue_ca.public_bytes(serialization.Encoding.PEM).decode())
    write("rogue-leaf.key", key_pem(rogue_key))
    write("rogue-leaf.crt", pem(rogue_leaf))


def main():
    ca_pem, leaf_rsa_key, leaf_rsa, leaf_ec_key, leaf_ec, leaf_expired, leaf_wronghost = mint_pki()
    export_server_pki("build/tls12-e2e-pki", ca_pem, leaf_rsa_key, leaf_rsa, leaf_ec_key,
                      leaf_ec, leaf_expired, leaf_wronghost)
    cr = hkdf32(SEED, b"tls12 client random")
    dc = p256_scalar(SEED)
    qc = p256_public(dc)
    kc = hkdf32(SEED, b"tls12 x25519")
    qcx = x25519_public(kc)
    ch = client_hello(HOST, cr)

    # The server's ephemeral keys, fixed so the vectors are stable across runs.
    ds_a = hashlib.sha256(b"tls12 vector server ephemeral a").digest()
    qs_a = p256_public(ds_a)
    ds_b = hashlib.sha256(b"tls12 vector server ephemeral b").digest()
    qs_b = p256_public(ds_b)
    dx_c = hashlib.sha256(b"tls12 vector server x25519 c").digest()
    qx_c = x25519_public(dx_c)

    sr_a = bytes(range(0x10, 0x30))
    sr_b = bytes(range(0x40, 0x60))
    sr_c = bytes(range(0x70, 0x90))

    out = []
    w = out.append
    w("/// GENERATED by test/tls12_vectors.py — do not edit by hand.")
    w("/// The known-answer material for kernel/tls12_tests.blood: a test CA, two leaves")
    w("/// for test.example, and complete recorded handshakes (server flights, expected")
    w("/// client flights, sealed application records) for three scenarios: RSA certificate")
    w("/// with P-256 and the extended master secret, ECDSA certificate with P-256 and the")
    w("/// classic master secret, and RSA certificate with X25519 on a SHA-384 suite.")
    w("namespace bloodos.tls12")
    w("")
    w("/// The test root CA the scenarios trust (RSA-2048, valid 2020..2035), as PEM.")
    w('pub const V_CA_PEM: str = """')
    w(ca_pem.rstrip())
    w('"""')
    w("")
    w("/// The leaf DERs the server flights carry: RSA and ECDSA P-256, both for test.example.")
    w('pub const V_LEAF_RSA_DER: str = "%s"' % leaf_rsa.public_bytes(serialization.Encoding.DER).hex())
    w('pub const V_LEAF_EC_DER: str = "%s"' % leaf_ec.public_bytes(serialization.Encoding.DER).hex())
    w("")
    w("/// Refusal-case leaves from the same CA: one expired in 2021, one covering only")
    w("/// wronghost.example.")
    w('pub const V_LEAF_EXPIRED_DER: str = "%s"' % leaf_expired.public_bytes(serialization.Encoding.DER).hex())
    w('pub const V_LEAF_WRONGHOST_DER: str = "%s"' % leaf_wronghost.public_bytes(serialization.Encoding.DER).hex())
    w("")
    w("/// The fixed handshake inputs: the seed, the randomness it stretches, the client's")
    w("/// ephemeral keys, and the server randoms of the three scenarios.")
    w('pub const V_SEED: str = "%s"' % SEED.hex())
    w('pub const V_CR: str = "%s"' % cr.hex())
    w('pub const V_DC: str = "%s"' % dc.hex())
    w('pub const V_QC: str = "%s"' % qc.hex())
    w('pub const V_KC: str = "%s"' % kc.hex())
    w('pub const V_QCX: str = "%s"' % qcx.hex())
    w('pub const V_SR_A: str = "%s"' % sr_a.hex())
    w('pub const V_SR_B: str = "%s"' % sr_b.hex())
    w('pub const V_SR_C: str = "%s"' % sr_c.hex())
    w("")
    w("/// The server hello done, the same in every scenario.")
    w('pub const V_SHD: str = "%s"' % rec_plain(22, hs(14, b"")).hex())
    w("")

    # Scenario A: RSA certificate, ECDHE-RSA-AES128-GCM-SHA256, P-256, extended master.
    params_a = b"\x03\x00\x17\x41" + qs_a
    sig_a = leaf_rsa_key.sign(
        cr + sr_a + params_a,
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
        hashes.SHA256())
    z_a = p256_shared(ds_a, qc)
    assert len(z_a) == 32 and z_a != b"\x00" * 32
    emit_scenario(w, "A", ch, cr, 0xC02F, sr_a,
                  leaf_rsa.public_bytes(serialization.Encoding.DER), params_a, qc,
                  sig_a, 0x0804, True, "sha256", z_a)

    # Scenario B: ECDSA certificate, ECDHE-ECDSA-AES128-GCM-SHA256, P-256, classic master.
    params_b = b"\x03\x00\x17\x41" + qs_b
    sig_b = leaf_ec_key.sign(cr + sr_b + params_b, ec.ECDSA(hashes.SHA256()))
    z_b = p256_shared(ds_b, qc)
    assert len(z_b) == 32 and z_b != b"\x00" * 32
    emit_scenario(w, "B", ch, cr, 0xC02B, sr_b,
                  leaf_ec.public_bytes(serialization.Encoding.DER), params_b, qc,
                  sig_b, 0x0403, False, "sha256", z_b)

    # Scenario C: RSA certificate, ECDHE-RSA-AES256-GCM-SHA384, X25519, extended master.
    params_c = b"\x03\x00\x1d\x20" + qx_c
    sig_c = leaf_rsa_key.sign(
        cr + sr_c + params_c,
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
        hashes.SHA256())
    z_c = x25519_shared(dx_c, qcx)
    assert len(z_c) == 32 and z_c != b"\x00" * 32
    emit_scenario(w, "C", ch, cr, 0xC030, sr_c,
                  leaf_rsa.public_bytes(serialization.Encoding.DER), params_c, qcx,
                  sig_c, 0x0804, True, "sha384", z_c)

    text = "\n".join(out) + "\n"
    with open("kernel/tls12_vectors_tests.blood", "w") as f:
        f.write(text)
    print("wrote kernel/tls12_vectors_tests.blood:", len(text), "bytes")
    print("CR =", cr.hex())
    print("DC =", dc.hex())
    print("QC =", qc.hex()[:32], "...")


if __name__ == "__main__":
    main()