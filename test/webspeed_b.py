#!/usr/bin/env python3
"""Machine B of the speed yardstick, on the hostilepages harness.

One machine stands up: a page past the budget (spill.html), then a small page
behind it (alive.html). Both sockets are read all the time, so neither the
monitor nor the serial line can stall the machine, and the address bar is
clicked at the same place the hostile pages use. The serial stands written to
build/shots/webspeed-b.log for the shell to read. Usage:
    python3 test/webspeed_b.py [PORT]
"""
import os, re, socket, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = sys.argv[1] if len(sys.argv) > 1 else "8948"
BAR = (400, 97)          # the address bar of the first browser window
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
KEYS = {".": "dot", "/": "slash", ":": "shift-semicolon", " ": "spc"}
LOG = os.path.join(ROOT, "build", "shots", "webspeed-b.log")


def main():
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    d = tempfile.mkdtemp(prefix="webspeed-b-")
    ser, mon = os.path.join(d, "b.ser"), os.path.join(d, "b.mon")
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser,
                          "-monitor", "unix:%s,server=on,wait=off" % mon,
                          "-netdev", "user,id=n", "-device", "e1000,netdev=n"] + KVM,
                         stderr=subprocess.DEVNULL)
    out = bytearray()
    rc = 1
    try:
        def link(path):
            end = time.time() + 10
            while True:
                try:
                    s = socket.socket(socket.AF_UNIX); s.connect(path); return s
                except OSError:
                    if time.time() > end: raise
                    time.sleep(0.05)

        # both lines are read all the time: a full one stops the machine
        def drain(s, keep):
            try:
                while True:
                    b = s.recv(4096)
                    if not b: return
                    if keep: out.extend(b)
            except OSError: pass
        s, m = link(ser), link(mon)
        threading.Thread(target=drain, args=(s, True), daemon=True).start()
        threading.Thread(target=drain, args=(m, False), daemon=True).start()
        at = [512, 384]

        def cmd(c, t=0.05):
            m.sendall(c.encode() + b"\n"); time.sleep(t)

        def click(x, y):
            while at != [x, y]:
                dx, dy = max(-100, min(100, x - at[0])), max(-100, min(100, y - at[1]))
                cmd("mouse_move %d %d" % (dx, dy), 0.02); at[0] += dx; at[1] += dy
            cmd("mouse_button 1", 0.1); cmd("mouse_button 0", 0.1)

        def typed(text):
            for c in text: cmd("sendkey " + KEYS.get(c, c))

        def until(rx, limit, since=0):
            end = time.time() + limit
            while time.time() < end:
                if b"KERNEL" in out: return None
                f = re.compile(rx).search(bytes(out), since)
                if f: return f
                time.sleep(0.05)
            return None

        def menu(n):
            cmd("sendkey esc", 0.3)
            for _ in range(n): cmd("sendkey down", 0.08)
            cmd("sendkey ret", 0.6)

        until(rb"> ", 20)
        # the console's own doors: the settings file takes one field to a
        # line, and the console's apps line saves the whole settings, js and
        # all, so both stand on the console here, as web.sh stands them
        s.sendall(b"settings js 1\n")                # the pages say by script that they came
        time.sleep(0.4)
        s.sendall(b"apps builtin\n")
        time.sleep(0.4)
        s.sendall(b"desktop\n")
        until(rb"turn:", 10)
        menu(3)                                      # the browser window
        until(rb"win Browser", 5)

        # the page past the budget
        here = len(out)
        click(*BAR)
        typed("http://10.0.2.2:%s/spill.html" % PORT)
        cmd("sendkey ret")
        until(rb"spill start", 30, here)
        until(rb"page cut|spill end", 60, here)      # its budget ends it, or it ends itself
        time.sleep(1.5)                              # the layout after the cut

        # a small page behind it: the machine must still be living
        here = len(out)
        click(*BAR)
        typed("http://10.0.2.2:%s/alive.html" % PORT)
        cmd("sendkey ret")
        until(rb"alive ok|page cut|KERNEL", 40, here)
        time.sleep(1)
        rc = 0
    finally:
        q.kill(); q.wait()
        with open(LOG, "wb") as f: f.write(bytes(out))
        import shutil; shutil.rmtree(d, ignore_errors=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
