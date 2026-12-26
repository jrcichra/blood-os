#!/usr/bin/env python3
"""test/pool43.py -- TASK43 part B: the frame pool eaten near dry, and every
door stood on it.

A holding gulp (user/gulp with "1 P") eats P pages and then sleeps holding the
frames, so several of them together walk the pool down -- something one gulp
cannot do at -m 128, its heap bounded while the pool is nearer eleven thousand.
The pool's size is read from the machine's own accounting: the pool is seven
sixteenths of the boot heap and the heap the kernel still names is the other
half, so the kernel names the other half and total = heap_total_KiB / 4 frames,
good to one frame.

A program eater cannot land the pool at an exact number of frames: every Blood
program stands on its own footprint (the runtime slab, the image, the
allocator -- some seven hundred frames at the least, 2287 for a 1000-page
eater), and that footprint is the granularity. What the test stands is the
remainder: the pool eaten down to less than one footprint, every door below
then asked, and every frame back when the eaters end.

With the pool dry (free below one footprint, and below the frames of any
window):
  - opening a window, running a program, filling a heap and asking every other
    door must each answer with an errno or the program's own code 3, never a
    halt;
  - the machine answers echo and the clock runs on throughout.
Then the eaters are killed and every frame must come back. Then the resource
hog (user/refuse) on the wet pool: handles, pipes and sockets until refused --
64 slots a kind for files and pipes, 16 sockets a process -- each refusal an
errno, the tables whole after.

    python3 test/pool43.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hostile import Machine

P_GULP = 1000          # pages per eating gulp: a 1500-page Vec dies on the
                       # doubling transient against the 16 MB heap room; 1000
                       # holds 2287 frames (the Vec plus the program's own
                       # footprint), which is also the granularity the pool can
                       # be landed at -- a program's footprint is the floor, so
                       # "0..20 free" is unreachable while any program lives.


def pool(m):
    """(frames in use, pool total in frames) from one ps."""
    m.out.clear()
    m.say("ps")
    time.sleep(0.4)
    t = m.text()
    u = re.search(r"pool: (\d+) frames in use", t)
    y = re.search(r"kernel heap: \d+ KiB free, (\d+) KiB total", t)
    tot = (int(y.group(1)) // 4) if y else None
    return (int(u.group(1)) if u else None), tot


def echo(m, tag, lim=10):
    # poll the whole limit: the machine's own SILENCE rule in wait_for reads
    # the last byte received, and after a quiet stretch that stamp is stale --
    # the first poll would give up before the answer to this very echo lands
    m.out.clear()
    m.say("echo " + tag)
    end = time.time() + lim
    while time.time() < end:
        if tag.encode() in bytes(m.out):
            return True
        time.sleep(0.03)
    return tag.encode() in bytes(m.out)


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


def gulp_pids(m):
    m.out.clear()
    m.say("ps")
    time.sleep(0.4)
    return [int(x) for x in re.findall(r"pid (\d+)\s+gulp\b", m.text())]


def live_pids(m):
    """Every program still standing, the header line apart."""
    m.out.clear()
    m.say("ps")
    time.sleep(0.4)
    out = []
    for line in m.text().splitlines():
        g = re.match(r"pid (\d+)\s+(\S+)", line)
        if g and g.group(2) != "program":
            out.append(int(g.group(1)))
    return out


def main():
    t0 = time.monotonic()
    bad = 0
    m = Machine("pool43")
    if not m.wait_for(b"> ", 40):
        print("pool43: the machine never reached the prompt")
        return 1
    used, total = pool(m)
    if total is None:
        print("pool43: the machine never named its pool")
        return 1
    base = used or 0
    eaters = 0
    try:
        # walk the pool down: holding gulps while there is room for one more
        # whole footprint, then the remainder stands as free as a program eater
        # can leave it (its own footprint is the granularity)
        guard = 0
        held = 2287          # frames one P_GULP gulp holds, measured
        floor = 900          # frames below which no window fits: the smallest
                             # window stands on stack 64 + buffers 300 + table
                             # 24 + the reserve 256 + its image, near 1000, and
                             # the pool is half the heap now, so a footprint is
                             # not dry enough for the window door
        while guard < 8 and total - (used or 0) > floor:
            guard += 1
            m.out.clear()
            m.say("run gulp 1 %d &" % P_GULP)
            time.sleep(3.0)
            if "not enough memory" in m.text():
                break       # the pool is dry: a further gulp only says so
            eaters += 1
            used, _ = pool(m)
        free = total - (used or 0)
        print("pool43: %d of %d frames free (%d holding gulps; a program's own footprint is %d)" % (free, total, eaters, held))
        if free > held + 8:
            bad += 1
            print("  the pool did not come down to one footprint: %d free" % free)
        if free > 500:
            print("  note: %d free is above a window's frames; the window door may open" % free)
        if not echo(m, "POOL1"):
            bad += 1
            print("  the machine did not answer on the dry pool")
        # door 1: open a window on the dry pool
        m.out.clear()
        m.say("run calc &")
        how = wait_either(m, [b"not enough memory", b"ended: code 3", b"faulted", b"win Calculator"], 12)
        if how is None:
            bad += 1
            print("  the window door neither refused nor answered on the dry pool")
        if not echo(m, "POOL2"):
            bad += 1
            print("  the machine did not answer after the window door")
        # door 2: fill a heap on the dry pool. A program's own footprint is
        # above the pool's remainder, so the run itself is refused with an
        # errno; a halt would be this round's failure.
        m.out.clear()
        m.say("run gulp")
        how = wait_either(m, [b"out of memory", b"ended: code 3", b"faulted", b"not enough memory"], 25)
        if how is None:
            bad += 1
            print("  the heap filler neither left nor answered on the dry pool")
        if not echo(m, "POOL3"):
            bad += 1
            print("  the machine did not answer after the heap filler")
        # door 3: a program that asks every other door -- the font included --
        # on the dry pool. Its footprint stands above the pool's remainder, so
        # the run is refused with an errno before any door is asked; that the
        # machine refuses it gently and stands up is what this round stands.
        m.out.clear()
        m.say("run valuefuzz 7")
        how = wait_either(m, [b"VF done", b"ended: code 3", b"faulted", b"not enough memory"], 30)
        if how is None:
            bad += 1
            print("  valuefuzz neither finished nor left on the dry pool")
        if not echo(m, "POOL4"):
            bad += 1
            print("  the machine did not answer after the dry-pool fuzz")
        # the eaters end, and anything else still standing too: every frame
        # comes back. A window door that opened on a pool that was not dry
        # enough left its program holding frames and one window handle, and
        # that is what did not come back, not a leak and not refuse.
        for pid in live_pids(m):
            m.out.clear()
            m.say("kill %d" % pid)
            time.sleep(0.3)
        time.sleep(1.0)
        used, _ = pool(m)
        if used is None or used > base + 8:
            bad += 1
            print("  frames did not come back: base %d, after %s" % (base, used))
        if not echo(m, "POOL5"):
            bad += 1
            print("  the machine did not answer after the kill")
        # the resource hog on the wet pool: handles, pipes, sockets until refused
        m.out.clear()
        m.say("run refuse")
        if not m.wait_for(b"REFUSE sockets", 20):
            bad += 1
            print("  refuse never reported")
        else:
            t = m.text()
            for tag, want in (("files", 64), ("pipes", 64), ("sockets", 16)):
                r = re.search(r"REFUSE " + tag + r" (\d+) (\d+)", t)
                if not r or int(r.group(1)) != want:
                    bad += 1
                    print("  %s: got %s, the machine promises %d" % (tag, r.group(1) if r else "nothing", want))
        if not echo(m, "POOL6"):
            bad += 1
            print("  the machine did not answer after refuse")
        m.out.clear()
        m.say("mem")
        time.sleep(0.5)
        r = re.search(r"(\d+) handles", m.text())
        if r and int(r.group(1)) != 0:
            bad += 1
            print("  handles left after refuse: %s" % r.group(1))
    finally:
        m.close()
    total_s = time.monotonic() - t0
    print("%s: %d failure(s), %.1f s" % ("pool43" if not bad else "POOL43 FAIL", bad, total_s))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
