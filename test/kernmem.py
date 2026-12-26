#!/usr/bin/env python3
"""The kernel's memory across fourteen windows, three rounds, two seeds.

Every round opens fourteen windows in a random order and closes them with the
keyboard, the way the desk and the monkey do it. The desk's own redraw storm
drops keys and clicks when fourteen windows stand at once, so the close is not
trusted after one burst: the quiet loop below counts the task bar's buttons
off a picture, answers whatever question stands (left, then enter: the first
button of every question is the one that lets the window go) and bursts the
keyboard again until the bar stands down to the menu alone, sixty seconds at
most. A round read before that quiet stands the programs' heaps as the round's
loss, which is what the old reading of this test did. Only then the round's
bytes are read.

The clauses: the heap of every round after the second stands within 64 KiB of
the second round's heap, and the lowest free heap of the whole run stands over
the desk's own limit for opening a window. A round that never reaches the
quiet stands red with a picture of the desk at that moment.

Run:  python3 -u test/kernmem.py [SEED ...]
"""
import importlib.util
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("tw", os.path.join(HERE, "tenwindows.py"))
tw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tw)

LIMIT = 2 * 1024 * 1024          # OPEN_LIMIT in kernel/desktop.blood
ROUNDS = 3
NEED = 14
QUIET_LIMIT = 60.0
SHOT = os.path.join(ROOT, "build", "kernmem-quiet.ppm")


def field(line, name):
    for part in line.split():
        if part.startswith(name + "="):
            return int(part.split("=")[1])
    return None


def buttons(m):
    m.shot(SHOT)
    return tw.button_count(tw.ppm(SHOT))


def read_hbs(m):
    t = m.out.decode(errors="replace")
    m.out.clear()
    return [ln for ln in t.split("\n") if ln.startswith("hb2 ")
            and field(ln, "bytes") is not None]


def run(seed, mem):
    m = tw.Machine("km50-%d-%d" % (seed, mem), mem=mem)
    m.out.clear()
    m.say("chaos", 0.5)
    m.say("desktop", 3.0)
    time.sleep(1.5)
    rng = random.Random(seed)
    heap = []
    fails = []
    all_bytes = []
    for r in range(ROUNDS):
        targets = list(range(11)) + [rng.randrange(11) for _ in range(NEED - 11)]
        rng.shuffle(targets)
        for i in targets:
            m.m.sendall(b"sendkey esc\n")
            time.sleep(0.1)
            for _ in range(i):
                m.m.sendall(b"sendkey down\n")
                time.sleep(0.03)
            m.m.sendall(b"sendkey ret\n")
            time.sleep(0.2)
        time.sleep(0.6)
        for _ in range(NEED):
            m.m.sendall(b"sendkey alt-f4\n")
            time.sleep(0.45)
        # The quiet: answer the questions, burst the closes again, and watch
        # the task bar until it stands down to the menu alone.
        end = time.monotonic() + QUIET_LIMIT
        count = buttons(m)
        procs = -1
        last = []
        while time.monotonic() < end:
            if count <= 1:
                hbs = read_hbs(m)
                if hbs:
                    last = hbs
                    procs = field(hbs[-1], "procs")
                if procs == 0:
                    break
            for _ in range(max(0, count - 1)):
                m.m.sendall(b"sendkey alt-f4\n")
                time.sleep(0.45)
            m.m.sendall(b"sendkey left\n")
            m.m.sendall(b"sendkey ret\n")
            time.sleep(0.5)
            count = buttons(m)
        if count > 1 or procs != 0:
            path = os.path.join(ROOT, "build", "kernmem-red-%d-%d.ppm" % (seed, mem))
            m.shot(path)
            if path in m.shot_files:
                m.shot_files.remove(path)   # the red picture is kept, not dropped
            fails.append("round %d: %d windows and %d programs standing after "
                         "%d s, picture at %s" % (r + 1, count - 1, procs,
                         QUIET_LIMIT, path))
            print("FAIL round %d: windows=%d procs=%d picture %s"
                  % (r + 1, count - 1, procs, path))
            break
        for ln in last:
            all_bytes.append(field(ln, "bytes"))
        heap.append(field(last[-1], "bytes"))
        print("round %d: bytes=%d" % (r + 1, heap[-1]))
    m.kill()
    if all_bytes:
        lowest = min(all_bytes)
        print("lowest free %d KiB over the run" % (lowest // 1024))
        if lowest <= LIMIT:
            fails.append("lowest free %d KiB stands under the limit %d KiB"
                         % (lowest // 1024, LIMIT // 1024))
    # Every round after the second stands within 64 KiB of the second.
    if len(heap) > 2:
        base = heap[1]
        for r in range(2, len(heap)):
            if abs(heap[r] - base) > 64 * 1024:
                fails.append("round %d stands %d KiB from round two, over 64 KiB"
                             % (r + 1, (heap[r] - base) // 1024))
    for f in fails:
        print("FAIL: %s" % f)
    return len(fails)


def main():
    seeds = [int(a) for a in sys.argv[1:]] or [10, 11]
    bad = 0
    start = time.monotonic()
    for seed in seeds:
        for mem in (128, 96):
            bad += run(seed, mem)
    print("kernmem: %d failure(s) in %.0f s" % (bad, time.monotonic() - start))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())