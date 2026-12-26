#!/usr/bin/env python3
"""TASK37 point 2: the https yardstick. The ring-3 browser fetches the fixture
page over TLS from a small Python server -- the ssl module, the same fixture
certificate the kernel was built with -- N times in one boot. Every run's
picture is read back by `hex`, its sha256 printed, and it must stand the
masked compare against the host program's render of the same page.

`openssl s_server -www` stops serving after about two connections; this
server takes as many as the session asks for, one per connection, and then
closes it (the browser speaks HTTP/1.0 and reads the body to the end).

usage (from the takein directory):
  python3 -I test/tlsyard.py [N] [PORT]      default N=10, PORT=18483
exit 0 when every run's picture matches the host render.
"""
import hashlib
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 18483
SERVE = "--serve" in sys.argv          # a listener and nothing else
OUT = "build/tlsyard"
PAGE = "page.html"
FIX = os.path.join("..", "test", "tls-fixtures")     # the fixture PKI at the repo root
WWW = os.path.join("..", "test", "httpwww", PAGE)    # the page the http yard uses


def fsbin_decode(data):
    """The file system's carrying of bytes (kernel/fsbin.blood): a byte at or
    above 128 stands as the two UTF-8 bytes of the code point equal to it."""
    out = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        if c < 128:
            out.append(c)
            i += 1
        elif c >= 0xC0 and i + 1 < len(data) and (data[i + 1] & 0xC0) == 0x80:
            cp = ((c & 0x1F) << 6) | (data[i + 1] & 0x3F)
            out.append(cp & 0xFF)
            i += 2
        else:
            out.append(c)
            i += 1
    return bytes(out)


def serve(page, SERVE):
    """One TLS listener: the fixture leaf, TLS 1.2, the suites the client speaks."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(FIX, "leaf.crt"), os.path.join(FIX, "leaf.key"))
    # the client speaks 1.3 first, as every real server does: the yard's server
    # stands both versions
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384")
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", PORT))
    srv.listen(32)

    def turn():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            try:
                t = ctx.wrap_socket(c, server_side=True)
                t.settimeout(15)
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = t.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                head = b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n"
                body = page
                if SERVE:
                    # the chain page: every connection stands its own fetch and
                    # asks for the next one, so one window fetches again and again
                    SERVE[0] += 1
                    body = ("<html><body><h1>https %d</h1><script>console.log(\"fetchOK%d\");"
                            " setTimeout(function () { location.href = \"/chain.html\"; }, 200);"
                            "</script></body></html>" % (SERVE[0], SERVE[0])).encode()
                t.sendall(head + body)
                # the client refuses a transport that ends without close_notify:
                # unwrap sends it, then the plain socket closes
                try:
                    t.unwrap().close()
                except OSError:
                    try:
                        t.close()
                    except OSError:
                        pass
            except OSError:
                try:
                    c.close()
                except OSError:
                    pass

    th = threading.Thread(target=turn, daemon=True)
    th.start()
    return srv


def main():
    if SERVE:
        counter = [0]
        srv = serve(b"", counter)
        print("serving on %d" % PORT, flush=True)
        while True:
            time.sleep(1)
        return
    os.makedirs(OUT, exist_ok=True)
    shutil.copy(WWW, os.path.join(OUT, PAGE))
    host = os.path.join(OUT, "host.png")
    subprocess.run(["./build/browser", "file://" + os.path.abspath(os.path.join(OUT, PAGE)), host],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True)
    page = open(os.path.join(OUT, PAGE), "rb").read()
    srv = serve(page, 0)
    try:
        time.sleep(0.5)
        lines = []
        expect = []
        # The test root stands in a file of the machine's tree, written by the
        # console's echo line by line, and the launch stands its path: a test
        # root whose key is in the repo never stands in the program.
        ca = open(os.path.join(FIX, "ca.pem"), "r").read().splitlines()
        lines.append("echo %s > /ca.pem" % ca[0])
        for ln in ca[1:]:
            lines.append("echo %s >> /ca.pem" % ln)
        for i in range(1, N + 1):
            lines.append("run browser https://10.0.2.2:%d/%s /c%d.png /ca.pem" % (PORT, PAGE, i))
            lines.append("echo mark%d" % i)
            lines.append("hex /c%d.png" % i)
            expect.append("mark%d" % i)
        lines.append("off")
        with open("test/tlsyard.txt", "w") as fh:
            fh.write("\n".join(lines) + "\n")
        with open("test/tlsyard.expect", "w") as fh:
            fh.write("\n".join(expect) + "\n")
        t0 = time.time()
        # a failed TLS run costs its guard plus the hex dump: 45 s per run covers
        # the failure case, or the boot is killed mid-measure and the count is short
        secs = 60 + 45 * N
        try:
            res = subprocess.run(["sh", "test/boot.sh", "tlsyard", str(secs)],
                                 capture_output=True, text=True, timeout=secs + 180)
            boot_rc, log = res.returncode, res.stdout + res.stderr
        finally:
            os.remove("test/tlsyard.txt")
            os.remove("test/tlsyard.expect")
        open(os.path.join(OUT, "boot.log"), "w").write(log)
        print("boot rc=%d in %.0f s" % (boot_rc, time.time() - t0))
    finally:
        srv.close()

    log = log.replace("\r", "")
    marks = list(re.finditer(r"^mark(\d+)$", log, re.M))
    bad = 0
    for k, m in enumerate(marks):
        i = int(m.group(1))
        end = marks[k + 1].start() if k + 1 < len(marks) else len(log)
        hexonly = "".join(re.findall(r"^[0-9a-f]+$", log[m.end():end], re.M))
        name = os.path.join(OUT, "run%02d.png" % i)
        if not hexonly:
            print("run %2d: no picture" % i)
            bad += 1
            continue
        data = fsbin_decode(bytes.fromhex(hexonly))
        open(name, "wb").write(data)
        sha = hashlib.sha256(data).hexdigest()[:16]
        cmp = subprocess.run(["sh", "test/pngcmp.sh", host, name], capture_output=True, text=True)
        ae = re.search(r"AE:\s*(\d+)", cmp.stdout + cmp.stderr)
        same = cmp.returncode == 0 and ae is not None and ae.group(1) == "0"
        print("run %2d: sha256 %s masked AE %s %s" % (i, sha, ae.group(1) if ae else "none",
                                                     "ok" if same else "FAIL"))
        bad += 0 if same else 1
    got = len(marks)
    print("https runs with a picture: %d of %d; picture failures: %d" % (got, N, bad))
    return 0 if got == N and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())