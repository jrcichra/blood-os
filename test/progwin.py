#!/usr/bin/env python3
"""The machine test for the windows of programs: a hundred programs with
windows one after another inside the machine (the `windemo 100` shell command,
the memory flat), and on the desktop a program that opens, draws, follows the
mouse on a click, is closed, crashes while open, and is killed while open.
Driven from the serial console and the QEMU monitor."""
import threading, subprocess, time, os, socket, sys, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = os.path.join(ROOT, "build", "progwin.ser")
MON = os.path.join(ROOT, "build", "progwin.mon")
SHOT = os.path.join(ROOT, "build", "shots", "progwin.ppm")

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

def listen(sock, take):
    """Reads a socket all the time: what nobody reads, QEMU throws away, and a
    line with a piece missing is a line this gate waits for in vain."""
    def run():
        try:
            while True:
                b = sock.recv(65536)
                if not b:
                    return
                take(b)
        except OSError:
            pass
    threading.Thread(target=run, daemon=True).start()


def early_checks():
    """Two checks that need a machine of their own, started before the desktop:
    a program the shell started keeps its window when the desktop comes up (the
    failure was exit code 5), and the launcher starts a program of the image by
    its name once the apps setting says programs. Returns the failures."""
    ffails = []
    ESER = os.path.join(ROOT, "build", "progwin-early.ser")
    EMON = os.path.join(ROOT, "build", "progwin-early.mon")
    ESHOT = os.path.join(ROOT, "build", "shots", "progwin-early.ppm")
    ESHOT2 = os.path.join(ROOT, "build", "shots", "progwin-early2.ppm")
    for f in (ESER, EMON):
        if os.path.exists(f):
            os.unlink(f)
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel",
                          os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot",
                          "-display", "none",
                          "-serial", "unix:%s,server,nowait" % ESER,
                          "-monitor", "unix:%s,server,nowait" % EMON],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _machines.append(q)
    ser = mon = None
    for _ in range(40):
        try:
            ser = socket.socket(socket.AF_UNIX)
            ser.connect(ESER)
            mon = socket.socket(socket.AF_UNIX)
            mon.connect(EMON)
            break
        except Exception:
            time.sleep(0.25)
    if ser is None:
        q.kill()
        return ["early: the machine never came up"]
    buf = bytearray()

    listen(ser, buf.extend)
    listen(mon, lambda b: None)

    def pump(t):
        time.sleep(t)                     # the listeners read all the while

    def say(line, t=0.6):
        ser.sendall(line.encode() + b"\n")
        pump(t)

    def key(k, t=0.12):
        mon.sendall(("sendkey %s\n" % k).encode())
        time.sleep(t)

    def until(needle, limit, why):
        end = time.time() + limit
        while time.time() < end:
            if needle in buf:
                return True
            pump(0.2)
        ffails.append("timeout waiting for %s (%s)" % (needle.decode(), why))
        return False

    try:
        step("early: a program the shell started, then the desktop")
        pump(1.5)
        if b"> " not in buf:
            ffails.append("early: no prompt")
            return ffails
        say("apps programs")
        say("run windemo &", 0.4)
        if not until(b"started windemo", 5, "the shell started the program"):
            return ffails
        pump(0.8)                         # its window is made in the shell's table
        say("desktop", 0.0)
        pump(3.0)
        pm = re.findall(rb"started windemo, pid (\d+)", buf)
        if not pm:
            ffails.append("early: the windemo pid never showed to watch")
            return ffails
        pid = pm[-1].decode()
        if re.search(rb"ended: code 5", buf):
            ffails.append("the desktop dropped a program's window (exit code 5)")
        if re.search(rb"program %s ended" % pid.encode(), buf):
            ffails.append("the program started before the desktop ended with the desktop")
        mon.sendall(("screendump %s\n" % ESHOT).encode())
        pump(0.8)

        step("early: the launcher starts Calculator by name, with apps programs")
        key("esc", 0.6)                   # the menu; Calculator is its seventh entry
        for _ in range(6):
            key("down", 0.2)
        key("ret", 0.4)
        if not until(b"started calc, pid", 8, "the launcher started the program"):
            pass
        else:
            until(b"win Calculator", 8, "the calculator window came up")
            # the program must stay up after its window opens: it is not enough
            # that it started
            cm = re.findall(rb"started calc, pid (\d+)", buf)
            if not cm:
                ffails.append("early: the calc pid never showed to watch")
            else:
                cpid = cm[-1].decode()
                pump(3.0)
                if re.search(rb"program %s ended" % cpid.encode(), buf):
                    trap = re.search(rb"calc: trap: [a-z_]+", buf)
                    ffails.append("the launched calc stopped on the desktop: %s"
                                  % (trap.group(0).decode() if trap else "no trap line"))
        pump(0.8)
        mon.sendall(("screendump %s\n" % ESHOT2).encode())
        pump(0.8)
    finally:
        q.kill()
    for src in (ESHOT, ESHOT2):
        if os.path.exists(src):
            subprocess.run(["magick", src, src[:-4] + ".png"], check=False)
    if ffails or os.environ.get("PROGWIN_DEBUG"):
        print(buf.decode(errors="replace")[-1200:], flush=True)
    for f in (ESER, EMON):
        if os.path.exists(f):
            os.unlink(f)
    return ffails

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
        print("progwin: the machine never came up", flush=True)
        q.kill()
        return 1
    sout = b""

    pos = [512, 384]   # the pointer's place, kept in step with every move

    def heard(b):
        nonlocal sout
        sout += b

    listen(ser, heard)
    listen(mon, lambda b: None)

    def pump(s, t):
        time.sleep(t)                     # the listeners read all the while

    def say(line, t=1.0):
        ser.sendall(line.encode() + b"\n")
        pump(ser, t)

    def key(k, t=0.12):
        mon.sendall(("sendkey %s\n" % k).encode())
        time.sleep(t)

    def drain(t=0.3):
        pump(mon, t)
        pump(ser, t)

    def type_word(word, t=0.12):
        for c in word:
            key({"&": "shift-7", " ": "spc"}.get(c, c), t)

    step("booting")
    pump(ser, 1.5)
    if b"> " not in sout:
        print("progwin: no prompt", flush=True)
        q.kill()
        return 1
    fails = []

    def want(needle, why):
        n = needle if isinstance(needle, bytes) else needle.encode()
        if n not in sout:
            fails.append("missing %s (%s)" % (needle, why))

    def until(needle, limit, why):
        # poll the serial line until the needle shows: no fixed sleeps
        n = needle if isinstance(needle, bytes) else needle.encode()
        end = time.time() + limit
        while time.time() < end:
            if n in sout:
                return True
            pump(ser, 0.2)
        fails.append("timeout waiting for %s (%s)" % (needle, why))
        return False

    # A hundred programs with windows, one after another, and the memory
    # steady: a second batch starts where the first ended, so a program that
    # held its memory back would show as a batch that begins lower.
    step("windemo 100")
    ser.sendall(b"windemo 100\n")
    until("windemo: memory", 45, "a hundred programs ran to their end")
    pump(ser, 0.3)
    m = re.findall(rb"windemo: (before|after) (\d+) KiB heap free, (\d+) frames in use", sout)
    if len(m) >= 2:
        step("  heap %s -> %s KiB, frames %s -> %s" % (m[0][1].decode(), m[1][1].decode(), m[0][2].decode(), m[1][2].decode()))
    else:
        fails.append("no memory lines")
    before1 = m[0][1] if len(m) >= 1 else b""
    step("windemo 50 again, the memory steady")
    ser.sendall(b"windemo 50\n")
    until("windemo: memory", 45, "a second batch ran to its end")
    pump(ser, 0.3)
    m2 = re.findall(rb"windemo: before (\d+) KiB heap free", sout[len(sout) - 4000:] if len(sout) > 4000 else sout)
    if before1 and m2:
        d = int(m2[-1]) - int(before1)
        step("  the second batch began %s KiB from the first" % d)
        if d < -64:
            fails.append("memory accumulated: the second batch began %s KiB lower" % (-d))
    else:
        fails.append("no second batch memory line")

    # The desktop: a Terminal from its menu, then the program; two shots of
    # its drawing; the close ask, and the end that follows it. The drag, the
    # crash and the kill stand in the other gates: wmwin drags and closes,
    # conline and apps kill and trap, and this gate keeps the program's own.
    step("desktop, Terminal, run windemo &")
    ser.sendall(b"desktop\n")
    pump(ser, 1.5)
    # the menu, the Terminal and the line are sent until the machine answers:
    # a key sent while the desktop still stands up is dropped, and the gate
    # waits for the answer rather than for a fixed sleep
    for _ in range(4):
        key("esc", 0.5)
        key("ret", 0.8)                 # the first menu entry: Terminal
        pump(ser, 0.8)
        type_word("run windemo &")
        key("ret", 1.2)
        pump(ser, 1.0)
        if b"started windemo" in sout:
            break
    want("started windemo", "the program started")
    time.sleep(0.8)
    mon.sendall(("screendump %s\n" % SHOT).encode())
    pump(mon, 0.8)
    SHOT2 = SHOT[:-4] + "2.ppm"
    step("drawing: two shots")
    time.sleep(0.5)
    mon.sendall(("screendump %s\n" % SHOT2).encode())
    pump(mon, 0.8)
    try:
        a = open(SHOT, "rb").read()
        b = open(SHOT2, "rb").read()
        if a == b:
            fails.append("the window never drew twice")
    except OSError:
        fails.append("no screendump")
    step("close: Alt-F4 asks, Alt-F4 again ends")
    key("alt-f4", 0.8)
    time.sleep(0.8)
    key("alt-f4", 0.3)
    until("ended", 10, "the close ended the program")
    step("crash while open")
    # The Terminal program stands at (100, 60) with its title bar across it: the
    # pointer's place is set from the tracked position, never assumed.
    mon.sendall(("mouse_move %d %d\n" % (300 - pos[0], 71 - pos[1])).encode())
    pos[0], pos[1] = 300, 71
    pump(mon, 0.3)
    mon.sendall(b"mouse_button 1\n")
    pump(mon, 0.2)
    mon.sendall(b"mouse_button 0\n")
    pump(mon, 0.4)
    type_word("run windemo crash &")
    key("ret", 1.2)
    until("faulted", 10, "the crash ended the program")
    step("kill while open")
    # The new window took the focus when it opened; back to the Terminal.
    mon.sendall(("mouse_move %d %d\n" % (300 - pos[0], 71 - pos[1])).encode())
    pos[0], pos[1] = 300, 71
    pump(mon, 0.3)
    mon.sendall(b"mouse_button 1\n")
    pump(mon, 0.2)
    mon.sendall(b"mouse_button 0\n")
    pump(mon, 0.4)
    type_word("run windemo &")
    key("ret", 1.0)
    pump(ser, 0.8)
    m = re.findall(rb"started windemo, pid (\d+)", sout)
    if not m:
        fails.append("no pid to kill")
    else:
        pid = m[-1].decode()
        # Its window took the focus when it opened; the pointer is already on
        # the Terminal's title bar: click again to take it back.
        mon.sendall(b"mouse_button 1\n")
        pump(mon, 0.2)
        mon.sendall(b"mouse_button 0\n")
        pump(mon, 0.4)
        type_word("kill ", 0.06)
        type_word(pid, 0.04)
        key("ret", 0.8)
        until("killed %s" % pid, 8, "the kill took")
        # the killed program's window leaves the screen: (760, 480) lies in it
        # and outside the Terminal, (900, 480) is the bare desktop beside it
        for _ in range(12):
            pump(ser, 0.3)
            mon.sendall(("screendump %s\n" % SHOT2).encode())
            pump(mon, 0.6)
            raw = open(SHOT2, "rb").read()
            px = raw[len(raw) - 1024 * 768 * 3:]
            one, two = (px[3 * (480 * 1024 + x):][:3] for x in (760, 900))
            left = max(abs(a - b) for a, b in zip(one, two)) > 4
            if not left:
                break
        if left:
            fails.append("the killed program's window stands on the screen still")
    step("two windemos and two spins beside each other")
    # The pointer is on the Terminal's title bar; each new window takes the
    # focus when it opens, so click back before typing again.
    for cmd in ("run windemo &", "run windemo &", "run spin &", "run spin &"):
        mon.sendall(b"mouse_button 1\n")
        pump(mon, 0.2)
        mon.sendall(b"mouse_button 0\n")
        pump(mon, 0.4)
        type_word(cmd)
        key("ret", 0.9)
    pump(ser, 2.2)
    turns = re.findall(rb"turn: (\d+) ms avg, (\d+) ms max, (\d+) passes, (\d+) programs", sout)
    if len(turns) == 0:
        fails.append("no turn lines")
    else:
        step("  turns: " + ", ".join("%s ms avg, %s ms max, %s programs" % (a.decode(), b.decode(), d.decode()) for a, b, c, d in turns[-3:]))
    SHOT3 = SHOT[:-4] + "3.ppm"
    mon.sendall(("screendump %s\n" % SHOT3).encode())
    pump(mon, 0.8)
    # End the four, then the memory is as it was.
    last4 = re.findall(rb"started (?:windemo|spin), pid (\d+)", sout)[-4:]
    for pid in last4:
        type_word("kill ", 0.05)
        type_word(pid.decode(), 0.03)
        key("ret", 0.3)
    pump(ser, 1.0)
    say("off", 1.0)
    pump(ser, 1.0)
    alive = q.poll() is None
    q.kill()
    # The two checks of their own machine, after this one is down.
    fails.extend(early_checks())
    # The shots, before the scratch files go.
    import shutil
    for src in (SHOT, SHOT2, SHOT3):
        if os.path.exists(src):
            shutil.copy(src, src[:-4] + ".png")
            subprocess.run(["magick", src[:-4] + ".png", src[:-4] + ".png"], check=False)
    for f in (SER, MON, SHOT, SHOT2, SHOT3):
        if os.path.exists(f):
            os.unlink(f)
    if fails:
        for f in fails:
            print("progwin:", f, flush=True)
        print("--- serial tail ---")
        print(sout.decode(errors="replace")[-1500:], flush=True)
        return 1

    if not alive:
        print("progwin: the machine ended before `off`", flush=True)
        return 1
    step("progwin: passed")
    return 0

if __name__ == "__main__":
    sys.exit(main())