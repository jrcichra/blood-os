#!/usr/bin/env python3
"""Pulls the plug on the machine while it writes files, then boots again.

The disk image is kept between rounds, so every round writes new content over
the content the disk already holds. The machine is killed at a random moment
while the files are being written (sometimes in the middle of `sync`, the
write to the disk itself). After the reboot the file system must be readable
and every file must hold either the content the disk had before the kill or
the content of this round - never a torn mix.

Usage: plug.py [ROUNDS]   (default 100)
"""
import os
import random
import re
import select
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
IMG = os.path.join(ROOT, "build", "plug.img")
LOG = os.path.join(ROOT, "build", "plug.log")
NFILES = 5
BAD = ["KERNEL FAULT", "PANIC", "out of memory", "System halted"]


class Machine:
    def __init__(self, rng):
        self.rng = rng
        self.buf = bytearray()

    def boot(self):
        self.q = subprocess.Popen(
            ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
             "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
             "-serial", "stdio", "-monitor", "none",
             "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % IMG,
             "-accel", "tcg", "-cpu", "max"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=open(os.path.join(ROOT, "build", "plug.qerr"), "w"))
        self.wait_for(b"> ", 25)

    def wait_for(self, marker, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            fd = self.q.stdout.fileno()
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                b = self.q.stdout.read1(4096)
                if b:
                    self.buf.extend(b)
                    if marker in bytes(self.buf):
                        return True
            if self.q.poll() is not None:
                return False
        return marker in bytes(self.buf)

    def send(self, line, marker=None, timeout=6):
        if self.q.poll() is not None:
            raise SystemExit("the machine died before %r, exit %s" % (line, self.q.poll()))
        self.q.stdin.write((line + "\r").encode())
        self.q.stdin.flush()
        if marker is None:
            time.sleep(0.15)
            return True
        t0 = time.time()
        while time.time() - t0 < timeout:
            fd = self.q.stdout.fileno()
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                b = self.q.stdout.read1(4096)
                if b:
                    self.buf.extend(b)
                    if marker in bytes(self.buf):
                        return True
            if self.q.poll() is not None:
                return False
        return False

    def pull(self):
        try:
            self.q.send_signal(signal.SIGKILL)
            self.q.wait(timeout=5)
        except Exception:
            pass

    def text(self):
        return bytes(self.buf).decode("utf-8", "replace")


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    rng = random.Random(20261223)
    log = open(LOG, "w")
    rc = 0
    synced = {}          # file index -> the round whose content is on disk
    if os.path.exists(IMG):
        os.unlink(IMG)
    with open(IMG, "wb") as f:
        f.write(b"\x00" * (32 * 1024 * 1024))
    for r in range(rounds):
        m = Machine(rng)
        m.boot()
        if r == 0:
            m.send("format", b"Type YES", 6)
            m.send("YES", b"taken over", 8)
        # write the new content of every file; the kill lands at a random
        # moment somewhere in here, sometimes in the middle of the sync
        for i in range(NFILES):
            m.send("write f%d.txt R%dNEW" % (i, r), None)
        did_sync = rng.randint(0, 1) == 1
        if did_sync:
            m.send("sync", b"sync: saved", 4)
            for i in range(NFILES):
                synced[i] = r
        else:
            time.sleep(rng.uniform(0.05, 0.4))
        m.pull()
        # boot again: the file system must come back readable
        m2 = Machine(rng)
        m2.boot()
        bad = [b for b in BAD if b.lower() in m2.text().lower()]
        ok = True
        why = []
        if bad:
            ok = False
            why.append("boot faulted: %s" % bad)
        m2.buf = bytearray()
        if not m2.send("ls", b"> ", 6):
            ok = False
            why.append("ls never returned")
        for i in range(NFILES):
            m2.buf = bytearray()
            if not m2.send("cat f%d.txt" % i, b"> ", 6):
                ok = False
                why.append("cat f%d never returned" % i)
                continue
            body = m2.text()
            lines = [l.strip() for l in body.split("\n")]
            # the shell echoes the command it was given before its answer
            first = lines[1] if lines and lines[0] == "cat f%d.txt" % i else \
                (lines[0] if lines else "")
            # the shell saves the tree before every command, so a file's bytes
            # reach the disk at the next command boundary: after a kill the
            # content is this round's or the last round's, never a torn mix
            good = first in ("R%dNEW" % r, "R%dNEW" % (r - 1))
            if r == 0 and not good:
                good = not first.startswith("R")   # never reached the disk
            if not good:
                ok = False
                why.append("f%d holds %r" % (i, first[:40]))
        m2.pull()
        line = "round %d: sync=%s kill=%s: %s" % (
            r, did_sync, "ok" if ok else "FAIL " + "; ".join(why), "ok" if ok else "")
        log.write(line + "\n")
        log.flush()
        print(line, flush=True)
        if not ok:
            rc = 1
            with open(os.path.join(ROOT, "build", "plug-fault.log"), "w") as f:
                f.write("round %d\n--- boot log ---\n" % r)
                f.write(m2.text())
            break
    log.close()
    print("plug: %d rounds, rc=%d" % (rounds if rc == 0 else r + 1, rc))
    sys.exit(rc)


if __name__ == "__main__":
    main()