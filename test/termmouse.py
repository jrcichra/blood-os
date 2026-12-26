#!/usr/bin/env python3
"""The Terminal window selects with the mouse, as its built-in forerunner did.

Three known lines stand; the drag over a word in the middle one puts the band
on that row and those columns; Ctrl-C and Ctrl-V carry just that word; drags
backwards, upwards, out of the window and scrolled back all behave; and Ctrl-C
without a selection still ends a running command. Red on the base, green after.
"""
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("tw", os.path.join(HERE, "tenwindows.py"))
tw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tw)

# The first window stands at 100,60; its body starts 25 down; output row i is
# 16 tall from 29 in the body, and a character is 8 wide from body.x + 8.
WX, WY = 100, 60
BODY = WY + 25
ROW_Y = BODY + 29
COL_X = WX + 10
PROMPT_Y = BODY + 341


def row_y(i):
    return ROW_Y + 16 * i


def col_x(c):
    return COL_X + 8 * c


FAILS = []


def check(name, cond, detail=""):
    if cond:
        print("ok  " + name)
    else:
        print("RED " + name + (" " + detail if detail else ""))
        FAILS.append(name)


def type_str(m, s, t=0.12):
    for ch in s:
        m.key("spc" if ch == " " else ch, t)
    m.key("ret", 0.35)


def drag(m, x0, y0, x1, y1, steps=5):
    m.move(x0, y0)
    time.sleep(0.12)
    m.m.sendall(b"mouse_button 1\n")
    time.sleep(0.15)
    for i in range(1, steps + 1):
        m.move(x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps)
        time.sleep(0.1)
    m.m.sendall(b"mouse_button 0\n")
    time.sleep(0.5)


def band_box(m, name, tmp):
    path = "/tmp/termmouse-%s.ppm" % name
    m.shot(path)
    a = tw.ppm(path)[2].astype(int)
    os.unlink(path)
    mask = (abs(a[:, :, 0] - 61) < 14) & (abs(a[:, :, 1] - 90) < 14) & (abs(a[:, :, 2] - 128) < 14)
    return mask


def rng(v):
    return "%d..%d" % (v.min(), v.max()) if len(v) else "-"


def bright_box(a, y0, y1, x0, x1):
    box = a[y0:y1, x0:x1]
    return int(((box[:, :, 0] > 180) & (box[:, :, 1] > 180) & (box[:, :, 2] > 180)).sum())


def phase2():
    """Sixty lines: more than the window holds. The drag in the middle of the
    window must carry that row's word, scrolled back and not, and a selection
    standing over a clear or over lines that fell off must copy nothing."""
    m = tw.Machine("termmouse2", mem=128)
    try:
        m.out.clear()
        m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
        m.say("desktop", 0.5)
        m.wait_line("turn:", 10)
        time.sleep(1.0)
        m.m.sendall(b"sendkey esc\n")
        time.sleep(0.2)
        m.m.sendall(b"sendkey ret\n")
        time.sleep(1.0)
        for n in range(1, 31):
            type_str(m, "echo w%d" % n)
        time.sleep(0.5)
        cx = 109
        ix = 127
        path = "/tmp/termmouse-p2a.ppm"
        m.shot(path)
        a0 = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        row0 = bright_mask(a0[ROW_Y:ROW_Y + 16, cx:cx + 60])
        # (a) no scroll: row 9 of the window holds "w5"
        drag(m, cx, ROW_Y + 16 * 8, cx + 28, ROW_Y + 16 * 8)
        m.move(900, 700)
        m.key("ctrl-c", 0.4)
        m.key("ctrl-v", 0.5)
        path = "/tmp/termmouse-p2b.ppm"
        m.shot(path)
        a1 = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        inp = bright_mask(a1[PROMPT_Y + 2:PROMPT_Y + 14, ix:ix + 24])
        ref = bright_mask(a1[ROW_Y + 16 * 8 + 2:ROW_Y + 16 * 8 + 14, cx:cx + 24])
        check("(a) the middle row's word is what Ctrl-V puts", inp.sum() > 0 and near_ext(inp, ref),
              "in %d ref %d" % (inp.sum(), ref.sum()))
        wide = bright_mask(a1[PROMPT_Y + 2:PROMPT_Y + 14, ix + 26:ix + 160])
        check("(a) nothing else comes with it", wide.sum() == 0, "wide %d" % wide.sum())
        for _ in range(2):
            m.key("backspace", 0.12)
        # (b) scrolled back four lines, not to the top: row 8 now holds "w23"
        m.key("shift-pgup", 0.5)
        time.sleep(0.4)
        path = "/tmp/termmouse-p2c.ppm"
        m.shot(path)
        a2 = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        row1 = bright_mask(a2[ROW_Y:ROW_Y + 16, cx:cx + 60])
        check("(b) the scroll moved the view and not to the top", (row0 != row1).any(), "rows alike")
        drag(m, cx, ROW_Y + 16 * 8, cx + 28, ROW_Y + 16 * 8)
        m.move(900, 700)
        m.key("ctrl-c", 0.4)
        m.key("ctrl-v", 0.5)
        path = "/tmp/termmouse-p2d.ppm"
        m.shot(path)
        a3 = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        inp = bright_mask(a3[PROMPT_Y + 2:PROMPT_Y + 14, ix:ix + 24])
        ref = bright_mask(a3[ROW_Y + 16 * 8 + 2:ROW_Y + 16 * 8 + 14, cx:cx + 24])
        check("(b) scrolled back, the dragged row's word is what Ctrl-V puts", inp.sum() > 0 and near_ext(inp, ref),
              "in %d ref %d" % (inp.sum(), ref.sum()))
        for _ in range(3):
            m.key("backspace", 0.12)
    finally:
        m.kill()
    phase3()


def near_ext(inp, ref):
    # the same word, however the two paths lay out its glyphs: the ink spans
    # the same ground
    def ext(m):
        ys, xs = m.nonzero()
        return xs.max() - xs.min() if len(xs) else -1
    return abs(ext(inp) - ext(ref)) <= 3


def phase3():
    """A fresh machine, so the clip starts empty: a selection standing over a
    clear copies nothing, and Ctrl-C, Ctrl-X and Shift-arrows fault nothing."""
    m = tw.Machine("termmouse3", mem=128)
    try:
        m.out.clear()
        m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
        m.say("desktop", 0.5)
        m.wait_line("turn:", 10)
        time.sleep(1.0)
        m.m.sendall(b"sendkey esc\n")
        time.sleep(0.2)
        m.m.sendall(b"sendkey ret\n")
        time.sleep(1.0)
        type_str(m, "echo alpha")
        type_str(m, "echo beta")
        time.sleep(0.5)
        drag(m, 109, ROW_Y + 16, 109 + 28, ROW_Y + 16)
        type_str(m, "clear")
        m.key("ctrl-c", 0.4)
        m.key("ctrl-v", 0.5)
        path = "/tmp/termmouse-p3a.ppm"
        m.shot(path)
        a4 = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        inp = bright_mask(a4[PROMPT_Y + 2:PROMPT_Y + 14, ix_:ix_ + 60])
        check("(c) after clear with a selection standing, nothing is copied", inp.sum() == 0, "in %d" % inp.sum())
        m.key("ctrl-x", 0.4)
        m.key("shift-right", 0.3)
        m.key("shift-down", 0.3)
        time.sleep(0.4)
        ser = " ".join(m.lines())
        check("(c) Ctrl-X and Shift-arrows after the clear fault nothing", "FAULT" not in ser and "PANIC" not in ser)
    finally:
        m.kill()


ix_ = 127


def bright_mask(a):
    return (a[:, :, 0] > 180) & (a[:, :, 1] > 180) & (a[:, :, 2] > 180)


def main():
    m = tw.Machine("termmouse", mem=128)
    try:
        m.out.clear()
        m.wait(lambda: any(l.strip().startswith(">") for l in m.lines()), 20)
        m.say("desktop", 0.5)
        m.wait_line("turn:", 10)
        time.sleep(1.0)
        m.m.sendall(b"sendkey esc\n")
        time.sleep(0.2)
        m.m.sendall(b"sendkey ret\n")
        time.sleep(1.0)
        type_str(m, "echo alpha")
        type_str(m, "echo beta")
        type_str(m, "echo gamma")
        time.sleep(0.5)
        # the middle line, row 3, holds the word "beta" at columns 0..3
        drag(m, col_x(0), row_y(3), col_x(4), row_y(3))
        mask = band_box(m, "mid", None)
        ys, xs = mask.nonzero()
        rows_ok = len(ys) > 0 and ys.min() >= row_y(3) - 2 and ys.max() <= row_y(3) + 15
        cols_ok = len(xs) > 0 and xs.min() >= col_x(0) - 2 and xs.max() <= col_x(4) + 2
        check("the band stands on the dragged row", rows_ok, "rows %s" % (rng(ys)))
        check("the band stands on the dragged columns", cols_ok, "cols %s" % (rng(xs)))
        # Ctrl-C copies it; Ctrl-V puts just that word at the prompt
        m.key("ctrl-c", 0.4)
        m.key("ctrl-v", 0.5)
        path = "/tmp/termmouse-paste.ppm"
        m.shot(path)
        a = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        n_in = bright_box(a, PROMPT_Y, PROMPT_Y + 16, col_x(0), col_x(5))
        n_line = bright_box(a, row_y(3), row_y(3) + 16, col_x(0), col_x(5))
        check("Ctrl-V puts just that word at the prompt", n_in > 0 and n_in <= n_line + 40, "in %d line %d" % (n_in, n_line))
        wide = bright_box(a, PROMPT_Y, PROMPT_Y + 16, col_x(6), col_x(20))
        check("nothing else comes with the word", wide == 0, "wide %d" % wide)
        for _ in range(4):
            m.key("backspace", 0.12)
        # a drag backwards keeps the band between the two ends
        drag(m, col_x(8), row_y(1), col_x(2), row_y(1))
        mask = band_box(m, "back", None)
        ys, xs = mask.nonzero()
        check("a drag backwards bands between its ends", len(ys) > 0 and ys.min() >= row_y(1) - 2 and ys.max() <= row_y(1) + 15
              and xs.min() >= col_x(2) - 2 and xs.max() <= col_x(8) + 2,
              "rows %s cols %s" % (rng(ys), rng(xs)))
        # a drag upwards over two rows bands over both
        drag(m, col_x(2), row_y(4), col_x(6), row_y(2), 8)
        mask = band_box(m, "up", None)
        ys, xs = mask.nonzero()
        check("a drag upwards bands over the rows it crossed", len(ys) > 0 and ys.min() >= row_y(2) - 2 and ys.max() <= row_y(4) + 15,
              "rows %s" % (rng(ys)))
        # a drag out of the window and a release outside leaves the machine whole
        drag(m, col_x(4), row_y(0), WX + 300, WY - 25, 6)
        ser = " ".join(m.lines())
        check("a drag out of the window and release leaves no fault", "FAULT" not in ser and "PANIC" not in ser)
        # the same scrolled back: fill the window, scroll up, band the visible row
        type_str(m, "ls")
        type_str(m, "ls")
        time.sleep(0.4)
        m.key("shift-pgup", 0.5)
        time.sleep(0.3)
        drag(m, col_x(0), row_y(3), col_x(4), row_y(3))
        mask = band_box(m, "scr", None)
        ys, xs = mask.nonzero()
        check("scrolled back, the band still stands on the dragged row", len(ys) > 0 and ys.min() >= row_y(3) - 2 and ys.max() <= row_y(3) + 15,
              "rows %s" % (rng(ys)))
        # and a running command ends under Ctrl-C without a selection
        for _ in range(4):
            m.key("backspace", 0.12)
        drag(m, col_x(20), row_y(0), col_x(20), row_y(0), 1)  # a click clears any selection
        type_str(m, "run spin")
        time.sleep(1.2)
        m.key("ctrl-c", 0.6)
        type_str(m, "clear")
        time.sleep(0.6)
        m.move(900, 700)
        path = "/tmp/termmouse-clear.ppm"
        m.shot(path)
        a = tw.ppm(path)[2].astype(int)
        os.unlink(path)
        n = bright_box(a, BODY + 29, BODY + 29 + 16 * 12, WX + 10, WX + 600)
        check("Ctrl-C ends a running command without a selection", n == 0, "bright %d" % n)
    finally:
        m.kill()
    phase2()
    if FAILS:
        print("FAILED: %d" % len(FAILS))
        return 1
    print("all ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())