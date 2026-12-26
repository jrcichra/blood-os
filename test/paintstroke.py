#!/usr/bin/env python3
"""Paint draws while the button is held and not a point longer: sixteen strokes,
one in each colour, stand alone on the canvas, and a rectangle stands once let go."""
import sys, time

import numpy as np
import tenwindows as tw

PAL = [0x000000, 0xFFFFFF, 0xC02030, 0x208030, 0x2050C0, 0xE0C020, 0x20A0A0, 0xA040C0,
       0xE07020, 0x704020, 0xE0A0C0, 0x808080, 0x404040, 0xC0C0C0, 0x6090E0, 0x90C060]
fails = []

def ok(name, cond, why=""):
    print("%s %s %s" % ("ok  " if cond else "FAILED", name, why))
    if not cond: fails.append(name)

def near(px, col): return all(abs(int(px[j]) - ((col >> (16 - 8 * j)) & 255)) < 24 for j in range(3))

m = tw.Machine("ps")
try:
    m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 609, 2.0)
    m.click(185, 151, 0.4)                                # brush 4
    def drag(x0, y0, x1, y1):
        m.move(x0, y0); time.sleep(0.15)
        m.m.sendall(b"mouse_button 1\n"); time.sleep(0.15)
        m.move(x1, y1); time.sleep(0.15)
        m.m.sendall(b"mouse_button 0\n"); time.sleep(0.3)
    for i in range(16):
        m.click(251 + 18 * i, 151, 0.3)
        drag(160, 210 + 18 * i, 400, 210 + 18 * i)
    time.sleep(0.5)
    a = tw.ppm(m.shot("/tmp/ps.ppm"))[2]
    wrong = [i for i in range(16) if not near(a[210 + 18 * i, 280], PAL[i])]
    ok("each colour lands where it was drawn", not wrong, str(wrong))
    between = [i for i in range(15) if not all(near(a[219 + 18 * i, x], 0xFFFFFF) for x in range(150, 620, 5))]
    ok("nothing is drawn between the strokes", not between, str(between))
    ok("nothing is drawn beside them", all(near(a[y, x], 0xFFFFFF) for y in range(200, 512, 6) for x in range(420, 630, 6)))
    m.click(300, 125, 0.4)                                # Rect
    m.click(251 + 18 * 2, 151, 0.3)
    drag(450, 230, 600, 400)
    m.move(700, 650); time.sleep(0.5)
    a = tw.ppm(m.shot("/tmp/ps2.ppm"))[2]
    ok("a rectangle stands once let go", near(a[230, 520], PAL[2]) or near(a[231, 520], PAL[2]) or near(a[229, 520], PAL[2]),
       str(tuple(int(v) for v in a[230, 520])))
finally:
    m.kill()
print("paintstroke: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
