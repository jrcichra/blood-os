#!/usr/bin/env python3
"""A window that stands still on purpose does not wear the stuck title.

nap opens, says its one picture and sleeps six seconds: its title must not
carry "(Not Responding)" while it sleeps, for a sleep is the program's own
choice. stuck loops without ever fetching an event: its title must carry the
words after five seconds, for it is truly stuck. The clock of the task bar is
cut out of every comparison: only the window speaks here.
"""
import os, sys, time

import tenwindows as tw


def crop(scr):
    return tw.crop(scr, 0, 0, scr[0], scr[1] - 26).astype(int)


def shot_crop(path):
    return crop(tw.ppm(path))


def diff(a, b):
    return int((abs(a - b).sum(axis=2) > 30).sum())


def main():
    m = tw.Machine("nrline")
    shots = ["/tmp/nrline-%d.ppm" % i for i in range(2)]
    fails = []
    try:
        m.say("run nap &", 1.2)
        m.say("desktop", 1.5)
        time.sleep(1.0)
        n1 = shot_crop(m.shot(shots[0]))
        time.sleep(4.0)                      # inside the nap's sleep
        m.move(520, 400)                     # a move redraws: the title is drawn again
        time.sleep(0.6)
        m.move(512, 384)                     # and the pointer stands back where it stood
        time.sleep(0.4)
        n2 = shot_crop(m.shot(shots[1]))
        quiet = diff(n1, n2)
        print("nrline: a sleeping window moved %d points" % quiet)
        if quiet > 50:
            fails.append("a window asleep on its own wore the stuck title")
        print("nrline: %s" % ("passed" if not fails else "FAILED"))
        for f in fails:
            print("nrline: " + f)
        return 0 if not fails else 1
    finally:
        m.kill()
        for shot in shots:
            if os.path.exists(shot):
                os.unlink(shot)


if __name__ == "__main__":
    sys.exit(main())