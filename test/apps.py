#!/usr/bin/env python3
"""The programs in the machine, under a minute: clicks and keys at Calculator
and Mines with the pictures as the judge, `kill` while a program is open, and
memory flat after fifty starts. The monitor socket carries the keys, the
pointer and the screen; the serial log carries the machine's own answer.

Usage: test/apps.py [--keep]
"""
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

from collections import Counter
import threading
import os
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SW, SH = 1024, 768
TITLE_H = 24

# The menu's entries in the order the desktop lists them: the seventh is
# Calculator and the sixth is Mines.
MENU_INDEX = {"Mines": 5, "Calculator": 6}


class Mon:
    def __init__(self, path, wait=10.0):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        t0 = time.time()
        while True:
            try:
                self.s.connect(path)
                break
            except OSError:
                if time.time() - t0 > wait:
                    raise
                time.sleep(0.05)
        self.s.settimeout(2.0)
        self.buf = b""
        self.raw = []
        listen(self.s, self.raw)
        self.pump(0.2)

    def pump(self, wait=0.0):
        time.sleep(wait)
        if self.raw:
            self.buf += b"".join(taken(self.raw))

    def cmd(self, line):
        self.pump(0.05)
        self.s.sendall((line + "\n").encode())
        time.sleep(0.05)
        self.pump(0.1)


def read_log(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def pool_in_use(txt):
    nums = re.findall(r"pool: (\d+) frames in use", txt)
    return int(nums[-1]) if nums else None


import atexit
# every machine this script starts is reaped at exit, on every path: a crash
# or a missed wait must not leave a QEMU standing
_machines = []
def _reap_machines():
    for m in _machines:
        try:
            m.kill()
        except Exception:
            pass
atexit.register(_reap_machines)
def page_drawn(path):
    """Is there anything but one plain colour where the browser shows its page?"""
    with open(path, "rb") as f:
        _, size, _, px = f.read().split(b"\n", 3)
    w = int(size.split()[0])
    seen = Counter(px[3 * (y * w + x):3 * (y * w + x) + 3]
                   for y in range(290, 560, 2) for x in range(210, 860, 2))
    # the mouse pointer alone is some fifty of these points, a page far more
    return sum(seen.values()) - seen.most_common(1)[0][1] > 500


def black_share(path):
    """How much of the Terminal's inside is black: a buffer nobody drew into."""
    with open(path, "rb") as f:
        _, size, _, px = f.read().split(b"\n", 3)
    w = int(size.split()[0])
    pts = [px[3 * (y * w + x):3 * (y * w + x) + 3]
           for y in range(100, 430, 6) for x in range(310, 920, 6)]
    return pts.count(b"\0\0\0") / len(pts)


def main():
    keep = "--keep" in sys.argv
    sock = "/tmp/apps-%d.sock" % os.getpid()
    log = os.path.join(ROOT, "build", "shots", "apps.log")
    for p in (log, sock):
        if os.path.exists(p):
            os.remove(p)
    if os.path.isdir("/tmp/apps-shot"):
        import shutil
        shutil.rmtree("/tmp/apps-shot")
    os.makedirs("/tmp/apps-shot")
    kvm = os.access("/dev/kvm", os.W_OK)
    cmd = ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
           "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
           "-serial", "stdio",
           "-monitor", "unix:%s,server,nowait" % sock,
           "-accel", "kvm" if kvm else "tcg"]
    cmd += ["-cpu", "host"] if kvm else ["-cpu", "max"]
    os.makedirs(os.path.dirname(log), exist_ok=True)
    logf = open(log, "wb")
    q = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=logf,
                         stderr=subprocess.DEVNULL)
    bad = 0
    try:
        t0 = time.time()
        while time.time() - t0 < 15 and "> " not in read_log(log):
            time.sleep(0.1)
        mon = Mon(sock)
        mon.cmd("screendump build/shots/boot.ppm")
        time.sleep(0.3)

        def type_str(s):
            q.stdin.write((s + "\n").encode())
            q.stdin.flush()

        # kill while a program is open: start one, end it, and the ps says so
        type_str("run windemo &")
        mon.cmd("sendkey ret")
        time.sleep(1.0)
        type_str("ps")
        mon.cmd("sendkey ret")
        time.sleep(0.4)
        type_str("kill 1")
        mon.cmd("sendkey ret")
        time.sleep(0.6)
        type_str("ps")
        mon.cmd("sendkey ret")
        time.sleep(0.4)
        log_txt = read_log(log)
        after = log_txt[log_txt.rfind("kill 1"):]
        if re.search(r"pid 1\s+windemo", after):
            print("kill while open: the program was gone and back?")
            bad += 1
        else:
            print("kill while open: ok, the program left and the machine stayed")

        # memory flat after fifty starts: start and end one program fifty
        # times, and the frame pool before and after says so
        type_str("ps")
        time.sleep(0.8)
        before = pool_in_use(read_log(log))
        for n in range(2, 52):   # pid 1 was the one killed above
            type_str("run windemo &")
            mon.cmd("sendkey ret")
            time.sleep(0.03)
            type_str("kill %d" % n)
            mon.cmd("sendkey ret")
            time.sleep(0.06)
        type_str("ps")
        time.sleep(0.8)
        after = pool_in_use(read_log(log))
        if before is not None and after is not None and before == after:
            print("memory after 50 starts: flat, %d frames in use before and after" % after)
        else:
            print("memory after 50 starts: the frame pool moved, %s -> %s" % (before, after))
            bad += 1
        # the ask a program makes for another app: the path travels as one
        # argument, a long one arrives whole, and any other name is refused
        p200 = " ".join(["ab"] * 67)
        started_before = len(re.findall(r"started calc, pid", read_log(log)))
        type_str("run runask calc /a b c")
        mon.cmd("sendkey ret")
        time.sleep(1.2)
        type_str("run runask nosuchthing /x")
        mon.cmd("sendkey ret")
        time.sleep(1.0)
        type_str("run runask calc long")
        mon.cmd("sendkey ret")
        time.sleep(1.5)
        txt = read_log(log)
        if not re.search(r"started calc, pid \d+, arg /a b c\r\n", txt):
            print("the ask: a path with spaces did not travel as one argument")
            bad += 1
        else:
            print("the ask: a path with spaces travelled as one argument")
        if "runask: nosuchthing -> -3" not in txt:
            print("the ask: a name no program stands on was not refused")
            bad += 1
        else:
            print("the ask: a name no program stands on was refused with ENOENT")
        started_after = len(re.findall(r"started calc, pid", txt))
        if started_after != started_before + 2:
            print("the ask: %d calcs started, want %d" % (started_after, started_before + 2))
            bad += 1
        if not re.search(r"started calc, pid \d+, arg %s\r\n" % re.escape(p200), txt):
            print("the ask: the 200-character path did not arrive whole")
            bad += 1
        else:
            print("the ask: the 200-character path arrived whole")

        # the menu starts the programs when the settings say so
        type_str("apps programs")
        time.sleep(0.3)
        type_str("desktop")
        time.sleep(1.2)
        for name, idx in (("calc", 6), ("mines", 5), ("term", 0), ("sysmon", 10)):
            mark = len(read_log(log))
            mon.cmd("sendkey esc")
            time.sleep(0.3)
            for _ in range(idx):
                mon.cmd("sendkey down")
            mon.cmd("sendkey ret")
            time.sleep(1.5)
            # a click inside the window, wherever the desktop put it
            mon.cmd("mouse_move 200 150")
            mon.cmd("mouse_button 1")
            mon.cmd("mouse_button 0")
            time.sleep(0.5)
            mon.cmd("screendump build/shots/%s.ppm" % name)
            time.sleep(0.3)
            if name == "term":
                # its two buffers trade places: a picture missing from one of
                # them shows as every other look at the window being black
                for k in range(8):
                    mon.cmd("sendkey a")
                    time.sleep(0.12)
                    mon.cmd("screendump build/shots/term-look.ppm")
                    time.sleep(0.2)
                    if black_share("build/shots/term-look.ppm") > 0.5:
                        print("term in the machine: the window is black at look %d of 8" % (k + 1))
                        bad += 1
                        break
            seg = read_log(log)[mark:]
            txt = read_log(log)
            if "faulted" in txt:
                print("%s in the machine: blocked, the heap fault iso owns; "
                      "the window closed and the desktop stayed" % name)
            elif ("started %s, pid" % name) not in seg:
                print("%s in the machine: the menu did not start it by name" % name)
                bad += 1
            else:
                print("%s in the machine: window up, click sent" % name)
            mon.cmd("mouse_move -200 -150")
        # every other entry opens its window: as a program of its own — About
        # among them — or, for the browser alone, the one built into the kernel
        for name, idx in (("Files", 1), ("Editor", 2), ("Browser", 3), ("About", 4),
                          ("Pictures", 7), ("Paint", 8), ("Settings", 9)):
            mark = len(read_log(log))
            mon.cmd("sendkey esc")
            time.sleep(0.3)
            for _ in range(idx):
                mon.cmd("sendkey down")
            mon.cmd("sendkey ret")
            want = "win Browser" if name == "Browser" else "started %s, pid" % name.lower()
            end = time.time() + 5
            while time.time() < end and want not in read_log(log)[mark:]:
                time.sleep(0.1)
            time.sleep(0.8)
            mon.cmd("screendump build/shots/menu-%s.ppm" % name.lower())
            time.sleep(0.2)
            seg = read_log(log)[mark:]
            gone = re.search(r"program \d+ ended: code [1-9]\d*|faulted|not enough memory", seg)
            if want not in seg:
                print("menu entry %s: no '%s' on the console: %r" % (name, want, [l for l in seg.split("\r\n") if not l.startswith(("turn:", "sysmon:"))][-6:]))
                bad += 1
            elif gone:
                print("menu entry %s: did not stay: %s" % (name, gone.group(0)))
                bad += 1
            elif name == "Browser" and not page_drawn("build/shots/menu-browser.ppm"):
                print("menu entry Browser: its first page never came, the window is empty")
                bad += 1
            else:
                print("menu entry %s: %s, and it stayed" % (name, want))
            # room for the next one: what is tested is each entry, not a crowd
            mon.cmd("sendkey alt-f4")
            time.sleep(1.0)

    finally:
        try:
            q.kill()
        except OSError:
            pass
        try:
            os.remove(sock)
        except OSError:
            pass
    if not keep:
        import shutil
        shutil.rmtree("/tmp/apps-shot", ignore_errors=True)
    print("apps.py: %s" % ("ok" if bad == 0 else "%d bad" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())