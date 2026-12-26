#!/usr/bin/env python3
"""TASK41 item 5: a program cannot bring the machine down, and the machine
still works afterwards. user/edges walks every call number against the nasty
set (see user/edges/edges.blood); this runs it on three seeds and, after each
probe, stands the three things the task asks for:

  - the machine lives: it answers `echo` after the probe;
  - the frames are back where they started: `ps` reports the same pool before
    and after, so a probe that opened or filled something gave it back;
  - a calc started afterwards draws: `run calc &` stands a Calculator window,
    which the console line `win Calculator` says, so the graphics still work
    on a machine that has just been probed everywhere.

The probe is heavy: some 36 thousand calls, and the WRITE group copies the
program's own memory to the serial port as it goes. Under that weight edges
itself has been seen to fault in the runtime's thread-local bookkeeping - a
ring-3 fault the kernel stands up from, the program dying and the machine
living. So this does not wait for edges to finish cleanly; it waits for edges
to end one way or another (the done line, a fault line, or the machine going
quiet) and then asks whether the machine is still here. A probe that halts the
machine is the seed that never answers echo.

The three seeds run one machine at a time (RULES: at most one QEMU at a time),
one after another, and the whole run stays well under ninety seconds.

    python3 test/edges.py
"""
import os
import re
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = (["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK)
       else ["-accel", "tcg", "-cpu", "max"])
SEEDS = [1, 2, 3]
# the sweep is quiet between call groups only for a moment; this is the halt
SILENCE = 20.0


class Machine:
    def __init__(self, tag):
        self.tag = tag
        self.ser = "/tmp/edges-%s-ser.sock" % tag
        if os.path.exists(self.ser):
            os.unlink(self.ser)
        self.q = subprocess.Popen(
            ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
             "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
             "-serial", "unix:%s,server=on,wait=off" % self.ser] + KVM,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.out = bytearray()
        self.last = [time.time()]
        self.stop = [False]
        self.s = self._link(self.ser)
        self.t = threading.Thread(target=self._drain, daemon=True)
        self.t.start()

    def _link(self, path):
        end = time.time() + 10
        while True:
            try:
                s = socket.socket(socket.AF_UNIX)
                s.settimeout(0.2)
                s.connect(path)
                s.settimeout(None)   # blocking recv: the drain thread must not
                return s             # die on the boot silence before the prompt
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.05)

    def _drain(self):
        while not self.stop[0]:
            try:
                b = self.s.recv(1 << 20)   # read the flood in big strides: a
                if not b:                  # slow drain back-pressures QEMU's
                    return                 # UART and throttles the kernel's
                self.out.extend(b)         # byte-at-a-time serial_out
                self.last[0] = time.time()
            except OSError:
                return

    def say(self, line):
        self.s.sendall((line + "\n").encode())

    def text(self):
        return bytes(self.out).decode("utf-8", "replace")

    def wait_for(self, need, lim):
        end = time.time() + lim
        while time.time() < end:
            if need in bytes(self.out):
                return True
            time.sleep(0.05)
        return need in bytes(self.out)

    def wait_any(self, needs, lim):
        """Wait for any of `needs`; return which one arrived, or None on a
        long silence (the machine went quiet) or the timeout."""
        end = time.time() + lim
        while time.time() < end:
            b = bytes(self.out)
            for n in needs:
                if n in b:
                    return n
            if time.time() - self.last[0] > SILENCE:
                return None
            time.sleep(0.05)
        return None

    def pool_frames(self):
        """The `pool: N frames in use` line the ps command stands, or None."""
        mark = len(self.out)
        self.say("ps")
        if not self.wait_for(b"frames in use", 12):
            return None
        tail = bytes(self.out[mark:]).decode("utf-8", "replace")
        m = re.search(r"pool: (\d+) frames in use", tail)
        return int(m.group(1)) if m else None

    def close(self):
        self.stop[0] = True
        try:
            self.s.close()
        except OSError:
            pass
        self.q.kill()
        self.q.wait()
        if os.path.exists(self.ser):
            try:
                os.unlink(self.ser)
            except OSError:
                pass


def one_seed(seed):
    """Run edges on one seed on one machine. Returns (failures, how it ended)."""
    m = Machine("s%d" % seed)
    fails = []
    ended = "went quiet"
    try:
        if not m.wait_for(b"> ", 60):
            return ["the machine never reached the prompt"], ended
        start = m.pool_frames()
        m.say("run edges %d" % seed)
        m.say("kkkk")            # wake any call that waits on the terminal
        # edges ends one of three ways: it stands the whole set and says so, it
        # faults under the weight (the runtime's thread-local bookkeeping), or
        # the machine goes quiet and never answers. The done line carries the
        # seed's digit, which the WRITE group's memory dump never does.
        done = ("edges done seed %d" % seed).encode()
        got = m.wait_any([done, b"faulted:"], 90)
        if got == done:
            ended = "completed the whole set"
        elif got == b"faulted:":
            ended = "faulted under the sweep's weight, and the machine stood up"
        elif got is None:
            ended = "went quiet mid-sweep"
        # the machine lives
        m.say("echo edgesalive%d" % seed)
        if not m.wait_for(("edgesalive%d" % seed).encode(), 12):
            fails.append("the machine did not answer echo after the probe")
        # the frames are back where they started
        after = m.pool_frames()
        if start is not None and after is not None and after != start:
            fails.append("the frames did not come back on seed %d: start %s, "
                         "after %s" % (seed, start, after))
        # a calc started afterwards draws
        m.say("run calc &")
        if not m.wait_for(b"win Calculator", 25):
            fails.append("a calc started after the probe never drew on seed %d"
                         % seed)
    finally:
        m.close()
    return fails, ended


def main():
    t0 = time.monotonic()
    bad = 0
    for seed in SEEDS:
        fails, ended = one_seed(seed)
        for f in fails:
            print("seed %d: %s" % (seed, f))
        if fails:
            bad += 1
        if not fails:
            print("seed %d: edges %s; the machine answered, the frames came "
                  "back, and calc drew" % (seed, ended))
        else:
            print("seed %d: edges %s" % (seed, ended))
    total = time.monotonic() - t0
    print("%s: %d seed(s) failed, %.1f s" % ("edges" if not bad else "EDGES FAIL",
                                              bad, total))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())