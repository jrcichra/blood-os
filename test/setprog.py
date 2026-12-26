#!/usr/bin/env python3
"""What is chosen in the Settings program survives a power off.

The menu starts Settings as a program of its own. Three choices are clicked in
its window, the machine is switched off from the menu, and the next start must
read them back from the disk. test/persist.sh does the same with the built-in
window.
"""
import os, socket, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
BODY = (104, 85)                      # where the first program window draws its rows
CLICKS = (("wallpaper=3", 210, 21), ("clock=12", 129, 93), ("tz=1", 264, 129))


class Machine:
    def __init__(self, d, n, img):
        ser, mon = os.path.join(d, "s%d" % n), os.path.join(d, "m%d" % n)
        self.q = subprocess.Popen(
            ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
             "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
             "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % img,
             "-serial", "unix:%s,server=on,wait=off" % ser,
             "-monitor", "unix:%s,server=on,wait=off" % mon] + KVM, stderr=subprocess.DEVNULL)
        self.out, self.at = bytearray(), [512, 384]
        self.s, self.m = self.link(ser), self.link(mon)
        for sock, keep in ((self.s, True), (self.m, False)):   # both read all the time
            threading.Thread(target=self.drain, args=(sock, keep), daemon=True).start()

    def link(self, path):
        end = time.time() + 10
        while True:
            try:
                s = socket.socket(socket.AF_UNIX); s.connect(path); return s
            except OSError:
                if time.time() > end: raise
                time.sleep(0.05)

    def drain(self, sock, keep):
        try:
            while True:
                b = sock.recv(4096)
                if not b: return
                if keep: self.out.extend(b)
        except OSError: pass

    def until(self, word, limit, since=0):
        end = time.time() + limit
        while time.time() < end:
            if word in bytes(self.out[since:]): return
            time.sleep(0.05)
        raise SystemExit("setprog: FAILED, no %r: %r" % (word, bytes(self.out[-300:])))

    def mon(self, c, t=0.05):
        self.m.sendall(c.encode() + b"\n"); time.sleep(t)

    def click(self, x, y):
        while self.at != [x, y]:
            dx, dy = (max(-100, min(100, a - b)) for a, b in zip((x, y), self.at))
            self.mon("mouse_move %d %d" % (dx, dy), 0.03); self.at[0] += dx; self.at[1] += dy
        self.mon("mouse_button 1", 0.15); self.mon("mouse_button 0", 0.3)

    def menu(self, downs):
        self.mon("sendkey esc", 0.3)
        for _ in range(downs): self.mon("sendkey down", 0.08)
        self.mon("sendkey ret", 0.3)


def main():
    with tempfile.TemporaryDirectory(prefix="setprog-") as d:
        img = os.path.join(d, "disk.img")
        with open(img, "wb") as f: f.truncate(16 << 20)
        a = b = None
        try:
            a = Machine(d, 1, img)
            a.until(b"> ", 20)
            a.s.sendall(b"desktop\n")
            time.sleep(2)                               # the desktop says nothing when it is up
            a.menu(9)
            a.until(b"started settings", 5)
            a.until(b"win Settings", 5)
            time.sleep(1)
            for _, x, y in CLICKS: a.click(BODY[0] + x, BODY[1] + y)
            time.sleep(1)
            a.mon("screendump %s" % os.path.join(ROOT, "build", "shots", "setprog.ppm"), 0.5)
            a.menu(20)                                  # stops at Power off, the last entry
            a.q.wait(20)
            b = Machine(d, 2, img)
            b.until(b"> ", 20)
            here = len(b.out)
            b.s.sendall(b"cat /settings.txt\n")
            time.sleep(1)
            text = bytes(b.out[here:]).decode("latin1")
            lost = [w for w, _, _ in CLICKS if w not in text]
            print("setprog: FAILED, lost %s: %r" % (lost, text[-400:]) if lost else "setprog: passed")
            return 1 if lost else 0
        finally:
            for m in (a, b):
                if m: m.q.kill(); m.q.wait()


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    sys.exit(main())
