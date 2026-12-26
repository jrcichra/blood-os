#!/usr/bin/env python3
"""A seeded monkey at the BloodOS desktop.

Boots the kernel with a disk image of its own (fresh, so it is formatted),
opens the desktop and sends random but repeatable input (the seed) over the
monitor socket: keys, text, shortcuts, mouse moves, clicks, double clicks,
drags, wheel, opening and closing every app from the menu, moving, resizing,
minimising, maximising, dragging windows off the screen, many windows at once.
The actions are weighted so the monkey really gets into the apps.

Every 50 actions it checks the machine is still live: the `chaos` heartbeat
line keeps advancing (the clock moves) and the serial log holds no PANIC,
FAULT or "out of memory". On a halt it writes the seed, the number of the
action and the last 100 actions to a report, and shrinks the action list to
the shortest that still halts (delta debugging over the replay).

Usage: monkey.py --seed N --seconds T [--img PATH] [--log PATH] [--leaky]
                 [--kvm] [--replay FILE] [--report DIR] [--quiet]
"""
import argparse
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ---- the geometry the window manager uses (kernel/wm.blood), in pixels ----
SW, SH = 1024, 768
TASK_H = 36
AREA_H = SH - TASK_H
TITLE_H = 24
BTN = 16
GRIP = 14
MIN_W, MIN_H = 240, 140
MENU_W, MENU_ROW = 170, 24

# name, width, height, min width, min height, start x, start y, menu item
APPS = [
    ("Terminal", 620, 380, 320, 180, 48, 24, 0),
    ("Files", 440, 420, 300, 220, 560, 60, 1),
    ("Editor", 660, 440, 340, 220, 180, 180, 2),
    ("Browser", 720, 480, 400, 300, 120, 60, 3),
    ("About", 420, 260, 300, 200, 620, 320, 4),
    ("Mines", 680, 440, 420, 340, 170, 60, 5),
    ("Calculator", 300, 410, 240, 300, 600, 120, 6),
    ("Pictures", 560, 440, 280, 200, 600, 330, 7),
    ("Paint", 560, 520, 420, 300, 6, 20, 8),
    ("Settings", 420, 260, 360, 200, 40, 320, 9),
    ("System monitor", 440, 360, 380, 260, 560, 240, 10),
]
MENU = [a[0] for a in APPS] + ["Restart", "Power off"]

KEY_NAMES = {
    "\n": "ret", " ": "spc", "\t": "tab",
    "`": "grave", "-": "minus", "=": "equal", "[": "bracketleft",
    "]": "bracketright", "\\": "backslash", ";": "semicolon",
    "'": "quote", ",": "comma", ".": "dot", "/": "slash", ":": "colon",
}
for i, ch in enumerate("abcdefghijklmnopqrstuvwxyz"):
    KEY_NAMES[ch] = ch
for i, ch in enumerate("0123456789"):
    KEY_NAMES[ch] = ch
for i in range(1, 13):
    KEY_NAMES["f%d" % i] = "f%d" % i
for i, nm in enumerate(["up", "down", "left", "right"]):
    KEY_NAMES[nm] = nm

def type_str(m, s):
    """Types `s` through the monitor. QEMU has no colon key: it is shift +
    semicolon, and every other character is a plain key name."""
    for ch in s:
        if ch == ":":
            m.m("sendkey shift-semicolon 10")
        elif ch in KEY_NAMES:
            m.m("sendkey %s 5" % KEY_NAMES[ch])
        time.sleep(0.02)


WORDS = ["hello", "Blood", "x", "1234", "the quick brown fox", "aaaa",
         "test.txt", "/hello.html", "file:///pages/a.html", "calc", "42",
         "rm /a.txt", "ls", "cd /", "write /n.txt hi", "beep", "play tone.wav",
         "basic /snd.bas", "date", "mem", "clear", "echo ho", "cat /a.txt"]
# "out of memory: wanted" is the machine's own halt (boot/shim.c); a program that
# finds no room says "out of memory: the machine has no room left to grow" and
# ends alone, which is right
BAD = ["KERNEL FAULT", "PANIC", "out of memory: wanted", "System halted",
       "double fault", "triple fault"]
BAD_BYTES = [b.lower().encode() for b in BAD]


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Monitor:
    """One line at a time to the QEMU monitor on a unix socket."""

    def __init__(self, path, wait=8.0):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        t0 = time.time()
        while True:
            try:
                self.s.connect(path)
                break
            except OSError:
                if time.time() - t0 > wait:
                    raise
                time.sleep(0.1)
        self.s.settimeout(2.0)
        self.drain()

    def drain(self):
        out = b""
        try:
            while True:
                self.s.settimeout(0.03)
                b = self.s.recv(4096)
                if not b:
                    break
                out += b
        except socket.timeout:
            pass
        self.s.settimeout(2.0)
        return out

    def cmd(self, line):
        self.s.sendall((line + "\n").encode())
        return self.drain()


class Monkey:
    def __init__(self, seed, seconds, img, log, leaky=False, kvm=False, quiet=False,
                 heavy=False, port=0, mem=128):
        self.heavy = heavy
        self.port = port
        self.mem = mem
        self.seed = seed
        self.rng = random.Random(seed)
        self.seconds = seconds
        self.img = img
        self.log = log
        self.leaky = leaky
        self.kvm = kvm
        self.quiet = quiet
        self.px, self.py = SW // 2, SH // 2
        self.cur_cmds = []
        self.wins = []          # dicts: kind, x, y, w, h, min_w, min_h,
        self.opened = {}        # saved_rect, minimized, maximized
        self.menu_open = False
        self.self_off = False
        self.actions = []       # every action, for the report
        self.hb = []            # (ticks, free) from the heartbeat
        self.buf = bytearray()  # serial output
        self.dead = None
        self.q = None
        self.mon = None

    def say(self, *a):
        print(*a, flush=True)

    # ---- the model of the window manager, kept close enough to be useful ----
    def task_bw(self):
        n = len(self.wins)
        if n == 0:
            return 0
        avail = SW - 96 - 90 - 8 * n
        return clamp(avail // n, 20, 140)

    def task_rect(self, i):
        bw = self.task_bw()
        x = min(96 + i * (bw + 8), SW - 90 - bw)
        return (x, AREA_H + 4, bw, TASK_H - 8)

    def menu_item_point(self, i):
        mh = 13 * MENU_ROW + 12
        y0 = AREA_H - mh - 6
        return (4 + 6 + (MENU_W - 12) // 2, y0 + 6 + i * MENU_ROW + (MENU_ROW - 2) // 2)

    def open_rect(self, name):
        for a in APPS:
            if a[0] == name:
                _, w, h, mw, mh, bx, by, _ = a
                break
        n = len(self.wins) % 4
        ax, ay, aw, ah = bx + 28 * n, by + 22 * n, w, h
        rw = max(mw, aw)
        rh = max(mh, ah)
        rw = min(rw, SW)
        rh = min(rh, AREA_H)
        x = clamp(ax, 0, SW - rw)
        y = clamp(ay, 0, AREA_H - rh)
        return {"kind": name, "x": x, "y": y, "w": rw, "h": rh,
                "min_w": mw, "min_h": mh, "saved": None,
                "minimized": False, "maximized": False}

    def top_at(self, x, y):
        """The window under the pointer: the most recently touched one."""
        for w in reversed(self.wins):
            if w["minimized"]:
                continue
            if w["x"] <= x < w["x"] + w["w"] and w["y"] <= y < w["y"] + w["h"]:
                return w
        return None

    def title_point(self, w):
        return (w["x"] + w["w"] // 2, w["y"] + TITLE_H // 2)

    def btn_point(self, w, which):
        y = w["y"] + (TITLE_H - BTN) // 2 + BTN // 2
        x = w["x"] + w["w"] - BTN - 6 + BTN // 2
        if which == "min":
            x -= BTN + 4
        elif which == "max":
            x -= 2 * (BTN + 4)
        return (x, y)

    def grip_point(self, w):
        return (w["x"] + w["w"] - GRIP // 2, w["y"] + w["h"] - GRIP // 2)

    def close_win(self, w):
        if w in self.wins:
            self.wins.remove(w)

    # ---- monitor plumbing ----
    def boot(self):
        cmd = ["qemu-system-x86_64", "-m", str(self.mem), "-no-reboot", "-display", "none",
               "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
               "-serial", "stdio",
               "-monitor", "unix:%s,server,nowait" % self.sock,
               "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % self.img,
               "-accel", "kvm" if self.kvm else "tcg"]
        if self.kvm:
            cmd += ["-cpu", "host"]
        else:
            cmd += ["-cpu", "max"]
        self.errf = open(os.path.join("build", "monkey-%d.qerr" % self.seed), "w")
        if getattr(self, "net", False):
            cmd += ["-netdev", "user,id=net0", "-device", "e1000,netdev=net0"]
        self.q = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=self.errf)
        self.mon = Monitor(self.sock)
        # the first serial byte is eaten while the shell starts: wait for the
        # prompt before typing
        t0 = time.time()
        while time.time() - t0 < 20:
            self.pump(0.2)
            if b"> " in self.buf:
                break
        self.serial("chaos")
        time.sleep(0.2)
        self.serial("format")
        time.sleep(0.3)
        self.serial("YES")
        time.sleep(0.5)
        self.serial("desktop")
        time.sleep(1.5)

    def serial(self, line):
        try:
            self.q.stdin.write((line + "\r").encode())
            self.q.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    def pump(self, wait=0.0):
        import select
        t0 = time.time()
        b = b""
        while True:
            fd = self.q.stdout.fileno()
            r, _, _ = select.select([fd], [], [], 0.05)
            if r:
                b = self.q.stdout.read1(4096)
                if b:
                    self.buf.extend(b)
            if wait <= 0 or time.time() - t0 > wait:
                return b

    def m(self, line):
        self.cur_cmds.append(line)
        self.mon.cmd(line)

    # ---- one action ----
    def act_move(self):
        dx = self.rng.choice([-1, 1]) * self.rng.randint(8, 400)
        dy = self.rng.choice([-1, 1]) * self.rng.randint(8, 400)
        self.m("mouse_move %d %d" % (dx, dy))
        self.px = clamp(self.px + dx, 0, SW - 1)
        self.py = clamp(self.py + dy, 0, SH - 1)
        return "move %d %d -> %d,%d" % (dx, dy, self.px, self.py)

    def act_goto(self, x, y):
        dx, dy = clamp(x, 0, SW - 1) - self.px, clamp(y, 0, SH - 1) - self.py
        if dx or dy:
            self.m("mouse_move %d %d" % (dx, dy))
        self.px, self.py = clamp(x, 0, SW - 1), clamp(y, 0, SH - 1)

    def act_click(self, x, y, dbl=False):
        self.act_goto(x, y)
        if dbl:
            self.m("mouse_button 1")
            self.m("mouse_button 0")
            self.m("mouse_button 1")
            self.m("mouse_button 0")
        else:
            self.m("mouse_button 1")
            self.m("mouse_button 0")
        return "click %s at %d,%d" % ("double " if dbl else "", x, y)

    def act_drag(self, x1, y1, x2, y2, steps=5):
        self.act_goto(x1, y1)
        self.m("mouse_button 1")
        for i in range(1, steps + 1):
            x = x1 + (x2 - x1) * i // steps
            y = y1 + (y2 - y1) * i // steps
            dx, dy = clamp(x, 0, SW - 1) - self.px, clamp(y, 0, SH - 1) - self.py
            self.m("mouse_move %d %d" % (dx, dy))
            self.px, self.py = clamp(x, 0, SW - 1), clamp(y, 0, SH - 1)
        self.m("mouse_button 0")

    def act_wheel(self):
        dz = self.rng.choice([-3, -2, -1, 1, 2, 3])
        self.m("mouse_move 0 0 %d" % dz)
        return "wheel %d" % dz

    def act_key(self):
        k = self.rng.choice(["ret", "esc", "up", "down", "left", "right",
                             "spc", "tab", "f1", "f2", "f3", "f5", "f6",
                             "a", "b", "c", "x", "1", "2", "9", "0",
                             "minus", "equal", "comma", "dot", "slash"])
        # Escape toggles the menu on the machine: the model has to toggle too,
        # or it drifts, and a drifted model leaves the machine with the menu
        # open while a random move and Enter choose an entry nobody watched
        if k == "esc":
            self.menu_open = not self.menu_open
        self.m("sendkey %s 5" % k)
        return "key %s" % k

    def act_combo(self):
        c = self.rng.choice(["alt-f4", "alt-tab", "ctrl-c", "ctrl-v",
                             "alt-left", "alt-right", "shift-ret"])
        self.m("sendkey %s" % c)
        return "combo %s" % c

    def act_text(self):
        s = " ".join(self.rng.sample(WORDS, self.rng.randint(1, 4)))
        if self.rng.randint(0, 4) == 0:
            s = "".join(self.rng.choice("abcXYZ019 .-_/") for _ in range(120))
        for ch in s:
            if ch in KEY_NAMES:
                self.m("sendkey %s 5" % KEY_NAMES[ch])
        return "text %r" % s[:60]

    def act_menu(self, open_=True):
        self.act_goto(*self.menu_point())
        self.m("mouse_button 1")
        self.m("mouse_button 0")
        self.menu_open = open_
        return "menu %s" % ("open" if open_ else "closed")

    def menu_point(self):
        return (4 + 42, AREA_H + 4 + (TASK_H - 8) // 2)

    def act_app_open(self, name):
        idx = MENU.index(name)
        self.menu_open = False
        # the menu is opened by clicking its button: the keyboard path left
        # the model and the machine out of step, and an out-of-step menu with a
        # random Enter chooses Power off
        self.act_menu(True)
        self.act_goto(*self.menu_item_point(idx))
        self.m("mouse_button 1")
        self.m("mouse_button 0")
        self.menu_open = False
        w = self.open_rect(name)
        self.wins.append(w)
        return "open %s at %d,%d %dx%d" % (name, w["x"], w["y"], w["w"], w["h"])

    def act_app_action(self):
        if not self.wins:
            return self.act_app_open(self.rng.choice([a[0] for a in APPS]))
        w = self.rng.choice(self.wins)
        # the leaky mix closes far more than it opens, so a long run is a run
        # of opening and closing windows, not of piling them up
        what = self.rng.choice(["close", "close", "close", "min", "max", "task",
                                "dragoff", "snap", "resize", "title", "body"]) \
            if self.leaky else \
            self.rng.choice(["close", "min", "max", "task", "dragoff",
                             "snap", "resize", "title", "body"])
        if what == "close":
            self.m("sendkey alt-f4")
            self.close_win(w)
            return "alt-f4 closes %s" % w["kind"]
        if what == "min" and not w["maximized"]:
            self.act_goto(*self.btn_point(w, "min"))
            self.m("mouse_button 1")
            self.m("mouse_button 0")
            w["minimized"] = True
            return "minimise %s" % w["kind"]
        if what == "max":
            if w["maximized"]:
                r = w["saved"] or (0, 0, w["w"], w["h"])
                w["x"], w["y"], w["w"], w["h"] = r
                w["maximized"] = False
                w["saved"] = None
            else:
                w["saved"] = (w["x"], w["y"], w["w"], w["h"])
                w["x"], w["y"], w["w"], w["h"] = 0, 0, SW, AREA_H
                w["maximized"] = True
            self.act_goto(*self.btn_point(w, "max"))
            self.m("mouse_button 1")
            self.m("mouse_button 0")
            return "max toggle %s" % w["kind"]
        if what == "task":
            i = self.wins.index(w)
            tx, ty, tw, th = self.task_rect(i)
            self.act_goto(tx + tw // 2, ty + th // 2)
            self.m("mouse_button 1")
            self.m("mouse_button 0")
            if w["minimized"]:
                w["minimized"] = False
            return "taskbar click %s" % w["kind"]
        if what == "dragoff":
            x, y = self.title_point(w)
            self.act_drag(x, y, x - 900, y - 500)
            w["x"] = clamp(w["x"] - 900, -w["w"] + 12, SW - 12)
            w["y"] = clamp(w["y"] - 500, -w["h"] + 12, AREA_H - 12)
            return "drag off screen %s -> %d,%d" % (w["kind"], w["x"], w["y"])
        if what == "snap":
            x, y = self.title_point(w)
            side = self.rng.randint(0, 3)
            tx, ty = [(0, 0), (SW // 2, 0), (0, AREA_H), (SW // 2, AREA_H)][side]
            self.act_drag(x, y, tx + 4, ty + 4)
            w["x"], w["y"] = (0 if side in (0, 2) else SW // 2), (0 if side in (0, 1) else AREA_H // 2)
            w["w"], w["h"] = SW // 2, AREA_H // 2
            return "snap %s to %d,%d" % (w["kind"], w["x"], w["y"])
        if what == "resize":
            x, y = self.grip_point(w)
            dx, dy = self.rng.randint(-160, 200), self.rng.randint(-80, 160)
            self.act_drag(x, y, x + dx, y + dy, steps=4)
            w["w"] = clamp(w["w"] + dx, w["min_w"], SW - w["x"])
            w["h"] = clamp(w["h"] + dy, w["min_h"], AREA_H - w["y"])
            return "resize %s to %dx%d" % (w["kind"], w["w"], w["h"])
        if what == "title":
            x, y = self.title_point(w)
            dx, dy = self.rng.randint(-200, 200), self.rng.randint(-150, 150)
            self.act_drag(x, y, x + dx, y + dy, steps=4)
            w["x"] = clamp(w["x"] + dx, -w["w"] + 12, SW - 12)
            w["y"] = clamp(w["y"] + dy, -w["h"] + 12, AREA_H - 12)
            return "move %s to %d,%d" % (w["kind"], w["x"], w["y"])
        x, y = w["x"] + self.rng.randint(10, w["w"] - 10), w["y"] + self.rng.randint(TITLE_H + 4, w["h"] - 4)
        return self.act_click(x, y)

    def act_files(self):
        if not any(w["kind"] == "Files" for w in self.wins):
            return self.act_app_open("Files")
        w = [x for x in self.wins if x["kind"] == "Files"][0]
        what = self.rng.randint(0, 5)
        if what == 0:   # enter a row
            self.act_click(w["x"] + w["w"] // 2, w["y"] + 60 + self.rng.randint(0, 6) * 22)
            return "files: row click"
        if what == 1:   # the toolbar: new folder / rename / copy / move / delete
            self.act_click(w["x"] + 20 + self.rng.randint(0, 5) * 60, w["y"] + 34)
            return "files: toolbar click"
        if what == 2:
            self.act_text()
            self.m("sendkey ret 20")
            return "files: type and ret"
        if what == 3:
            self.m("sendkey del 20")
            self.m("sendkey y 20")
            return "files: delete question"
        if what == 4:
            self.act_click(w["x"] + w["w"] // 2, w["y"] + 60)
            self.m("sendkey ret 20")
            return "files: row and ret"
        return self.act_key()

    def act_browser(self):
        if not any(w["kind"] == "Browser" for w in self.wins):
            return self.act_app_open("Browser")
        w = [x for x in self.wins if x["kind"] == "Browser"][0]
        self.act_click(w["x"] + 60, w["y"] + 34)
        s = self.rng.choice(["file:///pages/a.html", "file:///pages/b.html",
                             "http://invalid/", "file:///nope"])
        if self.heavy and self.rng.randint(0, 1):
            # a heavy page of its own, served by the monkey itself
            s = "http://10.0.2.2:%d/hw%d.html" % (self.port, self.rng.randrange(5))
        type_str(self, s)
        self.m("sendkey ret 20")
        return "browser: %s" % s

    def act_terminal(self):
        if not any(w["kind"] == "Terminal" for w in self.wins):
            return self.act_app_open("Terminal")
        w = [x for x in self.wins if x["kind"] == "Terminal"][0]
        self.act_click(w["x"] + w["w"] // 2, w["y"] + w["h"] - 30)
        cmd = self.rng.choice(["ls", "cd /", "pwd", "cat /a.txt", "date",
                               "uptime", "mem", "cpu", "echo hi", "clear",
                               "write /a.txt hello", "rm /a.txt",
                               "mkdir /d", "basic /snd.bas", "beep",
                               "play tone.wav", "help", "run crash",
                               "run spin &", "ps", "kill 2"])
        if self.heavy and self.rng.randint(0, 1):
            # big files into the bag: fetched, read and edited through the
            # window, so the editor, the terminal and the downloads grow
            cmd = self.rng.choice(["get http://10.0.2.2:%d/big.txt /big.txt" % self.port,
                                   "cat /big.txt", "edit /big.txt", "ls /"])
        type_str(self, cmd)
        self.m("sendkey ret 20")
        return "terminal: %s" % cmd

    def pick(self):
        self.cur_cmds = []
        if self.menu_open:
            # the menu is up: choose one of the apps, or close it. Never
            # Restart or Power off, which would end the run instead of the
            # machine halting
            desc = self._pick_menu()
        else:
            desc = self._pick()
        return desc, list(self.cur_cmds)

    def _pick_menu(self):
        if self.rng.randint(0, 3) == 0:
            self.menu_open = False
            self.m("sendkey esc 20")
            return "menu closed by key"
        idx = self.rng.randrange(len(APPS))
        self.act_goto(*self.menu_item_point(idx))
        self.m("mouse_button 1")
        self.m("mouse_button 0")
        self.menu_open = False
        w = self.open_rect(APPS[idx][0])
        self.wins.append(w)
        return "open %s" % APPS[idx][0]

    def _pick(self):
        r = self.rng.random()
        fresh = [a[0] for a in APPS if a[0] not in self.opened]
        if self.leaky:
            if r < 0.45 and self.wins:
                return self.act_app_action()
            if r < 0.75:
                name = self.rng.choice([a[0] for a in APPS])
                self.opened[name] = 1
                return self.act_app_open(name)
            return self.rng.choice([self.act_move, self.act_click_any,
                                    self.act_key, self.act_wheel])()
        if fresh and r < 0.55:
            name = self.rng.choice(fresh)
            self.opened[name] = 1
            return self.act_app_open(name)
        table = [
            (0.16, self.act_move), (0.10, self.act_click_any),
            (0.05, self.act_dbl), (0.10, self.act_random_drag),
            (0.05, self.act_wheel), (0.10, self.act_key),
            (0.06, self.act_combo), (0.08, self.act_text),
            (0.10, self.act_app_action), (0.05, self.act_files),
            (0.04, self.act_browser), (0.05, self.act_terminal),
            (0.02, self.act_wait),
        ]
        u, acc = self.rng.random(), 0.0
        for w, f in table:
            acc += w
            if u < acc:
                return f()
        return self.act_move()

    def act_click_any(self):
        r = self.rng.random()
        if r < 0.3 and self.wins:
            w = self.rng.choice(self.wins)
            return self.act_click(*self.title_point(w))
        if r < 0.5 and self.wins:
            i = self.rng.randrange(len(self.wins))
            tx, ty, tw, th = self.task_rect(i)
            return self.act_click(tx + tw // 2, ty + th // 2)
        if r < 0.6:
            return self.act_menu(True)
        return self.act_click(self.rng.randint(0, SW - 1), self.rng.randint(0, AREA_H - 1))

    def act_dbl(self):
        return self.act_click(self.rng.randint(0, SW - 1), self.rng.randint(0, AREA_H - 1), dbl=True)

    def act_random_drag(self):
        if self.wins and self.rng.randint(0, 1):
            w = self.rng.choice(self.wins)
            if self.rng.randint(0, 1):
                x, y = self.title_point(w)
            else:
                x, y = self.grip_point(w)
            x2, y2 = x + self.rng.randint(-250, 250), y + self.rng.randint(-200, 200)
            self.act_drag(x, y, x2, y2, steps=4)
            return "drag window %s %d,%d -> %d,%d" % (w["kind"], x, y, x2, y2)
        x1, y1 = self.rng.randint(0, SW - 1), self.rng.randint(0, AREA_H - 1)
        x2, y2 = x1 + self.rng.randint(-300, 300), y1 + self.rng.randint(-300, 300)
        self.act_drag(x1, y1, x2, y2, steps=4)
        return "drag desktop %d,%d -> %d,%d" % (x1, y1, x2, y2)

    def act_wait(self):
        time.sleep(self.rng.choice([0.1, 0.3, 0.6]))
        return "wait"

    # ---- liveness ----
    def check_live(self, n):
        if self.q.poll() is not None:
            if self.went_off():
                self.self_off = True
                return False
            self.dead = "the machine exited by itself at action %d" % n
            return False
        low = bytes(self.buf).lower()
        for b in BAD_BYTES:
            if b in low:
                self.dead = "%r in the serial log at action %d" % (b, n)
                return False
        now = [(int(t), int(f)) for t, f in re.findall(rb"hb (\d+) free=(\d+)", bytes(self.buf))]
        if now != self.hb:
            self.hb = now
            if not now and b"chaos on" not in low:
                self.dead = "no chaos heartbeat at action %d" % n
                return False
        return True

    def went_off(self):
        """True when the machine exited cleanly after naming its own way out:
        the monkey reached the shutdown dialog, which is the monkey's doing and
        not a halt of the machine."""
        return self.q.poll() == 0 and b"go_now" in bytes(self.buf).lower()

    def last_hb(self):
        now = [(int(t), int(f)) for t, f in re.findall(rb"hb (\d+) free=(\d+)", bytes(self.buf))]
        return now

    # ---- the run ----
    def run(self):
        self.sock = os.path.join("build", "monkey-%d.sock" % self.seed)
        try:
            os.unlink(self.sock)
        except OSError:
            pass
        try:
            return self.run_inner()
        finally:
            # never leave a machine behind: an orphan holds the disk's lock
            # and the socket path, and the next run would find it refused
            try:
                self.q.send_signal(signal.SIGKILL)
                self.q.wait(timeout=5)
            except Exception:
                pass
            try:
                os.unlink(self.sock)
            except OSError:
                pass

    def run_inner(self):
        self.boot()
        n = 0
        t0 = time.time()
        last_hb_wall = time.time()
        while time.time() - t0 < self.seconds:
            n += 1
            try:
                self.actions.append(self.pick())
            except Exception as e:                      # a monkey action must not kill the monkey
                self.cur_cmds = []
                self.actions.append(("error %r" % e, []))
            self.pump(0.05)
            if n % 50 == 0:
                hb = self.last_hb()
                now = time.time()
                if hb:
                    last_hb_wall = now
                # a loaded host stretches wall time against virtual time, so
                # the grace is wide: four heartbeats without one is a hang
                elif now - last_hb_wall > 40:
                    self.dead = "the clock stopped at action %d" % n
                if self.dead or not self.check_live(n):
                    break
            if self.q.poll() is not None and not self.self_off:
                self.dead = "the machine exited at action %d" % n
                break
        self.pump(0.3)
        try:
            self.q.send_signal(signal.SIGKILL)
        except Exception:
            pass
        try:
            self.q.wait(timeout=5)
        except Exception:
            pass
        # the serial buffer, for the leak check and for faults
        with open(os.path.join("build", "monkey-%d.ser" % self.seed), "wb") as f:
            f.write(bytes(self.buf))
        self.say("monkey seed %d: %d actions, %s" %
                 (self.seed, n,
                  "HALTED: " + self.dead if self.dead else
                  ("ended early: the monkey powered off itself, not a halt"
                   if self.self_off else "alive")))
        if self.dead:
            self.report(n)
        return 1 if self.dead else 0

    def report(self, n):
        path = os.path.join("build", "monkey-%d.halt" % self.seed)
        with open(path, "w") as f:
            f.write("seed %d\nactions %d\nhalted: %s\nlast 100 actions:\n" % (self.seed, n, self.dead))
            for a in self.actions[-100:]:
                f.write("  %s\n" % a[0])
        with open(path + ".cmds", "w") as f:
            for _desc, cmds in self.actions:
                f.write(json.dumps({"d": _desc, "c": cmds}) + "\n")
            f.write("\nserial tail:\n")
            f.write(bytes(self.buf[-2000:]).decode("utf-8", "replace"))
        try:
            self.errf.close()
        except Exception:
            pass
        code = self.q.poll()
        with open(path, "a") as f:
            f.write("\nexit code %s\nstderr:\n" % code)
            try:
                f.write(open(self.errf.name).read()[-2000:])
            except Exception:
                pass
        self.say("report:", path)
        small = ddmin(self.actions, self)
        with open(path + ".small", "w") as f:
            f.write("seed %d\nshortest halting list, %d actions:\n" % (self.seed, len(small)))
            for a in small:
                f.write("  %s\n" % a[0])
        with open(path + ".small.cmds", "w") as f:
            for a in small:
                f.write(json.dumps({"d": a[0], "c": a[1]}) + "\n")
        self.say("shrunk to %d actions:" % len(small), path + ".small")


def ddmin(seq, mk):
    """Delta debugging: the shortest sub-list of actions that still halts."""
    import copy
    c = list(seq)
    n = 2
    budget = [25]

    def test(sub):
        if budget[0] <= 0:
            return False
        budget[0] -= 1
        m = copy.copy(mk)
        m.actions = []
        m.hb = []
        m.buf = bytearray()
        m.dead = None
        m.seed = mk.seed
        m.rng = random.Random(mk.seed)
        m.seconds = min(30, len(sub) * 0.4 + 10)
        m.quiet = True
        m.boot()
        try:
            for _desc, cmds in sub:
                for c in cmds:
                    m.m(c)
                    time.sleep(0.02)
        except Exception:
            pass        # a replayed action that kills the machine is the answer
        # a hang with interrupts off leaves the clock dead: give the heartbeat
        # its ten seconds and a little more
        t_end = time.time() + 14
        while time.time() < t_end:
            m.pump(0.5)
            if re.search(rb"hb \d+ free=", bytes(m.buf)):
                break
        m.pump(0.5)
        low = bytes(m.buf).lower()
        # a silent exit leaves no line in the log: watch the process, and a
        # hang with interrupts off never prints its heartbeat
        dead = ((any(b in low for b in BAD_BYTES) or m.q.poll() is not None
                 or not re.search(rb"hb \d+ free=", bytes(m.buf)))
                and not (m.q.poll() == 0 and b"go_now" in low))
        try:
            m.q.send_signal(signal.SIGKILL)
            m.q.wait(timeout=5)
        except Exception:
            pass
        try:
            os.unlink(m.sock)
        except OSError:
            pass
        return dead

    while len(c) > 1 and budget[0] > 0:
        k = len(c)
        found = False
        for i in range(n):
            chunk = c[i * k // n:(i + 1) * k // n]
            if chunk and test(chunk):
                c = chunk
                n = max(n - 1, 2)
                found = True
                break
        if not found:
            if n >= len(c):
                break
            n = min(n * 2, len(c))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=50.0)
    ap.add_argument("--img", default=None)
    ap.add_argument("--heavy", action="store_true")
    ap.add_argument("--mem", type=int, default=128)
    ap.add_argument("--log", default=None)
    ap.add_argument("--leaky", action="store_true")
    ap.add_argument("--kvm", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--replay", default=None, help="run the actions of a .cmds file")
    ap.add_argument("--reshrink", default=None, help="delta-debug a .cmds file into .small.cmds")
    a = ap.parse_args()

    def load_cmds(path):
        # the .cmds file carries the actions as json lines, then the serial
        # tail as plain text: stop where the json stops
        acts = []
        for l in open(path):
            if not l.strip():
                continue
            try:
                acts.append(json.loads(l))
            except ValueError:
                break
        return acts

    if a.reshrink:
        acts = [(d["d"], d["c"]) for d in load_cmds(a.reshrink)]
        seed = int(os.path.basename(a.reshrink).split("-")[1].split(".")[0])
        img = os.path.join("build", "monkey-%d.img" % seed)
        if not os.path.exists(img) or os.path.getsize(img) == 0:
            with open(img, "wb") as f:
                f.write(b"\x00" * (32 * 1024 * 1024))
        m = Monkey(seed, 60, img, os.path.join("build", "monkey-%d.log" % seed), quiet=True)
        m.sock = os.path.join("build", "monkey-%d.sock" % seed)
        small = ddmin(acts, m)
        path = os.path.join("build", "monkey-%d.halt" % seed)
        with open(path + ".small", "w") as f:
            f.write("seed %d\nshortest halting list, %d actions:\n" % (seed, len(small)))
            for a in small:
                f.write("  %s\n" % a[0])
        with open(path + ".small.cmds", "w") as f:
            for a in small:
                f.write(json.dumps({"d": a[0], "c": a[1]}) + "\n")
        sys.exit(0)
    if a.replay:
        acts = load_cmds(a.replay)
        m = Monkey(a.seed, a.seconds, os.path.join("build", "monkey-%d.img" % a.seed),
                   a.log, quiet=a.quiet)
        m.actions = [(x["d"], x["c"]) for x in acts]
        m.sock = os.path.join("build", "monkey-%d.sock" % a.seed)
        try:
            os.unlink(m.sock)
        except OSError:
            pass
        m.boot()
        for _d, cmds in m.actions:
            for c in cmds:
                m.m(c)
                time.sleep(0.05)
            m.pump(0.05)
        time.sleep(1.0)
        m.pump(0.5)
        low = bytes(m.buf).lower()
        dead = any(b in low for b in BAD_BYTES) or m.q.poll() is not None
        print("replay: %s (%d actions)" % ("HALTED" if dead else "alive", len(acts)))
        try:
            m.q.send_signal(signal.SIGKILL)
            m.q.wait(timeout=5)
        except Exception:
            pass
        sys.exit(1 if dead else 0)
    img = a.img or os.path.join("build", "monkey-%d.img" % a.seed)
    if not os.path.exists(img) or os.path.getsize(img) == 0:
        with open(img, "wb") as f:
            f.write(b"\x00" * (32 * 1024 * 1024))
    port = 0
    if a.heavy:
        # the monkey serves its own heavy files, on its own port
        import functools
        import http.server
        import threading
        port = 8962 + a.seed % 200
        handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                    directory=os.path.join(ROOT, "build"))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    m = Monkey(a.seed, a.seconds, img, a.log, leaky=a.leaky, kvm=a.kvm, quiet=a.quiet,
               heavy=a.heavy, port=port, mem=a.mem)
    sys.exit(m.run())


if __name__ == "__main__":
    main()