#!/usr/bin/env python3
"""The Editor's way out, judged on the FILE after a restart that puts the tree
on the disk, and on the window that stands.

Point 2 of TASK51: (a) a window whose text did not change writes nothing on
its close, or an old text goes over another program's new one; (b) the Discard
of the Editor's own question discards and does not write; (c) a save refused
at the close keeps the window open with the reason instead of leaving with the
text lost.
Red on main-m22e: umain saves on the close and on want_close always, so (a)
writes an old text over a new one, (b) writes the text Discard dropped, and
(c) leaves with the text lost while the question stands.
Usage: python3 test/saveclose.py
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "sc51")
DISK = os.path.join(ROOT, "build", "sc51.img")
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
    # the ask's box fill, and the same fill dimmed when the desk puts its own
    # dialog on top: nothing else in the window wears either
    r, g, b = px
    return (abs(r - 36) <= 6 and abs(g - 29) <= 6 and abs(b - 41) <= 6) or \
           (abs(r - 18) <= 4 and abs(g - 14) <= 4 and abs(b - 20) <= 4)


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


def main():
    from PIL import Image
    import tenwindows as tw
    plain = subprocess.Popen

    def machine_noreboot():
        subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
        try:
            return tw.Machine("sc51", extra=["-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % DISK])
        finally:
            subprocess.Popen = plain

    m = machine_noreboot()
    m.drop_shots = lambda: None   # the shots stay in build/ for the record
    m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
    m.say("echo aaa111 > /scratch.txt", 0.5)
    m.say("desktop", 2.5)

    def shot(name):
        p = os.path.join(OUT, name + ".ppm")
        m.shot(p)
        return p

    def im(name):
        return Image.open(shot(name)).convert("RGB")

    def bands():
        return win_rects(shot("b"))

    def bc(win, i):
        return (win[0] + 50 + i * 85, win[1] + 41)

    def xb(win):
        return (win[0] + 648, win[1] + 12)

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

    # (a) the unchanged second window writes nothing over the first's new text
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    time.sleep(1.2)
    R1 = (bands()[0][0], bands()[0][1], bands()[0][0] + 660, bands()[0][1] + 460)
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    b2 = bands()
    r2 = [r for r in b2 if r[1] > R1[1] + 20]
    R2 = (r2[0][0], r2[0][1], r2[0][0] + 660, r2[0][1] + 460)
    type_keys("bbb222")
    m.click(*bc(R2, 0), 1.6)                     # the second window saves
    time.sleep(1.6)
    m.click(*bc(R2, 0), 1.6)                     # and again: the journal plays onto the machine
    time.sleep(1.6)
    im("a0")
    m.click(*xb(R1), 1.6)                        # the unchanged first closes
    time.sleep(2.0)
    im("a1")
    restart()
    got = cat("/scratch.txt")
    ok("the unchanged close writes nothing over the new text", got.strip() == "bbb222aaa111")

    # (b) the Discard of the Editor's own question discards
    m.say("desktop", 2.5)
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    time.sleep(1.2)
    R1 = (bands()[0][0], bands()[0][1], bands()[0][0] + 660, bands()[0][1] + 460)
    type_keys("ccc333")
    m.click(*bc(R1, 5), 0.8)                     # the toolbar Close asks
    time.sleep(0.8)
    asked = False
    for i in range(8):
        asked = asked or pop3("b%d" % i, R1)
        if asked:
            break
        time.sleep(0.3)
    bx = R1[0] + 150
    by = R1[1] + 187
    m.click(bx + 188, by + 90, 1.0)              # Discard
    time.sleep(1.0)
    restart()
    got = cat("/scratch.txt")
    ok("the Editor's own question stands and Discard writes nothing", asked and "ccc333" not in got and "bbb222" in got)

    # (c) a save refused at the close keeps the window open with the reason
    m.say("desktop", 2.5)
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    time.sleep(1.2)
    R1 = (bands()[0][0], bands()[0][1], bands()[0][0] + 660, bands()[0][1] + 460)
    type_keys("fff666")
    m.click(46, 750, 0.5)
    m.click(89, 468, 1.5)
    b2 = bands()
    r2 = [r for r in b2 if r[1] > R1[1] + 20]
    R2 = (r2[0][0], r2[0][1], r2[0][0] + 660, r2[0][1] + 460)
    type_keys("ggg777")
    m.click(*bc(R2, 0), 1.6)                     # the machine changes under the first
    time.sleep(1.6)
    m.click(*xb(R2), 1.6)                        # and the close plays its journal onto the machine
    time.sleep(1.6)
    m.click(*xb(R1), 1.6)                        # the first window's X, save refused
    time.sleep(1.2)
    stood = False
    for i in range(8):
        stood = stood or pop3("c%d" % i, R1)
        if stood:
            break
        time.sleep(0.3)
    m.kill()
    ok("the refused save keeps the window open with the reason", stood)
    print("saveclose: %s" % ("FAILED " + ", ".join(fails) if fails else "all held"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())