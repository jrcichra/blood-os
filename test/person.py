#!/usr/bin/env python3
"""The walk of TASK54, as a check that can fail.

A person at the machine with mouse and keyboard only: the Files window raised
by its title bar, the Calculator's equals key, and the System monitor's program
row. Each of the three was wrong once and is checked here the way the walk saw
it; the run stands under 150 seconds and exits 1 when any of them is red.

The picture is read for ink, the serial for the machine's own words: a check
that cannot fail is not a check. Windows cascade by 28 and 22 per open count,
so each phase closes what it opened and the next phase starts clean.
"""
import os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "test"))
import tenwindows as tw

FAILS = []

def report(name, ok, detail=""):
    print(("ok  " if ok else "RED ") + name + ((" " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)

def shot_band(m, x0, y0, x1, y1, keep):
    """A band of the screen as pixels: the display of the Calculator."""
    path = "/tmp/person-ink.ppm"
    m.shot(path)
    a = tw.ppm(path)[2].astype(int)[y0:y1, x0:x1]
    os.unlink(path)
    if keep:
        return a
    return a

def key(m, k, t=0.12):
    m.key(k, t)

def menu(m, item):
    key(m, "esc", 0.3)
    for _ in range(item):
        key(m, "down", 0.1)
    key(m, "ret", 0.8)

def click(m, x, y, t=0.8):
    """A press the guest has digested: the pointer stands still first."""
    m.move(x, y)
    time.sleep(0.2)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.12)
    m.m.sendall(b"mouse_button 0\n"); m.pump(t)

def type_str(m, s, t=0.05):
    for ch in s:
        key(m, {" ": "spc", "/": "slash", ".": "dot", ">": "shift-dot", "*": "shift-8"}.get(ch, ch), t)
    time.sleep(0.2)

PLAIN = __import__('subprocess').Popen

def p_menu_restart(m):
    """The menu's Restart: the question, then the machine resets in place."""
    key(m, "esc", 0.3)
    for _ in range(11):
        key(m, "down", 0.1)
    key(m, "ret", 0.8)
    time.sleep(0.6)
    click(m, 440, 426, 2.5)             # the question's Discard
def machine_person(tag):
    """a machine with a disk and a Restart that resets in place"""
    import subprocess
    subprocess.Popen = lambda a, **k: PLAIN([x for x in a if x != '-no-reboot'], **k)
    try:
        return tw.Machine(tag, mem=128, extra=["-drive", "file=/tmp/person54-disk.img,format=raw,if=ide,index=0,media=disk"])
    finally:
        subprocess.Popen = PLAIN

def main():
    t0 = time.time()
    with open("/tmp/person54-disk.img", "wb") as fh:
        fh.truncate(16 * 1024 * 1024)
    m = machine_person("person")
    try:
        m.say("desktop", 1.8)
        # ---- Files: raised by its title bar, the list is the list ----------
        menu(m, 1)                      # the Files window, the first
        menu(m, 0)                      # the Terminal, the second
        type_str(m, "echo hi > /a_probe.txt")
        key(m, "ret", 0.8)
        click(m, 300, 70)           # raise the Files window by its title
        time.sleep(0.5)
        m.out.clear()
        click(m, 200, 127, 0.15)     # its first row, where a_probe.txt stands:
        click(m, 200, 127, 1.2)      # a double click, the way a person opens it
        time.sleep(0.6)
        said = m.out.decode(errors="replace")
        report("files: a window raised by its title bar re-lists its folder",
               any("started editor" in l for l in said.splitlines()),
               "no editor came up" if not said else "")
        # ---- Files: the delete question stands on its name ---------------
        key(m, "alt-f4", 0.7)           # the editor the first check opened
        click(m, 650, 94, 0.4)          # the Terminal, so the typing lands there
        type_str(m, "rm /aprobe.txt")   # so b.txt stands on the first row
        key(m, "ret", 0.6)
        type_str(m, "echo b > /b.txt")
        key(m, "ret", 0.5)
        type_str(m, "echo c > /c.txt")
        key(m, "ret", 0.8)              # the idle refresh takes them in
        click(m, 300, 70, 0.4)          # raise the Files window above the Terminal
        click(m, 200, 127, 0.6)         # the b.txt row
        click(m, 495, 99, 0.6)          # the Delete button asks
        click(m, 650, 94, 0.4)          # the Terminal's title bar, to type there
        type_str(m, "echo a > /a.txt")
        key(m, "ret", 0.8)              # a.txt appears before b.txt
        click(m, 300, 70, 0.4)          # raise the Files window again
        click(m, 200, 145, 0.6)         # the b.txt row again, where it now stands
        key(m, "y", 1.2)                # the question, answered yes
        click(m, 650, 94, 0.4)          # and the Terminal again, to ask the tree
        m.out.clear()
        type_str(m, "cat /b.txt")
        key(m, "ret", 0.6)
        type_str(m, "cat /a.txt")
        key(m, "ret", 0.6)
        type_str(m, "cat /c.txt")
        key(m, "ret", 0.6)
        said = m.out.decode(errors="replace")
        # a cat that finds its file tells its bytes; a cat that finds an error
        # tells the error, which is longer than the one or two bytes these hold
        nb = [int(l.split("bytes ")[1]) for l in said.splitlines() if "ran cat code" in l]
        report("files: the delete question stands on the name it was made for",
               len(nb) == 3 and nb[0] > 2 and nb[1] <= 2 and nb[2] <= 2,
               str(nb) if nb else "no cat ran")
        for _ in range(3):
            key(m, "alt-f4", 0.7)       # the Files window, the Terminal, and the desk
        # ---- the Calculator: the equals key must evaluate ------------------
        menu(m, 6)                      # the Calculator, the first window
        type_str(m, "2*3")
        key(m, "equal", 0.6)
        with_equal = shot_band(m, 110, 90, 390, 152, True)
        key(m, "delete", 0.3)
        type_str(m, "2*3")
        key(m, "ret", 0.6)
        with_enter = shot_band(m, 110, 90, 390, 152, True)
        diff = int((abs(with_equal - with_enter) > 40).sum())
        report("calc: the equals key evaluates as Enter does",
               diff == 0,
               "%d pixels differ" % diff)
        key(m, "alt-f4", 0.7)
        # ---- the System monitor: a program row ends its program ------------
        menu(m, 0)                      # the Terminal, the second window
        type_str(m, "run spin")
        key(m, "ret", 1.0)
        menu(m, 10)                     # the monitor, the third window
        time.sleep(1.2)
        m.out.clear()
        click(m, 300, 307)          # the spin row of the monitor's list
        time.sleep(1.5)
        said = m.out.decode(errors="replace")
        report("sysmon: a click on a program row ends the program",
               any("ran spin code" in l for l in said.splitlines()),
               "serial quiet" if not said else "")
        # ---- every setting stands after a restart --------------------------
        click(m, 277, 113, 0.4)         # the third wallpaper
        click(m, 237, 185, 0.4)         # the 12-hour clock
        click(m, 367, 221, 0.4)         # time zone plus
        click(m, 367, 221, 0.4)
        click(m, 347, 257, 0.4)         # volume plus
        click(m, 292, 293, 0.4)         # error sound on
        click(m, 292, 329, 0.4)         # JavaScript on
        click(m, 397, 149, 0.4)         # Fast mouse last: it rescales the pointer
        m.say("sync", 0.6)
        m.move(760, 560)                # the arrow stands out of the picture
        time.sleep(0.3)
        for _ in range(4):
            key(m, "alt-f4", 0.5)       # every window shut, so the picture stands
        menu(m, 9)                      # the Settings window, the first
        time.sleep(0.6)
        before = shot_band(m, 100, 60, 520, 320, True)
        p_menu_restart(m)               # the menu's Restart asks and resets in place
        m.say("desktop", 1.8)
        m.move(760, 560)                # and out of the picture after the restart
        time.sleep(0.3)
        menu(m, 9)
        time.sleep(0.6)
        after = shot_band(m, 100, 60, 520, 320, True)
        diff = int((abs(before - after) > 40).sum())
        report("settings: every setting stands after a restart", diff == 0,
               "%d pixels differ" % diff)
    finally:
        m.kill()
    took = time.time() - t0
    print("person: %s in %.0fs" % ("all green" if not FAILS else "red: " + ", ".join(FAILS), took))
    return 1 if FAILS else 0

if __name__ == "__main__":
    sys.exit(main())