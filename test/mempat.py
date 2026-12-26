#!/usr/bin/env python3
"""A program's pages are its own: one program fills the stack below its frame
with a pattern and leaves, the next reads the same band without writing and
counts the matches. Zero matches is the pass: the pages the second program
starts on were cleared, so it sees none of what the first left. A SEES count
is the leak this guards. Usage: timeout 300 python3 test/mempat.py
"""
import os
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    sock = "/tmp/mempat.sock"
    if os.path.exists(sock):
        os.unlink(sock)
    args = ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
            "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
            "-serial", "unix:%s,server,nowait" % sock, "-monitor", "none"]
    if os.path.exists("/dev/kvm"):
        args[1:1] = ["-accel", "kvm"]
    q = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ser = None
    try:
        for _ in range(40):
            try:
                ser = socket.socket(socket.AF_UNIX)
                ser.connect(sock)
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("no serial")
        ser.settimeout(0.5)
        buf = bytearray()

        def pump(t):
            end = time.time() + t
            ser.settimeout(0.05)
            while time.time() < end:
                try:
                    b = ser.recv(65536)
                except socket.timeout:
                    continue
                except Exception:
                    break
                if not b:
                    break
                buf.extend(b)
            ser.settimeout(0.5)

        def cmd(s, w):
            ser.sendall((s + "\n").encode())
            pump(w)

        pump(3.0)
        cmd("run patfill &", 2.0)
        cmd("run patfind &", 3.0)
        out = bytes(buf).decode(errors="replace")
    finally:
        q.kill()
        if ser is not None:
            try:
                ser.close()
            except OSError:
                pass
        if os.path.exists(sock):
            os.unlink(sock)
    ok = True
    if "patfill: filled" not in out:
        ok = False
        print("mempat: the filling program never said it filled")
    if "patfind: clean" not in out:
        ok = False
        i = out.find("patfind: SEES")
        print("mempat: the stack was not zero: %s" % (out[i:i + 30] if i >= 0 else "no word from patfind"))
    print("mempat: ok" if ok else "mempat: FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())