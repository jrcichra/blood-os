#!/usr/bin/env python3
"""The kill door against bad numbers, and the machine after them.

The Terminal window's kill word stands on the kernel's SYS_KILL: a pid that is
not there answers ENOENT, a pid of 0 and the caller's own answer EACCES, and a
word with no number at all never reaches the kernel. This walks the Terminal
through all four and then asks the machine for a line of its own, so a guard
that let the machine halt or trap instead of answering fails here on the line
that never comes. The numbers on the serial line are the Terminal's own: every
kill answers with a line of its own, and ps speaks to the serial as well as to
the window, so the test can find the Terminal's pid without looking at pixels.

    python3 test/killbad.py
"""
import os
import re
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
EACCES = -6
ENOENT = -3
FAILS = []


def main():
    ser = "/tmp/killbad-ser.sock"
    mon = "/tmp/killbad-mon.sock"
    for p in (ser, mon):
        if os.path.exists(p):
            os.unlink(p)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser,
                          "-monitor", "unix:%s,server=on,wait=off" % mon] + KVM,
                         stderr=subprocess.DEVNULL)
    out = bytearray()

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
                time.sleep(0.05)

    s, m = link(ser), link(mon)

    def drain(sock, keep):
        try:
            while True:
                b = sock.recv(4096)
                if not b:
                    return
                if keep:
                    out.extend(b)
        except OSError:
            pass

    threading.Thread(target=drain, args=(s, True), daemon=True).start()
    threading.Thread(target=drain, args=(m, False), daemon=True).start()

    def text():
        return bytes(out).decode("utf-8", "replace")

    def until(needle, limit, what):
        end = time.time() + limit
        while time.time() < end:
            if needle in bytes(out):
                return True
            time.sleep(0.05)
        FAILS.append("never came: %s" % what)
        return False

    def type_line(line):
        for ch in line:
            m.sendall(("sendkey %s\n" % ("spc" if ch == " " else ch)).encode())
            time.sleep(0.05)
        m.sendall(b"sendkey ret\n")
        time.sleep(0.7)

    if not until(b"> ", 20, "the prompt"):
        return finish(q)
    s.sendall(b"kill 99999999999999999999999\n")   # the console's own word first
    if not until(b"kill: no such program", 5, "the console's answer to a number too long"):
        return finish(q)
    s.sendall(b"desktop\n")
    time.sleep(1.5)
    m.sendall(b"sendkey esc\n")
    time.sleep(0.5)
    m.sendall(b"sendkey ret\n")
    time.sleep(1.2)
    type_line("ps")
    mine = 0
    for line in re.findall(r"pid (\d+)\s+(\S+)", text()):
        if line[1] == "term":
            mine = int(line[0])
    if mine == 0:
        FAILS.append("ps did not name the Terminal's own pid")
    type_line("kill 0")
    type_line("kill 987654321")
    type_line("kill")
    type_line("kill 99999999999999999999999")    # more digits than a number holds
    type_line("kill 1x")                         # not a number: ends nobody
    if mine:
        type_line("kill %d" % mine)
    type_line("uptime")
    t = text()
    if "term: kill 0 code %d" % EACCES not in t:
        FAILS.append("kill 0 did not answer EACCES")
    if "term: kill 987654321 code %d" % ENOENT not in t:
        FAILS.append("kill of a pid that is not there did not answer ENOENT")
    if mine and "term: kill %d code %d" % (mine, EACCES) not in t:
        FAILS.append("kill of itself did not answer EACCES")
    if "term: ran kill code 0" not in t:
        FAILS.append("a kill word with no number never ran")
    if "term: ran uptime code 0" not in t:
        FAILS.append("the machine did not answer after the bad kills: it halted or trapped")
    return finish(q)


def finish(q):
    try:
        q.kill()
    except OSError:
        pass
    print("killbad: ok" if not FAILS else "killbad: FAILED")
    for f in FAILS:
        print("FAIL", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
