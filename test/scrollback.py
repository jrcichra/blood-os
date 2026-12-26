#!/usr/bin/env python3
"""The Terminal window scrolls back through the lines it holds.

Thirteen lines stand in the window and the wheel of the window — and
Shift-PageUp, which stands on the same stands — walk them back: the
screen changes. Shift-PageDown stands the view at the newest again and a
new line does too: the screen stands where it stood at the newest.
"""
import os, sys, time

import tenwindows as tw

KEYS = {"&": "shift-7", " ": "spc"}


def body_diff(a, b):
    return int((abs(a - b).sum(axis=2) > 30).sum())


def main():
    m = tw.Machine("scroll")
    shots = ["/tmp/scroll-%d.ppm" % i for i in range(4)]
    try:
        m.say("desktop", 1.5)
        m.key("esc", 0.5)
        m.key("ret", 1.5)                      # the Terminal from the menu
        end = time.time() + 20
        while time.time() < end and "win Terminal" not in m.lines():
            time.sleep(0.2)
        m.click(358, 36, 0.4)                  # the window keeps the keyboard
        for i in range(30):
            for ch in "echo line %d" % i:
                m.key(KEYS.get(ch, ch), 0.02)
            m.key("ret", 0.12)
        time.sleep(0.8)
        scr1 = tw.ppm(m.shot(shots[0]))[2]
        for _ in range(4):
            m.key("shift-pgup", 0.12)
        time.sleep(0.6)
        scr2 = tw.ppm(m.shot(shots[1]))[2]
        for _ in range(4):
            m.key("shift-pgdn", 0.12)
        time.sleep(0.6)
        scr3 = tw.ppm(m.shot(shots[2]))[2]
        for ch in "echo once more":
            m.key(KEYS.get(ch, ch), 0.02)
        m.key("ret", 0.8)
        scr4 = tw.ppm(m.shot(shots[3]))[2]
        back = body_diff(scr1, scr2)           # the stood lines show
        same = body_diff(scr1, scr3)           # and the view stands at the newest again
        fresh = body_diff(scr1, scr4)          # a new line stands it at the newest
        print("scrollback: stood %d points, newest %d points, a new line %d points" % (back, same, fresh))
        ok = back > 800 and same < 1500 and fresh < 2500
        print("scrollback: %s" % ("passed" if ok else "FAILED"))
        return 0 if ok else 1
    finally:
        m.kill()
        for shot in shots:
            if os.path.exists(shot):
                os.unlink(shot)


if __name__ == "__main__":
    sys.exit(main())