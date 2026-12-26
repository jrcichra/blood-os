#!/usr/bin/env python3
"""A click whose press and release come at once counts, a click reaches only
the front window, and a button let go outside its window is let go."""
import os, sys, time

import numpy as np
import tenwindows as tw

fails = []

def ok(name, cond, why=""):
    print("%s %s %s" % ("ok  " if cond else "FAILED", name, why))
    if not cond: fails.append(name)

m = tw.Machine("qc")
try:
    def look():
        return np.array(tw.ppm(m.shot("/tmp/qc.ppm"))[2]).astype(int)
    def quick(x, y, n):
        m.move(x, y); time.sleep(0.2)
        for _ in range(n):
            m.m.sendall(b"mouse_button 1\nmouse_button 0\n"); time.sleep(0.12)
        time.sleep(0.8)
    def digits(a):  # the runs of lit columns in the Calculator's upper line
        lit = (a[96:114, 110:392].min(axis=2) > 90).any(axis=0)
        return int(lit[0]) + int(np.sum(lit[1:] & ~lit[:-1]))
    m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(62, 560, 2.0)
    quick(216, 284, 8)                                    # the 8, eight times
    n = digits(look())
    ok("eight quick clicks are eight digits", n == 8, str(n))
    m.click(50, 747, 0.4); m.click(40, 609, 2.0)          # Paint over it
    quick(285, 284, 3)                                    # the canvas over the 9
    m.move(400, 300); time.sleep(0.2)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.2)
    m.move(760, 300); time.sleep(0.2)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.3)
    m.move(400, 480); time.sleep(0.2); m.move(200, 480); time.sleep(0.2); m.move(760, 650); time.sleep(0.5)
    a = look()
    ok("the stroke stands", a[298:303, 500].min() < 60)
    ok("let go outside is let go", a[320:530, 160:660].min() > 230, str(a[320:530, 160:660].min()))
    rows = [340, 370, 400, 430, 460, 490]                 # press, way and release at once
    for y in rows:
        m.move(400, y); time.sleep(0.2)
        m.m.sendall(b"mouse_button 1\nmouse_move 100 0\nmouse_button 0\n"); m.pos[0] += 100; time.sleep(0.25)
    m.move(760, 650); time.sleep(0.6)
    a = look()
    whole = sum(1 for y in rows if a[y - 2:y + 3, 420:481].min(axis=(0, 2)).max() < 60)
    ok("quick strokes stand to their end", whole == len(rows), "%d of %d" % (whole, len(rows)))
    m.click(140, 71, 0.8)                                 # the Calculator to the front
    k = digits(look())
    ok("a covered window hears no click", k == n, "%d, then %d" % (n, k))
finally:
    m.kill()
print("quickclick: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
