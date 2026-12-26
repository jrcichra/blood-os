#!/usr/bin/env python3
"""Open brings the machine's file, asks before it replaces changed text, and
keeps the text when the name is a folder, a missing name or worse.

Point 3 of TASK51: the Editor's Open knew only the window's own file and
answered "cannot open: not loaded" to any other name. Red on main-m22e: the
title does not change when a machine file is opened into the window, and no
question stands when changed text is about to be replaced.
Usage: python3 test/openask.py
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "oa51")
DISK = os.path.join(ROOT, "build", "oa51.img")
os.makedirs(OUT, exist_ok=True)
for p in (DISK,):
    if os.path.exists(p):
        os.unlink(p)
with open(DISK, "wb") as d:
    d.truncate(16 << 20)
fails = []


def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond:
        fails.append(name)


def redish(px):
    r, g, b = px
    return r > 120 and g < 80 and b < 80


def is_pop(px):
    r, g, b = px
    return abs(r - 36) <= 6 and abs(g - 29) <= 6 and abs(b - 41) <= 6


def win_rects(path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    out = []
    for col in [512, 300, 650, 200]:
        y = 30
        while y < h - 40:
            if redish(im.getpixel((col, y))):
                y0 = y
                while y < h - 40 and redish(im.getpixel((col, y))):
                    y += 1
                if y - y0 < 16:
                    continue
                row = y0 + 2
                x = col
                while x > 0 and redish(im.getpixel((x, row))):
                    x -= 1
                x0 = x + 1
                x = col
                while x < w and redish(im.getpixel((x, row))):
                    x += 1
                if x - 1 - x0 >= 200:
                    out.append((x0, y0, x - 1))
            y += 1
        if out:
            break
    return out


def crop_diff(a, b):
    ta, tb = a.tobytes(), b.tobytes()
    return sum(1 for i in range(0, len(ta), 3) if ta[i:i + 3] != tb[i:i + 3])


def main():
    from PIL import Image
    import tenwindows as tw
    plain = subprocess.Popen

    def machine_noreboot():
        subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
        try:
            return tw.Machine("oa51", extra=["-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % DISK])
        finally:
            subprocess.Popen = plain

    m = machine_noreboot()
    m.drop_shots = lambda: None   # the shots stay in build/ for the record
    m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
    m.say("mkdir /demo", 0.4)
    m.say("desktop", 2.5)

    def shot(name):
        p = os.path.join(OUT, name + ".ppm")
        m.shot(p)
        return p

    def im(name):
        return Image.open(shot(name)).convert("RGB")

    def bc(win, i):
        return (win[0] + 50 + i * 85, win[1] + 41)

    def title_band(win):
        return (win[0] + 2, win[1] + 2, win[0] + 400, win[1] + 22)

    def pop3(name, win):
        bx = win[0] + 150
        by = win[1] + 187
        g = im(name)
        pts = [(bx + 30, by + 12), (bx + 180, by + 12), (bx + 330, by + 12)]
        return all(is_pop(g.getpixel(p)) for p in pts)

    def type_keys(t):
        for c in t:
            m.key({" ": "spc", "/": "slash", ".": "dot"}.get(c, c), 0.06)

    def restart():
        n0 = len(m.lines())
        m.click(46, 750, 0.5)
        m.click(89, 419 + 24 * 11, 0.8)
        time.sleep(1.5)
        m.click(440, 426, 1.0)
        m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()[n0:]), 25)
        time.sleep(1.0)
        m.pos = [512, 384]

    def cat(path):
        n0 = len(m.lines())
        m.say("cat %s" % path, 1.0)
        ls = m.lines()
        i = len(ls) - 1
        while i >= 0 and ls[i].strip() not in ("cat %s" % path, "> cat %s" % path):
            i -= 1
        i += 1
        out = []
        while i < len(ls) and not ls[i].startswith(">"):
            out.append(ls[i])
            i += 1
        return "\n".join(out).strip()

    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    time.sleep(1.2)
    bb = win_rects(shot("r1"))
    R1 = (bb[0][0], bb[0][1], bb[0][0] + 660, bb[0][1] + 460)
    # a file of its own, saved out, for the second window to open
    m.click(*bc(R1, 2), 0.6)
    type_keys("/demo/b.txt")
    m.key("ret", 0.8)
    type_keys("beta99")
    m.click(*bc(R1, 0), 1.2)
    time.sleep(1.0)
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    time.sleep(1.0)
    b2 = win_rects(shot("r2"))
    r2 = [r for r in b2 if r[1] > R1[1] + 20]
    R2 = (r2[0][0], r2[0][1], r2[0][0] + 660, r2[0][1] + 460)
    t0 = im("t0")
    m.click(*bc(R2, 1), 0.6)                     # Open
    type_keys("/demo/b.txt")
    m.key("ret", 1.0)
    t1 = im("t1")
    ia = t0.crop(title_band(R2))
    ib = t1.crop(title_band(R2))
    brought = crop_diff(ia, ib) > 200
    ok("Open brings the machine's file into the window", brought)

    # changed text in the window: the open must ask before it replaces it
    type_keys("zzz")
    s0 = pop3("q0", R2)
    m.click(*bc(R2, 1), 0.6)
    type_keys("/demo/b.txt")
    m.key("ret", 0.8)
    time.sleep(0.8)
    asked = False
    for i in range(8):
        asked = asked or pop3("q%d" % i, R2)
        if asked:
            break
        time.sleep(0.3)
    ok("the open asks before it replaces changed text", asked and not s0)
    bx = R2[0] + 150
    by = R2[1] + 187
    m.click(bx + 188, by + 90, 1.0)              # Discard: the machine's text stands
    time.sleep(0.8)

    # a folder and a missing name say so and keep the text
    m.click(*bc(R2, 1), 0.6)
    type_keys("/demo")
    m.key("ret", 0.8)
    m.click(*bc(R2, 1), 0.6)
    type_keys("/nope.txt")
    m.key("ret", 0.8)
    m.click(*bc(R2, 2), 0.6)                     # Save as, the text kept
    time.sleep(0.9)
    type_keys("/demo/d.txt")
    m.key("ret", 1.0)
    m.click(*bc(R2, 2), 0.6)
    time.sleep(0.9)
    type_keys("/demo/e.txt")
    m.key("ret", 1.0)
    time.sleep(1.0)
    restart()
    d = cat("/demo/d.txt")
    e = cat("/demo/e.txt")
    btxt = cat("/demo/b.txt")
    ok("a folder and a missing name keep the text", "beta99" in d and "beta99" in e)
    ok("the standing file still holds its text", "beta99" in btxt and "zzz" not in btxt)
    m.kill()
    print("openask: %s" % ("FAILED " + ", ".join(fails) if fails else "all held"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())