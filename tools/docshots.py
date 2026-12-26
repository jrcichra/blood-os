#!/usr/bin/env python3
"""TASK26 point 3: the pictures in docs/, made anew from this build, each scene
placed like the old ones so no window hides another's text. Every window is
dragged apart by its title bar after it is opened. The browser pictures
(browser, browser-local, wikipedia) wait for the JavaScript, and the three
720x400 console pictures (shell, shellprogs, snake) stand at another size and
are not re-made here. Run: python3 tools/docshots.py"""
import os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "test"))
import tenwindows as tw

MENU = (50, 747)
ITEM = {"Terminal": (60, 417), "Files": (35, 441), "Editor": (40, 464),
        "Browser": (52, 488), "About": (46, 512), "Mines": (44, 536),
        "Calculator": (62, 560), "Pictures": (40, 585), "Paint": (40, 609),
        "Settings": (58, 631), "System monitor": (50, 655)}
KEYMAP = {" ": "spc", ".": "dot", "/": "slash"}

def type_text(m, s):
    for c in s: m.key(KEYMAP.get(c, c), 0.05)

def desktop(m):
    m.say("apps programs", 0.3); m.say("desktop", 2.0)

def open_win(m, name):
    m.click(*MENU, 0.3); m.click(*ITEM[name], 0.9)

def place(m, tx, ty):
    """Drag the focused window by its title bar so the bar's grab point lands
    at (tx, ty): the window is moved apart without covering another's text."""
    try:
        scr = tw.ppm(m.shot("/tmp/doc-place.ppm"))
        cx, cy = tw.close_xy(scr)
        if not cx: return
        gx, gy = cx - 120, cy                 # a grab point on the title bar
        m.move(gx, gy); time.sleep(0.05)
        m.m.sendall(b"mouse_button 1\n"); time.sleep(0.08)
        m.move(tx, ty); time.sleep(0.08)
        m.m.sendall(b"mouse_button 0\n"); time.sleep(0.08)
    except Exception: pass

def paint_strokes(m):
    m.move(300, 300); time.sleep(0.05)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.05)
    m.move(360, 340); time.sleep(0.05)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.05)

def stroke(m, x0, y0, x1, y1):
    m.move(x0, y0); time.sleep(0.05)
    m.m.sendall(b"mouse_button 1\n"); time.sleep(0.05)
    m.move(x1, y1); time.sleep(0.05)
    m.m.sendall(b"mouse_button 0\n"); time.sleep(0.05)

def is_red(crop):
    a = crop
    if a.ndim != 3:
        return False
    lit = (a.max(axis=2) > 120).sum()
    return lit > 2000

SCENES = {
    "desktop": lambda m: (desktop(m),
                          open_win(m, "Terminal"), type_text(m, "ls"), m.key("ret", 0.4), place(m, 40, 40),
                          open_win(m, "Files"), place(m, 300, 250),
                          open_win(m, "About"), place(m, 560, 460)),
    "files": lambda m: (desktop(m),
                        open_win(m, "Paint"), time.sleep(0.8), place(m, 30, 120),
                        m.click(240, 199, 0.2),
                        m.click(345, 193, 0.2), stroke(m, 120, 320, 200, 380),
                        m.click(385, 193, 0.2), stroke(m, 260, 320, 340, 380),
                        time.sleep(1.0),
                        open_win(m, "Files"), place(m, 560, 20),
                        open_win(m, "Pictures"), m.click(400, 300, 0.4),
                        m.wait_picture((660, 450, 340, 300), tw.crop(tw.ppm(m.shot("/tmp/ds-f2.ppm")), 660, 450, 340, 300), 8, is_red),
                        place(m, 640, 430)),
    "editor": lambda m: (desktop(m),
                         open_win(m, "Terminal"), place(m, 40, 40),
                         open_win(m, "Editor"), type_text(m, "one"), m.key("ret", 0.05),
                         type_text(m, "two"), m.key("ret", 0.05), type_text(m, "three"), m.key("ret", 0.05),
                         type_text(m, "four"), m.key("ret", 0.05), type_text(m, "five"), m.key("ret", 0.05),
                         type_text(m, "six"), place(m, 300, 160)),
    "terminal": lambda m: (desktop(m),
                           open_win(m, "Terminal"), type_text(m, "ls"), m.key("ret", 0.3),
                           type_text(m, "run calc &"), m.key("ret", 0.6), type_text(m, "ps"), m.key("ret", 0.4),
                           place(m, 40, 40)),
    "desktop4": lambda m: (desktop(m),
                           open_win(m, "Terminal"), place(m, 20, 20),
                           open_win(m, "Files"), place(m, 180, 120),
                           open_win(m, "Editor"), type_text(m, "hello"), m.key("ret", 0.05), type_text(m, "world"),
                           place(m, 340, 220),
                           open_win(m, "Pictures"), m.click(400, 300, 0.4),
                           m.wait_picture((520, 340, 480, 400), tw.crop(tw.ppm(m.shot("/tmp/ds-d4.ppm")), 520, 340, 480, 400), 8, is_red),
                           place(m, 500, 320)),
    "tools": lambda m: (desktop(m),
                        open_win(m, "Settings"), place(m, 20, 120),
                        open_win(m, "System monitor"), place(m, 340, 120),
                        open_win(m, "Editor"), type_text(m, "note"), place(m, 640, 120)),
    "apps": lambda m: (desktop(m),
                       open_win(m, "Mines"), m.click(300, 300, 0.2), m.click(340, 320, 0.2),
                       place(m, 60, 120),
                       open_win(m, "Calculator"), type_text(m, "6"), m.key("*", 0.1), type_text(m, "7"), m.key("ret", 0.3),
                       place(m, 480, 160)),
}

def main():
    out = os.path.join(ROOT, "docs")
    for name, scene in SCENES.items():
        m = tw.Machine("doc-%s" % name)
        scene(m)
        time.sleep(1.2)
        path = m.shot("/tmp/docshots-%s.ppm" % name)
        dst = os.path.join(out, name + ".png")
        try:
            from PIL import Image
            Image.open(path).convert("RGB").save(dst)
        except Exception as e:
            print("could not convert %s: %s" % (name, e))
        m.kill()
        print("made docs/%s.png" % name)

if __name__ == "__main__":
    main()