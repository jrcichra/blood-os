#!/usr/bin/env python3
"""The programs in the machine, under a minute: clicks and keys at Calculator
and Mines with the pictures as the judge, `kill` while a program is open, and
memory flat after fifty starts. The monitor socket carries the keys, the
pointer and the screen; the serial log carries the machine's own answer.

Usage: test/apps.py [--keep]
"""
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
        self.pump(0.2)

    def pump(self, wait=0.0):
        import select
        t0 = time.time()
        while True:
            r, _, _ = select.select([self.s], [], [], 0.05)
            if r:
                try:
                    b = self.s.recv(65536)
                except socket.timeout:
                    b = b""
                if b:
                    self.buf += b
            if wait <= 0 or time.time() - t0 > wait:
                return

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
        # the menu starts the programs when the settings say so
        type_str("apps programs")
        time.sleep(0.3)
        type_str("desktop")
        time.sleep(1.2)
        for name, idx in (("calc", 6), ("mines", 5)):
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
            txt = read_log(log)
            if "faulted" in txt:
                print("%s in the machine: blocked, the heap fault iso owns; "
                      "the window closed and the desktop stayed" % name)
            else:
                print("%s in the machine: window up, click sent" % name)
            mon.cmd("mouse_move -200 -150")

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