#!/usr/bin/env python3
"""Typing into the Terminal stays quick with two busy windows beside it.

A line is typed and the time from its Enter to the machine's answer is taken.
A Terminal that drew its window once for every key was 2.4 to 3 seconds behind
here; taking every waiting key before one drawing, it is under half a second.
The best of three lines counts, so a busy host does not turn the test red.
"""
import sys, time
import launchshots as L

LIMIT = 1.0
KEYS = {" ": "spc", "&": "shift-7"}


def main():
    m = L.Mon("keylag")
    try:
        def answers():
            return "\n".join(m.lines()).count("term: kill 999 code")

        def line(text, gap):
            for c in text:
                m.m.sendall(("sendkey %s\n" % KEYS.get(c, c)).encode())
                time.sleep(gap)
            m.m.sendall(b"sendkey ret\n")

        m.say("apps programs", 0.4)
        m.say("desktop", 1.5)
        L.open_entry(m, 0, 1.2)
        for dx, dy in ((-100, -100), (-100, -100), (-12, -80), (0, -33)):   # to its title bar
            m.m.sendall(("mouse_move %d %d\n" % (dx, dy)).encode())
            time.sleep(0.05)
        for want in (1, 2):
            line("run windemo &", 0.12)
            end = time.time() + 8
            while time.time() < end and "\n".join(m.lines()).count("win Windemo") < want:
                time.sleep(0.05)
            time.sleep(0.5)
            m.m.sendall(b"mouse_button 1\n"); time.sleep(0.15)
            m.m.sendall(b"mouse_button 0\n"); time.sleep(0.4)
        took = []
        for _ in range(3):
            had = answers()
            line("kill 999", 0.12)
            t = time.time()
            while answers() == had and time.time() - t < 6:
                time.sleep(0.02)
            took.append(time.time() - t)
            time.sleep(0.6)
        ok = min(took) < LIMIT
        print("keylag: %s, Enter answered after %s s (best under %.1f)"
              % ("passed" if ok else "FAILED", ", ".join("%.2f" % x for x in took), LIMIT))
        return 0 if ok else 1
    finally:
        m.kill()


if __name__ == "__main__":
    sys.exit(main())
