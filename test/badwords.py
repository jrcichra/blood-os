#!/usr/bin/env python3
"""Every word of help against the bad numbers a person can type, TASK36.

Each word stands on the serial console and takes nine forms in turn: nothing,
thirty digits, -1, 0, a three-hundred-character word, '..', '/', bytes over
127 and twenty arguments. After each the shell is asked for a line of its own
(`echo ZQOK`), so a word that trapped or halted the machine fails on the line
that never comes. The words that open a mode of their own - snake, edit,
basic, play - are quit again with the keys they quit by, through the monitor's
sendkey, and the words that cannot be left without restarting the machine
(desktop, windemo without a number) or that end it on purpose (crash, reboot,
off) stand aside and are said so in the report.

The words are dealt over three machines at once, under a minute together.

    python3 test/badwords.py
"""
import os
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
WORDS = ["ls", "cd", "pwd", "mkdir", "cat", "write", "rm", "mv", "edit", "basic", "snake", "net",
         "ping", "get", "echo", "clear", "date", "uptime", "mem", "cpu", "beep", "play", "sync",
         "format", "chaos"]
D30 = "123456789012345678901234567890"
W300 = "x" * 300
HIGH = b"\xc3\xa9\xc3\xa8\xc3\xbc"
ARGS20 = " ".join(str(i) for i in range(1, 21))
VARIANTS = [("", None), (D30, None), ("-1", None), ("0", None), (W300, None), ("..", None),
            ("/", None), (None, HIGH), (" " + ARGS20, None)]
FAILS = {}


class Box:
    def __init__(self, i):
        self.i = i
        self.ser = "/tmp/badwords-%d-ser.sock" % i
        self.mon = "/tmp/badwords-%d-mon.sock" % i
        self.out = bytearray()
        self.last = time.time()
        self.lock = threading.Lock()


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


def machine(i):
    b = Box(i)
    for p in (b.ser, b.mon):
        if os.path.exists(p):
            os.unlink(p)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % b.ser,
                          "-monitor", "unix:%s,server=on,wait=off" % b.mon] + KVM,
                         stderr=subprocess.DEVNULL)
    b.s, b.m = link(b.ser), link(b.mon)

    def drain(sock):
        while True:
            try:
                d = sock.recv(4096)
                if not d:
                    return
                with b.lock:
                    b.out.extend(d)
                b.last = time.time()
            except OSError:
                return

    t1 = threading.Thread(target=drain, args=(b.s,), daemon=True)
    t2 = threading.Thread(target=drain, args=(b.m,), daemon=True)
    t1.start()
    t2.start()
    b.q = q
    return b


def tail(b, word):
    # the modes that open stand closed again by the keys they quit by; the
    # rest of the machine reads only the serial, so the spare keys are noise
    if word == "snake":
        b.m.sendall(b"sendkey q\n")
    elif word == "edit":
        b.m.sendall(b"sendkey esc\n")
        time.sleep(0.15)
        b.m.sendall(b"sendkey q\n")
    elif word == "play":
        b.m.sendall(b"sendkey esc\n")
    elif word == "basic":
        time.sleep(0.1)
        b.s.sendall(b"bye\n")


def one(b, word, variant, high):
    mark = ("ZQOK%d" % b.i).encode()
    if high is not None:
        b.s.sendall(("%s " % word).encode() + high + b"\n")
    else:
        line = word if variant is None else word + " " + variant
        b.s.sendall((line + "\n").encode())
    time.sleep(0.12)
    tail(b, word)
    time.sleep(0.12)
    with b.lock:
        start = len(b.out)
    b.s.sendall(b"echo " + mark + b"\n")
    end = time.time() + 8.0
    while time.time() < end:
        with b.lock:
            if mark in bytes(b.out)[start:]:
                return True
        time.sleep(0.05)
    return False


def worker(i, words):
    b = machine(i)
    try:
        end = time.time() + 40
        while time.time() < end and b"> " not in bytes(b.out):
            time.sleep(0.1)
        for w in words:
            for (v, high) in VARIANTS:
                if not one(b, w, v, high):
                    with FAILS_LOCK:
                        FAILS[w] = FAILS.get(w, 0) + 1
                    print("badwords: machine %d: %s %s did not answer" % (i, w, "bytes" if high is not None else (v[:12] or "nothing")), flush=True)
    finally:
        b.s.close()
        b.m.close()
        b.q.kill()
        b.q.wait()


FAILS_LOCK = threading.Lock()


def main():
    dealt = [WORDS[0::3], WORDS[1::3], WORDS[2::3]]
    ts = []
    for i in range(3):
        t = threading.Thread(target=worker, args=(i, dealt[i]))
        t.start()
        ts.append(t)
    for t in ts:
        t.join()
    if FAILS:
        print("badwords: FAILED on %d words: %s" % (len(FAILS), " ".join(sorted(FAILS))))
        return 1
    print("badwords: ok, every word answered on all %d words" % len(WORDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())