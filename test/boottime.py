#!/usr/bin/env python3
"""How long a healthy boot takes, alone on the machine.

One machine at a time, ten boots of one medium from one root: the seconds from
starting QEMU to the shell's own word "Type help.", which is the whole load -
BIOS, loader, kernel - and nothing else. Usage:
    python3 test/boottime.py ROOT usb 10
    python3 test/boottime.py ROOT iso 10
"""
import os
import socket
import subprocess
import sys
import time

MEDIA = {
    "usb": ["-device", "usb-ehci", "-device",
            "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=%s/bloodos-usb.img",
            "-boot", "order=dc"],
    "iso": ["-cdrom", "%s/bloodos.iso", "-boot", "order=d"],
}


def one(root, media, kvm):
    sock = "/tmp/boottime.sock"
    if os.path.exists(sock):
        os.unlink(sock)
    args = ["qemu-system-x86_64", "-m", "128", "-display", "none", "-monitor", "none"]
    for a in MEDIA[media]:
        args.append(a.replace("%s", root) if "%s" in a else a)
    if kvm:
        args[1:1] = ["-accel", "kvm"]
    args += ["-serial", "unix:%s,server,nowait" % sock]
    t0 = time.time()
    q = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ser = None
        for _ in range(40):
            try:
                ser = socket.socket(socket.AF_UNIX)
                ser.connect(sock)
                break
            except Exception:
                time.sleep(0.25)
        if ser is None:
            raise RuntimeError("no serial")
        ser.settimeout(0.5)
        buf = bytearray()
        while time.time() - t0 < 150:
            ser.settimeout(0.05)
            try:
                b = ser.recv(65536)
            except socket.timeout:
                if b"Type help." in buf:
                    break
                continue
            except Exception:
                break
            if not b:
                break
            buf.extend(b)
            if b"Type help." in buf:
                break
        dt = time.time() - t0
    finally:
        q.kill()
        if ser is not None:
            try:
                ser.close()
            except OSError:
                pass
        if os.path.exists(sock):
            os.unlink(sock)
    return dt if b"Type help." in buf else None


def main():
    root = sys.argv[1]
    media = sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    kvm = os.access("/dev/kvm", os.W_OK)
    ts = []
    for i in range(n):
        dt = one(root, media, kvm)
        ts.append(dt)
        print("boot %d: %s" % (i + 1, "%.1f s" % dt if dt else "no prompt"), flush=True)
    good = [t for t in ts if t]
    if good:
        good.sort()
        print("boottime %s from %s: %d of %d answered, mean %.1f s, worst %.1f s"
              % (media, root, len(good), n, sum(good) / len(good), good[-1]))
    return 0 if len(good) == n else 1


if __name__ == "__main__":
    sys.exit(main())