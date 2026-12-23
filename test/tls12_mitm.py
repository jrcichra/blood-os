#!/usr/bin/env python3
"""A tampering relay for the TLS 1.2 refusal cases: it sits between the harness
and the real server and does one of three things to the server's flight.

    python3 test/tls12_mitm.py RELAY_PORT SERVER_PORT MODE

  sigflip  flip one byte of the ServerKeyExchange signature, so the client must
           refuse the key exchange signature.
  recflip  flip one byte of the first Certificate record, so the chain check must
           refuse the certificate.
  cut      let the ServerHelloDone through, then hang up mid-handshake; the client
           must report the transport ending.

Everything else is forwarded untouched. The relay exits after its verdict window.
"""
import socket
import struct
import sys
import threading
import time


def records_of(blob):
    out = []
    i = 0
    while i + 5 <= len(blob):
        ln = struct.unpack(">H", blob[i + 3:i + 5])[0]
        out.append((blob[i], blob[i + 5:i + 5 + ln]))
        i += 5 + ln
    return out


def main():
    relay_port = int(sys.argv[1])
    server_port = int(sys.argv[2])
    mode = sys.argv[3]

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", relay_port))
    listener.listen(1)
    up = socket.create_connection(("127.0.0.1", server_port), 5)
    print("listening", flush=True)
    cli, _ = listener.accept()

    stop = threading.Event()

    def pump_c2s():
        # the client's side is forwarded untouched; when the relay cuts, writes fail
        cli.settimeout(0.5)
        try:
            while not stop.is_set():
                d = cli.recv(65536)
                if not d:
                    break
                up.sendall(d)
        except (OSError, socket.timeout):
            pass

    def s2c():
        up.settimeout(0.5)
        buf = b""
        saw_sh = False
        saw_shd = False
        flipped_sig = False
        flipped_rec = False
        try:
            while not stop.is_set() and not saw_shd:
                try:
                    d = up.recv(65536)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not d:
                    break
                buf += d
                # forward whole records only, so a flip lands inside one record
                recs = records_of(buf)
                consumed = 0
                for ty, b in recs:
                    rlen = 5 + len(b)
                    body = b
                    if mode == "sigflip" and not flipped_sig:
                        # a handshake record whose payload starts with type 12
                        if ty == 22 and len(b) > 5 and b[0] == 12:
                            body = bytearray(b)
                            body[-1] ^= 0xFF
                            flipped_sig = True
                    if mode == "recflip" and not flipped_rec and saw_sh:
                        if ty == 22 and len(b) > 5 and b[0] == 11:
                            body = bytearray(b)
                            body[-1] ^= 0xFF
                            flipped_rec = True
                    if ty == 22 and len(b) > 4:
                        if b[0] == 2:
                            saw_sh = True
                        if b[0] == 14:
                            saw_shd = True
                    cli.sendall(bytes(body) if isinstance(body, bytearray) else body)
                    consumed += rlen
                buf = buf[consumed:]
        except OSError:
            pass
        if mode == "cut" and saw_shd:
            time.sleep(0.3)

    t = threading.Thread(target=pump_c2s)
    t2 = threading.Thread(target=s2c)
    t.start()
    t2.start()
    t2.join(timeout=10)
    stop.set()
    # let the client see the end
    for s in (cli, up):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    time.sleep(0.5)
    t.join(timeout=2)
    try:
        cli.close()
    except OSError:
        pass
    try:
        up.close()
    except OSError:
        pass
    print(f"mitm {mode}: done")
    return 0


if __name__ == "__main__":
    sys.exit(main())