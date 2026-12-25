"""The ten entries of the launcher with apps = programs, one shot each: an
entry whose program stands in the image opens that program, and an entry the
image has no program for opens the built-in window and stands one line on the
console. The shots stand in build/shots and are looked at, by eye or by a
machine test; this driver takes them and names each one."""
import os
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# the menu in the order the desk lays it out
ENTRIES = [("Terminal", 0), ("Files", 1), ("Editor", 2), ("Browser", 3),
           ("About", 4), ("Mines", 5), ("Calculator", 6), ("Pictures", 7),
           ("Paint", 8), ("Settings", 9), ("System monitor", 10)]


class Mon:
    def __init__(self, tag):
        self.ser = os.path.join(ROOT, "build", "launch-%s.ser" % tag)
        self.mon = os.path.join(ROOT, "build", "launch-%s.mon" % tag)
        for f in (self.ser, self.mon):
            try: os.unlink(f)
            except OSError: pass
        self.q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel", ROOT + "/build/bloodos.elf",
                                   "-no-reboot", "-display", "none", "-cpu", "max", "-accel", "tcg",
                                   "-serial", "unix:%s,server,nowait" % self.ser,
                                   "-monitor", "unix:%s,server,nowait" % self.mon],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.s = self.m = None
        for _ in range(40):
            try:
                self.s = socket.socket(socket.AF_UNIX); self.s.connect(self.ser)
                self.m = socket.socket(socket.AF_UNIX); self.m.connect(self.mon)
                break
            except Exception:
                self.s = None; time.sleep(0.25)
        self.s.settimeout(0.5)
        self.out = bytearray()
        self.stop = False
        self.th = threading.Thread(target=self.reader, daemon=True)
        self.th.start()
        time.sleep(2.0)

    def reader(self):
        while not self.stop:
            try:
                b = self.s.recv(65536)
                if not b: return
                self.out.extend(b)
            except socket.timeout: continue
            except Exception: return

    def say(self, l, t=1.0):
        self.s.sendall(l.encode() + b"\n"); time.sleep(t)

    def key(self, k, t=0.3):
        self.m.sendall(("sendkey %s\n" % k).encode()); time.sleep(t)

    def shot(self, name):
        self.m.sendall(("screendump %s\n" % name).encode()); time.sleep(0.7)
        return name

    def kill(self):
        self.stop = True
        self.q.kill(); self.q.wait()


def main():
    shots = os.path.join(ROOT, "build", "shots")
    if not os.path.isdir(shots): os.makedirs(shots)
    m = Mon("shots")
    bad = 0
    try:
        m.say("apps programs", 0.4)
        m.say("desktop", 1.5)
        for name, idx in ENTRIES:
            m.key("esc")
            for _ in range(idx):
                m.key("down", 0.12)
            m.key("ret", 1.4)
            path = m.shot(os.path.join(shots, "launch-%02d-%s.ppm" % (idx, name.split()[0].lower())))
            if not os.path.exists(path):
                print("no shot for %s" % name); bad += 1
            else:
                print("shot %s at build/shots/%s" % (name, os.path.basename(path)))
    finally:
        m.kill()
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
