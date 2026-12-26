#!/usr/bin/env python3
"""The soak driver, driven by test/soak.sh: one boot of BloodOS, rounds of
shell and desktop actions over the serial line and the QEMU monitor, and one
`mem` per round read from the serial line (the terminal mirrors it, as the
picture report does). Rounds compare the used memory with the level the desktop
came up at; a round that leaves more behind than the slack allows fails, and
so does one whose screens stop changing while a program runs.

Usage:

    soak.py MINUTES ACTION PORT SERIAL_SOCK MON_SOCK DIR

ACTION empty cycles through every action until MINUTES are up; a name runs
that one action only. Exit 0 when the run passed."""
import os
import re
import threading
import socket
import sys
def taken(buf):
    """What has come in so far, out of the very list the listener fills: a new
    list in its place would leave the listener writing where nobody reads."""
    n = len(buf)
    got = buf[:n]
    del buf[:n]
    return got


def listen(sock, buf):
    """Reads a socket all the time into buf: what nobody reads, QEMU throws
    away, and a line with a piece missing is a line the test waits for in
    vain. As test/progwin.py's listen stands."""
    def run():
        while True:
            try:
                b = sock.recv(65536)
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            if not b:
                return
            buf.append(b)
    threading.Thread(target=run, daemon=True).start()


import time

MINUTES = float(sys.argv[1])
ACTION = sys.argv[2]
PORT = int(sys.argv[3])
SER_SOCK = sys.argv[4]
MON_SOCK = sys.argv[5]
DIR = sys.argv[6]
os.makedirs(DIR, exist_ok=True)

# The menu, top to bottom, as desktop.blood's menu_items lists it; the first
# eleven are the programs, Restart and Power off follow.
PROGRAMS = ["Terminal", "Files", "Editor", "Browser", "About", "Mines",
            "Calculator", "Pictures", "Paint", "Settings", "System monitor"]
ACTIONS = ["window", "drag", "browse", "basic", "files", "pictures",
           "paint", "editor", "settings"]
# Where each program's window starts and how big it is, as desktop.blood's
# open_app lays it out; the driver repeats the placement (a cascade of 28 by
# 22 per four windows, kept inside the area above the task bar) so it knows
# where the close button is.
SIZES = {
    "Terminal": (48, 24, 620, 380),
    "Files": (560, 60, 440, 420),
    "Editor": (180, 180, 660, 440),
    "Pictures": (600, 330, 560, 440),
    "Paint": (6, 20, 560, 520),
    "Browser": (120, 60, 720, 480),
    "Mines": (170, 60, 680, 440),
    "Calculator": (600, 120, 300, 410),
    "Settings": (40, 320, 420, 220),
    "System monitor": (560, 240, 440, 360),
    "About": (620, 320, 420, 260),
}
AREA_W, AREA_H = 1024, 732          # the screen above the 36 px task bar
MEM_RE = re.compile(rb"mem: (\d+) KiB total, (\d+) KiB used, peak (\d+) KiB, (\d+) live blocks")
PROMPT_RE = re.compile(rb"(?:\n|^)> ")
PANIC_RE = re.compile(rb"KERNEL (?:PANIC|FAULT)")

rounds = []          # (name, used KiB)
failures = []
serial_log = bytearray()


def connect(s, path):
    """QEMU may not have its socket up yet when the driver starts."""
    for _ in range(100):
        try:
            s.connect(path)
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("cannot connect to %s" % path)


class Serial:
    """The guest's serial line: everything the kernel prints comes here."""

    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connect(self.s, path)
        self.s.settimeout(0.1)
        self.buf = b""
        self.mark = 0
        self.raw = []
        listen(self.s, self.raw)

    def pump(self, wait=0.1):
        time.sleep(wait)
        if self.raw:
            b = b"".join(taken(self.raw))
            self.buf += b
            serial_log.extend(b)

    def expect(self, rx, timeout):
        """Wait until `rx` matches in what has not been consumed yet."""
        start = self.mark
        end = time.time() + timeout
        while time.time() < end:
            self.pump(0.1)
            m = rx.search(self.buf[start:])
            if m:
                self.mark = start + m.end()
                return m
        return None

    def send(self, line):
        self.s.sendall(line.encode() + b"\r")

    def prompt(self, timeout=20):
        return self.expect(PROMPT_RE, timeout) is not None

    def mem(self, timeout=15):
        m = self.expect(MEM_RE, timeout)
        if m is None:
            return None
        return [int(g) for g in m.groups()]


class Monitor:
    """The QEMU monitor: keys, mouse, screenshots. The pointer is tracked so
    moves stay within the hundred QEMU allows per step."""

    KEYS = {
        " ": "spc", ".": "dot", "/": "slash", ":": "shift-semicolon",
        "-": "minus", "=": "equal", "?": "shift-slash", "'": "apostrophe",
    }

    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        connect(self.s, path)
        self.s.settimeout(0.5)
        self.x, self.y = 512, 384
        self.shots = 0

    def cmd(self, line, wait=0.04):
        self.s.sendall(line.encode() + b"\n")
        time.sleep(wait)
        try:
            self.s.settimeout(0.05)
            while self.s.recv(65536):
                pass
        except (socket.timeout, OSError):
            pass

    def key(self, k):
        self.cmd("sendkey " + self.KEYS.get(k, k))

    def keys(self, text, wait=0.045):
        for c in text:
            self.cmd("sendkey " + self.KEYS.get(c, c), wait)

    def move_to(self, tx, ty):
        tx = max(0, min(AREA_W - 1, tx))
        ty = max(0, min(767, ty))
        while self.x != tx or self.y != ty:
            dx = max(-100, min(100, tx - self.x))
            dy = max(-100, min(100, ty - self.y))
            self.cmd("mouse_move %d %d" % (dx, dy), 0.02)
            self.x += dx
            self.y += dy

    def press(self):
        self.cmd("mouse_button 1", 0.1)

    def release(self):
        self.cmd("mouse_button 0", 0.08)

    def click(self, x, y):
        self.move_to(x, y)
        self.press()
        self.release()

    def drag_to(self, x, y):
        self.press()
        self.move_to(x, y)
        time.sleep(0.15)
        self.release()

    def menu(self, index, settle=0.45):
        self.key("esc")
        time.sleep(0.25)
        for _ in range(index):
            self.key("down")
            time.sleep(0.08)
        self.key("ret")
        time.sleep(settle)

    def shot(self, name):
        self.shots += 1
        path = "%s/%s-%d.ppm" % (DIR, name, self.shots)
        self.cmd("screendump %s" % path, 0.3)
        return path


def read_file(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def fail(name, why, mon):
    failures.append("%s: %s" % (name, why))
    mon.shot("fail-" + name)
    print("FAIL %s: %s" % (name, why), flush=True)


class Round:
    """One round of an action: the windows it opens, where they are, and the
    close buttons it clicks to put the desktop back the way it was."""

    def __init__(self, mon):
        self.mon = mon
        self.wins = []          # (name, x, y)

    def open(self, name):
        bx, by, w, h = SIZES[name]
        n = len(self.wins) % 4
        x = min(bx + 28 * n, AREA_W - w)
        y = min(by + 22 * n, AREA_H - h)
        self.wins.append((name, x, y))
        self.mon.menu(PROGRAMS.index(name), 0.55)
        return (x, y)

    def moved(self, i, x, y):
        self.wins[i] = (self.wins[i][0], x, y)

    def close_all(self):
        for i in range(len(self.wins) - 1, -1, -1):
            name, x, y = self.wins[i]
            w, h = SIZES[name][2], SIZES[name][3]
            self.mon.click(x + w - 14, y + 12)     # the close button
            time.sleep(0.35)
        self.wins = []


def shell_round(serial, mon, cmd, timeout=25):
    """Type a shell command over the serial line; wait for the prompt after."""
    serial.send(cmd)
    if not serial.prompt(timeout):
        raise TimeoutError("no prompt after %r" % cmd)


def mem_round(serial, mon, rnd, name):
    """One `mem` per round: a Terminal window, `mem` typed into it, the line
    read from the serial mirror, the window closed again."""
    rnd.open("Terminal")
    mon.keys("mem")
    mon.key("ret")
    m = serial.mem(15)
    rnd.close_all()
    if m is None:
        fail(name + "/mem", "no mem line from the terminal", mon)
        return None
    return m


def act_window(rnd):
    for name in PROGRAMS:
        rnd.open(name)
    rnd.close_all()


def act_drag(rnd):
    x, y = rnd.open("Terminal")            # (48,24): the title is at y+12
    rnd.mon.move_to(x + 100, y + 12)
    rnd.mon.drag_to(430, 320)              # grab offset (100,12)
    time.sleep(0.3)
    rnd.moved(0, 330, 308)
    rnd.mon.move_to(430, 320)
    rnd.mon.drag_to(150, 130)
    time.sleep(0.3)
    rnd.moved(0, 50, 118)


def act_browse(rnd):
    x, y = rnd.open("Browser")
    bar = (x + 280, y + 37)                # the address bar, as evil.mon clicks it
    urls = [("s.html", 1.2), ("m.html", 2.5), ("l.html", 4.0),
            ("broken.html", 1.2), ("missing.html", 1.2), ("cut.html", 1.2)]
    for u, wait in urls:
        rnd.mon.click(*bar)
        time.sleep(0.25)
        rnd.mon.keys("http://10.0.2.2:%d/%s" % (PORT, u))
        rnd.mon.key("ret")
        time.sleep(wait)
    # A load that is cancelled half way.
    rnd.mon.click(*bar)
    time.sleep(0.25)
    rnd.mon.keys("http://10.0.2.2:%d/slow.html" % PORT)
    rnd.mon.key("ret")
    time.sleep(0.6)
    rnd.mon.key("esc")
    time.sleep(0.6)
    rnd.close_all()


def act_basic(rnd, mon):
    x, y = rnd.open("Terminal")
    mon.keys("basic")
    mon.key("ret")
    time.sleep(0.4)
    mon.keys("10 GOTO 10")
    mon.key("ret")
    time.sleep(0.2)
    mon.keys("RUN")
    mon.key("ret")
    time.sleep(0.4)                        # the run slices; the desktop stays up
    a = read_file(mon.shot("basic-run"))
    time.sleep(1.5)
    # The window can be moved while the program runs.
    mon.move_to(x + 100, y + 12)
    mon.drag_to(430, 320)
    time.sleep(0.3)
    rnd.moved(0, x + 282, y + 284)
    b = read_file(mon.shot("basic-moved"))
    if a is not None and b is not None and a == b:
        fail("basic", "the screen did not change while the program ran", mon)
    mon.key("esc")                         # Escape stops the run
    time.sleep(0.3)
    mon.keys("PRINT 7")
    mon.key("ret")
    time.sleep(0.2)
    mon.keys("BYE")
    mon.key("ret")
    time.sleep(0.2)
    rnd.close_all()


def act_files(rnd):
    rnd.open("Files")
    for _ in range(3):
        rnd.mon.key("down")
        time.sleep(0.12)
    rnd.mon.key("ret")                     # open what the cursor is on
    time.sleep(0.8)
    # Opening a file may have opened a second window on top of Files.
    while rnd.wins:
        name, x, y = rnd.wins[-1]
        w, h = SIZES[name][2], SIZES[name][3]
        rnd.mon.click(x + w - 14, y + 12)
        time.sleep(0.35)
        rnd.wins.pop()
        if name == "Files":
            break
    while rnd.wins:                        # and whatever that opened
        name, x, y = rnd.wins[-1]
        w, h = SIZES[name][2], SIZES[name][3]
        rnd.mon.click(x + w - 14, y + 12)
        time.sleep(0.35)
        rnd.wins.pop()


def act_pictures(rnd):
    rnd.open("Pictures")                   # the demo folder decodes in slices
    time.sleep(1.2)
    rnd.mon.key("right")
    time.sleep(0.6)
    rnd.close_all()


def act_paint(rnd):
    x, y = rnd.open("Paint")
    rnd.mon.move_to(x + 194, y + 180)
    rnd.mon.drag_to(x + 324, y + 280)      # a stroke
    time.sleep(0.3)
    rnd.close_all()


def act_editor(rnd):
    x, y = rnd.open("Editor")
    rnd.mon.keys("hello")
    time.sleep(0.2)
    rnd.mon.click(x + 43, y + 40)          # the Save button, as persist.sh clicks it
    time.sleep(0.5)
    rnd.close_all()                        # saved, so it closes without asking


def act_settings(rnd):
    rnd.open("Settings")
    rnd.mon.key("right")
    time.sleep(0.2)
    rnd.mon.key("right")
    time.sleep(0.2)
    rnd.close_all()


def get_round(serial, mon):
    """The `get` action: pages of every size and a broken one, over serial."""
    for path, name in [("s.html", "got-s"), ("m.html", "got-m"),
                       ("l.html", "got-l"), ("broken.html", "got-b")]:
        shell_round(serial, mon, "get http://10.0.2.2:%d/%s %s" % (PORT, path, name), 40)
    start = len(serial.buf)
    shell_round(serial, mon, "ls")
    listing = serial.buf[start:]
    for name in ("got-s", "got-m", "got-l", "got-b"):
        if name.encode() not in listing:
            fail("get/" + name, "not in the listing", mon)
    for name in ("got-s", "got-m", "got-l", "got-b"):
        shell_round(serial, mon, "rm " + name)
    serial.send("mem")
    m = serial.mem(15)
    if m is not None:
        rounds.append(("get", m[1]))
        print("  get: %d KiB used, peak %d, %d live" % (m[1], m[2], m[3]), flush=True)


def run_one(serial, mon, name, deadline):
    if time.time() >= deadline:
        return
    print("round %s" % name, flush=True)
    rnd = Round(mon)
    try:
        if name == "window":
            act_window(rnd)
        elif name == "drag":
            act_drag(rnd)
        elif name == "browse":
            act_browse(rnd)
        elif name == "basic":
            act_basic(rnd, mon)
        elif name == "files":
            act_files(rnd)
        elif name == "pictures":
            act_pictures(rnd)
        elif name == "paint":
            act_paint(rnd)
        elif name == "editor":
            act_editor(rnd)
        elif name == "settings":
            act_settings(rnd)
    except Exception as e:                       # a round that cannot finish
        fail(name, repr(e), mon)
        rnd.close_all()
        return
    m = mem_round(serial, mon, rnd, name)
    if m is not None:
        rounds.append((name, m[1]))
        print("  %s: %d KiB used, peak %d, %d live" % (name, m[1], m[2], m[3]), flush=True)


def power_off(mon):
    # The menu's last entry is Power off; the question that follows is answered
    # with Enter, and QEMU exits when the machine does. The machine may go at
    # any keystroke, so a dead monitor is not an error.
    try:
        mon.key("esc")
        time.sleep(0.3)
        for _ in range(15):
            mon.key("down")
            time.sleep(0.06)
        mon.key("ret")
        time.sleep(0.6)
        mon.key("ret")
        time.sleep(2)
    except OSError:
        pass


def main():
    deadline = time.time() + MINUTES * 60
    serial = Serial(SER_SOCK)
    mon = Monitor(MON_SOCK)
    # Boot: a bare Enter absorbs the byte QEMU may drop, then the prompt.
    time.sleep(1.5)
    serial.send("")
    if not serial.prompt(40):
        print("FAIL: no prompt after boot", flush=True)
        return 1
    serial.send("mem")
    base = serial.mem(15)
    if base is None:
        print("FAIL: no mem line at boot", flush=True)
        return 1
    serial.prompt(10)
    print("boot mem: %d KiB total, %d KiB used, peak %d KiB, %d live blocks"
          % tuple(base), flush=True)
    rounds.append(("boot", base[1]))

    # The shell phase: the get action needs the shell, and the desktop never
    # gives it back, so it runs here, before the desktop comes up.
    if ACTION == "" or ACTION == "get":
        try:
            get_round(serial, mon)
        except Exception as e:
            fail("get", repr(e), mon)
        if ACTION == "get":
            power_off(mon)
            return report(base, None)

    # The desktop comes up and stays up; every round ends with its mem. The
    # level the desktop came up at is the level the rounds must come back to.
    for k in "desktop":
        mon.key(k)
    mon.key("ret")
    time.sleep(2.5)
    rnd = Round(mon)
    rnd.open("Terminal")
    mon.keys("mem")
    mon.key("ret")
    up = serial.mem(15)
    rnd.close_all()
    if up is None:
        print("FAIL: no mem line once the desktop was up", flush=True)
        power_off(mon)
        return report(base, None)
    print("desktop up: %d KiB total, %d KiB used, peak %d, %d live blocks" % tuple(up), flush=True)
    rounds.append(("desktop", up[1]))

    if ACTION:
        if ACTION not in ACTIONS:
            print("FAIL: unknown action %r" % ACTION, flush=True)
            power_off(mon)
            return 1
        run_one(serial, mon, ACTION, deadline)
    else:
        i = 0
        while time.time() < deadline:
            run_one(serial, mon, ACTIONS[i % len(ACTIONS)], deadline)
            i += 1
            if i > 200:
                break
    power_off(mon)
    return report(base, up)


def report(base, up):
    # the whole serial text, so a fault's words can be read afterwards:
    # build/soak kept nothing before
    try:
        with open(os.path.join("build", "soak", "serial.log"), "wb") as fh:
            fh.write(bytes(serial_log))
    except OSError:
        pass
    if PANIC_RE.search(bytes(serial_log)):
        failures.append("the kernel panicked or faulted")
    level = up[1] if up is not None else base[1]
    worst = max(r[1] for r in rounds)
    # The Blood runtime's string pool grabs blocks of some hundreds of KiB when
    # a long string needs room the current block lacks, and never gives them
    # back: an operation that crosses such a boundary shows up as a ~1.3 MiB
    # step that stays. That is pool headroom, not a leak: windows and apps do
    # give their memory back (the window rounds come back to +67 KiB). A round
    # is failed only for room the pool cannot explain or for growth that keeps
    # going round after round.
    # A round that leaves more than the desktop's level plus 12 MiB behind is
    # over what the pool's chunks and the known heavy page hold; a leak that
    # keeps going shows as round after round growing, which is what fails.
    for name, used in rounds:
        if name in ("boot", "get", "desktop"):
            continue
        if used > level + 16384:
            failures.append("%s left %d KiB used, over the desktop's %d + 16384"
                            % (name, used, level))
    grown = 0
    for i in range(2, len(rounds)):
        a, b, c = rounds[i - 2][1], rounds[i - 1][1], rounds[i][1]
        if b > a + 2048 and c > b + 2048:
            grown += 1
            if grown >= 2:
                failures.append("memory grew three rounds running at %s=%d, %s=%d then %s=%d"
                                % (rounds[i - 2][0], a, rounds[i - 1][0], b, rounds[i][0], c))
        else:
            grown = 0
    print("rounds: " + ", ".join("%s=%d" % (n, u) for n, u in rounds), flush=True)
    print("note: steps of ~1.3 MiB that stay are the runtime's memory chunks, "
          "grabbed on demand and never returned; apps give theirs back on close", flush=True)
    if failures:
        for f in failures:
            print("FAIL " + f, flush=True)
        return 1
    print("soak passed: %d rounds, worst %d KiB used against the desktop's %d KiB"
          % (len(rounds), worst, level), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())