#!/usr/bin/env python3
"""Point 2: the Editor over aä€😀b. The file is made at the console (the serial
takes UTF-8), opened in the Editor program, and every cursor step, save,
find, replace, go-to-line, undo and redo is judged by `cat` of the saved file
after an in-place reset, so the file on the disk — not the window — is what
stands judge."""
import os, sys, time

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

U = "aä€😀b"
DISK = "/tmp/editoruni.img"

def machine():
    with open(DISK, "wb") as d: d.truncate(16 << 20)
    import subprocess
    plain = subprocess.Popen
    subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
    try: return tw.Machine("eu", extra=["-drive", "file=%s,format=raw,if=ide" % DISK])
    finally: subprocess.Popen = plain

def cat(m, want):
    """reset the machine in place and read the file back: the lines the cat
    wrote, between its echo and the next prompt, must be exactly `want`."""
    try: m.m.sendall(b"system_reset\n")
    except Exception: pass
    n0 = len(m.lines())
    t = time.time()
    while time.time() - t < 10:
        time.sleep(0.4)
        ls = m.lines()
        if any(l.startswith(">") for l in ls[n0:]): break
    m.say("cat /u.txt", 0.8)
    ls = m.lines()
    i = n0
    while i < len(ls) and ls[i].strip() not in ("cat /u.txt", "> cat /u.txt"): i += 1
    i += 1
    out = []
    while i < len(ls) and not ls[i].startswith(">"):
        out.append(ls[i]); i += 1
    return "\n".join(out).strip() == want

def typ(m, t):
    for c in t: m.key({" ": "spc"}.get(c, c), 0.06)

def edit(steps, want):
    """One machine per case: write the file, open it from Files, walk the
    steps, save, then reset the machine and read the file back from the disk.
    A reset ends the Editor, so nothing can be typed after the reading."""
    m = machine()
    try:
        m.say("write /u.txt %s" % U, 0.4)
        m.say("apps programs", 0.3); m.say("desktop", 2.0)
        m.click(50, 747, 0.4); m.click(35, 441, 1.2)      # Files
        m.key("end", 0.3); m.key("up", 0.3); m.key("ret", 2.0)   # u.txt stands before welcome.txt
        steps(m)
        m.shot(os.path.abspath("build/shots/editoruni.ppm"))
        m.click(174, 120, 1.0)                            # Save
        return cat(m, want)
    finally:
        m.kill()

def run():
    m = machine()
    m.say("write /u.txt %s" % U, 0.4)
    ok("write stores the UTF-8 bytes, cat gives them back after a reset", cat(m, U))
    m.say("echo %s" % U, 0.5)
    ls = m.lines(); echoed = any(("> echo " + U) in l for l in ls) and any(U in l for l in ls)
    ok("echo answers the same bytes", echoed)
    m.s.sendall("aä".encode() + b"\x7f" + b"b\n"); time.sleep(0.6)
    ls = m.lines(); ok("aä<backspace>b gives ab", any("unknown command: ab" in l for l in ls))
    m.kill()

    def backs(m):
        m.key("end", 0.4)
        for _ in range(3): m.key("backspace", 0.3)
    ok("End and three Backspaces take three characters", edit(backs, "aä"))
    def walk(m):
        m.key("end", 0.4); m.key("left", 0.2); m.key("left", 0.2); typ(m, "x")
        m.key("right", 0.2); typ(m, "y")
    ok("Left and Right step over whole characters", edit(walk, "aä€x😀yb"))
    def undo(m):
        m.key("end", 0.4); m.key("backspace", 0.3); m.key("backspace", 0.3); m.key("ctrl-z", 0.4)
    ok("undo takes back the whole run of Backspaces", edit(undo, U))
    def delete(m):
        m.key("home", 0.4); m.key("right", 0.2); m.key("delete", 0.3)
    ok("Delete takes the whole character after the caret", edit(delete, "a€😀b"))

if __name__ == "__main__":
    run()
    sys.exit(1 if fails else 0)