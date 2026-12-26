#!/usr/bin/env python3
"""The browser program and a page too big for it (TASK39 point 3).

A page of a few megabytes stands served by a server that dribbles it a chunk
at a time, so the window's fetch can reach the cap: the program cuts the page
at the cap, at the last whole tag, says the notice on the console and goes on
living. The log stands: the notice, turns after it, and no trap and no
arena_out_of_memory anywhere.

    python3 -I test/piccut.py
"""
import http.server
import os
import re
import socket
import subprocess
import sys
import threading
import time

PORT = 18533
OUT = "build/piccut"
PAGE = b"<html><body>" + b"".join(
    b"<p>filler line %06d with some text to lay out</p>" % i for i in range(23000)) + b"</body></html>"
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg"]


class Dribble(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        for i in range(0, len(PAGE), 32768):
            self.wfile.write(PAGE[i:i + 32768])
            self.wfile.flush()
            time.sleep(0.004)

    def log_message(self, *a):
        pass


def main():
    os.makedirs(OUT, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Dribble)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = os.path.join("/tmp", "piccut")
    os.makedirs(d, exist_ok=True)
    for f in ("ser", "mon"):
        p = os.path.join(d, f + ".sock")
        if os.path.exists(p):
            os.unlink(p)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", "build/bloodos.elf",
                          "-serial", "unix:" + os.path.join(d, "ser") + ",server=on,wait=off",
                          "-monitor", "unix:" + os.path.join(d, "mon") + ",server=on,wait=off",
                          "-netdev", "user,id=n", "-device", "e1000,netdev=n"] + KVM,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = bytearray()

    def link(path):
        end = time.time() + 10
        while True:
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                return s
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.05)

    def drain(s, keep):
        try:
            while True:
                b = s.recv(4096)
                if not b:
                    return
                if keep:
                    out.extend(b)
        except OSError:
            pass

    s, m = link(os.path.join(d, "ser")), link(os.path.join(d, "mon"))
    threading.Thread(target=drain, args=(s, True), daemon=True).start()
    threading.Thread(target=drain, args=(m, False), daemon=True).start()
    notes = []
    try:
        time.sleep(8)
        s.sendall(b"run browser http://10.0.2.2:%d/mid.html &\n" % PORT)
        time.sleep(6)
        s.sendall(b"desktop\n")
        time.sleep(240)
    finally:
        q.terminate()
        q.wait()
    os.makedirs("build/piccut", exist_ok=True)
    open(os.path.join(OUT, "boot.log"), "wb").write(bytes(out))
    txt = bytes(out).decode("utf8", "replace")
    lines = txt.splitlines()
    notice = "page too big: cut at 64 KiB"
    if not any(notice in l for l in lines):
        notes.append("the cut notice never stood")
    if re.search(rb"arena_out_of_memory|KERNEL PANIC|KERNEL FAULT|trap:", bytes(out)):
        notes.append("the machine trapped over the big page")
    at = max([i for i, l in enumerate(lines) if notice in l] or [-1])
    if at >= 0 and not any(l.startswith("turn:") for l in lines[at + 1:]):
        notes.append("the machine stood still after the cut")
    for n in notes:
        print("FAIL " + n)
    if notes:
        sys.exit(1)
    print("piccut: the page too big stands cut with the notice, the program lives")


main()