#!/usr/bin/env python3
"""TASK34: every redirect checked by typing keys into the Terminal WINDOW
(opened and focused exactly as termkeys.py does), judged by reading the file
back at the console and again after a system_reset. Never waits a clock for a
command: it waits for the program's own "term: ran" line."""
import os, subprocess, sys, time

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

KEYS = {' ': 'spc', '.': 'dot', '/': 'slash', '>': 'shift-dot', '=': 'equal', '*': 'shift-8'}

def machine():
    disk = "/tmp/termredir.img"
    with open(disk, "wb") as d: d.truncate(16 << 20)
    plain = subprocess.Popen
    subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
    try: return tw.Machine("tdr", extra=["-drive", "file=%s,format=raw,if=ide" % disk])
    finally: subprocess.Popen = plain

def type_cmd(m, s):
    for ch in s:
        m.key(KEYS.get(ch, 'shift-' + ch.lower() if ch.isupper() else ch))
        time.sleep(0.05)
    m.before = len(m.lines())
    m.key("ret")

def ran(m, word, limit=15):
    """The answer to the command just typed, never one of an earlier one."""
    return m.wait(lambda: any(("term: ran %s" % word) in l for l in m.lines()[max(0, m.before - 1):]), limit)

def cat(m, path):
    n0 = len(m.lines())
    m.say("cat %s" % path, 0.8)
    ls = m.lines()
    i = len(ls) - 1
    while i >= 0 and ls[i].strip() not in ("cat %s" % path, "> cat %s" % path): i -= 1
    i += 1
    out = []
    while i < len(ls) and not ls[i].startswith(">"):
        out.append(ls[i]); i += 1
    return "\n".join(out).strip()

def reset(m):
    try: m.m.sendall(b"system_reset\n")
    except Exception: pass
    n0 = len(m.lines())
    t = time.time()
    while time.time() - t < 12:
        time.sleep(0.4)
        if any(l.startswith(">") for l in m.lines()[n0:]): break

def run():
    m = machine()
    try:
        m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
        m.say("mkdir /demo", 0.5)
        m.say("echo keep > /old.txt", 0.5)
        m.say("echo bye > /gone.txt", 0.5)
        # open and focus the window exactly as termkeys.py does
        m.say("run term &", 1.0)
        m.wait_line("win Terminal", 10)
        m.say("desktop", 0.5)
        m.wait_line("turn:", 10)

        type_cmd(m, "echo hello > /t.txt");   ok("a: echo hello > /t.txt ran", ran(m, "echo"))
        type_cmd(m, "echo more >> /t.txt");   ok("b: echo more >> /t.txt ran", ran(m, "echo"))
        type_cmd(m, "echo new >> /old.txt");  ok("c: echo new >> /old.txt ran", ran(m, "echo"))
        type_cmd(m, "ls > /l.txt");           ok("d: ls > /l.txt ran", ran(m, "ls"))
        type_cmd(m, "cat /old.txt > /c.txt"); ok("e: cat /old.txt > /c.txt ran", ran(m, "cat"))
        type_cmd(m, "cd /demo");              ok("f: cd /demo ran", ran(m, "cd"))
        type_cmd(m, "echo x > a.txt");        ok("f: echo x > a.txt ran", ran(m, "echo"))
        type_cmd(m, "echo " + "a" * 150 + " > /m.txt"); ok("g: 150-char line ran", ran(m, "echo"))
        # the words that change files change the machine's, not a copy
        type_cmd(m, "write /w.txt kept");     ok("i: write ran", ran(m, "write"))
        type_cmd(m, "mkdir /neu");            ok("i: mkdir ran", ran(m, "mkdir"))
        type_cmd(m, "rm /gone.txt");          ok("i: rm ran", ran(m, "rm"))
        type_cmd(m, "echo y >");              ok("h: a bare > is told", m.wait_line("no file named", 10))

        # a file named once is never the next command's
        type_cmd(m, "write /safe.txt safe");  ok("j: write ran", ran(m, "write"))
        type_cmd(m, "nosuch > /safe.txt");    ok("j: no such program is told", ran(m, "nosuch"))
        type_cmd(m, "hello");                 ok("j: the next command ran", ran(m, "hello"))
        type_cmd(m, "echo a   b > /sp.txt");  ok("k: spaces ran", ran(m, "echo"))
        # at the BASIC prompt a > compares, and the lines are the program's
        shown = lambda: tw.ppm(m.shot("/tmp/tr.ppm"))[2].astype(int)
        type_cmd(m, "clear"); ran(m, "clear")
        type_cmd(m, "basic"); ran(m, "basic")
        type_cmd(m, "10 LET A = 7")
        type_cmd(m, "20 IF A > 5 THEN PRINT A * 111")
        time.sleep(0.8); before = shown()
        type_cmd(m, "RUN"); time.sleep(1.0); after = shown()
        rows = sorted(set(((abs(after - before).sum(axis=2) > 30)[95:420, 105:200]).any(axis=1).nonzero()[0] // 16))
        ok("l: RUN shows its own line and the answer", len(rows) >= 2)
        ok("l: no BASIC line went to the programs", not any("could not run" in l and "nosuch" not in l for l in m.lines()))
        type_cmd(m, "BYE"); type_cmd(m, "pwd"); ok("l: BYE leaves BASIC", ran(m, "pwd"))
        # Judged after a reset: with the desktop open the console's words go to
        # the window, and what counts is what the disk holds.
        time.sleep(1.5)
        reset(m)
        ok("a+b: /t.txt is hello then more", cat(m, "/t.txt") == "hello\nmore")
        ok("c: /old.txt keeps console's and window's", cat(m, "/old.txt") == "keep\nnew")
        ok("d: /l.txt is not empty", len(cat(m, "/l.txt")) > 0)
        ok("e: /c.txt is the old file's bytes", cat(m, "/c.txt") == "keep\nnew")
        ok("f: /demo/a.txt is x", cat(m, "/demo/a.txt") == "x")
        ok("g: the 150-character line is whole", cat(m, "/m.txt").replace("\n", "").strip() == "a" * 150)

        ok("j: the file kept its text", cat(m, "/safe.txt") == "safe")
        ok("k: the spaces stand", cat(m, "/sp.txt") == "a   b")
        ok("i: write reached the disk", cat(m, "/w.txt") == "kept")
        ok("i: rm reached the disk", "no such file" in cat(m, "/gone.txt"))
        n0 = len(m.lines()); m.say("ls", 0.8)
        ok("i: mkdir reached the disk", any("neu/" in l for l in m.lines()[n0:]))
    finally:
        open("build/termredir.ser","w").write("\n".join(m.lines())); m.kill()

if __name__ == "__main__":
    run()
    print("termredir: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
    sys.exit(1 if fails else 0)
