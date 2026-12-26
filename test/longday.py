#!/usr/bin/env python3
"""A long day on a real clock. test/longday.py MINUTES [SEED]: each minute is
60 seconds by time.time(); within it the day opens a program, types, drags,
resizes and closes it so windows do not pile up. `opened` counts the clicks
made; the minute is judged by serial_opened (how many programs the machine
really started) and closed. A minute with 0 serial_opened or 0 closed is
FAILED. At the end every window is closed and programs and handles must be as
at the start with frames within 5%, else FAILED. Every path carries the seed so
two days on one box never read each other's screen."""
import os, random, sys, time

import tenwindows as tw

PROGS = [("Terminal", (60, 417)), ("Files", (35, 441)), ("Editor", (40, 464)),
         ("Browser", (52, 488)), ("About", (46, 512)), ("Mines", (44, 536)),
         ("Calculator", (62, 560)), ("Pictures", (40, 585)), ("Paint", (40, 609)),
         ("System monitor", (50, 655))]
# Settings is left out: a chance click on its mouse speed of 200 % sends every
# later click beside the menu, and the day says "stuck" where nothing is.
KEYS = ["a", "b", "1", "spc", "dot", "ret"]

def stats(m):
    last = None
    for l in m.lines():
        if l.startswith("hb2"): last = l
    if last is None: return None
    d = dict(p.split("=") for p in last.split()[1:])
    return {k: int(v) for k, v in d.items()}

def started_count(m):
    return sum(1 for l in m.lines() if l.startswith("started "))

def drag(m, x0, y0, x1, y1):
    m.move(x0, y0); time.sleep(0.05)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.1)
    m.move(x1, y1); time.sleep(0.1)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.1)

def home(m):
    """The pointer in the corner, so a step lost under load is made good."""
    for _ in range(12): m.m.sendall(b"mouse_move -100 -100\n"); time.sleep(0.01)
    m.pos = [0, 0]

class Day:
    def __init__(self, m, seed):
        self.m = m; self.seed = seed
        self.slow = []      # answers to the question that stood over 2 s
        self.left = []      # windows a close did not take
    def shot(self, name):
        return "/tmp/long-%d-%s.ppm" % (self.seed, name)
    def png(self, name):
        return "/tmp/long-%d-%s.png" % (self.seed, name)

def ended_count(m):
    return sum(1 for l in m.lines() if "ended: code" in l)

def close_one(d):
    """Alt-F4 on the window in front; True when a program ended by it. When the
    unsaved question stands in its place it is answered with Don't save."""
    k = ended_count(d.m)
    t0 = time.time()
    d.m.key("alt-f4", 0.2)
    end = time.time() + 3
    c0 = False
    c1 = False
    c2 = False
    while time.time() < end:
        if ended_count(d.m) > k:
            lat = time.time() - t0
            if lat > 2.0: d.slow.append(round(lat, 1))
            return True
        t = end - time.time()
        if not c0 and t < 2.7:
            tw.discard(d.m, d.shot("ask"))   # the window's own question
            c0 = True
        if not c1 and t < 1.8:
            d.m.click(440, 426, 0.2)   # Discard on the two-button question
            c1 = True
        if not c2 and t < 1.0:
            d.m.click(512, 426, 0.2)   # Discard on the three-button question
            c2 = True
        d.m.pump(0.1)
    d.left.append(round(time.time() - t0, 1))
    return ended_count(d.m) > k

def run(minutes, seed):
    rng = random.Random(seed)
    d = Day(tw.Machine("long%d" % seed), seed)
    m = d.m
    m.say("apps programs", 0.3); m.say("chaos", 0.3); m.say("desktop", 2.0)
    for _ in range(30):
        if stats(m): break
        time.sleep(0.5)
    start = stats(m)
    rows = []
    t0 = time.time()
    prev_started = started_count(m)
    for minute in range(minutes):
        deadline = t0 + (minute + 1) * 60
        opened = closed = 0
        # every third round three windows stand open at once, closed after
        triple = (minute % 3 == 2)
        pending = 0
        while time.time() < deadline:
            name, xy = rng.choice(PROGS)
            home(m)
            m.click(50, 747, 0.25); m.click(xy[0], xy[1], 0.5); time.sleep(0.3)
            opened += 1
            for _ in range(rng.randint(0, 4)):
                k = rng.choice(KEYS)
                m.key(k, 0.04)
            drag(m, 300, 71, 300 + rng.randint(-80, 80), 71)      # move it
            try:
                scr = tw.ppm(m.shot(d.shot("res")))
                cx, cy = tw.close_xy(scr)
                m.click(cx - 40, cy, 0.2); m.click(cx - 40, cy, 0.2)  # maximise, then restore
            except Exception: pass
            if triple:
                pending += 1
                if pending == 3:
                    for _ in range(3):
                        if close_one(d): closed += 1
                    pending = 0
            else:
                if close_one(d): closed += 1
            time.sleep(0.2)
        s_started = started_count(m)
        d_open = s_started - prev_started
        prev_started = s_started
        s = stats(m)
        bad = (d_open * 2 < opened or closed == 0)
        rows.append((minute, s, opened, closed, d_open, bad))
        print("minute %d: %s opened=%d closed=%d serial_opened=%d %s"
              % (minute, s, opened, closed, d_open, "FAILED" if bad else "ok"), flush=True)
        if bad:
            try:
                from PIL import Image
                Image.open(m.shot(d.shot("stuck%d" % minute))).convert("RGB").save(d.png("stuck%d" % minute))
            except Exception: pass
            # a machine that stopped answering: let the serial text decide
            # is the pointer where it was sent, does the menu open?
            keep = os.path.join(tw.ROOT, "build", "shots"); os.makedirs(keep, exist_ok=True)
            def pic(n):
                try: Image.open(m.shot(d.shot("p"))).convert("RGB").save("%s/day%d-%s.png" % (keep, seed, n))
                except Exception as e: print("picture:", e)
            pic("stuck"); home(m); m.move(500, 300); time.sleep(1); pic("pointer-500-300")
            home(m); m.click(50, 747, 1.0); pic("menu")
            open("%s/day%d.ser" % (keep, seed), "w").write("\n".join(m.lines()))
            for l in m.lines()[-5:]: print("serial: %s" % l, flush=True)
            # a minute with closed=0 was printed FAILED sixty times before: stop
            # at the first such minute and keep its picture
            break
    # close every window still standing, answering the unsaved question, until
    # no window stands
    for _ in range(80):
        s = stats(m)
        if s and s.get("procs", 0) == 0: break
        if not close_one(d):
            # a window that does not answer alt-f4 may stand behind or be
            # minimised: bring each task-bar window up in turn and close it
            for x in (150, 250, 350, 450, 550, 650, 750, 850):
                d.m.click(x, 750, 0.15)
                if close_one(d): break
            s = stats(m)
            if s and s.get("procs", 0) == 0: break
    time.sleep(1.0)
    end = stats(m)
    tail = m.lines()[-5:]
    try:
        from PIL import Image
        Image.open(m.shot(d.shot("end"))).convert("RGB").save("/tmp/long-%d-end.png" % seed)
    except Exception as e: print("pic:", e)
    try: m.kill()
    except Exception: pass
    okend = True
    if end and start:
        if end["procs"] != 0: okend = False
        if end["handles"] != start["handles"]: okend = False
        if end["frames"] != 0: okend = False
    print("END %s start=%s %s" % (end, start, "ok" if okend else "FAILED"))
    if d.slow or d.left:
        print("judgement: slow answers %s windows left %s" % (d.slow, d.left))
    if end and start:
        nwin = sum(r[4] for r in rows)
        db = end["blocks"] - start["blocks"]
        dby = end["bytes"] - start["bytes"]
        per = (db / nwin) if nwin else 0.0
        print("leak: blocks %+d bytes %+d over %d opened (%.1f blocks/window)" % (db, dby, nwin, per))
    if not okend:
        for l in tail: print("serial: %s" % l, flush=True)
    print("table seed=%d" % seed)
    print("min frames blocks bytes handles procs opened closed serial_opened")
    for minute, s, opened, closed, d_open, bad in rows:
        if s: print("%3d %7d %6d %9d %7d %5d %6d %6d %8d" %
                    (minute, s["frames"], s["blocks"], s["bytes"], s["handles"], s["procs"], opened, closed, d_open))
    return okend and not any(r[5] for r in rows)

if __name__ == "__main__":
    minutes = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    sys.exit(0 if run(minutes, seed) else 1)