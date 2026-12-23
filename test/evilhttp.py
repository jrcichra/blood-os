#!/usr/bin/env python3
"""A server that misbehaves on purpose, so the kernel's refusals can be watched
rather than guessed. Each mode answers one GET badly, the way the task lists
them: endless headers, endless chunks, chunk sizes near 2^64, a Content-Length
that lies in both directions, a gzip bomb, one byte per second, 5000 cookies, a
redirect loop, and connections cut at random places.

    python3 test/evilhttp.py MODE PORT [SECONDS]

It serves until the seconds run out (or forever, when they are not given).
"""
import os
import random
import socket
import sys
import threading
import time

MODE = sys.argv[1]
PORT = int(sys.argv[2])
SECS = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0

T0 = time.time()
lock = threading.Lock()


def note(line):
    with lock:
        print("%.2f %s" % (time.time() - T0, line), flush=True)


def read_request(c):
    buf = b""
    while b"\r\n\r\n" not in buf:
        d = c.recv(4096)
        if not d:
            return None
        buf += d
    return buf.split(b"\r\n\r\n", 1)[0]


def send(c, data):
    try:
        c.sendall(data)
    except OSError:
        pass


def handle(c, rnd):
    head = read_request(c)
    if head is None:
        return
    note("REQ %s" % head.split(b"\r\n")[0].decode(errors="replace"))
    if MODE == "headers":
        # header lines forever: no blank line, no end
        i = 0
        while True:
            send(c, b"X-Endless-%d: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\r\n" % i)
            i += 1
            if i % 64 == 0:
                time.sleep(0.01)
    elif MODE == "chunks":
        # chunked, and the chunks never end
        send(c, b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
        i = 0
        while True:
            send(c, b"10\r\n0123456789abcdef\r\n")
            i += 1
            if i % 64 == 0:
                time.sleep(0.01)
    elif MODE == "bigchunk":
        send(c, b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                b"FFFFFFFFFFFFFFFF\r\n")
        time.sleep(0.2)
        send(c, b"0123456789abcdef")
    elif MODE == "liebig":
        # says a million bytes, sends ten and hangs up
        send(c, b"HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\n0123456789")
        time.sleep(0.2)
    elif MODE == "liesmall":
        # says five bytes, sends five thousand
        send(c, b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n" + b"x" * 5000)
    elif MODE == "gzbomb":
        # a gzip that opens to hundreds of megabytes of zeroes
        import gzip
        bomb = gzip.compress(b"\x00" * (300 * 1024 * 1024), 9)
        send(c, b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: "
                + str(len(bomb)).encode() + b"\r\n\r\n" + bomb)
    elif MODE == "drip":
        # one byte per second
        send(c, b"HTTP/1.1 200 OK\r\nContent-Length: 36\r\n\r\n")
        for i in range(36):
            time.sleep(1.0)
            send(c, b"abcdefghijklmnopqrstuvwxyz0123456789"[i:i + 1])
    elif MODE == "cookies":
        # five thousand cookies in one answer
        out = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
        pre = b"HTTP/1.1 200 OK\r\n"
        for i in range(5000):
            pre += b"Set-Cookie: c%d=v%d; Path=/\r\n" % (i, i)
        pre += b"Content-Length: 2\r\n\r\nok"
        send(c, pre)
    elif MODE == "loop":
        # a redirect to itself, forever
        send(c, b"HTTP/1.1 302 Found\r\nLocation: http://%s:%d/loop\r\n"
                b"Content-Length: 0\r\n\r\n" % (b"127.0.0.1", PORT))
    elif MODE == "cut":
        # part of an answer, then the connection dies mid-response
        rnd.seed(int(time.time() * 1000) % 100000)
        send(c, b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n" + b"y" * rnd.randrange(1, 400))
        time.sleep(0.1)
    else:
        send(c, b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
    try:
        c.close()
    except OSError:
        pass


listener = socket.socket()
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", PORT))
listener.listen(8)
note("LISTEN %s %d" % (MODE, PORT))
while True:
    if SECS > 0.0 and time.time() - T0 > SECS:
        break
    try:
        listener.settimeout(1.0)
        c, _ = listener.accept()
    except socket.timeout:
        continue
    except OSError:
        break
    threading.Thread(target=handle, args=(c, random.Random(7)), daemon=True).start()
listener.close()
note("done")