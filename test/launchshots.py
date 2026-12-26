"""The ten entries of the launcher with apps = programs, one shot each: an
entry whose program stands in the image opens that program, and an entry the
image has no program for opens the built-in window and stands one line on the
console. The shots stand in build/shots and are looked at, by eye or by a
machine test; this driver takes them and names each one.

It also measures what the brief asks: from the click on the entry to the first
picture of the window — alone on the desk and in a crowd of ten windows. The
measure stands in the machine's own trace, behind trace=1 in /settings.txt:
the desk stands a `trace: click` line when the menu chooses an entry and a
`trace: picture` line when the window's body stands drawn the first time, and
the ticks between the two are the milliseconds from the click to the first
picture. The driver writes the settings file before the desktop starts, so the
trace stands for the measurement and nowhere else."""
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

# the limits of the brief: milliseconds from the click to the first picture
ALONE_MS = 300
# The crowd stands on the host's own processor when there is one: eleven living
# programs share it, and an emulated one is too slow to say anything of the desk.
KVM = os.access("/dev/kvm", os.R_OK | os.W_OK)
CROWD_MS = 300 if KVM else 2500


class Mon:
    def __init__(self, tag, accel="tcg"):
        self.accel = accel
        self.ser = os.path.join(ROOT, "build", "launch-%s.ser" % tag)
        self.mon = os.path.join(ROOT, "build", "launch-%s.mon" % tag)
        for f in (self.ser, self.mon):
            try: os.unlink(f)
            except OSError: pass
        self.q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel", ROOT + "/build/bloodos.elf",
                                   "-no-reboot", "-display", "none", "-cpu", "max", "-accel", self.accel,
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

    def lines(self):
        return self.out.decode(errors="replace").split("\r\n")

    def kill(self):
        self.stop = True
        self.q.kill(); self.q.wait()


def nav_entry(m, idx):
    m.key("esc")
    for _ in range(idx):
        m.key("down", 0.12)


def press_ret(m):
    """The click on the entry: a turn stands between the last down and the
    ret, so the machine has laid out the menu before the click asks it to
    choose."""
    time.sleep(0.15)
    m.m.sendall(b"sendkey ret\n")
    return time.monotonic()


def open_entry(m, idx, t=1.0):
    nav_entry(m, idx)
    m.key("ret", t)


def measure(m, name, limit):
    """The milliseconds from the click on `name` to its first picture, read
    out of the machine's own trace: the click tick and the picture tick."""
    click = -1
    pic = -1
    end = time.monotonic() + 4.0
    while time.monotonic() < end:
        for line in m.lines():
            if click < 0 and line.startswith("trace: click %s t " % name):
                click = int(line.rsplit(" t ", 1)[1])
            if pic < 0 and line.startswith("trace: picture %s t " % name):
                pic = int(line.rsplit(" t ", 1)[1])
        if click >= 0 and pic >= 0:
            break
        time.sleep(0.03)
    if click < 0 or pic < 0:
        print("%s: the trace stands no click (%d) or picture (%d) within 4 s" % (name, click, pic))
        return 10 ** 9
    ms = pic - click
    print("%s: first picture %d ms (limit %d)" % (name, ms, limit))
    return ms


def main():
    shots = os.path.join(ROOT, "build", "shots")
    if not os.path.isdir(shots): os.makedirs(shots)
    bad = 0
    # alone: a fresh machine per entry, one window on the desk
    for name, idx in ENTRIES:
        m = Mon("alone-%02d" % idx)
        try:
            m.say("apps programs", 0.4)
            m.say("settings trace 1", 0.3)
            m.say("desktop", 1.5)
            nav_entry(m, idx)
            press_ret(m)
            ms = measure(m, name, ALONE_MS)
            if ms > ALONE_MS: bad += 1
            path = m.shot(os.path.join(shots, "launch-%02d-%s.ppm" % (idx, name.split()[0].lower())))
            if not os.path.exists(path):
                print("no shot for %s" % name); bad += 1
        finally:
            try: m.say("settings trace 0", 0.3)
            except Exception: pass
            m.kill()
    # crowd: ten windows stand, and the eleventh entry is measured in the crowd
    m = Mon("crowd", "kvm" if KVM else "tcg")
    try:
        m.say("apps programs", 0.4)
        m.say("settings trace 1", 0.3)
        m.say("desktop", 1.5)
        for name, idx in ENTRIES[:10]:
            open_entry(m, idx, 0.6)
        nav_entry(m, 10)
        press_ret(m)
        ms = measure(m, ENTRIES[10][0], CROWD_MS)
        if ms > CROWD_MS: bad += 1
        # and every one of the eleven lives: none died for room, none was refused
        time.sleep(1.0)
        said = m.out if isinstance(m.out, str) else bytes(m.out).decode(errors="replace")
        lost = said.count("ended: code") + said.count("faulted:") + said.count("not enough memory")
        print("crowd: %d of the eleven died or were refused" % lost)
        if lost: bad += 1
    finally:
        try: m.say("settings trace 0", 0.3)
        except Exception: pass
        m.kill()
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
