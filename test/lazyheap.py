#!/usr/bin/env python3
"""The heap takes a frame at the first touch: lazyheap's own word about it.

The program asks for eight megabytes in one go, touches three pages, reads an
untouched page as zeros, and hands untouched heap addresses to the calls that
read and write program memory -- a write syscall, the machine's numbers, a
pipe round trip, a window title, the clipboard: all must work, none may answer
EBADADDR. Then it touches one byte past the heap's end and must end on vector
14 while the machine lives. Between "ready" and the fatal touch the shell's
ps stands: the heap it shows counts frames in use -- about three pages plus
the pages the calls filled -- not eight megabytes handed over at the ask.
"""
import os, re, sys, time

import tenwindows as tw

m = tw.Machine("lazy")
fails = []
try:
    m.say("run lazyheap &", 0.5)
    if not m.wait(lambda: any("lazy: ready" in l for l in m.lines()), 40):
        fails.append("the program never said ready: %s" % m.lines()[-4:])
    got = "\n".join(m.lines())
    for what in ("zeros", "read", "write", "edge", "pipe", "title", "clip", "over"):
        if "lazy: %s ok" % what not in got:
            bad = [l for l in m.lines() if ("lazy: %s" % what) in l]
            fails.append("%s: %s" % (what, bad[0].strip() if bad else "no line at all"))
    if "lazy: the end did not fault" in got:
        fails.append("the byte past the heap's end did not fault")
    # ps while the program stands asleep: the heap it shows is frames in use
    m.say("ps", 1.2)
    ps = [l for l in m.lines() if "lazyheap" in l and "KiB heap" in l]
    found = re.search(r"(\d+) KiB heap\s+(\d+) frames", ps[-1]) if ps else None
    if found is None:
        fails.append("ps never showed the program: %s" % ps)
    else:
        kib, frames = int(found.group(1)), int(found.group(2))
        if kib > 500:
            fails.append("ps shows %d KiB of heap -- the frames came at the ask, not the touch" % kib)
        if frames > 400:
            fails.append("ps shows %d frames -- eight megabytes came at once" % frames)
    # the fatal touch ends the program on vector 14, and the machine lives
    if not m.wait(lambda: any("faulted: vector 14" in l for l in m.lines()), 15):
        fails.append("the program never ended on vector 14")
    n0 = len(m.lines())
    m.say("ps", 1.0)
    if not any("pid  program" in l for l in m.lines()[n0:]):
        fails.append("the machine did not live on after the fault")
finally:
    m.kill()

print("lazyheap: %d checks failed" % len(fails))
for f in fails:
    print("lazyheap: %s" % f)
print("lazyheap: %s" % ("passed" if not fails else "FAILED"))
sys.exit(0 if not fails else 1)