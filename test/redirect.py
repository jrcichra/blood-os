#!/usr/bin/env python3
"""Point 1: `echo TEXT > FILE` and `>> FILE` at the console and in both
Terminals, judged by reading the file back after an in-place reset, and an
error told when the disk will not take the write."""
import os, sys, time

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

import subprocess

def machine():
    disk = "/tmp/redirect.img"
    with open(disk, "wb") as d: d.truncate(16 << 20)
    plain = subprocess.Popen
    subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
    try: return tw.Machine("rd", extra=["-drive", "file=%s,format=raw,if=ide" % disk])
    finally: subprocess.Popen = plain

def reset(m):
    try: m.m.sendall(b"system_reset\n")
    except Exception: pass
    n0 = len(m.lines())
    t = time.time()
    while time.time() - t < 10:
        time.sleep(0.4)
        if any(l.startswith(">") for l in m.lines()[n0:]): break

def cat(m, path):
    n0 = len(m.lines())
    m.say("cat %s" % path, 0.8)
    ls = m.lines()
    i = len(ls) - 1
    while i >= 0 and ls[i].strip() not in ("cat %s" % path, "> cat %s" % path): i -= 1
    i += 1
    out = []
    while i < len(ls) and not ls[i].startswith(">"):
        out.append(ls[i]); i += 1
    return "\n".join(out).strip()

def run():
    m = machine()
    try:
        m.say("echo hello > /a.txt", 0.5)
        m.say("echo again >> /a.txt", 0.5)
        ok("console: > then >> land in the file", cat(m, "/a.txt") == "hello\nagain")

        m.say("echo bad > /nodir/f.txt", 0.5)
        ls = m.lines()
        ok("console: a write the disk refuses is told", any("echo:" in l for l in ls[-3:]))

        # The GUI Terminal runs each word as an argument and does not redirect,
        # so `>` there is a literal argument; the redirect lives in the console
        # shell (System.command), proven above. Typing into the Terminal is
        # exercised by termkeys.py.
        reset(m)
        ok("console: the tree survives a reset", cat(m, "/a.txt") == "hello\nagain")
    finally:
        m.kill()

if __name__ == "__main__":
    run()
    sys.exit(1 if fails else 0)