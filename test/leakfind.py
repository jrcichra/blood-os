#!/usr/bin/env python3
"""Finds which app leaks memory when its window is opened and closed again.

Boots once per app, opens and closes the app's window in a tight loop for
long enough that the `chaos` heartbeat (every ten seconds) prints a few
points, and compares the free heap of the first point with the last: a window
that gives its memory back comes back to the same free heap, one that does not
sinks. A control run of idle cycles shows what the machine itself does over
the same time.

Usage: leakfind.py [app ...]      (no names: every app, then the control)
"""
import os
import re
import select
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

APPS = [("Terminal", 0), ("Files", 1), ("Editor", 2), ("Browser", 3),
        ("About", 4), ("Mines", 5), ("Calculator", 6), ("Pictures", 7),
        ("Paint", 8), ("Settings", 9), ("System monitor", 10)]
CYCLES = 220


class Box:
    def __init__(self, img, sock):
        self.img = img
        self.sock = sock
        self.buf = bytearray()
        try:
            os.unlink(sock)
        except OSError:
            pass
        self.q = subprocess.Popen(
            ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
             "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
             "-serial", "stdio", "-monitor", "unix:%s,server,nowait" % sock,
             "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % img,
             "-accel", "tcg", "-cpu", "max"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.mon = None
        t0 = time.time()
        while time.time() - t0 < 8:
            try:
                import socket
                self.mon = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.mon.connect(sock)
                break
            except OSError:
                time.sleep(0.1)
        self.mon.settimeout(1.0)
        self.drain()

    def drain(self):
        try:
            while True:
                self.mon.settimeout(0.05)
                b = self.mon.recv(4096)
                if not b:
                    break
        except OSError:
            pass
        self.mon.settimeout(1.0)

    def send(self, line):
        self.mon.sendall((line + "\n").encode())
        self.drain()

    def key(self, k):
        self.send("sendkey %s 5" % k)

    def pump(self, wait=0.0):
        t0 = time.time()
        b = b""
        while True:
            fd = self.q.stdout.fileno()
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                x = self.q.stdout.read1(4096)
                if x:
                    self.buf.extend(x)
                    b += x
            if wait <= 0 or time.time() - t0 > wait:
                return b

    def wait_prompt(self, timeout=20):
        t0 = time.time()
        while time.time() - t0 < timeout:
            self.pump(0.1)
            if b"> " in bytes(self.buf):
                return True
        return False

    def serial(self, line):
        self.q.stdin.write((line + "\r").encode())
        self.q.stdin.flush()

    def hb(self):
        return [(int(t), int(f)) for t, f in
                re.findall(rb"hb (\d+) free=(\d+)", bytes(self.buf))]

    def kill(self):
        try:
            self.q.send_signal(signal.SIGKILL)
            self.q.wait(timeout=5)
        except Exception:
            pass
        try:
            os.unlink(self.sock)
        except OSError:
            pass


def run_app(name, index, cycles, img, sock):
    b = Box(img, sock)
    b.wait_prompt()
    b.serial("chaos")
    time.sleep(0.2)
    b.serial("format")
    time.sleep(0.3)
    b.serial("YES")
    time.sleep(0.5)
    b.serial("desktop")
    time.sleep(1.5)
    b.buf = bytearray()          # heartbeats from now on are the experiment
    t_end = time.time()
    for c in range(cycles):
        if index >= 0:
            b.key("esc")
            for _ in range(index):
                b.key("down")
            b.key("ret")
            b.key("alt-f4")
        else:
            b.pump(0.05)
        b.pump(0.02)
        if len(b.hb()) >= 4:
            break
    series = b.hb()
    b.kill()
    print("  %s: %d cycles, %d heartbeats" % (name, c, len(series)), flush=True)
    return series


def main():
    names = [a for a in APPS if len(sys.argv) <= 1 or a[0] in sys.argv[1:]]
    img = os.path.join(ROOT, "build", "leakfind.img")
    if not os.path.exists(img):
        open(img, "wb").write(b"\x00" * (16 * 1024 * 1024))
    sock = os.path.join(ROOT, "build", "leakfind.sock")
    rc = 0
    for name, index in names:
        series = run_app(name, index, CYCLES, img, sock)
        if len(series) < 3:
            print("%-15s too few heartbeats: %d" % (name, len(series)))
            rc = 1
            continue
        first = series[0][1]
        last = series[-1][1]
        low = min(f for _, f in series)
        drop = first - last
        print("%-15s free %s KiB over %s ticks: first %d, last %d, low %d: %s" %
              (name, [f for _, f in series], [t for t, _ in series][-1],
               first, last, low, "LEAK" if drop > 2048 else "flat"))
        if drop > 2048:
            rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()