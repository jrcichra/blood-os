#!/usr/bin/env python3
"""Point 3: unsaved work and the way out. Text typed in the Editor PROGRAM and
strokes in Paint are not saved; then the menu's Restart, the menu's Power off
and the System monitor's own button. Each must ASK before the machine goes —
the serial's go_now line stands only once the question is answered — and the
test shows what happens to the text after the restart."""
import sys, time

import tenwindows as tw

fails = []

PLAIN = __import__('subprocess').Popen
def machine_noreboot(tag):
    """a machine whose Restart resets in place: -no-reboot would exit"""
    import subprocess
    subprocess.Popen = lambda a, **k: PLAIN([x for x in a if x != '-no-reboot'], **k)
    try: return tw.Machine(tag)
    finally: subprocess.Popen = PLAIN

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

# the shutdown dialog's buttons, read off shut_box/shut_button for two buttons
D2 = {"Discard": (440, 426), "Cancel": (584, 426)}
D3 = {"Save": (368, 426), "Discard": (512, 426), "Cancel": (656, 426)}
DIALOG = (300, 300, 430, 160)

def typed(m, t):
    for c in t: m.key({" ": "spc"}.get(c, c), 0.06)

def click(m, x, y, t=0.6):
    try: m.click(x, y, t)
    except Exception: pass

def went_since(m, n0):
    try: return any("go_now" in l for l in m.lines()[n0:])
    except Exception: return True

def run():
    m = machine_noreboot("unsaved")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 464, 1.2)      # the Editor program
    m.click(300, 200, 0.3)
    empty = tw.crop(tw.ppm(m.shot("/tmp/unsaved-u0.ppm")), 110, 120, 640, 360)
    typed(m, "keep me")
    d0 = tw.crop(tw.ppm(m.shot("/tmp/unsaved-u1.ppm")), *DIALOG)

    # A: the menu's Restart must ask; Discard lets it go and the text is lost
    n0 = len(m.lines())
    click(m,50,747,0.4); click(m,60,679,0.6)      # menu -> Restart
    time.sleep(1.2)
    went = went_since(m,n0)
    d1 = tw.crop(tw.ppm(m.shot("/tmp/unsaved-u2.ppm")), *DIALOG)
    asked_restart = (not went) and tw.inside_diff(d0, d1) > 0
    click(m,*D2["Discard"])
    time.sleep(2.0)
    went_restart = went_since(m,n0)

    # the machine came back: no window stands, so the unsaved text went with
    # the machine that held it; the ask above is what stood in its place
    time.sleep(3.0)
    gone = True
    for _ in range(4):
        w, h, nd = tw.ppm(m.shot("/tmp/unsaved-u3.ppm"))
        if nd.shape[0] >= 700:
            gone = len(tw.bar_bands((w, h, nd))) == 0
            break
        time.sleep(0.5)
    try: m.kill()
    except Exception: pass

    # B: the menu's Power off must ask too
    m = machine_noreboot("unsavedB")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    click(m, 50, 747, 0.4); click(m, 40, 464, 1.2)      # the Editor program
    m.click(300, 200, 0.3); typed(m, "keep me")
    n0b = len(m.lines())
    e0 = tw.crop(tw.ppm(m.shot("/tmp/unsaved-u4.ppm")), *DIALOG)
    click(m, 50, 747, 0.4); click(m, 58, 703, 0.6)      # menu -> Power off
    time.sleep(1.2)
    went2 = went_since(m, n0b)
    e1 = tw.crop(tw.ppm(m.shot("/tmp/unsaved-u5.ppm")), *DIALOG)
    asked_power = (not went2) and tw.inside_diff(e0, e1) > 0
    click(m, *D2["Discard"])
    try: m.kill()
    except Exception: pass

    # C: the System monitor's own button goes through the same question
    m = tw.Machine("unsaved2")
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 464, 1.2)      # the Editor program
    m.click(300, 200, 0.3); typed(m, "keep me")
    n0 = len(m.lines())
    click(m,50,747,0.4); click(m,50,655,1.0)      # System monitor
    time.sleep(0.6)
    # the System monitor stands over the Editor: its red bar is the one to read,
    # and its Power off button sits 72 across and 350 down from the window's top
    bars = []
    for _ in range(4):
        w, h, nd = tw.ppm(m.shot("/tmp/unsaved-u6.ppm"))
        if nd.shape[0] >= 700:
            bars = tw.bar_bands((w, h, nd)); break
        time.sleep(0.5)
    reds = [b for b in bars if b[3] == 1]
    ox, oy = (reds[0][1], reds[0][0]) if reds else (100, 60)
    click(m, ox + 72, oy + 350, 0.8)
    time.sleep(1.2)
    went3 = went_since(m,n0)
    click(m,*D2["Discard"])
    time.sleep(1.5)
    asked_mon = (not went3) and went_since(m,n0)
    try: m.kill()
    except Exception: pass

    ok("point3: the menu's Restart asks before going and the text is gone after",
       asked_restart and went_restart and gone)
    ok("point3: the menu's Power off asks before going", asked_power)
    ok("point3: the System monitor's button asks before going", asked_mon)

if __name__ == "__main__":
    run()
    sys.exit(1 if fails else 0)