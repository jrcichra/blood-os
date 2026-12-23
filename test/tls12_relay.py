#!/usr/bin/env python3
"""Discovers what a real TLS 1.2 server expects from our client by relaying one
handshake and re-sealing the client's Finished record with candidate derivations.

    python3 test/tls12_relay.py RELAY_PORT SERVER_PORT VARIANT

The client uses the fixed 0xC7 seed, so every candidate master secret is
computable here. The relay forwards everything untouched except the first
sealed client record, which it replaces with the variant's own. It prints
whether the server took it (sealed records back, no alert) or refused it.
"""
import hashlib
import hmac
import importlib.util
import os
import socket
import struct
import sys
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("v", REPO + "/test/tls12_vectors.py")
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

SEED = v.SEED


def prf(secret, label, seed, n, alg="sha256"):
    return v.prf(alg, secret, label, seed, n)


def records_of(blob):
    out = []
    i = 0
    while i + 5 <= len(blob):
        ln = struct.unpack(">H", blob[i + 3:i + 5])[0]
        out.append((blob[i], blob[i + 5:i + 5 + ln]))
        i += 5 + ln
    return out


def hs_msgs(recs, types):
    out = []
    buf = b""
    for t, b in recs:
        if t != 22:
            continue
        buf += b
        while len(buf) >= 4:
            ln = int.from_bytes(buf[1:4], "big")
            if len(buf) < 4 + ln:
                break
            if buf[0] in types:
                out.append(buf[:4 + ln])
            buf = buf[4 + ln:]
    return out


def variant_master(name, msgs, cfin, ccs, cr, sr, z):
    """(master, finished_seed) for one candidate derivation."""
    ch, sh, cert, ske, shd, cke = msgs
    T = ch + sh + cert + ske + shd
    h = hashlib.sha256
    fin_seed = h(T + cke).digest()
    if name == "base" or name in ("seq1", "ne1", "nerand"):
        # the seq/ne variants seal with the base master but a different nonce or AAD seq
        return prf(z, b"extended master secret", h(T + cke).digest(), 48), fin_seed
    if name == "nocke":
        return prf(z, b"extended master secret", h(T).digest(), 48), fin_seed
    if name == "withcfin":
        return prf(z, b"extended master secret", h(T + cke + cfin).digest(), 48), fin_seed
    if name == "withccs":
        return prf(z, b"extended master secret", h(T + cke + ccs).digest(), 48), fin_seed
    if name == "classic":
        return prf(z, b"master secret", cr + sr, 48), fin_seed
    if name == "bodies":
        body = b"".join(m[4:] for m in msgs)
        return prf(z, b"extended master secret", h(body).digest(), 48), fin_seed
    if name == "recfull":
        full = b"".join(bytes([22, 3, 3]) + len(m).to_bytes(2, "big") + m for m in msgs)
        return prf(z, b"extended master secret", h(full).digest(), 48), fin_seed
    if name == "sha384seed":
        h2 = hashlib.sha384
        return prf(z, b"extended master secret", h2(T + cke).digest(), 48, "sha384"), fin_seed
    if name == "noshd":
        return prf(z, b"extended master secret", h(ch + sh + cert + ske + cke).digest(), 48), fin_seed
    if name == "sha1seed":
        h1 = hashlib.sha1
        return prf(z, b"extended master secret", h1(T + cke).digest(), 48), fin_seed
    if name == "withsccs":
        return prf(z, b"extended master secret", h(T + cke + ccs).digest(), 48), fin_seed
    raise SystemExit("unknown variant " + name)


def main():
    relay_port = int(sys.argv[1])
    server_port = int(sys.argv[2])
    name = sys.argv[3]

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", relay_port))
    listener.listen(1)
    up = socket.create_connection(("127.0.0.1", server_port), 5)
    cli, _ = listener.accept()
    s2c = []
    stop = threading.Event()

    def pump_s2c():
        up.settimeout(0.5)
        try:
            while not stop.is_set():
                d = up.recv(65536)
                if not d:
                    break
                s2c.append(d)
                cli.sendall(d)
        except (OSError, socket.timeout):
            pass

    t = threading.Thread(target=pump_s2c)
    t.start()

    # forward the client's records one by one; the first sealed record after the
    # change_cipher_spec is the Finished, and that one gets replaced
    cli.settimeout(8)
    buf = b""
    fin_sent = False
    fin_body = b""
    tail = b""
    pre_all = b""
    seen_ccs = False
    deadline = time.time() + 8
    while not fin_sent and time.time() < deadline:
        try:
            d = cli.recv(65536)
        except socket.timeout:
            continue
        except OSError:
            break
        if not d:
            break
        buf += d
        recs = records_of(buf)
        consumed = 0
        out = b""
        for ty, b in recs:
            rlen = 5 + len(b)
            if ty == 20:
                seen_ccs = True
            elif seen_ccs and ty == 22:
                # the client's Finished: remember it, do not forward it
                fin_body = b
                consumed += rlen
                fin_sent = True
                break
            out += buf[consumed:consumed + rlen]
            consumed += rlen
        if out:
            up.sendall(out)
        pre_all += out
        if fin_sent:
            tail = buf[consumed:]
            break
        buf = buf[consumed:]
    if not fin_sent:
        print(f"{name}: never saw the client's sealed record")
        return 1
    pre = pre_all

    # the server's flight must be in by now
    time.sleep(0.4)
    down_msgs = hs_msgs(records_of(b"".join(s2c)), (2, 11, 12, 14))
    if len(down_msgs) < 4:
        print(f"{name}: server flight incomplete ({len(down_msgs)} messages)")
        return 1
    up_msgs = hs_msgs(records_of(pre), (1, 16))
    if len(up_msgs) < 2:
        print(f"{name}: client flight incomplete ({len(up_msgs)} messages)")
        return 1
    ch, cke = up_msgs[0], up_msgs[1]
    sh, cert, ske, shd = down_msgs[:4]
    ccs = b"\x14\x03\x03\x00\x01\x01"
    cr = ch[6:38]
    sr = sh[6:38]
    p = ske[4:]
    point = p[4:4 + p[3]]
    z = v.p256_shared(v.p256_scalar(SEED), point)

    # sanity: the base model must open the client's own record
    base_master, base_fin_seed = variant_master("base", [ch, sh, cert, ske, shd, cke], b"", ccs, cr, sr, z)
    kb0 = prf(base_master, b"key expansion", sr + cr, 40)
    try:
        ne = fin_body[:8]
        pt = v.AESGCM(kb0[0:16]).decrypt(kb0[32:36] + ne, fin_body[8:],
                                         (0).to_bytes(8, "big") + bytes([22, 3, 3]) + (len(fin_body) - 24).to_bytes(2, "big"))
        cfin = pt
    except Exception:
        print(f"{name}: base model could NOT open the client's record — relay premise broken")
        return 1

    master, fin_seed = variant_master(name, [ch, sh, cert, ske, shd, cke], cfin, ccs, cr, sr, z)
    kb = prf(master, b"key expansion", sr + cr, 40)
    ckey, civ = kb[0:16], kb[32:36]
    vd = prf(master, b"client finished", fin_seed, 12)
    fin_msg = bytes([20, 0, 0, 12]) + vd
    # the seal variants: which sequence number the AAD carries, and which explicit
    # nonce rides on the wire
    aad_seq = 0
    ne = (0).to_bytes(8, "big")
    if name == "seq1":
        aad_seq = 1
        ne = (1).to_bytes(8, "big")
    elif name == "ne1":
        ne = (1).to_bytes(8, "big")
    elif name == "nerand":
        ne = bytes.fromhex("e6840eb7dc0fb11a")
    aad = aad_seq.to_bytes(8, "big") + bytes([22, 3, 3]) + len(fin_msg).to_bytes(2, "big")
    ct = v.AESGCM(ckey).encrypt(civ + ne, fin_msg, aad)
    sealed = bytes([22, 3, 3]) + (8 + len(fin_msg) + 16).to_bytes(2, "big") + ne + ct
    up.sendall(pre)
    up.sendall(sealed)
    if tail:
        up.sendall(tail)

    # wait for the server's reaction
    time.sleep(2.0)
    stop.set()
    t.join(timeout=2)
    try:
        cli.close()
    except OSError:
        pass
    try:
        up.close()
    except OSError:
        pass
    down = b"".join(s2c)
    down_recs = records_of(down)
    alert = any(ty == 21 for ty, _ in down_recs)
    ccs_idx = None
    for i, (ty, _) in enumerate(down_recs):
        if ty == 20:
            ccs_idx = i
    sealed_back = ccs_idx is not None and any(
        ty == 22 and len(b) > 16 for ty, b in down_recs[ccs_idx + 1:])
    print(f"{name}: alert={alert} sealed_back={sealed_back} s2c_bytes={len(down)}")
    return 0 if (sealed_back and not alert) else 1


if __name__ == "__main__":
    sys.exit(main())