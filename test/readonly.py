#!/usr/bin/env python3
"""TASK31 item 2: a READ-ONLY disk.

QEMU refuses readonly on IDE disks, so writes are made to fail with blkdebug
inject-error on write_aio (errno 5). The disk is first booted plainly so the
good tree is on it; then booted with the blkdebug drive so every write is
refused. The same checks as the full disk: told on the serial, and the last
good tree survives a reset.
"""
import os, sys, time

from PIL import Image

import tenwindows as tw

fails = []

def ok(name, cond):
    print(("ok  " if cond else "FAILED ") + name)
    if not cond: fails.append(name)

def bar(m, name):
    got = False
    for _ in range(8):
        time.sleep(0.5)
        scr = tw.ppm(m.shot("/tmp/readonly-%s.ppm" % name))
        strip = scr[2][694:724, 200:620]
        if int((strip > 150).sum()) > 100: got = True
    Image.fromarray(scr[2][694:724, 0:1024]).save("/tmp/readonly-%s-bar.png" % name)
    return got

import subprocess

DISK = "/tmp/ro.img"
BLK = ["-drive",
       "driver=blkdebug,image.driver=raw,image.file.driver=file,image.file.filename=%s,"
       "inject-error.0.event=write_aio,inject-error.0.errno=5,inject-error.0.once=off,if=ide" % DISK]

def machine(extra):
    plain = subprocess.Popen
    subprocess.Popen = lambda a, **k: plain([x for x in a if x != "-no-reboot"], **k)
    try: return tw.Machine("ro", extra=extra)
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
    with open(DISK, "wb") as d: d.truncate(2 << 20)
    m = machine(["-drive", "file=%s,format=raw,if=ide" % DISK])
    m.say("echo hello > /a.txt", 0.6)          # a good tree, written while writable
    m.kill()

    m = machine(BLK)
    try:
        ok("read-only: the good tree is read back", cat(m, "/a.txt") == "hello")
        m.say("run filldisk /big1.bin 700", 8.0)
        m.say("run filldisk /big2.bin 700", 8.0)
        ls = m.lines()
        ok("read-only: the refused save is told on the serial",
           any("would not take the files" in l for l in ls) or any("save failed" in l for l in ls))
        m.say("sync", 2.0)
        ok("read-only: sync tells too",
           any("would not take the files" in l for l in m.lines()))
        m.say("apps programs", 0.3); m.say("desktop", 2.0); time.sleep(1.0)
        m.click(50, 747, 0.4); m.click(40, 464, 1.5); time.sleep(0.5)
        m.click(174, 120, 0.5)
        ok("read-only: Editor is told above the task bar", bar(m, "editor"))
        m.click(50, 747, 0.4); m.click(35, 441, 1.5); time.sleep(0.5)
        m.click(148, 99, 0.5)
        ok("read-only: Files is told above the task bar", bar(m, "files"))
        m.click(50, 747, 0.4); m.click(40, 609, 1.5); time.sleep(0.5)
        m.click(255, 177, 0.5)
        ok("read-only: Paint is told above the task bar", bar(m, "paint"))
        reset(m)
        ok("read-only: the last good tree survives a reset", cat(m, "/a.txt") == "hello")
    finally:
        m.kill()

if __name__ == "__main__":
    run()
    print("readonly:", "passed" if not fails else "FAILED " + ", ".join(fails))
    sys.exit(1 if fails else 0)