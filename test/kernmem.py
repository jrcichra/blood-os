#!/usr/bin/env python3
"""The kernel's memory across fourteen windows, ten rounds, two seeds.

Every round opens fourteen windows in a random order and closes them in
another random order, and the desk's own heartbeat (the `chaos` command's
serial line) carries the heap's free bytes every turn. The test stands three
things at the end of every run: the machine still alive, the lowest free heap
across the whole run above the desk's own limit for opening a window, and the
heap back at what it started at, within 64 KiB, once every window is closed.

Usage: python3 test/kernmem.py [seed ...]   (default seeds 10 11)
"""
import importlib.util, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("tw", os.path.join(HERE, "tenwindows.py"))
tw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tw)

# The width of each menu window, off wm.app_box: the cross stands at its right.
W = [620, 440, 660, 720, 420, 680, 300, 560, 560, 420, 440]
LIMIT = 2 * 1024 * 1024          # OPEN_LIMIT in kernel/desktop.blood
ROUNDS = 10
NEED = 14


def bytes_of(line):
    for part in line.split():
        if part.startswith("bytes="):
            return int(part.split("=")[1])
    return None


def blocks_of(line):
    for part in line.split():
        if part.startswith("blocks="):
            return int(part.split("=")[1])
    return None


def run(seed, mem):
    m = tw.Machine("km%d-%d" % (seed, mem), mem=mem)
    m.out.clear()
    m.say("chaos", 0.5)
    m.say("desktop", 3.0)
    time.sleep(1.5)
    rng = random.Random(seed)
    open_w = []                   # (cross_x, cross_y, menu index), in order
    for _ in range(ROUNDS):
        targets = list(range(11)) + [rng.randrange(11) for _ in range(NEED - 11)]
        rng.shuffle(targets)
        for i in targets:
            n = len(open_w)
            ax, ay = 100 + 28 * (n % 4), 60 + 22 * (n % 4)
            open_w.append((ax + W[i] - 20, ay + 12, i))
            m.m.sendall(b"sendkey esc\n")
            time.sleep(0.2)
            for _ in range(i):
                m.m.sendall(b"sendkey down\n")
                time.sleep(0.05)
            m.m.sendall(b"sendkey ret\n")
            time.sleep(0.35)
        time.sleep(1.0)
        # The keyboard closes the focused window, the way the desk and the
        # monkey do it: a cross click at a computed corner misses whenever the
        # title bar's buttons do not stand where the arithmetic says.
        for _ in open_w:
            m.m.sendall(b"sendkey alt-f4\n")
            time.sleep(0.3)
        open_w = []
        time.sleep(0.5)
    time.sleep(2.0)
    t = m.out.decode(errors="replace")
    alive = m.q.poll() is None
    m.kill()
    hbs = [bytes_of(ln) for ln in t.split("\n") if ln.startswith("hb2 ")]
    hbs = [b for b in hbs if b is not None]
    blks = [blocks_of(ln) for ln in t.split("\n") if ln.startswith("hb2 ")]
    blks = [b for b in blks if b is not None]
    fails = []
    if not hbs:
        fails.append("no heartbeat at all: the machine did not stand")
    else:
        lowest = min(hbs)
        delta = abs(hbs[-1] - hbs[0])
        print("seed %d at %d MiB: lowest free %d KiB, start %d KiB, end %d KiB, "
              "back within %d KiB, blocks %d -> %d" % (seed, mem, lowest // 1024,
                                      hbs[0] // 1024, hbs[-1] // 1024, delta // 1024,
                                      blks[0], blks[-1]))
        if lowest <= LIMIT:
            fails.append("lowest free %d KiB stands under the limit %d KiB"
                         % (lowest // 1024, LIMIT // 1024))
        if delta > 64 * 1024:
            fails.append("heap ended %d KiB from where it started, over 64 KiB"
                         % (delta // 1024))
    if not alive:
        fails.append("the machine did not stand to the end")
    for f in fails:
        print("FAIL: %s" % f)
    return len(fails)


if __name__ == "__main__":
    seeds = [int(a) for a in sys.argv[1:]] or [10, 11]
    bad = 0
    for s in seeds:
        for mem in (128, 96):
            bad += run(s, mem)
    print("kernmem: %d failure(s)" % bad)
    sys.exit(1 if bad else 0)