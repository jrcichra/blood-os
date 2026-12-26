#!/usr/bin/env python3
"""The Terminal's mouths speak the errno as a word, and stand it on the serial.

A run that the machine refuses answers in the window and on the serial line
with the word of the errno — "no such file or program" for a name no program
stands on — never the bare number, which tells a person nothing.
"""
import sys, time

import tenwindows as tw

KEYS = {"&": "shift-7", " ": "spc"}


def type_word(m, word):
    for ch in word:
        m.key(KEYS.get(ch, ch), 0.03)
    m.key("ret", 0.5)


def main():
    m = tw.Machine("errnowords")
    fails = []
    try:
        m.say("desktop", 1.5)
        m.key("esc", 0.5)
        m.key("ret", 1.5)
        end = time.time() + 20
        while time.time() < end and "win Terminal" not in m.lines():
            time.sleep(0.2)
        m.click(358, 36, 0.4)
        type_word(m, "run nosuchprog")
        want = "could not run nosuchprog: no such file or program"
        end = time.time() + 10
        got = ""
        while time.time() < end:
            for l in m.lines():
                if l.startswith("could not run"):
                    got = l
                    break
            if got:
                break
            time.sleep(0.2)
        print("errnowords: the line stands: %s" % (got or "none"))
        if got != want:
            fails.append("the refusal is not the word: %r" % got)
        print("errnowords: %s" % ("passed" if not fails else "FAILED"))
        for f in fails:
            print("errnowords: " + f)
        return 0 if not fails else 1
    finally:
        m.kill()


if __name__ == "__main__":
    sys.exit(main())