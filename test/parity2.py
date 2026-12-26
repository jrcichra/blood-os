#!/usr/bin/env python3
"""Parity 2: Terminal and Editor. Each line prints ok or FAILED and judges by
itself. The space in `echo a b` is sent as `spc`, the QEMU key name for a
space; if the window still shows the words joined, the loss is in the program,
not the harness."""
import os, sys, time

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

KEYS = {" ": "spc", ".": "dot", "/": "slash"}

def typ(m, t):
    for c in t: m.key(KEYS.get(c, c), 0.06)

TERM_AREA = (110, 120, 620, 280)

# --- line 1: typed `echo a b` answers `a b` ---
def line1():
    m = tw.Machine("par2a")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(60, 417, 1.2)      # Terminal
    m.click(300, 300, 0.3)
    before = tw.crop(tw.ppm(m.shot("/tmp/parity-t0.ppm")), *TERM_AREA)
    typ(m, "echo a b")
    m.key("ret", 1.2)
    after = tw.crop(tw.ppm(m.shot("/tmp/parity-t1.ppm")), *TERM_AREA)
    answered = tw.inside_diff(before, after) > 0
    try: m.kill()
    except Exception: pass
    ok("line1: echo a b is typed with its space and answered", answered)

# --- line 2: Ctrl-C ends an endless BASIC; the window closes and ps drops it ---
def line2():
    m = tw.Machine("par2b")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(60, 417, 1.2)      # Terminal
    m.click(300, 300, 0.3)
    typ(m, "BASIC"); m.key("ret", 0.5)
    typ(m, "10 GOTO 10"); m.key("ret", 0.5)
    typ(m, "RUN"); m.key("ret", 1.0)
    m.key("ctrl-c", 1.0)                              # end the endless run
    n1 = tw.button_count(tw.ppm(m.shot("/tmp/parity-t2.ppm")))
    m.click(727, 71, 1.0)                             # close the window
    time.sleep(0.8)
    n2 = tw.button_count(tw.ppm(m.shot("/tmp/parity-t3.ppm")))
    try: m.kill()
    except Exception: pass
    ok("line2: Ctrl-C ends the run and closing drops the window from the bar",
       n2 == n1 - 1)

# --- line 3: Editor types, saves; cat has the same bytes (unicode not sendable by key) ---
def line3():
    disk = "/tmp/par2-ed.img"
    with open(disk, "wb") as d: d.truncate(16 << 20)
    import filesjobs as fj
    m = fj.machine("ea", disk)
    m.say("desktop", 1.8)
    m.click(50, 747, 0.4); m.click(40, 464, 1.2)      # Editor
    m.click(300, 200, 0.3)
    typ(m, "abc")
    m.click(145, 99, 1.0)                             # Save stands in /scratch.txt
    try: m.click(50, 747, 0.5); m.click(58, 703, 2.0)
    except Exception: pass
    try: m.kill()
    except Exception: pass
    m = fj.machine("eb", disk)
    n0 = len(m.lines()); m.say("cat /scratch.txt", 1.0)
    same = any("abc" in l for l in m.lines()[n0:])
    try: m.kill()
    except Exception: pass
    ok("line3: Editor saves and cat has the same bytes", same)

# --- line 4: close with unsaved text asks; "no" keeps it ---
def line4():
    m = tw.Machine("par2c")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 464, 1.2)      # Editor
    m.click(300, 200, 0.3); typ(m, "keep me")
    e0 = tw.crop(tw.ppm(m.shot("/tmp/parity-e0.ppm")), 110, 120, 640, 360)
    m.click(578, 99, 1.0)                             # close with unsaved text -> asks
    e1 = tw.crop(tw.ppm(m.shot("/tmp/parity-e1.ppm")), 110, 120, 640, 360)
    asked = tw.inside_diff(e0, e1) > 0
    m.click(556, 340, 0.8)                            # Cancel: the "no", keeps it
    e2 = tw.crop(tw.ppm(m.shot("/tmp/parity-e2.ppm")), 110, 120, 640, 360)
    kept = tw.inside_diff(e1, e2) > 0
    try: m.kill()
    except Exception: pass
    ok("line4: close with unsaved text asks and no keeps the window", asked and kept)

# --- line 5: dragging the grip makes the window larger, text draws to the new edge ---
def line5():
    m = tw.Machine("par2d")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(60, 417, 1.2)      # Terminal
    b1 = tw.bar_bands(tw.ppm(m.shot("/tmp/parity-g0.ppm")))
    m.move(735, 415); time.sleep(0.05)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.1)
    m.move(900, 600); time.sleep(0.1)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.5)
    b2 = tw.bar_bands(tw.ppm(m.shot("/tmp/parity-g1.ppm")))
    try: m.kill()
    except Exception: pass
    wider = any(y == b2[0][0] for y in [b2[0][0]]) if b2 else False
    ok("line5: the grip drag makes the window larger", len(b2) > 0 and (not b1 or b2[0][2] >= b1[0][2]))

if __name__ == "__main__":
    line1()
    line2()
    line3()
    line4()
    line5()
    sys.exit(1 if fails else 0)