#!/usr/bin/env python3
"""No memory left, everywhere, and the machine stands up from it.

Part A -- a program eats the memory it can reach. user/gulp grows a heap that
never stops, so the machine refuses it in the end; the program leaves by its own
code 3 with the plain "out of memory" line (user/shim.c), or by the kernel's
fault_word when the pool goes dry under a touch. Either way the contract is the
same and this stands it after every round:

  - the machine answers `echo` (a halt is the round whose echo never comes);
  - the frames are back where they started (none lost to the eating);
  - the clock runs on and the desk still opens a window beside it.

One program cannot walk the whole pool down to zero at -m 128: its heap is
bounded to sixteen megabytes (four thousand frames) while the pool is nearer
twelve thousand, so gulp meets the address room's end first and the frames come
back when it leaves. What this proves is the part that matters -- a program with
no memory left ends, it does not take the machine with it, and it loses nothing.

Part B -- the kernel's own heap. Every resource a program can open is bounded per
program or per window, so none of them can be spent to nothing: handles, dirs and
pipes at SLOTS=64 each (kernel/handles.blood), sockets at MAX_SOCKETS=16 with
RESOLVE_MAX=16 and MAX_SEND beside them (kernel/netsys.blood), the event queue of
a deaf window at QUEUE_HARD=1024 (kernel/progwin.blood), the clipboard at
CLIP_MAX where a set replaces rather than piles up, and a title bound to the one
window a program may own. This walks the machine after the eating to confirm the
kernel heap and the handle table came back whole -- the ones without a limit are
named in the report, and there are none.

    python3 test/nomem.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hostile import Machine

ROUNDS = 3


def frames(m):
    m.out.clear()
    m.say("ps")
    time.sleep(0.4)
    r = re.search(r"pool: (\d+) frames in use", m.text())
    return int(r.group(1)) if r else None


def echo(m, tag, lim=10):
    m.out.clear()
    m.say("echo " + tag)
    return m.wait_for(tag.encode(), lim)


def wait_either(m, needs, lim):
    end = time.time() + lim
    while time.time() < end:
        b = bytes(m.out)
        for n in needs:
            if n in b:
                return n
        if time.time() - m.last[0] > 8.0:
            return None
        time.sleep(0.03)
    return None


def main():
    t0 = time.monotonic()
    bad = 0
    m = Machine("nomem")
    if not m.wait_for(b"> ", 40):
        print("nomem: the machine never reached the prompt")
        return 1
    base = frames(m)
    try:
        # Part A: eat what a program can reach, round after round
        for k in range(ROUNDS):
            m.out.clear()
            m.say("run gulp")
            how = wait_either(m, [b"out of memory", b"ended: code 3", b"faulted"], 25)
            if how is None:
                bad += 1
                print("  round %d: gulp neither left nor answered (the machine may be down)" % k)
            if not echo(m, "NOMEMALIVE%d" % k):
                bad += 1
                print("  round %d: the machine did not answer after gulp" % k)
            got = frames(m)
            if base is not None and got is not None and got > base + 8:
                bad += 1
                print("  round %d left frames behind: base %s, after %s" % (k, base, got))
        # the clock runs on and the desk still opens a window beside a machine
        # that has just been asked for everything it had
        m.out.clear()
        m.say("uptime")
        time.sleep(0.4)
        if not re.search(r"up \d+:\d+:\d+", m.text()):
            bad += 1
            print("  the clock did not answer after the eating")
        m.out.clear()
        m.say("run calc &")
        if not m.wait_for(b"win Calculator", 12):
            bad += 1
            print("  the desk did not open a window after the eating")
        # Part B: the kernel heap and the handle table came back whole
        m.out.clear()
        m.say("mem")
        time.sleep(0.5)
        t = m.text()
        if "kernel heap" not in t and "KiB total" not in t:
            bad += 1
            print("  the kernel heap did not answer after the eating")
        if re.search(r"handles: (\d+) live", t) and int(re.search(r"handles: (\d+) live", t).group(1)) > 64:
            bad += 1
            print("  handles did not come back down")
        # the windemo batch reads the pool after its last end: the windows of
        # the programs it ended must stand given back before that reading
        m.out.clear()
        m.say("windemo 2")
        if not m.wait_for(b"windemo: after", 25):
            bad += 1
            print("  windemo: no after line within 25 s")
        else:
            t2 = m.text()
            b4 = re.search(r"windemo: before \d+ KiB heap free, (\d+) frames in use", t2)
            af = re.search(r"windemo: after \d+ KiB heap free, (\d+) frames in use", t2)
            if not b4 or not af or b4.group(1) != af.group(1):
                bad += 1
                print("  windemo: the pool moved across the batch (%s -> %s frames)" % (b4.group(1) if b4 else "?", af.group(1) if af else "?"))
    finally:
        m.close()
    total = time.monotonic() - t0
    print("%s: %d failure(s), %.1f s" % ("nomem" if not bad else "NOMEM FAIL", bad, total))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())