#!/usr/bin/env python3
"""The four words the console knew and the Terminal window did not stand in it.

beep stands a tone through the tone door, killall ends a program of the
name through the kill door, edit and windemo stand through the run door,
and help lists exactly the words that stand in the window: every one of
them answers on the serial line, and the windemo that killall ends is
gone from the ps lines afterwards.
"""
import sys, time

import tenwindows as tw

KEYS = {"&": "shift-7", " ": "spc"}


def type_word(m, word):
    for ch in word:
        m.key(KEYS.get(ch, ch), 0.03)
    m.key("ret", 0.5)


def wait_line(m, needle, limit=12):
    end = time.time() + limit
    while time.time() < end:
        if needle in "\n".join(m.lines()):
            return True
        time.sleep(0.2)
    return False


def main():
    m = tw.Machine("termwords")
    fails = []
    try:
        # the windemo stands before the desktop: no window opens to take the
        # keys away in the middle of the test
        m.say("run windemo &", 1.5)
        m.say("desktop", 1.5)
        m.key("esc", 0.5)
        m.key("ret", 1.5)
        if not wait_line(m, "win Terminal"):
            fails.append("the Terminal never stood up")
        m.click(358, 36, 0.4)
        type_word(m, "help")
        if not wait_line(m, "term: ran help code 0"):
            fails.append("help did not answer")
        type_word(m, "beep")
        if not wait_line(m, "term: ran beep code 0"):
            fails.append("beep did not answer")
        m.click(358, 36, 0.4)
        type_word(m, "killall windemo")
        if not wait_line(m, "term: ran killall code 0"):
            fails.append("killall did not answer")
        m.click(358, 36, 0.4)                  # and again after the kill
        type_word(m, "ps")
        time.sleep(1.0)
        ps = [l for l in m.lines() if l.startswith("pid ")]
        if any("windemo" in l for l in ps):
            fails.append("windemo stands in the ps lines after killall")
        if not ps:
            fails.append("ps answered no lines at all")
        m.click(358, 36, 0.4)
        type_word(m, "edit /welcome.txt")
        if not wait_line(m, "started editor, pid"):
            fails.append("edit never stood the editor up")
        print("termwords: %s" % ("passed" if not fails else "FAILED"))
        for f in fails:
            print("termwords: " + f)
        return 0 if not fails else 1
    finally:
        m.kill()


if __name__ == "__main__":
    sys.exit(main())