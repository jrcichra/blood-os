#!/usr/bin/env python3
"""TASK10 point 1: shows where the memory of one machine goes.

Boots the system on its own blank image in build/ (never the user's), with the
chaos heartbeat on, and pushes each app as far into memory as its own limits
let it: five browser windows on five heavy pages at once, Paint at its largest
with a storm of strokes, a Terminal asked for long output again and again, the
Editor fed a long text with an undo storm behind it, BASIC run in a window.
The caller serves build/ on port 8961 (python3 -m http.server 8961 --directory
build) and stops it afterwards.

For each scenario it prints the free heap before, the lowest it reached and
whether the machine halted. Usage: heavy.py [scenario ...]
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monkey as mk

HOST = "10.0.2.2:8961"
BAD = [b"panic", b"fault", b"out of memory"]


def free_of(m):
    return [int(f) for _, f in re.findall(rb"hb (\d+) free=(\d+)", bytes(m.buf))]


def type_str(m, s):
    mk.type_str(m, s)


def new_machine(tag):
    img = os.path.join(mk.ROOT, "build", "heavy-%s.img" % tag)
    if not os.path.exists(img) or os.path.getsize(img) == 0:
        with open(img, "wb") as f:
            f.write(b"\x00" * (32 * 1024 * 1024))
    log = os.path.join(mk.ROOT, "build", "heavy-%s.log" % tag)
    seed = 4242 + sum(ord(c) for c in tag)
    m = mk.Monkey(seed, 600, img, log, quiet=True)
    m.net = True
    m.sock = os.path.join("build", "heavy-%s.sock" % tag)
    try:
        os.unlink(m.sock)
    except OSError:
        pass
    m.boot()
    return m


def alive(m, why):
    if m.q is not None and m.q.poll() is not None:
        return "halted: the machine exited (%s)" % why
    low = bytes(m.buf).lower()
    for b in BAD:
        if b in low:
            return "halted: %s in the log (%s)" % (b.decode(), why)
    return ""


def watch(m, secs, why):
    t0 = time.time()
    while time.time() - t0 < secs:
        m.pump(0.2)
        if alive(m, why):
            return alive(m, why)
    return ""


def sc_browser5(m):
    for i in range(5):
        m.act_app_open("Browser")
        time.sleep(0.4)
        w = m.wins[-1]
        m.act_click(w["x"] + 300, w["y"] + 40)   # first click focuses the window
        time.sleep(0.2)
        m.act_click(w["x"] + 300, w["y"] + 40)   # second puts the caret in the field
        type_str(m, "http://%s/hw%d.html" % (HOST, i))
        m.m("sendkey ret 20")
        time.sleep(2.0)
        watch(m, 8.0, "browser window %d loading hw%d" % (i, i))
    return watch(m, 10.0, "five heavy pages in five windows")


def sc_paint(m):
    m.act_app_open("Paint")
    time.sleep(0.5)
    w = m.wins[-1]
    m.act_click(*m.btn_point(w, "max"))
    time.sleep(0.5)
    for i in range(120):
        x1 = w["x"] + 30 + (i * 37) % (w["w"] - 80)
        y1 = w["y"] + 60 + (i * 53) % (w["h"] - 120)
        m.act_drag(x1, y1, x1 + 60, y1 + 40, steps=3)
        if i % 30 == 0:
            if watch(m, 1.0, "paint stroke %d" % i):
                return alive(m, "paint strokes")
    return watch(m, 4.0, "paint at its largest with 120 strokes")


def sc_terminal(m):
    m.act_app_open("Terminal")
    time.sleep(0.5)
    w = m.wins[-1]
    m.act_click(w["x"] + w["w"] // 2, w["y"] + w["h"] - 30)
    for i in range(25):
        type_str(m, "ls /demo")
        m.m("sendkey ret 20")
        m.pump(0.1)
        type_str(m, "cat /demo/primes.bas")
        m.m("sendkey ret 20")
        m.pump(0.1)
    return watch(m, 4.0, "a terminal asked for long output 50 times")


def sc_editor(m):
    m.act_app_open("Editor")
    time.sleep(0.5)
    w = m.wins[-1]
    m.act_click(w["x"] + w["w"] // 2, w["y"] + w["h"] // 2)
    txt = "the quick brown fox jumps over the lazy dog " * 60
    type_str(m, txt)
    for i in range(40):
        m.m("sendkey ctrl-z 5")
        m.m("sendkey ctrl-y 5")
    return watch(m, 4.0, "the editor fed a long text and an undo storm")


def sc_basic(m):
    m.act_app_open("Terminal")
    time.sleep(0.5)
    w = m.wins[-1]
    m.act_click(w["x"] + w["w"] // 2, w["y"] + w["h"] - 30)
    type_str(m, "basic /demo/primes.bas")
    m.m("sendkey ret 20")
    watch(m, 3.0, "basic running in a window")
    for i in range(6):
        type_str(m, "basic /demo/primes.bas")
        m.m("sendkey ret 20")
        m.pump(0.2)
    return watch(m, 3.0, "basic run again and again")


def sc_browser5anim(m):
    for i in range(5):
        m.act_app_open("Browser")
        time.sleep(0.4)
        w = m.wins[-1]
        m.act_click(w["x"] + 300, w["y"] + 40)
        time.sleep(0.2)
        m.act_click(w["x"] + 300, w["y"] + 40)
        type_str(m, "http://%s/hw1.html" % HOST)
        m.m("sendkey ret 20")
        time.sleep(2.0)
        watch(m, 8.0, "browser window %d loading hw1" % i)
    return watch(m, 12.0, "five windows of animating big.gif")


SCEN = {"browser5anim": sc_browser5anim, "browser5": sc_browser5, "paint": sc_paint, "terminal": sc_terminal,
        "editor": sc_editor, "basic": sc_basic}


def main():
    names = sys.argv[1:] or list(SCEN)
    for name in names:
        m = new_machine(name)
        m.buf = bytearray()
        base = free_of(m)
        why = SCEN[name](m)
        with open(os.path.join(mk.ROOT, "build", "heavy-%s.ser" % name), "wb") as f:
            f.write(bytes(m.buf))
        series = free_of(m)
        low = min(series) if series else 0
        print("%-9s free before %s KiB, lowest %d KiB: %s" %
              (name, base[-1] if base else "?", low, why or "alive"), flush=True)
        try:
            m.q.send_signal(mk.signal.SIGKILL)
            m.q.wait(timeout=5)
        except Exception:
            pass
        try:
            os.unlink(m.sock)
        except OSError:
            pass


if __name__ == "__main__":
    main()