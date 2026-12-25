#!/usr/bin/env python3
"""A save whose program is closed in between never leaves half a file.

Fifty-one saves of the editor program, shared by three machines, each with a
disk of its own. The window's close follows the click on Save at once: every
time the machine's file holds the whole old text or the whole new one. At least
a third of the rounds must have saved, or the clicks missed and nothing was
tested. (test/crashsave.sh cuts the power during the write itself.)
Usage: python3 test/savesafe.py [ROUNDS]
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = "/demo/primes.bas"
MACHINES = 3
KVM = ["-accel", "kvm"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg"]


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
            time.sleep(0.1)


def machine(k, rounds, d):
    """Runs `rounds` saves on machine `k`: (saved, kept, the broken ones)."""
    img, ser_p, mon_p = (os.path.join(d, "%d.%s" % (k, x)) for x in ("img", "ser", "mon"))
    with open(img, "wb") as f:
        f.truncate(16 << 20)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser_p,
                          "-monitor", "unix:%s,server=on,wait=off" % mon_p,
                          "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % img] + KVM,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out = bytearray()
    try:
        ser, mon = link(ser_p), link(mon_p)

        # both lines are read all the time: a full one stops the machine
        def drain(s, keep):
            try:
                while True:
                    b = s.recv(65536)
                    if not b:
                        return
                    if keep:
                        out.extend(b)
            except OSError:
                pass
        for s, keep in ((ser, True), (mon, False)):
            threading.Thread(target=drain, args=(s, keep), daemon=True).start()

        def cmd(text, wait):
            ser.sendall((text + "\n").encode())
            time.sleep(wait)

        at = [512, 384]

        def mv(x, y):
            while at != [x, y]:
                dx, dy = max(-100, min(100, x - at[0])), max(-100, min(100, y - at[1]))
                mon.sendall(b"mouse_move %d %d\n" % (dx, dy))
                at[0] += dx
                at[1] += dy
                time.sleep(0.02)

        def click(x, y):
            mv(x, y)
            mon.sendall(b"mouse_button 1\n")
            time.sleep(0.05)
            mon.sendall(b"mouse_button 0\n")
            time.sleep(0.1)

        def text_now():
            here = len(out)
            cmd("cat " + FILE, 0.8)
            t = bytes(out[here:]).decode("latin1")
            i = t.find("cat " + FILE)
            return t[i:].split("\r\n", 1)[1].rsplit("\r\n> ", 1)[0] if i >= 0 and "\r\n> " in t[i:] else ""

        time.sleep(3)
        old = text_now()
        if "PRINT" not in old.upper():
            return 0, 0, ["machine %d: the old text could not be read: %r" % (k, old[:60])]
        saved, kept, bad = 0, 0, []
        for n in range(rounds):
            cmd("run editor %s &" % FILE, 1.5)
            cmd("desktop", 3.0)
            click(300, 70)                      # the title: the focus first
            mv(300, 300)
            mon.sendall(b"sendkey x\n")
            time.sleep(0.03 + 0.01 * (n % 5))
            click(140, 94)                      # Save
            time.sleep(0.01 * (n % 6))
            click(747, 71)                      # the window's own X, at once
            time.sleep(0.6)
            if n == 0:
                mon.sendall(b"screendump %s\n" % os.path.join(ROOT, "build", "shots", "savesafe-%d.ppm" % k).encode())
            # Menu, Restart: the file is read back from the disk, not from memory
            here = len(out)
            click(44, 747)
            time.sleep(0.4)
            click(80, 677)
            end = time.time() + 15
            while time.time() < end and b"Type help" not in out[here:]:
                time.sleep(0.1)
            time.sleep(1.0)
            at[:] = [512, 384]                  # the new boot's pointer stands in the middle
            got = text_now()
            if got == old:
                kept += 1
            elif len(got) == len(old) + 1 and got.count("x") == old.count("x") + 1:
                saved += 1
            else:
                bad.append("machine %d round %d: neither the old nor the new text: %r" % (k, n, got[-60:]))
            old = got
        return saved, kept, bad
    finally:
        q.kill()
        q.wait()


def main():
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 51
    share = [total // MACHINES + (1 if k < total % MACHINES else 0) for k in range(MACHINES)]
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="savesafe-") as d, ThreadPoolExecutor(MACHINES) as ex:
        done = list(ex.map(lambda k: machine(k, share[k], d), range(MACHINES)))
    saved, kept = sum(x[0] for x in done), sum(x[1] for x in done)
    bad = [b for x in done for b in x[2]]
    if not bad and saved * 3 < total:
        bad.append("only %d of %d rounds saved: the clicks missed" % (saved, total))
    print("savesafe: %d rounds: %d new texts whole, %d old texts whole, %d broken" % (total, saved, kept, len(bad)))
    for b in bad:
        print("savesafe: FAILED " + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
