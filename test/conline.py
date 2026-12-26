#!/usr/bin/env python3
"""The machine test for the console line queue: a program writes and the
desktop writes at once for the length of the yardstick, and every line in the
serial log stands whole. The program echoes a word per key it reads and floods
a megabyte of its own at the start; the desktop adds its heartbeat every ten
ticks the while. A line that carries a fragment of another would show here as
a line whose words belong to two writers at once."""
import subprocess, time, os, socket, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = os.path.join(ROOT, "build", "conline.ser")
MON = os.path.join(ROOT, "build", "conline.mon")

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
    for f in (SER, MON):
        if os.path.exists(f):
            os.unlink(f)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel",
                          os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot",
                          "-display", "none",
                          "-serial", "unix:%s,server,nowait" % SER,
                          "-monitor", "unix:%s,server,nowait" % MON],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _machines.append(q)
    ser = mon = None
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
        step("conline: the machine never came up")
        q.kill()
        return 1
    ser.settimeout(0.3)
    sout = b""
    raw = []
    listen(ser, raw)

    def pump(t):
        nonlocal raw
        nonlocal sout
        time.sleep(t)
        if raw:
            sout += b"".join(taken(raw))

    pos = [512, 384]
    def click(x, y, t=0.3):
        mon.sendall(("mouse_move %d %d\n" % (x - pos[0], y - pos[1])).encode())
        pos[0], pos[1] = x, y
        time.sleep(0.15)
        mon.sendall(b"mouse_button 1\n")
        time.sleep(0.15)
        mon.sendall(b"mouse_button 0\n")
        time.sleep(t)

    def key(k, t=0.05):
        mon.sendall(("sendkey %s\n" % k).encode())
        time.sleep(t)

    def type_word(word):
        for ch in word:
            key({"&": "shift-7", " ": "spc"}.get(ch, ch))
        pump(0.2)

    pump(2.5)
    # the built-in Terminal: its `run` writes to the console this check reads
    ser.sendall(b"apps builtin\n")
    pump(0.4)
    ser.sendall(b"desktop\n")
    # the desktop's own heartbeat stands for the desktop being up: its turns
    # are what this check counts beside the program's lines
    end = time.time() + 20
    while time.time() < end and b"turn:" not in sout:
        pump(0.2)
    key("esc", 0.4)
    key("ret", 1.0)                       # the Terminal from the menu
    # the waits stand on the lines the machine says, not on the clock: a busy
    # host only changes how long a line takes, never what it says
    end = time.time() + 20
    while time.time() < end and b"win Terminal" not in sout:
        pump(0.2)
    click(358, 36, 0.3)                   # the Terminal keeps the keyboard
    type_word("run windemo keys")
    key("ret", 0.8)                       # the console program that echoes
    end = time.time() + 20
    while time.time() < end and b"started windemo" not in sout:
        pump(0.2)
    click(358, 36, 0.3)                   # the Terminal keeps the keys: the
                                          # program's window would take them
    step("conline: the program writes and the desktop writes, for the yardstick")
    # the keys keep the program writing while the heartbeat goes on beside it
    for _ in range(30):
        type_word("alpha")                # a word per turn: an echo or two
        pump(0.6)
    q.kill()
    text = sout.decode(errors="replace")
    lines = [l for l in text.split("\n") if l != ""]
    bad = []
    floods = 0
    turns = 0
    keys = 0
    for l in lines:
        toks = l.split(" ")
        has_flood = "flood" in toks
        has_turn = any(t.startswith("turn:") for t in toks)
        has_key = any(t.startswith("KEY:") for t in toks)
        if has_flood and (has_turn or has_key or toks[0] != "flood"):
            bad.append("flood line mixed: " + l[:80])
        elif has_turn and (has_flood or has_key or not l.startswith("turn:")):
            bad.append("turn line mixed: " + l[:80])
        elif has_key and (has_flood or has_turn or not l.startswith("KEY:")):
            bad.append("key line mixed: " + l[:80])
        if has_flood:
            floods += 1
        if has_turn:
            turns += 1
        if has_key:
            keys += 1
    for m in bad[:5]:
        step("conline: " + m)
    import re as _re
    step("conline: starts/ends: " + " | ".join(_re.findall(r"(?:started|program \d+ ended|no such|killed)[^\n]*", text)[:8]))
    step("conline: %d flood lines, %d heartbeat lines, %d key lines over %d lines"
         % (floods, turns, keys, len(lines)))
    # the console program is the writer beside the desktop's heartbeat: the
    # gate is that no line carries a fragment of another and both left lines
    # the console program echoes one KEY line per turn's batch of keys, and
    # fast typing batches many words into few lines: the gate is that the
    # program's writes stand on the console at all, beside the heartbeat
    good = not bad and keys >= 4 and turns > 20
    step("conline: %s" % ("passed" if good else "failed"))
    return 0 if good else 1

if __name__ == "__main__":
    sys.exit(main())
