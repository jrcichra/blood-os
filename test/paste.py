#!/usr/bin/env python3
"""One clipboard for all programs: what is copied in the Editor is pasted in the
Terminal. Read off the picture."""
import sys, time

import tenwindows as tw


def ink(m, reg):
    x, y, w, h = reg
    return int((tw.ppm(m.shot("/tmp/paste.ppm"))[2][y:y + h, x:x + w].min(axis=2) > 110).sum())


def menu(m, downs):
    m.key("esc", 0.4)
    for _ in range(downs): m.key("down", 0.12)
    m.key("ret", 2.5)


def main():
    m, fails = tw.Machine("paste"), []
    try:
        m.say("desktop", 1.8)
        menu(m, 2)                                   # the Editor, at 100,60
        for c in "hello": m.key(c, 0.06)
        m.key("ctrl-a", 0.2); m.key("ctrl-c", 0.4)
        menu(m, 0)                                   # the Terminal, at 148,90
        line = (170, 440, 560, 40)
        a = ink(m, line); m.key("ctrl-v", 0.8); b = ink(m, line)
        print("paste: Editor to Terminal: %d points of ink, then %d" % (a, b))
        if b < a + 40: fails.append("Editor to Terminal")
    finally:
        m.kill()
    print("paste: " + ("passed" if not fails else "FAILED: " + "; ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
