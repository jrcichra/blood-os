#!/usr/bin/env python3
"""The Editor by mouse: a drag selects, and typing takes the place of what was
selected."""
import sys, time

import numpy as np
import tenwindows as tw

fails = []

def ok(name, cond, why=""):
    print("%s %s %s" % ("ok  " if cond else "FAILED", name, why))
    if not cond: fails.append(name)

m = tw.Machine("em")
try:
    def look():
        m.pump(1.0)
        return np.array(tw.ppm(m.shot("/tmp/em.ppm"))[2]).astype(int)
    def typ(t):
        for c in t: m.key({" ": "spc"}.get(c, c), 0.08)
    def ink(a, x0, x1, y):                                # lit columns of a line of text
        return int((a[y - 7:y + 7, x0:x1].min(axis=2) > 120).any(axis=0).sum())
    m.say("desktop", 2.0)
    for _ in range(2): m.click(50, 747, 0.4); m.click(40, 464, 2.0)
    typ("hello world again")
    whole = ink(look(), 150, 400, 146)
    m.move(210, 146); time.sleep(0.2); m.m.sendall(b"mouse_button 1\n"); time.sleep(0.2)
    m.move(250, 146); time.sleep(0.2); m.m.sendall(b"mouse_button 0\n"); time.sleep(0.2)
    m.move(500, 400)
    a = look()
    band = int((a[146, 150:400, 2] - a[146, 150:400, 0] > 40).sum())
    ok("a drag leaves its band", 25 <= band <= 60, str(band))
    typ("x")
    now = ink(look(), 150, 400, 146)
    ok("typing takes the place of the selection", now < whole - 10, "%d, then %d" % (whole, now))
finally:
    m.kill()
print("editormouse: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
