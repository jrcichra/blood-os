#!/usr/bin/env python3
"""A HTTP/1.1 keep-alive server for the kernel's pool test: it answers GETs with
a counted length and keeps the connection, and it writes one line per request
and per closed connection to the stats file, so the test can tell whether the
kernel reused one connection for all of them or opened a new one each time.

    python3 test/ka_server.py STATS_FILE PORT
"""
import socket
import sys
import threading

stats_path = sys.argv[1]
port = int(sys.argv[2])

FILES = {
    b"/a.txt": b"the first file, served over a connection that stays open\n",
    b"/b.txt": b"the second file, on the very same connection\n",
    b"/plain.txt": b"plain\n",
}

lock = threading.Lock()
logf = open(stats_path, "w")


def note(line):
    with lock:
        logf.write(line + "\n")
        logf.flush()


def handle(c, n):
    reqs = 0
    buf = b""
    c.settimeout(30)
    try:
        while True:
            d = c.recv(65536)
            if not d:
                break
            buf += d
            while b"\r\n\r\n" in buf:
                head, buf = buf.split(b"\r\n\r\n", 1)
                line = head.split(b"\r\n")[0]
                parts = line.split(b" ")
                path = parts[1] if len(parts) > 1 else b"/"
                for hl in head.split(b"\r\n")[1:]:
                    if hl.lower().startswith(b"cookie:"):
                        note("COOKIE conn=%d %s" % (n, hl.decode()))
                body = FILES.get(path, b"no such file\n")
                # the plain answer carries no Set-Cookie: it may be kept in
                # memory, which is what the fifth get proves
                cookie = b"" if path == b"/plain.txt" else b"Set-Cookie: ka=1; Path=/\r\n"
                resp = (b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode()
                        + b"\r\nContent-Type: text/plain\r\n" + cookie
                        + b"Cache-Control: max-age=60\r\nETag: \"ka1\"\r\nConnection: keep-alive\r\n\r\n" + body)
                c.sendall(resp)
                reqs += 1
                note("REQ conn=%d path=%s" % (n, path.decode()))
    except (OSError, socket.timeout):
        pass
    note("CONN %d closed after %d requests" % (n, reqs))
    try:
        c.close()
    except OSError:
        pass


listener = socket.socket()
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", port))
listener.listen(8)
note("LISTEN %d" % port)
n = 0
while True:
    try:
        c, _ = listener.accept()
    except OSError:
        break
    n += 1
    note("CONN %d opened" % n)
    threading.Thread(target=handle, args=(c, n), daemon=True).start()