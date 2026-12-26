#!/usr/bin/env python3
"""Mines by mouse: a right click on a closed cell puts a flag on it and opens
nothing; a later left click on the flagged cell still opens nothing.

Red on the base: the program's event loop handed every press to the game as
button 0, the left one, so a right click opened the field instead of flagging
it and the flag never stood.
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ELF = os.path.join(ROOT, "build", "bloodos.elf")
SOCK = "/tmp/m50flag.sock"
OUT = "/tmp/minesflag"
CUR = [512, 384]
N = [0]


def cmd(line, wait):
    try:
        s.sendall((line + "\n").encode())
    except BrokenPipeError:
        return
    time.sleep(wait)


def shot(name):
    p = os.path.join(OUT, name + ".ppm")
    cmd("screendump " + p, 0.3)
    N[0] += 1
    return p


def redish(px):
    r, g, b = px
    return r > 120 and g < 80 and b < 80


def red_count(im, box):
    x0, y0, x1, y1 = box
    n = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            if redish(im.getpixel((x, y))):
                n += 1
    return n


def win_rect(im):
    w, h = im.size
    for col in [512, 300, 200, 650]:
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
                    return (x0, y0, x - 1)
            y += 1
    return None


def main():
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    from PIL import Image
    import socket
    global s
    q = subprocess.Popen(
        ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
         "-kernel", ELF, "-serial", "stdio", "-monitor", "unix:%s,server,nowait" % SOCK,
         "-accel", "tcg", "-cpu", "max"],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    time.sleep(1.0)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(100):
        try:
            s.connect(SOCK)
            break
        except OSError:
            time.sleep(0.1)
    q.stdin.write(b"windemo\n")
    q.stdin.flush()
    time.sleep(2.0)
    cmd("mouse_move %d %d" % (46 - CUR[0], 750 - CUR[1]), 0.4)
    CUR[0], CUR[1] = 46, 750
    cmd("mouse_button 1", 0.2)
    cmd("mouse_button 0", 0.6)
    cmd("mouse_move %d %d" % (89 - CUR[0], (419 + 24 * 5) - CUR[1]), 0.3)
    CUR[0], CUR[1] = 89, 419 + 24 * 5
    cmd("mouse_button 1", 0.2)
    cmd("mouse_button 0", 1.5)
    im = Image.open(shot("a_opened")).convert("RGB")
    R = win_rect(im)
    if R is None:
        print("minesflag: FAIL no Mines window")
        q.kill()
        return 1
    x0, y0 = R[0], R[1]
    cx, cy = x0 + 249, y0 + 163          # the first cell of the 9x9 board
    cmd("mouse_move %d %d" % (cx - CUR[0], cy - CUR[1]), 0.3)
    CUR[0], CUR[1] = cx, cy
    cmd("mouse_button 2", 0.15)          # right press
    cmd("mouse_button 0", 0.8)
    im = Image.open(shot("b_right")).convert("RGB")
    n_flag = red_count(im, (cx - 11, cy - 11, cx + 11, cy + 11))
    cmd("mouse_button 1", 0.15)          # left on the flagged cell
    cmd("mouse_button 0", 0.8)
    im = Image.open(shot("c_left_after")).convert("RGB")
    n_still = red_count(im, (cx - 11, cy - 11, cx + 11, cy + 11))
    # the face starts a new game: the flag is gone and the board is closed
    fx, fy = x0 + 33, y0 + 52
    cmd("mouse_move %d %d" % (fx - CUR[0], fy - CUR[1]), 0.2)
    CUR[0], CUR[1] = fx, fy
    cmd("mouse_button 1", 0.15)
    cmd("mouse_button 0", 0.8)
    im = Image.open(shot("d_face")).convert("RGB")
    n_face = red_count(im, (cx - 11, cy - 11, cx + 11, cy + 11))
    # and the 16x16 level button stands selected, its board wider
    lx, ly = x0 + 70, y0 + 55
    cmd("mouse_move %d %d" % (lx - CUR[0], ly - CUR[1]), 0.2)
    CUR[0], CUR[1] = lx, ly
    cmd("mouse_button 1", 0.15)
    cmd("mouse_button 0", 0.8)
    im = Image.open(shot("e_level")).convert("RGB")
    n_lvl = red_count(im, (lx - 24, ly - 10, lx + 24, ly + 10))
    q.kill()
    if n_flag < 2:
        print("minesflag: FAIL a right click put no flag on the cell (red px %d)" % n_flag)
        return 1
    if n_still < 2:
        print("minesflag: FAIL the flagged cell opened on a left click (red px %d)" % n_still)
        return 1
    if n_face != 0:
        print("minesflag: FAIL the face did not start a new game (red px %d)" % n_face)
        return 1
    if n_lvl < 4:
        print("minesflag: FAIL the 16x16 level button did not take (red px %d)" % n_lvl)
        return 1
    print("minesflag: OK flag stands, opens nothing, face and level answer (red px %d, %d, %d, %d)" % (n_flag, n_still, n_face, n_lvl))
    return 0


if __name__ == "__main__":
    sys.exit(main())