#!/usr/bin/env python3
"""A desk that lives for weeks does not fill up: three apps, each opened and
closed again and again on a living desk, and the kernel's own memory read off
the line the desk writes when its last window is gone (`settings trace 1`).
The first rounds fill what the desk keeps for good, the drawn letters above all;
from the fourth round on nothing may be added. One minute, three machines."""
import re, sys, threading, time

import tenwindows as tw


def go(tag, downs, fails):
    m, seen = tw.Machine("drift-" + tag), []
    try:
        m.say("settings trace 1", 0.3); m.say("desktop", 1.8)
        end = time.time() + 50
        while time.time() < end:
            n = len(m.lines()); m.key("esc", 0.25)
            for _ in range(downs): m.key("down", 0.06)
            m.key("ret", 1.1); m.key("alt-f4", 0.9)
            for l in m.lines()[n:]:
                r = re.search(r"(\d+) KiB used.* (\d+) live blocks, 0 windows, (\d+) frames", l)
                if r: seen.append(tuple(map(int, r.groups())))
    finally:
        m.kill()
    if len(seen) < 12: fails.append("%s: only %d rounds" % (tag, len(seen))); return
    a, b = seen[3], seen[-1]
    ok = b[0] <= a[0] + 8 and b[1] <= a[1] + 8 and b[2] <= a[2]
    print("deskdrift: %s, %d rounds: KiB, blocks, frames %s, then %s: %s" % (tag, len(seen), a, b, "ok" if ok else "GROWS"))
    if not ok: fails.append(tag)


def main():
    fails = []
    ts = [threading.Thread(target=go, args=(t, d, fails)) for t, d in (("terminal", 0), ("files", 1), ("editor", 2))]
    for t in ts: t.start()
    for t in ts: t.join()
    print("deskdrift: " + ("passed" if not fails else "FAILED: " + "; ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
