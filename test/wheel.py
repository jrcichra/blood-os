#!/usr/bin/env python3
"""The wheel goes to the window under the pointer, and the right way.

Read off the picture inside each window. At the newest line of the Terminal the
wheel down does nothing, up shows earlier lines, and down again brings back the
very same picture. The browser and the editor stand at their top instead: up
does nothing, down moves on, up comes back. Over the bare desk nothing moves,
and a thousand fast notches stop nothing. The two machines run side by side.
"""
import sys, threading, time

import tenwindows as tw

KEYS = {" ": "spc", ".": "dot", "/": "slash", ":": "shift-semicolon", "&": "shift-7"}


class Desk:
    def __init__(self, tag):
        self.tag, self.n, self.fails = tag, 0, []
        self.m = tw.Machine("wheel" + tag)
        self.m.say("desktop", 1.8)

    def to(self, x, y):
        p = self.m.pos
        while p[0] != x or p[1] != y:
            dx, dy = max(-100, min(100, x - p[0])), max(-100, min(100, y - p[1]))
            self.m.m.sendall(b"mouse_move %d %d\n" % (dx, dy)); p[0] += dx; p[1] += dy; time.sleep(0.06)
        time.sleep(0.2)

    def click(self, x, y):
        self.to(x, y)
        for b in (b"1", b"0"): self.m.m.sendall(b"mouse_button " + b + b"\n"); time.sleep(0.12)

    def menu(self, downs):
        self.m.key("esc", 0.4)
        for _ in range(downs): self.m.key("down", 0.12)
        self.m.key("ret", 2.2)

    def typ(self, line):
        for c in line: self.m.key(KEYS.get(c, c), 0.05)
        self.m.key("ret", 0.8)

    def wheel(self, n, gap=0.05):
        """`n` notches, up when positive."""
        for _ in range(abs(n)): self.m.m.sendall(b"mouse_move 0 0 %d\n" % (1 if n > 0 else -1)); time.sleep(gap)
        time.sleep(0.8)

    def look(self, reg):
        self.n += 1
        x, y, w, h = reg
        return tw.ppm(self.m.shot("/tmp/wheel-%s-%d.ppm" % (self.tag, self.n)))[2][y:y + h, x:x + w].astype(int)

    def case(self, name, reg, stuck, free):
        """`stuck`: the way that must do nothing here; `free`: the other one."""
        diff = lambda a, b: int((abs(a - b).sum(axis=2) > 30).sum())
        a = self.look(reg); self.wheel(stuck); b = self.look(reg)
        self.wheel(free); c = self.look(reg); self.wheel(-free); d = self.look(reg)
        end, gone, back = diff(a, b), diff(b, c), diff(b, d)
        ok = end < 60 and gone > 800 and back < 60
        print("wheel: %s: at the end %d points, away %d, back again %d: %s" % (name, end, gone, back, "ok" if ok else "WRONG"))
        if not ok: self.fails.append(name)


def terminal(d):
    d.menu(0)
    for line in ("help", "ls demo", "cat welcome.txt", "help", "cat demo/primes.bas", "date"): d.typ(line)
    d.to(300, 300)
    inside = (110, 90, 400, 320)
    d.case("Terminal", inside, -4, 4)
    a = d.look((760, 100, 220, 500)); d.to(880, 600); t = d.look(inside); d.wheel(5)
    if abs(d.look(inside) - t).sum() or abs(d.look((760, 100, 220, 400)) - a[:400]).sum():
        d.fails.append("the bare desk moved something")
    d.to(300, 300)
    d.wheel(-1000, 0.001)
    d.case("Terminal after a thousand notches", inside, -4, 4)
    d.typ("edit /demo/unicode.html"); time.sleep(1.5)
    d.to(420, 420)
    d.wheel(-40, 0.02)                       # the cursor goes down, the text follows
    a = d.look((170, 200, 400, 200)); d.wheel(60, 0.02); b = d.look((170, 200, 400, 200))
    moved = int((abs(a - b).sum(axis=2) > 30).sum())
    print("wheel: Editor: %d points between the end and the top" % moved)
    if moved < 800: d.fails.append("Editor")


def browser(d):
    d.menu(3)
    d.click(700, 101); d.m.key("ctrl-a", 0.2); d.typ("about:test"); time.sleep(2.5)
    d.to(560, 330)
    d.case("Browser", (400, 130, 420, 300), 4, -4)


def main():
    fails = []

    def run(tag, what):
        d = Desk(tag)
        try: what(d)
        except Exception as e: d.fails.append("%s: %r" % (tag, e))
        finally: d.m.kill(); fails.extend(d.fails)
    ts = [threading.Thread(target=run, args=a) for a in (("a", terminal), ("b", browser))]
    for t in ts: t.start()
    for t in ts: t.join()
    print("wheel: " + ("passed" if not fails else "FAILED: " + "; ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
