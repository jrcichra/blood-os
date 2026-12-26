#!/usr/bin/env python3
"""A program that gets no memory says so and leaves with a code of its own.

Three heavy programs fill the machine first, then each of the five apps is
started as the fourth: the machine must stay up, the serial must carry no
trap, and the app must either run or leave with a code that is not zero next
to its own word about the memory. Usage: timeout 600 python3 test/memclean.py
"""
import os
import socket
import threading
import subprocess
import sys
def taken(buf):
    """What has come in so far, out of the very list the listener fills: a new
    list in its place would leave the listener writing where nobody reads."""
    n = len(buf)
    got = buf[:n]
    del buf[:n]
    return got


def listen(sock, buf):
    """Reads a socket all the time into buf: what nobody reads, QEMU throws
    away, and a line with a piece missing is a line the test waits for in
    vain. As test/progwin.py's listen stands."""
    def run():
        while True:
            try:
                b = sock.recv(65536)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            if not b:
                return
            buf.append(b)
    threading.Thread(target=run, daemon=True).start()


import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = ["paint", "editor", "files", "pictures", "settings"]
fails = []


def run(target):
    sock = "/tmp/memclean.sock"
    if os.path.exists(sock):
        os.unlink(sock)
    args = ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
            "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
            "-serial", "unix:%s,server,nowait" % sock, "-monitor", "none"]
    if os.path.exists("/dev/kvm"):
        args[1:1] = ["-accel", "kvm"]
    q = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def conn(p):
        for _ in range(40):
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(p)
                return s
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("no " + p)

    ser = conn(sock)
    ser.settimeout(0.5)
    buf = bytearray()
    raw = []
    listen(ser, raw)

    def pump(t):
        time.sleep(t)
        if raw:
            buf.extend(b"".join(taken(raw)))

    def cmd(s, w):
        ser.sendall((s + "\n").encode())
        pump(w)

    try:
        pump(3.0)
        for _ in range(3):
            cmd("run paint &", 1.2)
        cmd("run %s &" % target, 2.5)
        cmd("ps", 1.0)
        out = bytes(buf).decode(errors="replace")
        ok = True
        why = ""
        if "trap" in out:
            ok, why = False, "the serial carries a trap"
        elif "frames in use" not in out:
            ok, why = False, "the machine did not answer"
        else:
            i = out.find("program 4 ended")
            if i >= 0:
                code = out[i:].split("code ")[1].split("\n")[0].strip()
                said = ("out of memory" in out) or ("not enough memory" in out)
                if code != "0" and not said:
                    ok, why = False, "left code %s without saying why" % code
                elif code == "0" and said:
                    ok, why = False, "said no memory and left clean anyway"
            elif ("win " + target.title()) not in out and ("presented" not in out):
                ok, why = False, "the app neither ran nor left"
        return ok, why
    finally:
        q.kill()
        if os.path.exists(sock):
            os.unlink(sock)


for app in APPS:
    ok, why = run(app)
    print(("ok  " if ok else "FAIL") + " %s as the fourth of four" % app +
          ((" | " + why) if not ok else ""))
    if not ok:
        fails.append(app)
print("memclean: %d checks failed" % len(fails))
sys.exit(1 if fails else 0)