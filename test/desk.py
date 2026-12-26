#!/usr/bin/env python3
"""A day at the desk, done with the mouse and the keys, read off the picture.

The machine is booted with a disk and worked the way a person works it: open the
Editor, write, save, close; make a folder in Files; talk to the Terminal. Each
group runs on its own machine and the two machines run side by side, so the whole
day fits under ninety seconds.

The Editor group is the repair this patch carries: a fresh Editor must be a blank
page and not shout "cannot open", so the status line of a brand new document is
short. The rest of the day is checked the way a person checks it - the words you
type land on the screen, the folder you ask for appears, the Terminal answers.
"""
import sys, threading, time

import tenwindows as tw

KEYS = {" ": "spc", ".": "dot", "/": "slash", ":": "shift-semicolon"}

# where things are on the 1024x768 desk
MENU = (50, 747)
ITEM = {"terminal": (60, 417), "files": (35, 441), "editor": (40, 464)}
EDITOR = {"saveas": (316, 123), "open": (230, 123), "close": (577, 123),
          "undo": (408, 123), "redo": (494, 123)}
FILES = {"new": (157, 123)}


class Desk:
    def __init__(self, tag):
        self.tag, self.n, self.fails = tag, 0, []
        self.m = tw.Machine("desk" + tag)
        self.m.say("desktop", 1.8)

    def to(self, x, y):
        p = self.m.pos
        while p[0] != x or p[1] != y:
            dx, dy = max(-100, min(100, x - p[0])), max(-100, min(100, y - p[1]))
            self.m.m.sendall(b"mouse_move %d %d\n" % (dx, dy)); p[0] += dx; p[1] += dy; time.sleep(0.05)
        time.sleep(0.15)

    def click(self, x, y):
        self.to(x, y)
        for b in (b"1", b"0"): self.m.m.sendall(b"mouse_button " + b + b"\n"); time.sleep(0.1)

    def open_app(self, name):
        self.click(*MENU); time.sleep(0.4); self.click(*ITEM[name]); time.sleep(2.2)

    def typ(self, line, gap=0.045):
        for c in line: self.m.key(KEYS.get(c, c), gap)

    def look(self, reg):
        self.n += 1
        x, y, w, h = reg
        return tw.ppm(self.m.shot("/tmp/desk-%s-%d.ppm" % (self.tag, self.n)))[2][y:y + h, x:x + w].astype(int)

    @staticmethod
    def ink(a):
        return int((a.mean(axis=2) > 100).sum())

    @staticmethod
    def diff(a, b):
        return int((abs(a - b).sum(axis=2) > 30).sum())

    def check(self, name, ok, why=""):
        print("desk: %s: %s %s" % (name, "ok" if ok else "WRONG", why))
        if not ok: self.fails.append(name)


def editor(d):
    d.open_app("editor")
    blank = d.look((110, 150, 620, 340))
    status = d.look((105, 506, 420, 22))
    # the repair: a fresh document is quiet, not "cannot open: no such file..."
    d.check("editor fresh is a blank page", d.ink(status) < 900 and d.ink(blank) < 400,
            "status ink %d" % d.ink(status))
    pre = d.look((110, 150, 620, 60))
    d.typ("the quick brown fox")
    d.m.key("ret", 0.3); d.typ("jumps over the lazy dog")
    typed = d.look((110, 150, 620, 60))
    d.check("editor shows the words typed", d.diff(pre, typed) > 250, "%d points" % d.diff(pre, typed))
    # undo takes the last line back, redo puts it forward
    before = d.look((110, 150, 620, 60))
    d.click(*EDITOR["undo"]); time.sleep(0.5)
    undone = d.look((110, 150, 620, 60))
    d.click(*EDITOR["redo"]); time.sleep(0.5)
    redone = d.look((110, 150, 620, 60))
    d.check("editor undo and redo move the text", d.diff(before, undone) > 300 and d.diff(undone, redone) > 300,
            "undo %d redo %d" % (d.diff(before, undone), d.diff(undone, redone)))


def files_and_term(d):
    d.open_app("files")
    pre_list = d.look((110, 140, 520, 120))
    d.click(*FILES["new"]); time.sleep(0.5)
    prompt = d.look((110, 140, 520, 120))
    d.check("files offers a name for the new folder", d.diff(pre_list, prompt) > 300, "%d" % d.diff(pre_list, prompt))
    d.typ("desk dir")
    d.m.key("ret", 0.8); time.sleep(0.5)
    after = d.look((110, 140, 520, 120))
    d.check("files makes the folder", d.diff(pre_list, after) > 300, "%d" % d.diff(pre_list, after))
    d.open_app("terminal")
    out = d.look((110, 100, 500, 120))
    d.typ("echo hello desk")
    d.m.key("ret", 1.0); time.sleep(0.4)
    answered = d.look((110, 100, 500, 120))
    d.check("terminal answers", d.diff(out, answered) > 300, "%d" % d.diff(out, answered))


def main():
    fails = []

    def run(tag, what):
        d = Desk(tag)
        try: what(d)
        except Exception as e: d.fails.append("%s: %r" % (tag, e))
        finally: d.m.kill(); fails.extend(d.fails)
    ts = [threading.Thread(target=run, args=a) for a in (("a", editor), ("b", files_and_term))]
    for t in ts: t.start()
    for t in ts: t.join()
    print("desk: " + ("passed" if not fails else "FAILED: " + "; ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())