#!/usr/bin/env python3
"""TASK31 item 1: a truly FULL disk.

The disk is exactly 2 MiB and disk.blood gives one slot half of it, at least
1 MiB, so one slot is 1 MiB. filldisk writes 1500 KiB, above the slot, and the
save must fail and be told: on the serial, and on the task bar while the
desktop is open. The pictures go to /tmp for the eye; the reset must bring the
last good tree back.
"""
import os, sys, time

from PIL import Image

import tenwindows as tw

fails = []

def bar(m, name):
    # the refused-save box stands above the task bar (rows 694-724), as
    # test/nomemline.py reads it; poll a few frames and keep the strip png
    got = False
    for _ in range(8):
        time.sleep(0.5)
        scr = tw.ppm(m.shot("/tmp/fulldisk-%s.ppm" % name))
        strip = scr[2][694:724, 200:620]
        if int((strip > 150).sum()) > 100: got = True
    Image.fromarray(scr[2][694:724, 0:1024]).save("/tmp/fulldisk-%s-bar.png" % name)
    return got

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

import subprocess

def machine():
    disk = "/tmp/fulldisk.img"
    with open(disk, "wb") as d: d.truncate(2 << 20)   # exactly 2 MiB, one 1 MiB slot
    plain = subprocess.Popen
    subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
    try: return tw.Machine("fd", extra=["-drive", "file=%s,format=raw,if=ide" % disk])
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
        limit = 2 << 20
        print("limit: %d bytes, one slot %d bytes" % (limit, limit // 2))
        m.say("echo hello > /a.txt", 0.6)          # a good tree, saved while there was room
        m.say("run filldisk /big1.bin 700", 8.0)
        m.say("run filldisk /big2.bin 700", 8.0)
        ls = m.lines()
        wrote = [l for l in ls if "filldisk: wrote" in l]
        print("used:", [l for l in wrote], "limit slot 1024 KiB")
        ok("full disk: 2x700 KiB is above the 1 MiB slot", len(wrote) == 2)
        ok("full disk: the refused save is told on the serial",
           any("would not take the files" in l for l in ls) or any("save failed" in l for l in ls))
        m.say("sync", 2.0)
        ls = m.lines()
        ok("full disk: sync tells too", any("would not take the files" in l for l in ls))

        m.say("apps programs", 0.3); m.say("desktop", 2.0); time.sleep(1.0)
        m.click(50, 747, 0.4); m.click(40, 464, 1.5); time.sleep(0.5)
        m.click(174, 120, 0.5)
        ok("full disk: Editor is told above the task bar", bar(m, "editor"))
        m.click(50, 747, 0.4); m.click(35, 441, 1.5); time.sleep(0.5)
        m.click(148, 99, 0.5)
        ok("full disk: Files is told above the task bar", bar(m, "files"))
        m.click(50, 747, 0.4); m.click(40, 609, 1.5); time.sleep(0.5)
        m.click(255, 177, 0.5)
        ok("full disk: Paint is told above the task bar", bar(m, "paint"))

        reset(m)
        ok("full disk: the last good tree survives a reset", cat(m, "/a.txt") == "hello")
    finally:
        m.kill()

if __name__ == "__main__":
    run()
    print("fulldisk:", "passed" if not fails else "FAILED " + ", ".join(fails))
    sys.exit(1 if fails else 0)