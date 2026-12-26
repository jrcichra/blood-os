#!/usr/bin/env python3
"""Every program closes soon after it is asked to, however busy the machine is.

Six programs stand open on a machine without kvm. Each app is opened, made as
large as the screen, given a burst of keys and closed at once: it must be gone
within two seconds, before the desk asks "does not answer. End it?".
Usage: python3 test/closefast.py [APP...]
"""
import os, re, sys, time

import tenwindows as tw

APPS = [("Pictures", 585), ("Paint", 609), ("Files", 441), ("Editor", 464), ("Browser", 488),
        ("Mines", 536), ("Calculator", 560), ("Settings", 631), ("System monitor", 655),
        ("Terminal", 417), ("About", 512)]
LIMIT = 2000

def last(m, pat):
    hit = [re.search(pat, l) for l in m.lines()]
    hit = [int(h.group(1)) for h in hit if h]
    return len(hit), (hit[-1] if hit else 0)

def one(name, y):
    m = tw.Machine("cf")
    try:
        m.say("settings trace 1", 0.3); m.say("apps programs", 0.3); m.say("desktop", 2.0)
        for other in (536, 560, 655, 585, 512, 488):
            m.click(50, 747, 0.3); m.click(50, other, 1.2)
        m.click(50, 747, 0.4); m.click(50, y, 3.0)
        m.key("right", 0.05)
        xy = tw.close_xy(tw.ppm(m.shot("/tmp/cf.ppm")))
        m.click(xy[0] - 42, xy[1], 1.5)                 # as large as the screen
        if name not in ("Editor", "Paint", "Terminal"):  # these would ask about the text
            for k in ("right", "left", "right", "left", "right", "left"): m.key(k, 0.02)
        m.shot("build/shots/closefast-%s.ppm" % name.split()[0].lower())   # what was open and how large
        n0, _ = last(m, r"ended: code \d+ t (\d+)")
        m.key("alt-f4", 0.1)
        end = time.time() + 60
        while time.time() < end and last(m, r"ended: code \d+ t (\d+)")[0] == n0: time.sleep(0.1)
        c = last(m, r"close: click .* t (\d+)")[1]
        n1, e = last(m, r"ended: code \d+ t (\d+)")
        return e - c if n1 > n0 and c else 60000
    finally:
        m.kill()

def main():
    want = sys.argv[1:]
    bad = []
    for name, y in APPS:
        if want and name not in want: continue
        ms = one(name, y)
        print("%-15s gone %5d ms after the close%s" % (name, ms, "" if ms <= LIMIT else "   TOO LATE"), flush=True)
        if ms > LIMIT: bad.append(name)
    print("closefast: %s" % ("passed" if not bad else "FAILED " + ", ".join(bad)))
    sys.exit(1 if bad else 0)

main()
