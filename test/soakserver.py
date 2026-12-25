#!/usr/bin/env python3
"""The soak's own server: a thread per connection, so a fetch never waits on
the last one. Answers any request with the yardstick page."""
import socket, threading, sys

BODY = b"soak yardstick page\n"
# the js-budget page: a budgeted payload of a size the serial line carries in
# a few turns, so the soak can run it beside four spins
JSBODY = b"js-budget page\n" + b"// budget 1000 steps per frame\n" * 40

def serve(conn):
    try:
        conn.settimeout(5.0)
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 8192:
            b = conn.recv(2048)
            if not b:
                break
            data += b
        line = data.split(b"\r\n")[0]
        body = JSBODY if b"/jsbudget" in line else BODY
        head = b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\nContent-Length: %d\r\n\r\n" % len(body)
        conn.sendall(head + body)
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass

def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8097
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(64)
    while True:
        conn, _ = s.accept()
        threading.Thread(target=serve, args=(conn,), daemon=True).start()

if __name__ == "__main__":
    main()
