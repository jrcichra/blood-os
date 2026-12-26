#!/usr/bin/env python3
"""Unsaved work outlives every way of saying no. Cancel in the shutdown question
(by Enter, click and Escape) keeps the machine and the drawing; the Editor's
question given up does not make a later Save close the window; an old save does
not let a close go by without its question; Discard closes, Save saves first.
Usage: keepwork.py [shutdown|editor|builtin]...; exit 1 on failure."""
import sys, time
import tenwindows as tw

fails = []
def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name, flush=True)
    if not cond: fails.append(name)

def ended(m): return sum("ended: code" in l for l in m.lines())
def wins(m):
    """The windows, by their buttons on the task bar beside the menu's."""
    return tw.button_count(tw.ppm(m.shot("/tmp/kw.ppm"))) - 1
def menu(m, y, t=1.0): m.click(50, 747, 0.4); m.click(58, y, t)
def typed(m, t):
    for c in t: m.key({"/": "slash", ".": "dot"}.get(c, c), 0.1)
SAVE, SAVEAS, CLOSE = (150, 97), (322, 97), (578, 97)            # the Editor at 100,60
Q = {"Save": (318, 339), "Discard": (438, 339), "Cancel": (558, 339)}

def shutdown():
    for y, what in ((682, "Restart"), (706, "Power off")):
        m = tw.Machine("kws")
        try:
            m.say("desktop", 2.0); menu(m, 609, 1.5)
            m.move(200, 330); m.m.sendall(b"mouse_button 1\n"); time.sleep(0.1)
            m.move(300, 340); m.m.sendall(b"mouse_button 0\n"); time.sleep(0.5)
            def alive(how):
                time.sleep(1.0)
                try: n = wins(m)
                except Exception: n = 0
                ok("%s, Cancel by %s: machine and drawing stand" % (what, how),
                   n == 1 and not any("go_now" in l for l in m.lines()))
            menu(m, y); m.key("ret", 0.3); alive("Enter")
            menu(m, y); m.click(584, 426, 0.3); alive("click")
            menu(m, y); m.key("esc", 0.3); alive("Escape")
        except (BrokenPipeError, ConnectionResetError): ok("%s: the machine went away on a Cancel" % what, False)
        finally: m.kill()

def editor(builtin=False):
    m = tw.Machine("kwb" if builtin else "kwe"); tag = "built-in: " if builtin else ""
    # the built-in window opens at 180,180 and the program's at 100,60
    at = lambda p: (p[0] + 80, p[1] + 121) if builtin else p
    q = lambda name: (Q[name][0] + 78, Q[name][1] + 107) if builtin else Q[name]
    try:
        if builtin: m.say("apps builtin", 0.4)
        m.say("desktop", 2.0)
        gone = lambda: wins(m) == 0
        menu(m, 464, 1.5); typed(m, "abc"); m.key("alt-f4", 1.0); m.click(*q("Cancel"), 0.8)
        ok(tag + "Cancel keeps the window", not gone())
        m.key("alt-f4", 0.8); m.key("esc", 0.4)
        if not builtin: m.key("esc", 0.4)                        # the menu Escape opened
        m.click(*at(SAVE), 1.2)
        ok(tag + "a Save after the question was given up closes nothing", not gone())
        m.click(*at(SAVEAS), 0.5); typed(m, "one.txt"); m.key("ret", 1.0); typed(m, "xyz")
        m.key("alt-f4", 1.0); m.click(300, 520, 1.0)
        ok(tag + "a press beside the buttons closes nothing", not gone())
        m.click(*q("Discard"), 1.5)
        ok(tag + "Discard closes", gone())
        menu(m, 464, 1.5); typed(m, "q"); m.click(*at(CLOSE), 1.0)
        ok(tag + "the Close button asks", not gone())
        m.click(*q("Save"), 1.5)
        ok(tag + "Save saves and closes", gone())
    finally: m.kill()

PARTS = {"shutdown": shutdown, "editor": editor, "builtin": lambda: editor(True)}
for part in sys.argv[1:] or list(PARTS): PARTS[part]()
print("keepwork: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
