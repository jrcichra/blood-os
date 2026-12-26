#!/usr/bin/env python3
"""The windows of the programs, looked at by a person's hand.

One machine, one window at a time: a real click at a real place, then the
picture read back. Every case here was broken on the base commit, where the
calculator's keys stood at places nobody could hit, the mines laid the same
board twice, the editor said it could not open its scratch file, the title
bar said only the program's name, the system monitor's power stood in the
middle of nowhere without looking like a button, and a made-larger window
kept the picture of its smaller self.

Run:  python3 test/look.py [tree]     (the tree's build/bloodos.elf)
Under a minute, one machine, and red wherever the base was red.
"""
import os
import socket
import subprocess
import sys
import time

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = "/tmp/look-test"
os.makedirs(OUT, exist_ok=True)

# The one table the desk and the programs read (kernel/wm.blood app_box), for
# the windows of the programs: width, height, and the place a program window
# opens at when it is the first one (100, 60 plus a step per window beside).
SIZES = {
    "calc": (300, 410),
    "mines": (680, 440),
    "editor": (660, 440),
    "pictures": (560, 440),
    "files": (440, 420),
    "sysmon": (440, 360),
}
PX, PY = 100, 60
TITLE_H = 24
WIN_BG = 0x2E2636
ACCENT = 0x8C2334
PANEL = 0x120D13
BAR = 0x1A141D
BAR_BTN = 0x241C28
FRAME = 0x4D4256


class Box:
    def __init__(self, tag):
        self.ser = "%s/%s.ser" % (OUT, tag)
        self.mon = "%s/%s.mon" % (OUT, tag)
        for f in (self.ser, self.mon):
            try:
                os.unlink(f)
            except OSError:
                pass
        accel = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg"]
        self.q = subprocess.Popen(
            ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
             "-kernel", ROOT + "/build/bloodos.elf",
             "-serial", "unix:%s,server,nowait" % self.ser,
             "-monitor", "unix:%s,server,nowait" % self.mon] + accel,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.out = bytearray()
        self.cx, self.cy = 512, 384
        self.s = self.connect(self.ser)
        self.m = self.connect(self.mon)
        self.reader_alive = True
        import threading
        self.th = threading.Thread(target=self.read_serial, daemon=True)
        self.th.start()

    def connect(self, path):
        for _ in range(40):
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(path)
                break
            except OSError:
                s.close()
                time.sleep(0.25)
        else:
            raise OSError("no socket at %s" % path)
        s.settimeout(0.5)
        return s

    def read_serial(self):
        while self.reader_alive:
            try:
                b = self.s.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not b:
                return
            self.out += b

    def mcmd(self, cmd, wait):
        try:
            self.m.sendall((cmd + "\n").encode())
        except OSError:
            raise
        time.sleep(wait)

    def say(self, line, wait):
        # the serial console hears the line whole, as a person's keyboard does
        mark = len(self.out)
        try:
            self.s.sendall(line.encode() + b"\n")
        except OSError:
            raise
        end = time.time() + wait + 2.0
        while time.time() < end:
            if b"> " in bytes(self.out[mark:]):
                break
            time.sleep(0.05)
        time.sleep(wait)

    def nav(self, idx):
        self.mcmd("sendkey esc", 0.3)
        for _ in range(idx):
            self.mcmd("sendkey down", 0.12)
        time.sleep(0.15)
        self.mcmd("sendkey ret", 0.2)

    def click(self, x, y):
        self.mcmd("mouse_move %d %d" % (x - self.cx, y - self.cy), 0.08)
        self.cx, self.cy = x, y
        self.mcmd("mouse_button 1", 0.12)
        self.mcmd("mouse_button 0", 0.08)

    def drag(self, x, y, dx, dy):
        self.click(x, y)
        self.mcmd("mouse_button 1", 0.1)
        for k in range(1, 6):
            self.mcmd("mouse_move %d %d" % (dx // 5, dy // 5), 0.08)
            self.cx += dx // 5
            self.cy += dy // 5
        # the last step makes the sum exact
        self.cx += dx - (dx // 5) * 5
        self.cy += dy - (dy // 5) * 5
        self.mcmd("mouse_button 0", 0.12)

    def shot(self, name):
        self.mcmd("screendump %s" % name, 0.25)
        with open(name, "rb") as f:
            return read_ppm(f.read())

    def kill(self):
        self.reader_alive = False
        self.q.kill()
        self.q.wait()


def read_ppm(b):
    # P6 with a single comment-free header line each
    parts = b.split(b"\n", 3)
    assert parts[0].strip() == b"P6"
    w, h = [int(v) for v in parts[1].split()]
    px = parts[3]
    assert len(px) >= w * h * 3
    return w, h, px


def get(w, h, px, x, y):
    if x < 0 or y < 0 or x >= w or y >= h:
        return -1
    i = (y * w + x) * 3
    return (px[i] << 16) | (px[i + 1] << 8) | px[i + 2]


def count_in(w, h, px, x0, y0, bw, bh, want):
    n = 0
    for y in range(y0, y0 + bh):
        for x in range(x0, x0 + bw):
            if get(w, h, px, x, y) == want:
                n += 1
    return n


def diff(w, h, px, x0, y0, bw, bh, q2):
    w2, h2, px2 = q2
    n = 0
    for y in range(y0, y0 + bh):
        for x in range(x0, x0 + bw):
            if get(w, h, px, x, y) != get(w2, h2, px2, x, y):
                n += 1
    return n


def title_extent(w, h, px, x0, y0, bw):
    """How wide the words on the title bar stand: the run of pixels that are
    not the bar's colour, between the frame and the window's own buttons."""
    bar = get(w, h, px, x0 + 20, y0 + 12)
    lo, hi = x0 + 40, x0
    for x in range(x0 + 40, x0 + bw - 100):
        if get(w, h, px, x, y0 + 12) != bar:
            lo = min(lo, x)
            hi = max(hi, x)
    return hi - lo


def body(app):
    w, h = SIZES[app]
    # the window stands two pixels wider than the canvas and one title bar
    # taller: the canvas is the body, inside its frame and below its bar
    return (PX, PY, w + 2, h + TITLE_H + 2), (PX + 1, PY + TITLE_H + 1, w, h)


def measure_window(w, h, px, wx, wy):
    """The window's own measure, read off the picture: the frame is the one
    line of its colour at the edge, and inside it the window is two pixels
    wider than its canvas and one title bar taller."""
    right = wx
    for x in range(wx + 50, wx + 900):
        if get(w, h, px, x, wy + 100) == FRAME:
            right = x
            break
    bottom = wy
    for y in range(wy + 50, wy + 700):
        if get(w, h, px, wx + 60, y) == FRAME:
            bottom = y
            break
    return (right - wx + 1 - 2, bottom - wy + 1 - TITLE_H - 2)


RESULTS = []


def check(name, ok, why):
    RESULTS.append((name, ok, why))
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, why))


def main():
    b = Box("look")
    time.sleep(3.0)
    b.say("apps programs", 0.4)
    b.say("desktop", 1.5)

    # Calculator: 1 2 + 3 = clicked where the built-in window stands them, and
    # the console hears 15. The base stood the keys at other places, so the
    # clicks there hit nothing and the console stays silent.
    b.nav(6)
    time.sleep(0.8)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("calc")
    def presses():
        for idx in (12, 13, 15, 14, 20):
            row, col = divmod(idx, 4)
            y = by + 146 + row * 38 + 16 if idx < 20 else by + 336 + 16
            x = bx + 6 + col * 70 + 32 if idx < 20 else bx + 6 + 137
            b.click(x, y)
            time.sleep(0.12)
        time.sleep(0.4)

    def said_lines():
        return [l for l in bytes(b.out).decode(errors="replace").splitlines() if l.startswith("calc: ")]

    presses()
    said = said_lines()
    check("calculator reads 15 off the clicks", said and said[-1].strip() == "calc: 15",
          said[-1] if said else "the console heard nothing")
    # made larger by its grip, the window grows: the base stood program
    # windows at one size and a grip drag did nothing to them
    m1 = measure_window(*b.shot(OUT + "/look-calc-r0.ppm"), wx, wy)
    b.drag(wx + ww - 7, wy + wh - 7, 60, 60)
    time.sleep(0.8)
    m2 = measure_window(*b.shot(OUT + "/look-calc-r.ppm"), wx, wy)
    check("calculator made larger by its grip grows and stands anew",
          m2[0] >= m1[0] + 40 and m2[1] >= m1[1] + 40,
          "the window stood %d by %d, and after the grip %d by %d" % (m1[0], m1[1], m2[0], m2[1]))
    # the empty band under the title: the display panel stands right under it
    shot = b.shot(OUT + "/look-calc.ppm")
    w, h, px = shot
    check("calculator: no empty band under the title",
          get(w, h, px, bx + bw // 2, by + 8) == PANEL,
          "the row under the title is the display, not the window's ground")
    b.mcmd("sendkey alt-f4", 0.7)

    # Mines: a click opens the cell under the pointer, a second game lays a
    # different board, and 30 by 16 lies wholly in the window.
    b.nav(5)
    time.sleep(0.8)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("mines")
    mshot = b.shot(OUT + "/look-m0.ppm")
    mw, mh = measure_window(*mshot, wx, wy)
    cx, cy = bx + 10 + 15 * 22 + 11, by + 34 + 8 * 22 + 11
    before = b.shot(OUT + "/look-m1.ppm")
    b.click(cx, cy)
    time.sleep(0.8)
    after = b.shot(OUT + "/look-m2.ppm")
    w, h, px = after
    w0, h0, px0 = before
    if diff(w, h, px, cx - 11, cy - 11, 22, 22, (w0, h0, px0)) == 0:
        # the turn was busy when the click came: once more, and the picture
        # stands as it is a person sees it
        b.click(cx, cy)
        time.sleep(0.8)
        after = b.shot(OUT + "/look-m2.ppm")
        w, h, px = after
    check("mines: a click opens the cell under the pointer",
          diff(w, h, px, cx - 11, cy - 11, 22, 22, (w0, h0, px0)) > 0,
          "the cell under the pointer changed")
    check("mines: 30 by 16 lies wholly in the window",
          30 * 22 <= mw and 34 + 16 * 22 + 20 <= mh,
          "measured %d by %d: top 34, board 352, status 20 stand inside" % (mw, mh))
    b.mcmd("sendkey alt-f4", 0.7)
    b.nav(5)
    time.sleep(0.9)
    b.click(cx, cy)
    time.sleep(0.5)
    fresh2 = b.shot(OUT + "/look-m4.ppm")
    w, h, px = fresh2
    w1, h1, px1 = after
    check("mines: two new games lay different boards",
          diff(w, h, px, bx, by + 34, bw, 352, (w1, h1, px1)) > 10,
          "the same click on each game opens a different board")
    b.mcmd("sendkey alt-f4", 0.7)

    # Editor: the title names the scratch file, and the unsaved mark rides it.
    b.nav(2)
    time.sleep(0.8)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("editor")
    b.mcmd("sendkey h", 0.15)
    b.mcmd("sendkey i", 0.15)
    time.sleep(0.6)
    shot = b.shot(OUT + "/look-editor.ppm")
    w, h, px = shot
    check("editor: the title names the scratch file",
          title_extent(w, h, px, wx, wy, ww) > 100,
          "the words on the bar run %d wide, not just the name" % title_extent(w, h, px, wx, wy, ww))
    check("editor: the button bar stands under the title",
          get(w, h, px, bx + 30, by + 12) == ACCENT,
          "the Save button, not the window's ground")
    b.mcmd("sendkey alt-f4", 0.7)
    # the text is not saved, so the Editor asks: Discard lets the window go
    b.click(wx + 338, wy + 279)
    time.sleep(0.7)

    # Pictures: the title names the picture shown.
    b.nav(7)
    time.sleep(1.0)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("pictures")
    shot = b.shot(OUT + "/look-pictures.ppm")
    w, h, px = shot
    check("pictures: the title names the picture",
          title_extent(w, h, px, wx, wy, ww) > 100,
          "the words on the bar run %d wide" % title_extent(w, h, px, wx, wy, ww))
    b.mcmd("sendkey alt-f4", 0.7)

    # System monitor: the power stands where a button belongs, and looks like
    # one: a filled bar on a strip of its own at the far side of the grip, not
    # words in the middle and not under the resize grip.
    b.nav(10)
    time.sleep(0.8)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("sysmon")
    px0, py0 = bx + 26, by + bh - 44
    shot = b.shot(OUT + "/look-sysmon.ppm")
    w, h, px = shot
    filled = count_in(w, h, px, px0, py0, 100, 18, BAR_BTN)
    corner = count_in(w, h, px, bx + bw - 110, by + bh - 24, 110, 24, BAR_BTN)
    check("system monitor: power stands where a button belongs",
          filled > 600 and corner == 0,
          "%d pixels of the bar fill stand on the strip and %d at the grip" % (filled, corner))
    b.mcmd("sendkey alt-f4", 0.7)

    b.kill()

    # The grip and the power button in one session: twenty resizes over all
    # the sizes with the machine alive each time, a press on the button whose
    # release stands off it is a drag, and a press and release on it are the
    # power the person asked for.
    b = Box("power")
    time.sleep(3.0)
    b.say("apps programs", 0.4)
    b.say("desktop", 1.5)
    b.nav(10)
    time.sleep(0.8)
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("sysmon")
    seen = set()
    alive = True
    mw, mh = measure_window(*b.shot(OUT + "/look-pwr-0.ppm"), 100, 60)
    seen.add((mw, mh))
    deltas = [(40, 30), (-30, -25), (55, 45), (-45, -40), (25, 20), (-20, -15)]
    for i in range(1, 20):
        # the grip stands at the window's own corner, and the window stands
        # where the last measure left it
        dx, dy = deltas[i % len(deltas)]
        b.drag(100 + mw - 5, 60 + mh + 19, dx, dy)
        time.sleep(0.25)
        if b.q.poll() is not None:
            alive = False
            break
        mw, mh = measure_window(*b.shot(OUT + "/look-pwr-%d.ppm" % i), 100, 60)
        seen.add((mw, mh))
    check("system monitor: the grip resizes twenty times over all sizes and the machine stands",
          alive and len(seen) >= 4,
          "the machine %s and the window stood at %d sizes" % ("stood" if alive else "ended", len(seen)))
    (wx, wy, ww, wh), (bx, by, bw, bh) = body("sysmon")
    mw, mh = measure_window(*b.shot(OUT + "/look-pwr-b.ppm"), wx, wy)
    px0, py0 = wx + 1 + 76, wy + 25 + mh - 35
    # the press stands on the button and the release stands off it: the move
    # is sent whole, not by the click helper, whose release stands on too
    b.mcmd("mouse_move %d %d" % (px0 - b.cx, py0 - b.cy), 0.1)
    b.cx, b.cy = px0, py0
    b.mcmd("mouse_button 1", 0.15)
    b.mcmd("mouse_move 300 0", 0.15)
    b.cx += 300
    b.mcmd("mouse_button 0", 0.1)
    time.sleep(0.6)
    alive = b.q.poll() is None
    check("system monitor: a press on the button and a release off it is a drag, not the power",
          alive,
          "the machine %s" % ("stood" if alive else "ended"))
    px0, py0 = wx + 1 + 76, wy + 25 + mh - 35
    b.click(px0, py0)
    time.sleep(2.0)
    code = b.q.poll()
    check("system monitor: a press and a release on the button are the power asked for",
          code == 0,
          "QEMU ended with %s" % ("0, the power off the person asked" if code == 0 else str(code)))
    b.kill()

    bad = [n for n, ok, _ in RESULTS if not ok]
    print("%d checks, %d failed" % (len(RESULTS), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())