#!/usr/bin/env python3
"""The System monitor lives: its numbers move by themselves while nobody touches
the machine, and a window made larger is drawn whole at its new size."""
import sys, time

import numpy as np
import tenwindows as tw

fails = []

def ok(name, cond, why=""):
    print("%s %s %s" % ("ok  " if cond else "FAILED", name, why))
    if not cond: fails.append(name)

def body(m, name):
    return tw.ppm(m.shot("/tmp/ml-%s.ppm" % name))[2].astype(int)

def diff(a, b): return int((abs(a - b).sum(axis=2) > 30).sum())

m = tw.Machine("ml")
try:
    m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(50, 655, 2.5)
    a = body(m, "a")
    n = 0
    for i in range(4):
        time.sleep(1.6)
        b = body(m, "b%d" % i)
        # the window's inside only: the clock on the bar does not count
        if diff(a[90:400, 105:535], b[90:400, 105:535]) > 10: n += 1
        a = b
    ok("the numbers move by themselves", n >= 2, "%d of 4 looks differ" % n)
    x, y = tw.close_xy(tw.ppm(m.shot("/tmp/ml-c.ppm")))
    m.click(x - 42, y, 2.0)                     # as large as the screen
    big = body(m, "big")
    ground = big[400, 512]
    # the power button stands at the bottom left of the window at its new size
    foot = big[660:732, 5:250]
    ok("the larger window is drawn to its foot", diff(foot, np.broadcast_to(ground, foot.shape)) > 800,
       "%d points" % diff(foot, np.broadcast_to(ground, foot.shape)))
    m.shot("build/shots/monlive.ppm")
finally:
    m.kill()
print("monlive: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
