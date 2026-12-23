#!/usr/bin/env python3
"""Captures a live BloodOS tls12 client <-> TLS 1.2 server exchange through a
relaying socket, then re-derives everything in Python (the same maths
test/tls12_vectors.py proves) and says whose bytes do not add up.

    python3 test/tls12_capture.py RELAY_PORT SERVER_PORT

The client's key material comes from the fixed 0xC7 seed the e2e driver uses, so
the shared secret is recomputable here even though the private key never travels.
Exits 0 when both Finished messages decrypt and verify, 1 otherwise.
"""
import hashlib
import importlib.util
import socket
import struct
import sys
import threading
import time

spec = importlib.util.spec_from_file_location("v", "test/tls12_vectors.py")
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

SEED = v.SEED
SUITE_HASH = {0xC02B: "sha256", 0xC02F: "sha256", 0xC02C: "sha384", 0xC030: "sha384"}
PRF_LABEL = {"sha256": b"TLS v1.2 finished"}  # unused; prf below is RFC 5245


def capture(relay_port, server_port, seconds=4, server_host="127.0.0.1"):
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", relay_port))
    listener.listen(1)
    up = socket.create_connection((server_host, server_port), 8)
    cli, _ = listener.accept()
    log = {"c2s": [], "s2c": []}

    def pump(src, dst, key):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                log[key].append(data)
                dst.sendall(data)
        except OSError:
            pass

    t1 = threading.Thread(target=pump, args=(cli, up, "c2s"))
    t2 = threading.Thread(target=pump, args=(up, cli, "s2c"))
    t1.start()
    t2.start()
    time.sleep(seconds)
    for s in (cli, up):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    t1.join(timeout=2)
    t2.join(timeout=2)
    return b"".join(log["c2s"]), b"".join(log["s2c"])


def records(blob):
    out = []
    i = 0
    while i + 5 <= len(blob):
        typ = blob[i]
        ln = struct.unpack(">H", blob[i + 3:i + 5])[0]
        out.append((typ, blob[i + 5:i + 5 + ln]))
        i += 5 + ln
    return out


def handshake_messages(recs):
    """Handshake messages in order, headers included; CCS records excluded."""
    msgs = []
    buf = b""
    for typ, body in recs:
        if typ != 22:
            continue
        buf += body
        while len(buf) >= 4:
            ln = int.from_bytes(buf[1:4], "big")
            if len(buf) < 4 + ln:
                break
            msgs.append(buf[:4 + ln])
            buf = buf[4 + ln:]
    return msgs


def unseal(key, iv, seq, rec_type, version, body):
    """One TLS 1.2 AEAD record (RFC 5246 §6.2.3.3, RFC 5288 §3): the body is the 8-byte
    explicit nonce, then ciphertext and tag; the AEAD nonce is iv || explicit part; the
    AAD binds this side's sequence number, the header fields and the plaintext length."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ne = body[:8]
    ct = body[8:]
    pt_len = len(ct) - 16
    aad = struct.pack(">Q", seq) + bytes([rec_type, version >> 8, version & 0xFF]) + struct.pack(">H", pt_len)
    return AESGCM(key).decrypt(iv + ne, ct, aad)


def main():
    relay_port = int(sys.argv[1])
    server_port = int(sys.argv[2])
    server_host = sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1"
    c2s, s2c = capture(relay_port, server_port, 4, server_host)
    print(f"captured {len(c2s)} up, {len(s2c)} down")
    open("build/capture-c2s.bin", "wb").write(c2s)
    open("build/capture-s2c.bin", "wb").write(s2c)

    up_recs = records(c2s)
    down_recs = records(s2c)
    print("client records:", [(t, len(b)) for t, b in up_recs])
    print("server records:", [(t, len(b)) for t, b in down_recs])

    up_msgs = handshake_messages(up_recs)
    down_msgs = handshake_messages(down_recs)
    for m in up_msgs:
        print(f"  up   hs type {m[0]} len {int.from_bytes(m[1:4], 'big')}")
    for m in down_msgs:
        print(f"  down hs type {m[0]} len {int.from_bytes(m[1:4], 'big')}")
    if len(up_msgs) < 2 or len(down_msgs) < 4:
        print("INCOMPLETE: the exchange did not get far enough to judge")
        return 1

    # the client's Finished is sealed, so it never shows up as a plaintext message
    ch, cke_msg = up_msgs[0], up_msgs[1]
    sh, cert, ske, shd = down_msgs[0], down_msgs[1], down_msgs[2], down_msgs[3]

    # --- ClientHello ---
    cr = ch[6:38]
    print(f"CH: version {ch[4:6].hex()} sid_len {ch[38]} cr {cr.hex()[:16]}...")

    # --- ServerHello ---
    body = sh[4:]
    sr = body[2:34]
    sid_len = body[34]
    suite = struct.unpack(">H", body[35 + sid_len:37 + sid_len])[0]
    ext_total = struct.unpack(">H", body[38 + sid_len:40 + sid_len])[0]
    exts = body[40 + sid_len:40 + sid_len + ext_total]
    ems = False
    i = 0
    while i + 4 <= len(exts):
        et, el = struct.unpack(">HH", exts[i:i + 4])
        if et == 23:
            ems = True
        i += 4 + el
    print(f"SH: ver {body[0:2].hex()} sid_len {sid_len} suite {suite:#06x} ems {ems} exts {exts.hex()}")
    if suite not in SUITE_HASH:
        print(f"unknown suite {suite:#06x}")
        return 1
    alg = SUITE_HASH[suite]
    h = hashlib.sha256 if alg == "sha256" else hashlib.sha384
    klen = 16 if alg == "sha256" else 32

    # --- SKE ---
    p = ske[4:]
    named = struct.unpack(">H", p[1:3])[0]
    plen = p[3]
    point = p[4:4 + plen]
    print(f"SKE: curve {named} point {plen} bytes; rest {p[4 + plen:].hex()[:24]}...")

    # --- client key material from the fixed seed ---
    cpoint = cke_msg[5:]  # hs header(4) + length byte(1)
    print(f"CKE: point {len(cpoint)} bytes: {cpoint.hex()[:16]}...")
    if named == 23:
        d = v.p256_scalar(SEED)
        expect = v.p256_public(d)
        z = v.p256_shared(d, point)
    elif named == 29:
        k = v.hkdf32(SEED, b"tls12 x25519")
        expect = v.x25519_public(k)
        z = v.x25519_shared(k, point)
    else:
        print(f"curve {named} is not one this client speaks")
        return 1
    if cpoint != expect:
        print(f"MISMATCH: the client sent a {named}-curve point that the seed does not produce")
        print(f"  sent:     {cpoint.hex()}")
        print(f"  expected: {expect.hex()}")
        return 1
    print("CKE point matches the seed's public key: the client used the right curve")

    # --- master secret, key block ---
    transcript = ch + sh + cert + ske + shd
    if ems:
        master = v.prf(alg, z, b"extended master secret", h(transcript + cke_msg).digest(), 48)
    else:
        master = v.prf(alg, z, b"master secret", cr + sr, 48)
    kb = v.prf(alg, master, b"key expansion", sr + cr, 2 * klen + 8)
    ckey, skey = kb[0:klen], kb[klen:2 * klen]
    civ, siv = kb[2 * klen:2 * klen + 4], kb[2 * klen + 4:]
    print(f"z {z.hex()[:16]}... master {master.hex()[:16]}...")

    # --- client Finished: decrypt with the client write key, seq 0 ---
    fin_recs = [b for t, b in up_recs if t == 22 and len(b) > 16]
    if not fin_recs:
        print("no sealed client record arrived")
        return 1
    fin_body = fin_recs[-1]
    vd_c = v.prf(alg, master, b"client finished", h(transcript + cke_msg).digest(), 12)
    expect_fin = bytes([20]) + len(vd_c).to_bytes(3, "big") + vd_c
    try:
        plain = unseal(ckey, civ, 0, 22, 0x0303, fin_body)
        print("client Finished decrypts; verify_data",
              "MATCHES" if plain == expect_fin else f"DIFFERS (got {plain.hex()[:24]}, want {expect_fin.hex()[:24]})")
    except Exception as e:
        print(f"CLIENT FINISHED did not decrypt with the derived key: {e!r}")
        # bisect: try the obvious variants so the divergence can be named
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        import struct as st
        ct = fin_body[:-16]
        tag = fin_body[-16:]
        for seq_try in (0, 1):
            for plen_try in (len(expect_fin), len(expect_fin) + 8):
                aad = st.pack(">Q", seq_try) + bytes([22, 3, 3]) + st.pack(">H", plen_try)
                nonce = civ + st.pack(">Q", seq_try)
                try:
                    AESGCM(ckey).decrypt(nonce, ct, aad)
                    print(f"  variant DID open: seq {seq_try}, aad len {plen_try}")
                except Exception:
                    pass
        # and what the record would look like with the derived key
        nonce = civ + (0).to_bytes(8, "big")
        aad = (0).to_bytes(8, "big") + bytes([22, 3, 3]) + len(expect_fin).to_bytes(2, "big")
        want = bytes([22, 3, 3]) + len(expect_fin + b"").to_bytes(2, "big")
        sealed = AESGCM(ckey).encrypt(nonce, expect_fin, aad)
        print(f"  client sent:  160303{fin_body.hex()[:4]} {fin_body.hex()}")
        print(f"  derived would 160303{len(sealed).to_bytes(2,'big').hex()} {sealed.hex()}")
        return 1
    if plain != expect_fin:
        return 1

    # --- server Finished: decrypt with the server write key, seq 0 ---
    sfin_bodies = [b for t, b in down_recs if t == 22 and len(b) > 20]
    if not sfin_bodies:
        print("the server never sent its Finished — it refused ours first")
        return 1
    try:
        plain_s = unseal(skey, siv, 0, 22, 0x0303, sfin_bodies[-1])
    except Exception as e:
        print(f"SERVER FINISHED did not decrypt with the derived key: {e!r}")
        print("-> the client's view of the key block differs from this derivation")
        return 1
    vd_s = v.prf(alg, master, b"server finished", h(transcript + cke_msg + bytes(plain)).digest(), 12)
    expect_fin_s = bytes([20]) + len(vd_s).to_bytes(3, "big") + vd_s
    ok_s = plain_s == expect_fin_s
    print("server Finished decrypts; verify_data", "MATCHES" if ok_s else f"DIFFERS (got {plain_s.hex()[:24]}, want {expect_fin_s.hex()[:24]})")
    if not ok_s:
        return 1
    print("BOTH FINISHED MESSAGES VERIFY: the derivation is consistent end to end")
    return 0


if __name__ == "__main__":
    sys.exit(main())