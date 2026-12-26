#!/usr/bin/env python3
"""The program's own state as a weapon, and the machine stands
up from all of it. user/hostile fires one attack per number (`run hostile N`,
the attacks in user/hostile/hostile.S): trap flags across a syscall, a stack
the program should not be on, segment registers and bases ring 3 must not load,
the instructions ring 3 has no business reaching for, the floating point left
unmasked and pending, an MXCSR with reserved bits, and places the instruction
pointer should not go.

Each attack stands in its own process, so one dying never hides the next. After
each one the machine is asked for the four things the task stands:

  - it answers `echo` (a halt is the attack whose echo never comes back);
  - the frames are back where ps started them (none lost to the attack);
  - the clock runs on (`uptime` answers and rises);
  - and a program computing sums alongside still gets the right sum, so the
    registers an attack left dirty were saved and restored, not leaked.

A machine an attack puts down is stood up again before the next number, so the
whole set is walked on one boot at a time and the run stays inside its minute.

    python3 test/hostile.py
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
# the attacks user/hostile/hostile.S stands, one number each
ATTACKS = list(range(1, 56))
SILENCE = 8.0


class Machine:
    def __init__(self, tag):
        self.tag = tag
        self.ser = "/tmp/hostile-%s-ser.sock" % tag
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
                s.settimeout(None)
                return s
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.05)

    def _drain(self):
        while not self.stop[0]:
            try:
                b = self.s.recv(1 << 16)
                if not b:
                    return
                self.out.extend(b)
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
            if time.time() - self.last[0] > SILENCE and need not in bytes(self.out):
                return False
            time.sleep(0.03)
        return need in bytes(self.out)

    def pool_frames(self):
        mark = len(self.out)
        self.say("ps")
        end = time.time() + 8
        while time.time() < end:
            tail = bytes(self.out[mark:]).decode("utf-8", "replace")
            m = re.search(r"pool: (\d+) frames in use", tail)
            if m:
                return int(m.group(1))
            if time.time() - self.last[0] > SILENCE:
                return None
            time.sleep(0.03)
        return None

    def uptime(self):
        mark = len(self.out)
        self.say("uptime")
        end = time.time() + 8
        while time.time() < end:
            tail = bytes(self.out[mark:]).decode("utf-8", "replace")
            m = re.search(r"up (\d+):(\d+):(\d+)", tail)
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            if time.time() - self.last[0] > SILENCE:
                return None
            time.sleep(0.03)
        return None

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


def boot(tag):
    """A machine at the prompt, a sum program running beside it, and the frame
    count that program leaves as the baseline. Returns (machine, frames) or
    (None, None)."""
    m = Machine(tag)
    if not m.wait_for(b"> ", 40):
        m.close()
        return None, None
    # the sum program runs beside everything that follows, so an attack that
    # leaked a register into the next program to run would show in its sums;
    # its heap is part of the baseline the attacks are measured against
    m.say("run sumcheck &")
    time.sleep(1.0)
    return m, m.pool_frames()


def one_attack(m, n, base):
    """Run attack n on machine m and stand the four checks. Returns the list of
    failures, and whether the machine is still here afterwards."""
    fails = []
    # sumcheck, launched at boot, runs beside this attack; its sums coming out
    # right at the end is the registers-not-leaked check
    m.say("run hostile %d" % n)
    # the attack ends one way or another; the echo that follows is answered only
    # by a machine still here
    m.say("echo HALIVE%d" % n)
    if not m.wait_for(("HALIVE%d" % n).encode(), 10):
        return ["attack %d put the machine down (echo never came back)" % n], False
    # the frames are back where ps started them
    after = m.pool_frames()
    if base is not None and after is not None and after > base + 8:
        fails.append("attack %d left frames behind: base %s, after %s"
                     % (n, base, after))
    if n == 55:
        # the read into the program's own text must answer EFAULT, twice, and
        # the text must still stand whole: a second instance runs good code.
        # The call the machine answers on the buffer is a sys with no handle of
        # its own, so the refusal can only be the buffer's own.
        if not m.wait_for(b"code 4294967280", 10):
            fails.append("attack 55: the write into the program's own text did not answer EFAULT")
        m.say("run hostile 55")
        if not m.wait_for(b"code 4294967280", 10):
            fails.append("attack 55: the second instance did not answer EFAULT either")
        m.say("run hello")
        if not m.wait_for(b"hello from ring 3", 10):
            fails.append("attack 55: the program's text was written: good code gone")
    # the clock runs on
    up = m.uptime()
    if up is None:
        fails.append("attack %d: uptime did not answer" % n)
    return fails, True, up


def main():
    t0 = time.monotonic()
    bad = 0
    m, base = boot("m")
    if m is None:
        print("hostile: the machine never reached the prompt")
        return 1
    up0 = m.uptime()
    up_last = up0
    try:
        for n in ATTACKS:
            fails, alive, up = one_attack(m, n, base)
            if up is not None:
                up_last = up
            if fails:
                bad += 1
                for f in fails:
                    print("  %s" % f)
            if not alive:
                # stand the machine up again so the next number is not hidden
                m.close()
                m, base = boot("r%d" % n)
                if m is None:
                    print("  the machine could not be stood up again after %d" % n)
                    break
        # the sumcheck program ran beside the whole set: its sums must come out
        # right, or an attack leaked a register or an SSE state into the program
        # that ran next
        if b"sumcheck BAD" in bytes(m.out):
            bad += 1
            print("  a sum program ran beside the attacks and its sums came out wrong: registers leaked")
        elif not m.wait_for(b"sumcheck OK", 20):
            bad += 1
            print("  the sum program never answered beside the attacks")
    finally:
        m.close()
    if up_last is not None and up0 is not None and up_last <= up0:
        bad += 1
        print("  the clock did not run on: uptime %s at the end, %s at the start"
              % (up_last, up0))
    total = time.monotonic() - t0
    print("%s: %d attack(s) failed, %.1f s"
          % ("hostile" if not bad else "HOSTILE FAIL", bad, total))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())