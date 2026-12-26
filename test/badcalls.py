#!/usr/bin/env python3
"""Every call of the machine's own table, against hostile arguments, TASK36.

user/badall walks every call of kernel/abi.blood - the two that end things on
purpose, 0 and 45, stand aside - and puts each of six numbers in each argument
in turn and then in all six at once: the edges of a word, and a place outside
the program's memory. The machine must live and answer a number every time.
This test watches the serial: the program says one lived line per call number,
so a call that traps or halts the kernel is seen as the line that never comes
and the silence after it. Then the shell is asked for a line of its own, so a
machine that died on the way never answers here either.

    python3 test/badcalls.py
"""
import os
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
FAILS = []
SILENCE = 20.0


def main():
    ser = "/tmp/badcalls-ser.sock"
    for p in (ser,):
        if os.path.exists(p):
            os.unlink(p)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser] + KVM,
                         stderr=subprocess.DEVNULL)
    out = bytearray()
    last = [time.time()]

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

    s = link(ser)
    stop = [False]

    def drain():
        while not stop[0]:
            try:
                b = s.recv(4096)
                if not b:
                    return
                out.extend(b)
                last[0] = time.time()
            except OSError:
                return

    t = threading.Thread(target=drain, daemon=True)
    t.start()

    def wait_for(need, limit):
        end = time.time() + limit
        while time.time() < end:
            if need in bytes(out):
                return True
            if time.time() - last[0] > SILENCE and need == b"badall done":
                return False
            time.sleep(0.05)
        return need in bytes(out)

    try:
        wait_for(b"> ", 60)
        s.sendall(b"run badall\n")
        # a wait on the program's own stdin wakes at once when bytes are
        # waiting: without these the legitimate waits would silence the
        # serial for the minute a wait lasts and the sweep would look hung
        s.sendall(b"kkkk\n")
        got = wait_for(b"badall done", 240)
        if not got:
            n = bytes(out).count(b"lived")
            FAILS.append("the sweep never finished: %d of the calls lived, silence after" % n)
        s.sendall(b"echo ok\n")
        if not wait_for(b"ok", 15):
            FAILS.append("the machine did not answer echo ok after the sweep")
    finally:
        stop[0] = True
        s.close()
        q.kill()
        q.wait()

    if FAILS:
        for f in FAILS:
            print("badcalls: FAIL " + f)
        return 1
    print("badcalls: ok, every call answered")
    return 0


if __name__ == "__main__":
    sys.exit(main())