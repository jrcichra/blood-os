#!/usr/bin/env python3
"""The Terminal as a program's home, on the machine: a program's words appear
in the window that started it, its keys come from that window and Ctrl-C ends
it, a program that stops answering is ended from its title bar, a flood of
output leaves the desktop turning, and closing the Terminal ends the programs
it started in the foreground while the windows of the others stay."""
import subprocess, time, os, socket, sys, re, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = os.path.join(ROOT, "build", "termwin.ser")
MON = os.path.join(ROOT, "build", "termwin.mon")
SHOT = os.path.join(ROOT, "build", "shots", "termwin.ppm")
TERM_XY = (358, 36)   # the Terminal's title bar: it always opens at (48, 24)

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


import atexit
# every machine this script starts is reaped at exit, on every path: a crash
# or a missed wait must not leave a QEMU standing
_machines = []
def _reap_machines():
    for m in _machines:
        try:
            m.kill()
        except Exception:
            pass
atexit.register(_reap_machines)
def step(msg):
    print(msg, flush=True)

def main():
    for f in (SER, MON, SHOT):
        if os.path.exists(f):
            os.unlink(f)
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel",
                          os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot",
                          "-display", "none",
                          "-serial", "unix:%s,server,nowait" % SER,
                          "-monitor", "unix:%s,server,nowait" % MON],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _machines.append(q)
    ser = None
    mon = None
    for _ in range(40):
        try:
            ser = socket.socket(socket.AF_UNIX)
            ser.connect(SER)
            mon = socket.socket(socket.AF_UNIX)
            mon.connect(MON)
            break
        except Exception:
            time.sleep(0.25)
    if ser is None:
        print("termwin: the machine never came up", flush=True)
        q.kill()
        return 1
    ser.settimeout(0.5)
    mon.settimeout(0.5)
    out = b""
    sout = b""
    px, py = 512, 384
    fails = []

    raw_ser, raw_mon = [], []
    listen(ser, raw_ser)
    listen(mon, raw_mon)

    def pump(s, t):
        nonlocal raw_ser, raw_mon
        nonlocal out, sout
        time.sleep(t)
        if s is ser:
            if raw_ser:
                sout += b"".join(taken(raw_ser))
        else:
            if raw_mon:
                out += b"".join(taken(raw_mon))

    def say(line, t=0.8):
        ser.sendall(line.encode() + b"\n")
        pump(ser, t)

    def key(k, t=0.06):
        mon.sendall(("sendkey %s\n" % k).encode())
        time.sleep(t)

    def type_word(word):
        for c in word:
            key({"&": "shift-7", " ": "spc"}.get(c, c))
        pump(ser, 0.12)

    def click(x, y, t=0.2):
        nonlocal px, py
        mon.sendall(("mouse_move %d %d\n" % (x - px, y - py)).encode())
        px, py = x, y
        pump(mon, 0.2)
        mon.sendall(b"mouse_button 1\n")
        pump(mon, 0.15)
        mon.sendall(b"mouse_button 0\n")
        pump(mon, t)

    def term():
        click(*TERM_XY, 0.25)   # the Terminal takes the focus back

    def shot(name):
        mon.sendall(("screendump %s\n" % name).encode())
        pump(mon, 0.4)

    def until(needle, limit, why, base):
        # only what arrives from now on counts: the serial line is long and
        # old lines would answer for new ones
        n = needle if isinstance(needle, bytes) else needle.encode()
        end = time.time() + limit
        while time.time() < end:
            if n in sout[base:]:
                return True
            pump(ser, 0.2)
        fails.append("timeout waiting for %s (%s)" % (needle, why))
        return False

    def window_up(base):
        # the program's window comes up on the desktop, and a new window takes
        # the focus: the Terminal is clicked only after the machine says so
        # (the line "win Windemo"), never on a fixed delay that a loaded run misses
        until("win Windemo", 4, "the windemo window came up", base)

    def last_pid(name):
        m = re.findall(("started %s, pid (\\d+)" % name).encode(), sout)
        return m[-1].decode() if m else ""

    step("booting")
    pump(ser, 1.0)
    if b"> " not in sout:
        print("termwin: no prompt", flush=True)
        q.kill()
        return 1
    # the built-in Terminal's console is what this check stands on: say so
    say("apps builtin", 0.4)
    say("desktop", 0.8)
    key("esc", 0.3)
    key("ret", 0.4)                       # the first menu entry: Terminal

    step("a program's words in the window that started it")
    shot(SHOT[:-4] + "0.ppm")
    term()
    type_word("run hello &")
    key("ret", 0.1)
    pump(ser, 0.8)
    shot(SHOT[:-4] + "1.ppm")
    try:
        if open(SHOT[:-4] + "0.ppm", "rb").read() == open(SHOT[:-4] + "1.ppm", "rb").read():
            fails.append("hello's words never reached the window")
    except OSError:
        fails.append("no screendump (hello's words)")

    step("kill takes a program of its own, window and button and all")
    term()
    w0 = len(sout)
    type_word("run windemo &")
    key("ret", 0.1)
    window_up(w0)
    pid = last_pid("windemo")
    if pid == "":
        fails.append("no windemo pid")
    else:
        b = len(sout)
        term()
        type_word("kill " + pid)
        key("ret", 0.1)
        until("killed " + pid, 4, "the kill took", b)

    step("the console program: its keys, and Ctrl-C ends it")
    term()
    type_word("run windemo keys")
    key("ret", 0.1)
    pump(ser, 0.7)
    shot(SHOT[:-4] + "2.ppm")
    term()                                # the window took the focus at start
    b = len(sout)
    type_word("ab")
    until("KEY:", 3, "the keys never reached the console program", b)
    pump(ser, 0.3)
    shot(SHOT[:-4] + "3.ppm")
    key("ctrl-c", 0.2)
    pump(ser, 0.8)
    pid = last_pid("windemo")
    b = len(sout)
    term()
    type_word("kill " + pid)
    key("ret", 0.1)
    until("no such program", 4, "Ctrl-C ended the console program", b)

    step("a program that stops answering is asked, and End it ends it")
    term()
    type_word("run windemo hang")
    key("ret", 0.1)
    pump(ser, 1.0)
    key("alt-f4", 0.3)                    # the close goes to the program, which stands
    pump(ser, 2.6)                        # and two seconds later the desk asks
    shot(SHOT)                            # the question, in the desk's own style
    key("left", 0.2)                      # End it is the first button; Keep it is the default
    key("ret", 0.3)
    pump(ser, 1.0)
    pid = last_pid("windemo")
    b = len(sout)
    term()
    type_word("kill " + pid)
    key("ret", 0.1)
    until("no such program", 4, "the end ask ended the hung program", b)

    step("a megabyte of output leaves the desktop turning")
    term()
    type_word("run spin &")
    key("ret", 0.1)
    type_word("run windemo flood &")
    key("ret", 0.1)
    b = len(sout)
    pump(ser, 1.5)
    if b"turn:" not in sout[b:]:
        fails.append("the desktop stopped turning through the flood")
    shot(SHOT[:-4] + "4.ppm")

    step("closing the Terminal ends its console program and keeps the others")
    term()
    w0 = len(sout)
    type_word("run windemo &")
    key("ret", 0.1)
    window_up(w0)
    keep = last_pid("windemo")
    term()                                # the window took the focus at start
    w1 = len(sout)
    type_word("run windemo keys")
    key("ret", 0.1)
    window_up(w1)
    gone = last_pid("windemo")
    term()
    b = len(sout)
    key("alt-f4", 0.2)                    # the Terminal closes, asking nothing
    pump(ser, 1.0)
    key("esc", 0.3)
    key("ret", 0.4)                       # a Terminal of its own to ask with
    type_word("kill " + gone)
    key("ret", 0.1)
    until("no such program", 4, "closing the Terminal ended its console program", b)
    b = len(sout)
    type_word("kill " + keep)
    key("ret", 0.1)
    until("killed " + keep, 4, "the program of the closed Terminal lives on", b)
    shot(SHOT[:-4] + "5.ppm")             # its window is still on the screen

    say("off", 0.8)
    pump(ser, 0.8)
    q.kill()
    for f in (SHOT[:-4] + "0.ppm", SHOT[:-4] + "1.ppm", SHOT[:-4] + "2.ppm",
              SHOT[:-4] + "3.ppm", SHOT, SHOT[:-4] + "4.ppm", SHOT[:-4] + "5.ppm"):
        if os.path.exists(f):
            import shutil
            shutil.copy(f, f[:-4] + ".png")
    for f in (SER, MON):
        if os.path.exists(f):
            os.unlink(f)
    if fails:
        open("/tmp/tw.sout", "wb").write(sout)
        for f in fails:
            print("termwin: " + f, flush=True)
        return 1
    print("termwin: passed", flush=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())