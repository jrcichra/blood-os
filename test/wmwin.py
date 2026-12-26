#!/usr/bin/env python3
"""The machine test for the pointer landing on what is drawn: three windows up,
the menu rows clicked at their drawn places, a window under another dragged by
its title to a measured place, the front one dragged over another and the raise
seen in the pixels, and a covered window's visible strip clicked and its raise
seen. Driven from the QEMU monitor and the serial console, under a minute."""
import subprocess, time, os, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = os.path.join(ROOT, "build", "wmwin.ser")
MON = os.path.join(ROOT, "build", "wmwin.mon")
SHOTS = [os.path.join(ROOT, "build", "shots", "wmwin%d.ppm" % i) for i in range(1, 6)]

ACCENT = (0x8c, 0x23, 0x34)      # a focused window's title bar
DARK = (0x5e, 0x23 - 1, 0x34 - 18)  # and an unfocused one's: 0x5e1620
DARK = (0x5e, 0x16, 0x20)

def taken(buf):
    """What has come in so far, out of the very list the listener fills: a new
    list in its place would leave the listener writing where nobody reads."""
    n = len(buf)
    got = buf[:n]
    del buf[:n]
    return got


def listen(sock, buf):
    """Reads a socket all the time into buf: what nobody reads, QEMU throws
    away, and a line with a piece missing is a line the test waits for in
    vain. As test/progwin.py's listen stands."""
    def run():
        while True:
            try:
                b = sock.recv(65536)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            if not b:
                return
            buf.append(b)
    threading.Thread(target=run, daemon=True).start()


import atexit
# every machine this script starts is reaped at exit, on every path: a crash
# or a missed wait must not leave a QEMU standing
_machines = []
def _reap_machines():
    for m in _machines:
        try:
            m.kill()
        except Exception:
            pass
atexit.register(_reap_machines)
def step(msg):
    print(msg, flush=True)

def read_ppm(path):
    data = open(path, "rb").read()
    head = data.split(b"\n", 3)
    w, h = [int(v) for v in head[1].split()[:2]]
    return w, h, head[3]

def bands(w, h, px):
    """The title bars on screen: a band of the manager's reds, one group per
    window, each group (y, x0, x1)."""
    def at(x, y):
        i = (y * w + x) * 3
        return px[i], px[i + 1], px[i + 2]
    def red(t):
        r, g, b = t
        return (0x50 < r < 0xa5 and 0x08 < g < 0x45 and 0x18 < b < 0.60 if False else
                0x50 < r < 0xa5 and 0x08 < g < 0x45 and 0x18 < b < 0x60)
    rows = []
    for y in range(0, h - 24, 2):
        cnt = 0
        for x in range(0, w, 4):
            if red(at(x, y)):
                cnt += 1
        if cnt > 40:
            rows.append(y)
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] <= 4:
            groups[-1].append(y)
        else:
            groups.append([y])
    out = []
    for g in groups:
        y = g[len(g) // 2]
        xs = [x for x in range(0, w, 2) if red(at(x, y))]
        if xs:
            out.append((y, min(xs), max(xs)))
    return out

def pick(band, width):
    for y, x0, x1 in band:
        if abs((x1 - x0) - width) <= 8:
            return (y, x0, x1)
    return None

def main():
    for f in (SER, MON) + tuple(SHOTS):
        if os.path.exists(f):
            os.unlink(f)
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel",
                          os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot",
                          "-display", "none",
                          "-serial", "unix:%s,server,nowait" % SER,
                          "-monitor", "unix:%s,server,nowait" % MON],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _machines.append(q)
    ser = mon = None
    for _ in range(40):
        try:
            ser = socket.socket(socket.AF_UNIX)
            ser.connect(SER)
            mon = socket.socket(socket.AF_UNIX)
            mon.connect(MON)
            break
        except Exception:
            time.sleep(0.25)
    if ser is None:
        step("wmwin: the machine never came up")
        q.kill()
        return 1
    ser.settimeout(0.5)
    mon.settimeout(0.5)
    pos = [512, 384]
    sout = b""
    raw = []
    listen(ser, raw)

    def pump(t):
        nonlocal raw
        nonlocal sout
        time.sleep(t)
        if raw:
            sout += b"".join(taken(raw))

    def key(k, t=0.08):
        mon.sendall(("sendkey %s\n" % k).encode())
        time.sleep(t)

    def move(x, y):
        mon.sendall(("mouse_move %d %d\n" % (x - pos[0], y - pos[1])).encode())
        pos[0], pos[1] = x, y
        time.sleep(0.15)

    def click(x, y, t=0.3):
        move(x, y)
        time.sleep(0.1)
        mon.sendall(b"mouse_button 1\n")
        time.sleep(0.15)
        mon.sendall(b"mouse_button 0\n")
        time.sleep(t)

    def drag(x1, y1, x2, y2):
        move(x1, y1)
        time.sleep(0.15)
        mon.sendall(b"mouse_button 1\n")
        time.sleep(0.2)
        move(x2, y2)
        time.sleep(0.25)
        mon.sendall(b"mouse_button 0\n")
        time.sleep(0.4)

    def shot(n):
        mon.sendall(("screendump %s\n" % SHOTS[n - 1]).encode())
        pump(0.5)
        return read_ppm(SHOTS[n - 1])

    def at(px, w, x, y):
        i = (y * w + x) * 3
        return px[i], px[i + 1], px[i + 2]

    pump(2.5)
    # this check stands the built-in windows' geometry: the default menu
    # starts the programs of their own, so the check says what it wants
    ser.sendall(b"apps builtin\n")
    ser.sendall(b"desktop\n")
    pump(1.0)
    fails = []

    def span(px, w, y, color):
        """The x range of one colour on a row: where a title bar stands."""
        xs = [x for x in range(0, w, 2) if at(px, w, x, y) == color]
        if not xs:
            return None
        return (min(xs), max(xs))

    def row(i):
        return (89, 408 + 24 * i + 11)

    # The three windows open at places the machine always gives them: Mines at
    # (170,60), Calculator below its right, the Terminal over Mines' left. Their
    # title bars therefore occupy rows the others do not: Mines' top rows 60-67,
    # the Terminal's rows 85-91 below Mines', Calculator's from 136 on.
    key("esc", 0.5)
    click(*row(5), 0.9)                     # Mines
    w, h, px = shot(1)
    if span(px, w, 64, DARK) is None and span(px, w, 64, ACCENT) is None:
        fails.append("the Mines row did not open Mines")
    key("esc", 0.5)
    click(*row(6), 0.9)                     # Calculator
    w, h, px = shot(2)
    if span(px, w, 148, DARK) is None and span(px, w, 148, ACCENT) is None:
        fails.append("the Calculator row did not open Calculator")
    key("esc", 0.5)
    click(*row(0), 0.9)                     # Terminal
    w, h, px = shot(3)
    bt = span(px, w, 88, ACCENT) or span(px, w, 88, DARK)   # the Terminal's rows
    step("wmwin: the three rows opened their windows by click: %s" % (bt is not None))
    if bt is None:
        fails.append("the Terminal row did not leave its title where it stands")
        q.kill()
        step("wmwin: failed")
        return 1
    step("wmwin: at rest the Terminal's title stands %s" % (bt,))

    # a drag with three windows up: the Terminal's title rows are clear of the
    # other two; drag it right until the screen edge stops it and read it back
    drag(bt[0] + 250, 88, bt[0] + 190, 88)   # leftward: the edges would snap
    w, h, px = shot(4)
    bt2 = span(px, w, 88, ACCENT) or span(px, w, 88, DARK)
    want_x = 106 - 60
    if not bt2 or abs(bt2[0] - want_x) > 10:
        fails.append("the drag with three windows up did not move the Terminal to x=%d: %s" % (want_x, bt2))
    else:
        step("wmwin: the drag with three windows up moved the Terminal to x=%d" % bt2[0])
    bt = bt2
    # a covered window's visible strip: Mines stands under the Terminal and its
    # body shows below the Terminal's bottom edge and left of its left edge;
    # click that strip, and Mines brightens and stands over the Terminal
    click(250, 490, 0.5)
    w, h, px = shot(5)
    mine = span(px, w, 76, ACCENT)          # Mines' title, bright now
    under = span(px, w, 76, DARK)           # the Terminal's title, right of Mines
    if not mine or not under:
        fails.append("the click on the strip lost the windows: %s %s" % (mine, theirs if False else under))
    else:
        step("wmwin: the visible strip focused Mines and raised it over the Terminal")
        # and a drag of the front window by its title: Mines moves up 36 and the
        # rows where its title stood show the Terminal's body and title instead
        drag(300, 72, 300, 36)
        w, h, px = shot(5)
        moved = span(px, w, 36, ACCENT)     # Mines' title, 36 higher
        stood = at(px, w, 600, 76)          # where Mines' title stood: not a title now
        if not moved or abs(moved[0] - 170) > 8:
            fails.append("the front window did not move with three windows up: %s" % (moved,))
        elif stood == ACCENT or stood == DARK:
            fails.append("where the front window stood, a title still stands: %s" % (stood,))
        else:
            step("wmwin: the front window moved over the other and left it standing")
    # the borders: a plain drag to a border leaves the window where it was
    # let go — the half is filled only while Shift is held, so the title bar
    # keeps its own width at every edge instead of half the screen
    def wide(span):
        return span is not None and (span[1] - span[0]) > 560
    # the borders are measured on the Terminal alone: the other two are
    # closed first, so no window stands between the press and the title
    click(840, 36, 0.4)                   # Mines' close button: it stands at (170,24)
    click(916, 148, 0.4)                  # and Calculator's
    w, h, px = shot(4)
    step("wmwin: the borders left the window put unless Shift says otherwise")
    drag(bt[0] + 250, 88, 5, 88)          # left border
    w, h, px = shot(4)
    sp = span(px, w, 88, ACCENT)
    if not wide(sp) or sp[0] > 4:
        fails.append("the left border snapped the window: %s" % (sp,))
    drag(sp[0] + 200, 88, 1019, 88)       # right border, from where it stands
    w, h, px = shot(4)
    sp = span(px, w, 88, ACCENT)
    if not wide(sp) or sp[1] < 1018:
        fails.append("the right border snapped the window: %s" % (sp,))
    drag(sp[0] + 200, 88, sp[0] + 200, 2) # top border: straight up
    w, h, px = shot(4)
    sp = span(px, w, 12, ACCENT)
    if not wide(sp):
        fails.append("the top border snapped the window: %s" % (sp,))
    drag(sp[0] + 200, 12, sp[0] + 200, 730)  # bottom border: straight down
    w, h, px = shot(4)
    sp = span(px, w, 364, ACCENT)
    if not wide(sp):
        fails.append("the bottom border snapped the window: %s" % (sp,))
    q.kill()
    for f in fails:
        step("wmwin: " + f)
    step("wmwin: %s" % ("passed" if not fails else "failed"))
    return 0 if not fails else 1

if __name__ == "__main__":
    sys.exit(main())
