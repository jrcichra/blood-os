#!/usr/bin/env python3
"""TASK38 point 5: the page that kills the browser kills only the browser.

The budget page asks the heap for more than the program stands and the machine
traps it -- that is the point of the whole project: the death ends the one
program that died. The session stands the budget page in a window, a second
program beside it, and the desktop over all of it; then the log must show the
browser's trap, the desktop's own notice of the stopped window, the second
program's own line after the trap, and the desktop's turn lines still standing
after everything: the machine goes on behind a dead browser.
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
OUT = "build/bdies"


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = [
        "demo budget",
        "run browser file:///demo/budget.html &",
        "echo wopen",
        "run perf &",
        "echo popen",
        "run napper &",
        "desktop",
    ]
    expect = ["wopen", "popen"]
    with open("test/browserdies.txt", "w") as fh:
        fh.write("\n".join(lines) + "\n")
    with open("test/browserdies.expect", "w") as fh:
        fh.write("\n".join(expect) + "\n")
    try:
        res = subprocess.run(["sh", "test/boot.sh", "browserdies", "90"],
                             capture_output=True, text=True, timeout=240)
        rc, log = res.returncode, res.stdout + res.stderr
    finally:
        for f in ("test/browserdies.txt", "test/browserdies.expect"):
            if os.path.exists(f):
                os.remove(f)
    open(os.path.join(OUT, "boot.log"), "w").write(log)
    trap_at = log.find("trap")
    perf_at = log.find("perf 200000")
    turns = re.findall(r"turn: (\d+) ms avg", log[trap_at:]) if trap_at >= 0 else []
    checks = [
        ("the browser trapped on the budget page", trap_at >= 0),
        ("the second program stood its own line after the trap",
         trap_at >= 0 and perf_at > trap_at),
        ("the desktop kept turning after the death", len(turns) > 0),
        ("a program stood alive beside it", "programs" in log[trap_at:]),
    ]
    bad = 0
    for name, ok in checks:
        print("%s %s" % ("ok  " if ok else "FAIL", name))
        if not ok:
            bad += 1
    print("browserdies: %s" % ("every check passed" if bad == 0 else "%d failed" % bad))
    sys.exit(1 if bad else 0)


main()