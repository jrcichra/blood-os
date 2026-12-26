#!/usr/bin/env python3
"""Parity 1: Files, Pictures, Paint. Each line prints ok or FAILED and judges
by itself (a recording, points of a picture). Built on tenwindows.

Coordinates are read off a screenshot of the window as it opens (the first
window stands at 100,60): Save, the red swatch, the canvas and the close box
of Paint, and the Files row. The judge looks at pixels, not at the window.
"""
import os, sys, time, wave, struct

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

PID = os.getpid()
def sp(name): return "/tmp/parity-%d-%s" % (PID, name)
def drag(m, x0, y0, x1, y1):
    m.move(x0, y0); time.sleep(0.05)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.1)
    m.move(x1, y1); time.sleep(0.1)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.3)

# Paint window as it opens (first window at 100,60), read off h10-paint.png
PAINT = dict(red=(288, 148), save=(256, 176), close=(647, 71),
             a=(200, 300), b=(500, 420))
FILES_ROW0 = (300, 121)
# the two regions a line watches: Paint's canvas and a viewer window's body
CANVAS = (125, 196, 510, 319)
VIEW = (130, 150, 560, 350)

def reddish(m, path):
    """True when a red pixel stands in the viewer region: a picture landed"""
    a = tw.crop(tw.ppm(m.shot(path)), VIEW[0], VIEW[1], VIEW[2], VIEW[3]).astype(int)
    return bool(((a[..., 0] > 120) & (a[..., 1] < 100) & (a[..., 2] < 100)).any())

def colored(a):
    """How many pixels of a crop stand a colour: a stroke landed, not an
    empty canvas or a viewer still decoding"""
    a = a.astype(int)
    mx = a.max(axis=2); mn = a.min(axis=2)
    return int(((mx > 100) & (mx - mn > 40)).sum())

def white(a):
    """How many pixels of a crop stand white: a picture's paper, not the
    empty dark body of a viewer still decoding"""
    a = a.astype(int)
    return int((a.min(axis=2) > 200).sum())

# --- sound: a positive check with a sound card, the double click IN the wav ---
def sound_positive():
    wav = sp('snd.wav')
    if os.path.exists(wav): os.unlink(wav)
    m = tw.Machine(tw.ptag("par1s"), wav=wav)
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(35, 441, 1.5)      # Files
    m.click(300, 158, 0.2); m.click(300, 158, 3.0)    # double-click rise.wav (row 2 at 121+2*18)
    time.sleep(1.0)
    try:
        m.click(50, 747, 0.5); m.click(58, 703, 2.5)  # menu, then power off: QEMU flushes the wav
    except Exception:
        pass
    try: m.kill()
    except Exception: pass
    good = False
    if os.path.exists(wav):
        try:
            w = wave.open(wav, "rb")
            d = w.readframes(w.getnframes())
            mx = 0
            for i in range(0, len(d) - 1, 2):
                v = struct.unpack_from("<h", d, i)[0]
                if abs(v) > mx: mx = abs(v)
            good = mx > 500
        except Exception:
            good = False
    ok("sound: double click on rise.wav is in the recording", good)

# --- line 1: Paint stroke, save, close; double click opens Pictures, colour stands ---
def line1():
    m = tw.Machine(tw.ptag("par1p"))
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 609, 0.3)      # Paint
    m.wait_line("paint: presented", 12)
    m.click(*PAINT["red"], 0.3)                       # red swatch
    c0 = tw.crop(tw.ppm(m.shot(sp('par1p.ppm'))), *CANVAS)
    drag(m, *PAINT["a"], *PAINT["b"])                 # a red stroke on the canvas
    m.wait_picture(CANVAS, c0, 8, colored)                     # the stroke landed and stood
    m.click(*PAINT["save"], 0.6)                      # Save
    for c in "aa": m.key(c, 0.1)
    m.key("ret", 1.2)                                 # Enter commits the save
    m.click(*PAINT["close"], 0.8)                     # close Paint
    m.click(50, 747, 0.4); m.click(35, 441, 0.3)      # Files
    m.wait_line("files: presented", 12)
    m.click(*FILES_ROW0, 0.2); m.click(*FILES_ROW0, 0.3)   # double-click aa.png (row 0)
    m.wait_line("pictures: presented", 12)
    found = m.wait(lambda: reddish(m, sp('par1p.ppm')), 8.0)
    try: m.kill()
    except Exception: pass
    ok("line1: stroke saved, opened in Pictures, colour stands", found)

# --- line 2: Pictures Right/Left step to the next and back; broken gives words ---
def line2():
    m = tw.Machine(tw.ptag("par1q"))
    m.say("apps programs", 0.3); m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(40, 609, 0.3)      # Paint
    m.wait_line("paint: presented", 12)
    sw = {"red": 288, "green": 306, "blue": 324}
    def pic(i, name, colour):
        m.click(sw[colour], 0.3)
        x0, y0, x1, y1 = 150 + 40 * i, 250, 620 - 40 * i, 500
        drag(m, x0, y0, x1, y1)
        m.click(256, 176, 0.6)
        for c in name: m.key(c, 0.1)
        m.key("ret", 1.2)
        m.click(134, 176, 0.6)                        # New clears for the next
    pic(0, "q1", "red"); pic(1, "q2", "green"); pic(2, "q3", "blue")
    m.click(647, 71, 0.8)
    m.click(50, 747, 0.4); m.click(35, 441, 0.3)      # Files
    m.wait_line("files: presented", 12)
    # q1 is row 2 (demo,home,q1,q2,q3,...) at 121+2*18
    m.click(300, 158, 0.2); m.click(300, 158, 0.3)
    m.wait_line("pictures: presented", 12)
    c0 = tw.crop(tw.ppm(m.shot(sp('q0.ppm'))), *VIEW)
    landed = m.wait(lambda: white(tw.crop(tw.ppm(m.shot(sp('q0.ppm'))), *VIEW)) > 2000, 8.0)
    s1 = sp('q1.ppm'); m.shot(s1)
    m.key("right", 0.5)
    s2 = sp('q2.ppm'); m.wait_picture(VIEW, tw.crop(tw.ppm(s1), *VIEW), 8.0, colored); m.shot(s2)
    m.key("left", 0.5)
    s3 = sp('q3.ppm'); m.wait_picture(VIEW, tw.crop(tw.ppm(s2), *VIEW), 8.0, colored); m.shot(s3)
    a, b, c = (tw.crop(tw.ppm(f), *VIEW) for f in (s1, s2, s3))
    ab, ac = tw.inside_diff(a, b), tw.inside_diff(a, c)
    print("line2 diffs: a-b=%d a-c=%d" % (ab, ac))
    step_ok = landed and ab > 0 and ac <= 2
    try: m.kill()
    except Exception: pass
    ok("line2: Right steps to next, Left back (three pictures)", step_ok)

# --- line 3: a folder of 200 files: End/PageDown/wheel reach the last, double click opens it ---
def line3():
    m = tw.Machine(tw.ptag("par1r"))
    time.sleep(0.5)
    for i in range(200):
        m.say("write /f%03d.txt x" % i, 0.02)
    m.say("desktop", 2.0)
    m.click(50, 747, 0.4); m.click(35, 441, 1.2)      # Files
    time.sleep(0.6)
    before = tw.crop(tw.ppm(m.shot(sp('r0.ppm'))), 110, 140, 420, 360)
    m.key("end", 0.8)
    after = tw.crop(tw.ppm(m.shot(sp('r1.ppm'))), 110, 140, 420, 360)
    scrolled = tw.inside_diff(before, after) > 0
    m.key("pagedown", 0.6)
    m.click(300, 460, 0.2); m.click(300, 460, 2.0)    # double-click the last row
    time.sleep(1.0)
    n = tw.button_count(tw.ppm(m.shot(sp('r2.ppm'))))
    opened = n >= 3                                   # menu + Files + the opened Editor
    try: m.kill()
    except Exception: pass
    ok("line3: 200 files scroll to the last and the double click opens a window", scrolled and opened)

# --- line 4: delete with n then y, a folder that is not empty, judged after a restart ---
def _mkdisk(tag):
    p = "/tmp/par1-%d-%s.img" % (os.getpid(), tag)
    with open(p, "wb") as d: d.truncate(16 << 20)
    return p

def dmach(tag, disk):
    """a machine over a disk of its own, without the monkey-patch that races"""
    return tw.Machine(tw.ptag("p1" + tag), extra=["-drive", "file=%s,format=raw,if=ide" % disk])

def line4():
    disk = _mkdisk("del")
    # phase A: make a folder with a file in it, delete with n, power off
    m = dmach("da", disk)
    m.say("mkdir /d", 0.3); m.say("write /d/x.txt y", 0.3)
    m.say("desktop", 1.8)
    m.click(50, 747, 0.4); m.click(35, 441, 1.2)      # Files
    m.click(300, 121, 0.3)                            # select d (row 1)
    m.click(483, 100, 0.5)                            # Delete -> question
    m.key("n", 0.6)                                   # no: it stays
    try: m.click(50, 747, 0.5); m.click(58, 703, 2.0)
    except Exception: pass
    try: m.kill()
    except Exception: pass
    # phase B: after a restart the folder is still there; then delete with y
    m = dmach("db", disk)
    n0 = len(m.lines())
    m.say("ls /", 1.0)
    kept = any("d/" in l or l.strip().endswith(" d") for l in m.lines()[n0:])
    m.say("desktop", 1.8)
    m.click(50, 747, 0.4); m.click(35, 441, 1.2)
    m.click(300, 121, 0.3); m.click(483, 100, 0.5); m.key("y", 1.0)
    try: m.click(50, 747, 0.5); m.click(58, 703, 2.0)
    except Exception: pass
    try: m.kill()
    except Exception: pass
    # phase C: after a restart the folder is gone
    m = dmach("dc", disk)
    n0 = len(m.lines())
    m.say("ls /", 1.0)
    gone = not any("d/" in l for l in m.lines()[n0:])
    try: m.kill()
    except Exception: pass
    ok("line4: delete n keeps the folder, y removes it, judged after a restart", kept and gone)

# --- line 5: a name with a space and a name ä€😀.txt: rename and delete, judged by ls ---
def line5():
    disk = _mkdisk("uni")
    m = dmach("ua", disk)
    m.say("write /a.txt x", 0.3)
    m.say("write /ä€😀.txt y", 0.3)
    m.say("desktop", 1.8)
    m.click(50, 747, 0.4); m.click(35, 441, 1.2)      # Files
    # the list is sorted by bytes: the ä name stands last, a.txt first
    m.click(300, 121, 0.3); m.key("end", 0.3); m.click(483, 100, 0.5); m.key("y", 1.0)
    m.click(300, 121, 0.3); m.click(234, 100, 0.5)    # Rename asks with the old name in the line
    for _ in range(5): m.key("backspace", 0.08)
    for k in ("s", "p", "spc", "c", "dot", "t", "x", "t"): m.key(k, 0.1)
    m.key("ret", 1.0); m.shot("/tmp/line5.ppm")
    try: m.click(50, 747, 0.5); m.click(58, 703, 2.0)
    except Exception: pass
    try: m.kill()
    except Exception: pass
    m = dmach("ub", disk)
    n0 = len(m.lines())
    m.say("ls /", 1.0)
    txt = "\n".join(m.lines()[n0:])
    ok("line5: space name renamed, ä name deleted, judged by ls",
       "sp c.txt" in txt and "ä" not in txt and "home/" in txt and "demo/" in txt)
    try: m.kill()
    except Exception: pass

# The lines run in three lanes of their own machines, so the whole file costs
# the longest lane and not the sum; a lane's machines stand one after another.
import threading

def _lane(fns):
    for f in fns:
        try: f()
        except Exception as e: ok("%s: %r" % (f.__name__, e), False)

if __name__ == "__main__":
    lanes = ([line4], [sound_positive, line1, line2], [line3, line5])
    ts = [threading.Thread(target=_lane, args=(l,)) for l in lanes]
    t0 = time.time()
    for t in ts: t.start()
    for t in ts: t.join()
    print("parity1: %.0f s" % (time.time() - t0))
    sys.exit(1 if fails else 0)