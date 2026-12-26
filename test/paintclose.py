#!/usr/bin/env python3
"""Paint asks before it throws an unsaved drawing away: on the X, on Alt-F4, on
New and on Open. Save, Discard and Cancel do what they say, a save that is
refused keeps the drawing, and a program that ignores its close is still asked
about by the desk. Usage: paintclose.py [ask|save|refused]...; exit 1 on failure."""
import sys, time
import numpy as np
import tenwindows as tw

fails = []
def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name, flush=True)
    if not cond: fails.append(name)

def shot(m): return tw.ppm(m.shot("/tmp/pc.ppm"))[2].astype(int)
def ended(m): return sum("ended: code" in l for l in m.lines())
def gone(m, k, t=5): return m.wait(lambda: ended(m) > k, t)

# Paint opens at 100,60; its question stands in the middle of the body
INK = (slice(205, 505), slice(130, 620))
def ink(m):
    """Dark pixels on the white canvas: the drawing."""
    return int((shot(m)[INK].max(axis=2) < 60).sum())
def white(m): return int((shot(m)[INK].min(axis=2) > 240).sum())

def paint(m):
    m.click(50, 747, 0.4); m.click(50, 609, 1.5); m.move(800, 650); time.sleep(0.3)
def stroke(m):
    m.move(200, 330); m.m.sendall(b"mouse_button 1\n"); time.sleep(0.1)
    m.move(300, 340); time.sleep(0.1); m.m.sendall(b"mouse_button 0\n"); time.sleep(0.3)
    m.move(800, 650); time.sleep(0.4)
def asked(m, base):
    """The question covers part of the white canvas."""
    return white(m) < base - 15000
def button(m, name):
    m.key({"Save": "left", "Discard": "left", "Cancel": "ret"}[name], 0.2)
    if name == "Save": m.key("left", 0.2)
    if name != "Cancel": m.key("ret", 0.2)
    time.sleep(0.6)
def word(m, w):
    for c in w: m.key({"/": "slash", ".": "dot"}.get(c, c), 0.08)
    m.key("ret", 0.2); time.sleep(0.8)
def esc(m):
    """Escape goes to the program and opens the menu; the second closes the menu."""
    m.key("esc", 0.4); m.key("esc", 0.6)
def desk_asks(m): return sum("close: ask" in l for l in m.lines())

def ask():
    m = tw.Machine("pca")
    try:
        m.say("settings trace 1", 0.3); m.say("run stuck &", 0.8); m.say("desktop", 2.0)
        k = ended(m); m.key("alt-f4", 3.2)
        ok("a program that ignores its close is asked about", desk_asks(m) == 1 and ended(m) == k)
        m.key("left", 0.2); m.key("ret", 0.5)
        ok("and ended by the answer", m.wait(lambda: any("desk: 0 windows" in l for l in m.lines()), 4))
        paint(m); k = ended(m); m.key("alt-f4", 0.1)
        ok("an unchanged Paint closes at once", gone(m, k, 2))
        paint(m); stroke(m); w = white(m); n = ink(m); k = ended(m); d = desk_asks(m)
        ok("the stroke stands", n > 50)
        m.key("alt-f4", 5.0)
        ok("Alt-F4 asks, the desk does not", asked(m, w) and ended(m) == k and desk_asks(m) == d)
        m.shot("/tmp/pc-ask.ppm")
        button(m, "Cancel")
        ok("Cancel keeps the drawing", ended(m) == k and ink(m) == n)
        xy = tw.close_xy(tw.ppm(m.shot("/tmp/pc.ppm"))); m.click(xy[0], xy[1], 0.8)
        ok("the X asks", asked(m, w) and ended(m) == k)
        esc(m)
        ok("Escape keeps the drawing", ended(m) == k and ink(m) == n)
        m.key("alt-f4", 0.8); stroke(m); esc(m)
        ok("strokes do not reach the canvas under the question", ink(m) == n)
        m.key("alt-f4", 0.8); button(m, "Discard")
        ok("Discard closes", gone(m, k))
    finally: m.kill()

def save():
    m = tw.Machine("pcs")
    try:
        m.say("settings trace 1", 0.3); m.say("desktop", 2.0)
        paint(m); stroke(m); w = white(m); n = ink(m); k = ended(m)
        m.click(134, 172, 0.8)                      # New
        ok("New asks", asked(m, w))
        button(m, "Discard"); m.move(800, 650); time.sleep(0.4)
        ok("New, Discard: a clean canvas, Paint stays", ended(m) == k and ink(m) == 0)
        stroke(m); m.key("alt-f4", 0.8); button(m, "Save"); esc(m)
        ok("a name given up keeps window and drawing", ended(m) == k and ink(m) == n)
        m.click(255, 172, 0.5); word(m, "one")      # the Save button itself
        ok("an ordinary save afterwards does not close", ended(m) == k)
        m.click(134, 172, 0.8)
        ok("New on a saved drawing does not ask", ink(m) == 0)
        stroke(m); m.key("alt-f4", 0.8); button(m, "Save"); word(m, "two")
        ok("Save closes once the name is given", gone(m, k))
        paint(m); m.click(194, 172, 0.5); word(m, "two"); m.move(800, 650); time.sleep(0.5)
        ok("the saved file opens with the drawing", ink(m) > 50)
    finally: m.kill()

def refused():
    m = tw.Machine("pcr")
    try:
        m.say("settings trace 1", 0.3); m.say("desktop", 2.0)
        paint(m); stroke(m); w = white(m); n = ink(m); k = ended(m)
        m.key("alt-f4", 0.8); button(m, "Save"); word(m, "/nodir/three"); time.sleep(1)
        ok("a refused save keeps window and drawing", ended(m) == k and ink(m) == n)
        m.key("alt-f4", 0.8)
        ok("and the next close asks again", asked(m, w) and ended(m) == k)
        button(m, "Save"); word(m, "three")
        ok("a good name then saves and closes", gone(m, k))
    finally: m.kill()

for part in sys.argv[1:] or ["ask", "save", "refused"]: {"ask": ask, "save": save, "refused": refused}[part]()
print("paintclose: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
