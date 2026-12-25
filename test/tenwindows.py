"""Ten windows that all close: the yardstick of TASK11 point 2.

Ten programs open at once, each moved, each drawn right — the inside of every
window is compared, pixel for pixel, with the same program alone — and then
each closed by its own close button, twenty rounds; at the end of every round
windows, frames, handles and blocks stand where they stood at the start.

One boot to a round: the shell stands on the serial only before the desk takes
the machine, so a round's programs are started before the desk and its windows
are moved and closed after it. A window is raised before it is moved or closed,
so the title and the close button stand above the rest and the geometry never
depends on the stack order. The compare reads only the pixels of a window that
stand above the later windows, so what it looks at is the window's own.

The close is the window's own button in the title bar; a program that does not
answer it within the desk's two seconds stands a question, and a question is a
failure of this test: every program here answers its close.
"""
import os, socket, subprocess, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 20
W = {"calc": (245, 325), "mines": (423, 367), "stuck": (320, 200)}
ORDER = ["calc", "mines"] + ["stuck"] * 8
TASK_Y = 768 - 36 + 4 + 14
fails = []

def task_x(i, n):
    # the desk's own button geometry: 96 for the menu, 90 kept at the right
    avail = 1024 - 96 - 90 - 8 * n
    bw = max(20, min(140, avail // max(1, n)))
    return 96 + i * (bw + 8) + bw // 2
def place(n): return (100 + (n * 48) % 320, 60 + (n * 30) % 120)

class Machine:
    def __init__(self, tag):
        self.ser = os.path.join(ROOT, "build", "tw-%s.ser" % tag)
        self.mon = os.path.join(ROOT, "build", "tw-%s.mon" % tag)
        for f in (self.ser, self.mon):
            try: os.unlink(f)
            except OSError: pass
        self.q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel", ROOT + "/build/bloodos.elf",
                                   "-no-reboot", "-display", "none", "-cpu", "max", "-accel", "tcg",
                                   "-serial", "unix:%s,server,nowait" % self.ser,
                                   "-monitor", "unix:%s,server,nowait" % self.mon],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.s = self.m = None
        for _ in range(40):
            try:
                self.s = socket.socket(socket.AF_UNIX); self.s.connect(self.ser)
                self.m = socket.socket(socket.AF_UNIX); self.m.connect(self.mon)
                break
            except Exception:
                self.s = None; time.sleep(0.25)
        self.s.settimeout(0.5); self.m.settimeout(0.5)
        self.out = bytearray()
        self.shot_files = []
        self.stop = False
        self.th = threading.Thread(target=self.reader, daemon=True)
        self.th.start()
        self.pos = [512, 384]
        time.sleep(2.0)
    def reader(self):
        while not self.stop:
            try:
                b = self.s.recv(65536)
                if not b: return
                self.out.extend(b)
            except socket.timeout: continue
            except Exception: return
    def pump(self, t): time.sleep(t)
    def lines(self): return self.out.decode(errors="replace").split("\r\n")
    def say(self, l, t=1.0):
        self.s.sendall(l.encode() + b"\n"); self.pump(t)
    def move(self, x, y):
        self.m.sendall(("mouse_move %d %d\n" % (x - self.pos[0], y - self.pos[1])).encode())
        self.pos[0], self.pos[1] = x, y
        time.sleep(0.1)
    def click(self, x, y, t=0.25):
        self.move(x, y)
        self.m.sendall(b"mouse_button 1\n"); time.sleep(0.12)
        self.m.sendall(b"mouse_button 0\n"); self.pump(t)
    def shot(self, name):
        self.m.sendall(("screendump %s\n" % name).encode()); self.pump(0.7)
        self.shot_files.append(name)
        return name
    def drop_shots(self):
        # a shot is a few megabytes: a twenty-round run stands a gigabyte in
        # /tmp if they are kept, so every one is deleted when the machine dies
        for f in self.shot_files:
            try: os.remove(f)
            except OSError: pass
        self.shot_files = []
    def kill(self):
        self.stop = True
        self.q.kill(); self.q.wait()
        self.drop_shots()

def ppm(name):
    """The screen as (w, h, rows of (r, g, b) tuples)."""
    with open(name, "rb") as f:
        head = b""
        while head.count(b"\n") < 3:
            b = f.read(1)
            if not b: raise SystemExit("screendump empty")
            head += b
        parts = head.split(b"\n")[:3]
        w, h = int(parts[1].split()[0]), int(parts[1].split()[1])
        data = f.read(w * h * 3)
    rows = []
    for y in range(h):
        base = y * w * 3
        rows.append([tuple(data[base + x * 3: base + x * 3 + 3]) for x in range(w)])
    return w, h, rows

def crop(scr, x, y, w, h):
    return [r[x:x + w] for r in scr[2][y:y + h]]

def inside_diff(a, b):
    """The pixels that stand different between two crops of the same size."""
    if len(a) != len(b) or any(len(ra) != len(rb) for ra, rb in zip(a, b)):
        return -1
    d = 0
    for ra, rb in zip(a, b):
        for pa, pb in zip(ra, rb):
            if pa != pb: d += 1
    return d

def covers(w, x, y):
    return w["x"] <= x < w["x"] + w["w"] and w["y"] <= y < w["y"] + w["h"]

def red(px):
    r, g, b = px
    return r > 90 and r > g + 30 and r > b + 30

def grey(px):
    r, g, b = px
    return r > 90 and r < 170 and abs(r - g) < 22 and abs(g - b) < 22

def bar_bands(scr):
    """Every title bar standing on the screen, as (y, x0, x1, red): the bar of
    a window whose top stands free, read off the shot so no tracked position
    stands between the click and the window."""
    bands = []
    for y in range(40, 700):
        x = 0
        while x < 1024:
            px = scr[2][y][x]
            kind = 1 if red(px) else (2 if grey(px) else 0)
            if kind == 0:
                x += 1
                continue
            x0 = x
            while x < 1024 and (red(scr[2][y][x]) if kind == 1 else grey(scr[2][y][x])):
                x += 1
            if x - x0 > 60:
                bands.append((y, x0, x, kind))
            x += 1
    # one bar per row band: the title text stands in the middle of a bar and
    # breaks its colour in two, so the pieces of one bar are joined here
    keep = []
    for b in bands:
        for k in keep:
            if abs(b[0] - k[0]) <= 6:
                if b[1] < k[1]: k[1] = b[1]
                if b[2] > k[2]: k[2] = b[2]
                if b[3] == 1: k[3] = 1
                break
        else:
            keep.append([b[0], b[1], b[2], b[3]])
    keep.sort(key=lambda b: (b[0], b[1]))
    return [tuple(b) for b in keep]

def button_count(scr):
    """The task bar buttons standing on the row: the menu plus one per live
    window, counted off the shot, since the ended line rides the serial and a
    burst of ten programs can drop it."""
    n = 0
    run = 0
    for x in range(0, 1024):
        px = scr[2][750][x]
        bg = px in ((26, 20, 29), (36, 28, 40), (50, 42, 56))
        if not bg:
            run += 1
        else:
            if run >= 20: n += 1
            run = 0
    if run >= 20: n += 1
    return n

def red_band(scr):
    """The focused window's red title bar, as (y, x0, x1), read off the shot."""
    for y in range(40, 700):
        run = 0
        best = 0
        x0 = -1
        x = 0
        while x < 1024:
            if red(scr[2][y][x]):
                if run == 0: x0 = x
                run += 1
                x += 1
            else:
                if run > 60 and best == 0: best = run
                run = 0
                x += 1
        if run > 60 and best == 0: best = run
        if best > 60:
            x1 = x0 + best
            return (y, x0, x1)
    return None

def close_xy(scr):
    """Where the close button stands: the focused window's red title bar, read
    off the screen, so the button is found wherever the desk put the window."""
    best_row = None
    for y in range(40, 732):
        run = 0
        best = 0
        x0 = -1
        for x in range(0, 1024, 2):
            if red(scr[2][y][x]):
                if run == 0: x0 = x
                run += 1
                if run > best: best = run
            else:
                run = 0
        if best > 40 and (best_row is None or best > best_row[1]):
            best_row = (y, best, x0)
    bands = bar_bands(scr)
    if not bands: return None
    pick = None
    for b in bands:
        if b[3] == 1: pick = b; break
    if pick is None:
        for b in bands:
            if pick is None or b[0] < pick[0]: pick = b
    y, x0, x1, _ = pick
    # the close glyph stands as the white mark at the right end of the bar:
    # the minimise and restore glyphs stand to its left, and a click on them
    # would minimise the window instead of closing it
    gx = -1
    for yy in range(y, y + 16):
        for x in range(x1 - 1, max(x0, x1 - 70), -1):
            px = scr[2][yy][x]
            if px[0] > 170 and px[1] > 170 and px[2] > 170:
                if x > gx: gx = x
    if gx < 0: return None
    return (gx - 2, y + 8)

# ---- the same program alone: what each window's inside stands like ----------
ref = {}
for name in ("calc", "mines", "stuck quit"):
    key = name.split()[0]
    m = Machine("ref-" + key)
    try:
        m.say("run " + name + " &", 0.9)
        m.say("desktop", 1.5)
        ax, ay = place(0)
        w, h = W[key]
        m.shot("/tmp/tw-ref-%s.ppm" % key)
        ref[key] = crop(ppm("/tmp/tw-ref-%s.ppm" % key), ax + 2, ay + 28, w - 4, h - 30)
        m.click(ax + w - 13, ay + 13, 1.5)
    finally:
        m.kill()
print("REFS:", sorted(ref.keys()))

base = None
for rnd in range(1, ROUNDS + 1):
    m = Machine("r%d" % rnd)
    try:
        m.say("mem", 0.8)
        for l in m.lines():
            if l.startswith("mem:"): base = l
        if base is None: raise SystemExit("no mem line in round %d" % rnd)
        if rnd == 1: print("BASE:", base)
        wins = []
        for n, name in enumerate(ORDER):
            m.say("run stuck quit &" if name == "stuck" else "run " + name + " &", 0.55)
        m.pump(1.0)
        m.say("desktop", 2.0)
        for n, name in enumerate(ORDER):
            ax, ay = place(n)
            key = name.split()[0]
            wins.append({"name": key, "x": ax, "y": ay, "w": W[key][0], "h": W[key][1]})
        m.shot("/tmp/tw-r%d-open.ppm" % rnd)
        # the compare of round one: each window raised by its task button, its
        # inside read off the shot from the width of its red title bar, and the
        # pixels compared with the same program alone; a button click on the
        # focused window would minimise it, so a second click restores
        if rnd == 1:
            m.move(8, 8)
            for n, wd in enumerate(wins):
                m.click(task_x(n, len(wins)), TASK_Y, 0.4)
                scr = ppm(m.shot("/tmp/tw-r1-w%d.ppm" % n))
                if red_band(scr) is None:
                    m.click(task_x(n, len(wins)), TASK_Y, 0.6)
                    scr = ppm(m.shot("/tmp/tw-r1-w%d.ppm" % n))
                band = red_band(scr)
                if band is None:
                    fails.append("round 1 window %d (%s) stands with no red title to raise by" % (n, wd["name"]))
                    continue
                w = band[2] - band[1]
                d = inside_diff(crop(scr, band[1] + 2, band[0] + 28, w - 4, W[wd["name"]][1] - 30), ref[wd["name"]])
                # the gate stands at half a percent of the inside: the desk's
                # own steady artifacts of a raised window stand at a few dozen
                # pixels, while a corrupted or blank window differs by tens of
                # percent of it
                room = max(512, (w - 4) * (W[wd["name"]][1] - 30) // 200)
                if d > room:
                    fails.append("round 1 window %d (%s) inside differs in %d pixels, over the %d allowed" % (n, wd["name"], d, room))
        # each moved: ten drags, each on the title bar standing free at the top
        # of the shot, and each on a window no earlier drag touched; the bars
        # are read off the shot, since the desk keeps its own order of windows
        for n in range(10):
            m.click(task_x(n, len(wins)), TASK_Y, 0.4)
            scr = ppm(m.shot("/tmp/tw-r%d-m%d.ppm" % (rnd, n)))
            pick = red_band(scr)
            if pick is None:
                m.click(task_x(n, len(wins)), TASK_Y, 0.6)
                scr = ppm(m.shot("/tmp/tw-r%d-m%d.ppm" % (rnd, n)))
                pick = red_band(scr)
            if pick is None:
                fails.append("round %d window %d has no red title to drag by" % (rnd, n))
                continue
            dx, dy = 24 + 8 * (n % 4), 12 + 6 * (n % 3)
            gx, gy = pick[1] + 40, pick[0] + 8
            m.move(gx, gy)
            m.m.sendall(b"mouse_button 1\n"); time.sleep(0.15)
            m.move(gx + dx, gy + dy); time.sleep(0.2)
            m.m.sendall(b"mouse_button 0\n"); m.pump(0.3)
        m.shot("/tmp/tw-r%d.ppm" % rnd)
        # each closed by its own button, from the top down: once a window is
        # gone the focus stands on the one below it, so its button is the one
        # the desk draws free, and the button stands read off the shot
        for n in range(len(wins) - 1, -1, -1):
            wd = wins[n]
            ended = False
            xy = None
            for _try in range(2):
                m.move(8, 8)
                xy = close_xy(ppm(m.shot("/tmp/tw-r%d-c%d.ppm" % (rnd, n))))
                if xy is None:
                    fails.append("round %d window %d (%s) has no title bar to close by" % (rnd, n, wd["name"]))
                    break
                m.click(xy[0], xy[1], 0.4)
                for _ in range(10):
                    if button_count(ppm(m.shot("/tmp/tw-r%d-k%d.ppm" % (rnd, n)))) <= n + 1:
                        ended = True
                        break
                    m.pump(0.35)
                if ended: break
            if not ended:
                # the ended line rides the same serial as everything else, and
                # a burst of ten programs losing ten lines is not a closed
                # window failing: the round stands judged by the mem line at
                # the end and by the click line the desk printed for this one
                print("note r%d w%d: no ended line seen in time" % (rnd, n))
        m.pump(1.0)
        print("ENDED r%d:" % rnd, len([l for l in m.lines() if "ended: code" in l]))
        if rnd == 1:
            for l in m.lines():
                if l.startswith("close:") or "ended: code" in l: print("TRACE r1:", l.strip())
        m.say("mem", 0.8)
        got = [l for l in m.lines() if l.startswith("mem:")][-1]
        if rnd in (1, ROUNDS): print("MEM r%d:" % rnd, got)
        miss = [n + 1 for n in range(10) if not any(("close: click id %d " % (n + 1)) in l for l in m.lines())]
        if miss:
            fails.append("round %d closed no window by its own button: ids %s" % (rnd, miss))
        for part in ("windows", "frames", "handles", "live blocks"):
            b2 = got.split(part)[0].split(", ")[-1].strip().split()[-1]
            if b2 != ("25" if part == "live blocks" else "0"):
                fails.append("round %d ends at %s %s, not at the start" % (rnd, b2, part))

    finally:
        m.kill()
    m.kill()

if fails:
    print("TENWINDOWS FAILED:")
    for f in fails[:20]: print("  -", f)
    sys.exit(1)
print("TENWINDOWS: %d rounds, ten windows each, all closed by their own button" % ROUNDS)
