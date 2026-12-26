#!/usr/bin/env python3
"""The person sees a program that ended for want of memory, and only such a one.

`run exitc a b` leaves with code 3, a program's own word for "no memory": the
task bar must carry the refused start's line for it, and lose it again after.
`run runask` leaves with code 1, a plain failure: the task bar says nothing.
"""
import os, sys, time

import tenwindows as tw


def changed(line, name):
    m = tw.Machine(name)
    shots = ["/tmp/%s-%s.ppm" % (name, k) for k in "ab"]
    try:
        # before the desktop: with it open the console's words go to a window
        m.say(line, 0.4)
        time.sleep(1.0)
        m.say("desktop", 1.8)
        bars = []
        for shot in shots:
            scr = tw.ppm(m.shot(shot))
            # the middle of the task bar, without the menu and the clock
            bars.append(tw.crop(scr, 200, scr[1] - 26, 620, 24).astype(int))
            time.sleep(3.6)
        return int((abs(bars[0] - bars[1]).sum(axis=2) > 30).sum())
    finally:
        m.kill()
        for shot in shots:
            if os.path.exists(shot):
                os.unlink(shot)


said = changed("run exitc a b &", "nomem")
quiet = changed("run runask &", "nomemq")
print("nomemline: no memory changed %d points of the task bar, a plain failure %d" % (said, quiet))
ok = said >= 300 and quiet < 50
print("nomemline: %s" % ("passed" if ok else "FAILED"))
sys.exit(0 if ok else 1)
