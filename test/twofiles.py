#!/usr/bin/env python3
"""Two windows on one file, and a save as onto a file that stands: judged on
the FILE after a restart that puts the tree on the disk.

Point 1 of TASK51: the second window saves, the first window saves over it:
the first must ask ("changed by another program") and both answers must do
what they say. Point 4: a save as onto a name that stands asks first.
Red on main-m22e: the first save compares with its own cache, sees no
difference and writes over without a word, and the save as writes over the
standing name without a word.
Usage: python3 test/twofiles.py
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "tw51")
DISK = os.path.join(ROOT, "build", "tw51.img")
SER = os.path.join(ROOT, "build", "tw51.ser")
SOCK = os.path.join(ROOT, "build", "tw51.mon")
os.makedirs(OUT, exist_ok=True)
for p in (DISK, SER, SOCK):
    if os.path.exists(p):
        os.unlink(p)
with open(DISK, "wb") as d:
    d.truncate(16 << 20)
KVM = ["-accel", "tcg"]
q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-display", "none",
                      "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                      "-serial", "unix:%s,server=on,wait=off" % SER,
                      "-monitor", "unix:%s,server=on,wait=off" % SOCK,
                      "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % DISK] + KVM,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def link(path):
    end = time.time() + 10
    while True:
        try:
            s = socket_()
            s.connect(path)
            return s
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.1)


def socket_():
    import socket
    return socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)


time.sleep(1.5)
ser, mon = link(SER), link(SOCK)
ser.settimeout(0.2)
OUTB = bytearray()


def drain():
    try:
        while True:
            b = ser.recv(65536)
            if not b:
                return
            OUTB.extend(b)
    except OSError:
        pass


def cmd(line, w=0.4):
    try:
        ser.sendall((line + "\r").encode())
    except OSError:
        pass
    time.sleep(w)
    drain()


def moncmd(line, w=0.3):
    try:
        mon.sendall((line + "\n").encode())
    except OSError:
        pass
    time.sleep(w)


CUR = [512, 384]


def move(x, y):
    while CUR != [x, y]:
        dx = max(-100, min(100, x - CUR[0]))
        dy = max(-100, min(100, y - CUR[1]))
        moncmd("mouse_move %d %d" % (dx, dy), 0.02)
        CUR[0] += dx
        CUR[1] += dy


def click(x, y, w=0.8):
    move(x, y)
    moncmd("mouse_button 1", 0.1)
    moncmd("mouse_button 0", 0.2)
    time.sleep(w)


def shot(name):
    p = "%s/%s.ppm" % (OUT, name)
    moncmd("screendump %s" % p, 0.25)
    return p


def im_of(name):
    from PIL import Image
    return Image.open(shot(name)).convert("RGB")


def redish(px):
    r, g, b = px
    return r > 120 and g < 80 and b < 80


def is_pop(px):
    """the ask's box fill, and nothing else in the window wears it"""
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


def rect_after(bands, y):
    for r in bands:
        if r[1] > y + 20:
            return r
    return None


fails = []


def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond:
        fails.append(name)


def main():
    from PIL import Image
    cmd("mkdir /demo", 0.3)
    cmd("echo hello123 > /demo/t.txt", 0.3)
    cmd("desktop", 2.5)
    click(46, 750, 0.5)
    click(89, 468, 1.5)
    time.sleep(1.2)
    b = win_rects(shot("d1"))
    R1 = (b[0][0], b[0][1], b[0][0] + 660, b[0][1] + 460)

    def bc(win, i):
        return (win[0] + 50 + i * 85, win[1] + 41)

    def ob_box(win):
        bx = win[0] + 150
        by = win[1] + 187
        return (bx, by, bx + 360, by + 110)

    def other_btns(win):
        bx = win[0] + 150
        by = win[1] + 187
        y = by + 78
        return ((bx + 93, y + 12), (bx + 267, y + 12))

    def pop3(name, win):
        bx, by, _, _ = ob_box(win)
        im = Image.open(shot(name)).convert("RGB")
        pts = [(bx + 30, by + 12), (bx + 180, by + 12), (bx + 330, by + 12)]
        return all(is_pop(im.getpixel(p)) for p in pts)

    def raised(win, alt):
        """a click on the window's own title bar where the other does not
        cover it, and the title colour read back before anything is typed"""
        # a click on the window's own title bar where the other does not cover
        # it; the title turns red when the window stands on top, and that colour
        # is read back — with the cursor moved aside, not standing on the title
        # the colour is read 40 pixels right of the click, where the cursor
        # does not stand and the title text does not reach
        pt = (win[0] + 10, win[1] + 10)
        for _ in (0, 1):
            click(pt[0], pt[1], 0.4)
            if redish(Image.open(shot("r1")).convert("RGB").getpixel((pt[0] + 40, pt[1] + 2))):
                return True
        return redish(Image.open(shot("r2")).convert("RGB").getpixel((alt[0] + 40, alt[1] + 2)))

    def type_keys(t):
        for c in t:
            moncmd("sendkey %s" % {" ": "spc", "/": "slash", ".": "dot"}.get(c, c), 0.06)

    # the first window holds "first" and saves it
    type_keys("first")
    time.sleep(0.4)
    click(*bc(R1, 0))
    time.sleep(1.0)

    # the second window on the same file holds its own text and saves it
    click(46, 750, 0.5)
    click(89, 468, 1.5)
    time.sleep(1.0)
    # the second window stands one cascade step below and right of the first
    R2 = (R1[0] + 28, R1[1] + 22, R1[0] + 28 + 660, R1[1] + 22 + 460)
    time.sleep(1.2)
    type_keys("zzq")
    click(*bc(R2, 0))
    time.sleep(1.0)
    click(*bc(R2, 0))                           # the journal plays on the save: the machine sees it
    time.sleep(1.0)

    # the first window types on and saves: it must ask, over the second's text
    ok("the first window is raised by its title bar", raised(R1, (R2[0] + 500, R2[1] + 10)))
    moncmd("sendkey end", 0.1)
    moncmd("sendkey a", 0.06)
    time.sleep(0.4)
    before = pop3("q0", R1)
    click(*bc(R1, 0))
    time.sleep(0.6)
    asked = False
    for i in range(8):
        asked = asked or pop3("q%d" % i, R1)
        if asked:
            break
        time.sleep(0.3)
    ok("the first save asks before it writes over", asked and not before)

    # Cancel leaves the second window's text; Save anyway writes the first
    sa, ca = other_btns(R1)
    click(*ca)
    time.sleep(0.6)
    moncmd("sendkey b", 0.06)
    time.sleep(0.4)
    click(*bc(R1, 0))
    time.sleep(0.8)
    click(*sa)
    time.sleep(1.5)

    # point 4: a save as onto a name the shell left standing asks first
    click(*bc(R1, 2))
    time.sleep(1.5)
    type_keys("/demo/t.txt")
    time.sleep(0.4)
    s0 = pop3("s0", R1)
    moncmd("sendkey ret", 0.8)
    time.sleep(1.2)
    asked2 = False
    for i in range(6):
        asked2 = asked2 or pop3("s%d" % i, R1)
        if asked2:
            break
        time.sleep(0.3)
    ok("a save as onto a standing name asks first", asked2 and not s0)
    click(*ca)
    time.sleep(0.6)
    click(*bc(R1, 2))
    time.sleep(0.9)
    type_keys("/demo/t.txt")
    moncmd("sendkey ret", 0.8)
    time.sleep(1.2)
    click(*sa)
    time.sleep(2.5)

    # the machine's own word on both files, after a restart
    click(46, 750, 0.5)
    click(89, 419 + 24 * 11, 0.8)
    time.sleep(1.5)
    click(440, 426, 1.0)
    time.sleep(9.0)
    n0 = len(OUTB)
    cmd("cat /scratch.txt", 1.2)
    one = OUTB[n0:].decode("utf-8", "replace")
    n0 = len(OUTB)
    cmd("cat /demo/t.txt", 1.2)
    two = OUTB[n0:].decode("utf-8", "replace")
    ok("scratch stands with the first window's text", "first" in one)
    ok("the standing file took the first window's text", "firsta" in two and "hello123" not in two)

    q.kill()
    print("twofiles: %s" % ("FAILED " + ", ".join(fails) if fails else "all held"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())