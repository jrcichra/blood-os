#!/usr/bin/env python3
"""Watches the free heap over a long monkey run for a steady loss.

The `chaos` heartbeat prints `hb <ticks> free=<KiB>` every ten seconds. A run
that opens and closes windows for minutes must come back to the same free
heap after its windows go away: the low points of the curve (the quietest
moments, when fewest windows hold memory) must not sink. This tool takes the
heartbeat lines of a serial dump and compares the low points of its first and
last thirds.

Usage: leakcheck.py FILE.ser [FILE.ser ...]
"""
import re
import sys

WIN = 6          # heartbeat lines in a smoothing window (a minute)
LOSS_KIB = 3072  # a third below the start's low point is a steady loss


def main():
    rc = 0
    for path in sys.argv[1:]:
        text = open(path, "rb").read().decode("utf-8", "replace")
        hb = [(int(t), int(f)) for t, f in re.findall(r"hb (\d+) free=(\d+)", text)]
        if len(hb) < 3 * WIN:
            print("%s: only %d heartbeats, too short to judge" % (path, len(hb)))
            rc = 1
            continue
        # the low point of a third of the run: the quietest moment in it
        n = len(hb)
        thirds = [hb[: n // 3], hb[n // 3: 2 * n // 3], hb[2 * n // 3:]]
        lows = []
        for part in thirds:
            best = None
            for i in range(len(part)):
                win = part[i: i + WIN]
                if len(win) < WIN:
                    break
                v = min(f for _, f in win)
                if best is None or v < best:
                    best = v
            lows.append(best)
        drop = lows[0] - lows[-1]
        print("%s: low points %s KiB, first-to-last drop %d KiB: %s" %
              (path, lows, drop, "LEAK" if drop > LOSS_KIB else "flat"))
        if drop > LOSS_KIB:
            rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()