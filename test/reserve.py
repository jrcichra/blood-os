#!/usr/bin/env python3
"""Measures the reserve the desktop itself needs (TASK10 point 2).

Boots with the chaos heartbeat on and records the free heap while idle, then
runs three storms: a Terminal writing files over and over (the file system's
save buffers), the menu left open, and a dialog left open. The reserve is what
the storms took off the idle heap, plus a margin: that much has to stay free
for the desktop itself so a menu, a dialog and saving a file always work.

Usage: reserve.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monkey as mk


def hbs(m):
    return [int(f) for _, f in re.findall(rb"hb (\d+) free=(\d+)", bytes(m.buf))]


def main():
    img = os.path.join(mk.ROOT, "build", "reserve.img")
    if not os.path.exists(img) or os.path.getsize(img) == 0:
        with open(img, "wb") as f:
            f.write(b"\x00" * (32 * 1024 * 1024))
    m = mk.Monkey(31337, 600, img, os.path.join(mk.ROOT, "build", "reserve.log"),
                  quiet=True)
    m.sock = os.path.join("build", "reserve.sock")
    try:
        os.unlink(m.sock)
    except OSError:
        pass
    m.boot()
    time.sleep(0.5)
    m.buf = bytearray()
    # idle: the heap as it stands with nothing open
    t0 = time.time()
    while time.time() - t0 < 14:
        m.pump(0.2)
    idle = hbs(m)
    base = min(idle) if idle else 0
    m.buf = bytearray()
    # storm 1: a Terminal writing files, so the save buffers are live
    m.act_app_open("Terminal")
    time.sleep(0.5)
    w = m.wins[-1]
    m.act_click(w["x"] + w["w"] // 2, w["y"] + w["h"] - 30)
    t0 = time.time()
    while time.time() - t0 < 20:
        mk.type_str(m, "write /n.txt hello world hello world")
        m.m("sendkey ret 20")
        m.pump(0.02)
    # storm 2: the menu left open
    m.m("sendkey esc 20")
    t0 = time.time()
    while time.time() - t0 < 20:
        m.pump(0.2)
    # storm 3: a dialog left open, over the menu's last entry
    m.act_goto(*m.menu_item_point(12))
    time.sleep(0.5)
    t0 = time.time()
    while time.time() - t0 < 20:
        m.pump(0.2)
    storm = hbs(m)
    low = min(storm) if storm else 0
    try:
        m.q.send_signal(mk.signal.SIGKILL)
        m.q.wait(timeout=5)
    except Exception:
        pass
    print("idle %d KiB, storm low %d KiB, taken %d KiB" % (base, low, base - low))
    print("reserve with a 1 MiB margin: %d bytes" % ((base - low + 1048576) & ~15))


if __name__ == "__main__":
    main()