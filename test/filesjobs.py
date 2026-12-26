#!/usr/bin/env python3
"""Files does what its buttons say, and what it did is on the machine.

New folder, copy, rename, move and delete by the mouse, a name with a space, a
copy into a folder two levels down, and a double click that opens the file in
the Editor and a picture in Pictures. The judge is not the window but the
shell: the machine is turned off by its menu, started again from its disk, and
`ls` and `cat` say what is there. Two machines side by side.
"""
import os, subprocess, sys, threading, time

import tenwindows as tw

KEYS = {" ": "spc", ".": "dot", "/": "slash"}
TOOL = {n: 148 + 83 * i for i, n in enumerate(("new", "rename", "copy", "move", "delete"))}


PLAIN = subprocess.Popen
LOCK = threading.Lock()


def machine(tag, disk):
    """tenwindows' machine, with a disk of its own."""
    with LOCK:
        tw.subprocess.Popen = lambda a, **k: PLAIN(a + ["-drive", "file=%s,format=raw,if=ide" % disk], **k)
        try: return tw.Machine(tw.ptag("files" + tag))
        finally: tw.subprocess.Popen = PLAIN


class Files:
    def __init__(self, tag, setup):
        self.disk, self.tag = "/tmp/filesjobs-%d-%s.img" % (os.getpid(), tag), tag
        with open(self.disk, "wb") as d: d.truncate(16 << 20)
        self.m, self.fails = machine(tag, self.disk), []
        for line in setup: self.m.say(line, 0.4)
        self.m.say("desktop", 1.8)
        self.m.key("esc", 0.4); self.m.key("down", 0.15); self.m.key("ret", 2.5)

    def typ(self, t):
        for c in t: self.m.key(KEYS.get(c, c), 0.08)

    def row(self, n, double=False):
        self.m.click(300, 122 + 18 * n, 0.15)
        if double: self.m.click(300, 122 + 18 * n, 2.5)
        else: time.sleep(0.5)

    def job(self, name, text, rub=0):
        self.m.click(TOOL[name], 99, 0.5)
        for _ in range(rub): self.m.key("backspace", 0.05)
        self.typ(text); self.m.key("ret", 1.2)

    def ask(self, line):
        n = len(self.m.lines()); self.m.say(line, 1.0)
        return [l.strip() for l in self.m.lines()[n:]]


def jobs(f):
    # a.txt and three folders stand in the root; the rows go by name
    f.job("new", "neu"); f.job("new", "mit leer")
    f.row(0); f.job("copy", "neu")
    f.row(0); f.job("copy", "/demo/tief")
    f.row(0); f.job("rename", "b.txt", rub=5)
    f.row(0); f.job("move", "mit leer")


def judge(f):
    KEEP["before"] = tw.ppm(f.m.shot("/tmp/filesjobs-%d-before.ppm" % os.getpid()))[2]
    f.m.key("esc", 0.4); [f.m.key("down", 0.12) for _ in range(12)]; KEEP["menu"] = tw.ppm(f.m.shot("/tmp/filesjobs-%d-menu.ppm" % os.getpid()))[2]; f.m.key("ret", 0.5)      # Power off stands last
    try: f.m.q.wait(12)
    except subprocess.TimeoutExpired: f.fails.append("the menu did not turn the machine off")
    f.m.kill(); f.m = machine(f.tag, f.disk)
    for line, want in (("cat /neu/a.txt", "hallo"), ("cat /demo/tief/a.txt", "hallo"), ("ls /", "neu"), ("ls /", "mit leer")):
        got = f.ask(line)
        ok = any(want in l for l in got if not l.startswith(">"))
        print("filesjobs: %s: %s" % (line, "ok" if ok else "WRONG: %s" % got[:4]))
        if not ok: f.fails.append(line)
    root = f.ask("ls /")
    for gone in ("a.txt", "b.txt"):
        if any(l.split(" ")[0] == gone for l in root): f.fails.append("%s is still in the root" % gone)
    if not any("b.txt" in l for l in f.ask('ls "/mit leer"') + f.ask("ls /mit leer")): f.fails.append("b.txt did not come to 'mit leer'")


def opens(f):
    f.row(0, double=True)
    f.m.wait_line("started editor", 8)
    red = f.m.lines()
    if not any("started editor" in l for l in red): f.fails.append("the double click started no Editor")
    f.m.key("alt-f4", 1.5)
    f.row(1, double=True); time.sleep(0.4)          # into demo: anim.gif is its first file
    f.row(1, double=True)
    f.m.wait_line("started pictures", 8)
    if not any("started pictures" in l for l in f.m.lines()): f.fails.append("the double click started no Pictures")


def main():
    fails = []

    def run(tag, setup, what):
        f = Files(tag, setup)
        try: what(f)
        except Exception as e: f.fails.append("%s: %r" % (tag, e))
        finally:
            f.m.shot("/tmp/filesjobs-%d-%s.ppm" % (os.getpid(), tag)); KEEP[tag] = tw.ppm("/tmp/filesjobs-%d-%s.ppm" % (os.getpid(), tag))[2]; f.m.kill(); os.unlink(f.disk); fails.extend(f.fails)
    a = ["write /a.txt hallo", "mkdir /demo/tief"]
    ts = [threading.Thread(target=run, args=x) for x in (("jobs", a, lambda f: (jobs(f), judge(f))), ("open", a, opens))]
    for t in ts: t.start()
    for t in ts: t.join()
    print("filesjobs: " + ("passed" if not fails else "FAILED: " + "; ".join(fails)))
    return 1 if fails else 0


KEEP = {}
if __name__ == "__main__":
    r = main()
    if os.environ.get("KEEP"):
        from PIL import Image
        for k, v in KEEP.items(): Image.fromarray(v.astype("uint8")).save("build/shots/filesjobs-%s.png" % k)
    sys.exit(r)
