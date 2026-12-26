#!/usr/bin/env python3
"""TASK43 part A: the value fuzz, and the machine that stands up from it.

user/valuefuzz asks every door the machine answers -- the file doors, the
handle arithmetic, the pipes, the window, the clipboard, the fonts, the
Terminal's keys, the net, and the rest -- with the strange things a program
can put in a register: offsets around 2^31, 2^40 and 2^63, lengths past the
clamp, pointers that are zero, the kernel's image or not canonical, names
that are cut characters, NULs and 0xFF, 64 KiB of them. Every call says its
own mark first, "VF <tag> <a0> ... <a5>", so a machine that stands still says
which call stood it still, down to the numbers.

This walks three seeds on one machine and stands the contract after each:
the run ends ("VF done"), the machine answers `echo`, the frames come back to
the baseline, the clock runs on, and the program left by its own hand (code
0), not by a fault.

    python3 test/valuefuzz.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hostile import Machine

SEEDS = (1, 2, 3)
PER_SEED = 25


def main():
    t0 = time.monotonic()
    bad = 0
    m = Machine("valuefuzz")
    if not m.wait_for(b"> ", 40):
        print("valuefuzz: the machine never reached the prompt")
        return 1
    base = m.pool_frames()
    try:
        for seed in SEEDS:
            mark = len(m.out)
            m.say("run valuefuzz %d" % seed)
            end = time.time() + PER_SEED
            done = False
            while time.time() < end:
                time.sleep(0.05)
                if b"VF done" in bytes(m.out[mark:]):
                    done = True
                    break
                if time.time() - m.last[0] > 12.0:
                    break
            tail = bytes(m.out[mark:]).decode("utf-8", "replace")
            if not done:
                marks = re.findall(r"^VF .*$", tail, re.M)
                lastmark = marks[-1] if marks else "(no mark at all)"
                m.out.clear()
                m.say("echo VFPROBE%d" % seed)
                alive = m.wait_for(("VFPROBE%d" % seed).encode(), 10)
                bad += 1
                print("  seed %d: the run never ended; last mark: %s; machine %s"
                      % (seed, lastmark, "answered" if alive else "STOOD STILL"))
                continue
            m.out.clear()
            m.say("echo VFALIVE%d" % seed)
            if not m.wait_for(("VFALIVE%d" % seed).encode(), 10):
                bad += 1
                print("  seed %d: the machine did not answer after the run" % seed)
            got = m.pool_frames()
            if base is not None and got is not None and got > base + 2:
                bad += 1
                print("  seed %d left frames behind: base %s, after %s" % (seed, base, got))
            if m.uptime() is None:
                bad += 1
                print("  seed %d: the clock did not answer" % seed)
            mm = re.search(r"program \d+ ended: code (\d+)", tail)
            if mm and mm.group(1) != "0":
                bad += 1
                print("  seed %d: the program left by code %s, not by its own hand" % (seed, mm.group(1)))
            fa = re.search(r"program \d+ faulted: vector \d+", tail)
            if fa:
                bad += 1
                print("  seed %d: the program faulted: %s" % (seed, fa.group(0)))
    finally:
        m.close()
    total = time.monotonic() - t0
    print("%s: %d failure(s), %.1f s" % ("valuefuzz" if not bad else "VALUEFUZZ FAIL", bad, total))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())