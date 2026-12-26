#!/usr/bin/env python3
"""Pages made to exhaust memory, one after another in the same browser window.

Eight pages, each far past what 128 MiB holds: the machine lives through all of
them, shows something of each, and has its memory back once the window is
closed. Two machines share the list. Usage: python3 test/hostilepages.py [PAGE...]
"""
import functools, http.server, os, re, socket, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["hcells", "hnested", "hlinks", "hinputs", "honeword", "hrules", "hspans", "hpics"]
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
KEYS = {".": "dot", "/": "slash", ":": "shift-semicolon", " ": "spc"}
BAR = (400, 97)          # the address bar of the first browser window
MEM = re.compile(rb"mem: \d+ KiB total, (\d+) KiB used")
SLACK = 16384            # KiB the runtime may keep in chunks of its own
RAM = os.environ.get("HOSTILE_MEM", "128")   # the machine's memory, in MiB


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def machine(pages, port, d):
    tag = pages[0]
    ser, mon = os.path.join(d, tag + ".ser"), os.path.join(d, tag + ".mon")
    q = subprocess.Popen(["qemu-system-x86_64", "-m", RAM, "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser,
                          "-monitor", "unix:%s,server=on,wait=off" % mon,
                          "-netdev", "user,id=n", "-device", "e1000,netdev=n"] + KVM,
                         stderr=subprocess.DEVNULL)
    out, bad, notes = bytearray(), [], []
    try:
        def link(path):
            end = time.time() + 10
            while True:
                try:
                    s = socket.socket(socket.AF_UNIX)
                    s.connect(path)
                    return s
                except OSError:
                    if time.time() > end:
                        raise
                    time.sleep(0.05)

        # both lines are read all the time: a full one stops the machine
        def drain(s, keep):
            try:
                while True:
                    b = s.recv(4096)
                    if not b:
                        return
                    if keep:
                        out.extend(b)
            except OSError:
                pass
        s, m = link(ser), link(mon)
        threading.Thread(target=drain, args=(s, True), daemon=True).start()
        threading.Thread(target=drain, args=(m, False), daemon=True).start()
        at = [512, 384]

        def cmd(c, t=0.05):
            m.sendall(c.encode() + b"\n")
            time.sleep(t)

        def click(x, y):
            while at != [x, y]:
                dx, dy = max(-100, min(100, x - at[0])), max(-100, min(100, y - at[1]))
                cmd("mouse_move %d %d" % (dx, dy), 0.02)
                at[0] += dx
                at[1] += dy
            cmd("mouse_button 1", 0.1)
            cmd("mouse_button 0", 0.1)

        def typed(text):
            for c in text:
                cmd("sendkey " + KEYS.get(c, c))

        def until(rx, limit, since=0):
            end = time.time() + limit
            while time.time() < end:
                if b"KERNEL" in out:
                    return None
                f = re.compile(rx).search(bytes(out), since)
                if f:
                    return f
                time.sleep(0.05)
            return None

        def menu(n):
            cmd("sendkey esc", 0.3)
            for _ in range(n):
                cmd("sendkey down", 0.08)
            cmd("sendkey ret", 0.6)

        def used():
            here = len(out)
            menu(0)                                  # the Terminal is first
            typed("mem")
            cmd("sendkey ret", 0.1)
            f = until(MEM.pattern, 15, here)
            cmd("sendkey alt-f4", 0.4)
            return int(f.group(1)) if f else None

        until(rb"> ", 20)
        s.sendall(b"settings js 1\n")     # the pages say by script that they came
        time.sleep(0.5)
        s.sendall(b"apps builtin\n")                 # its `mem` answers on the console read here
        time.sleep(0.5)
        s.sendall(b"desktop\n")
        until(rb"turn:", 10)
        before = used()
        here = len(out)
        menu(BROWSER)
        until(rb"win Browser", 5, here)
        for p in pages:
            here = len(out)
            click(*BAR)
            typed("http://10.0.2.2:%d/%s.html" % (port, p))
            cmd("sendkey ret")
            t0 = time.time()
            # its script speaks, or, when the page is cut, the cut line does
            seen = until(p.encode() + rb" loaded|page cut", 30, here)
            if not seen:
                bad.append("%s: %s" % (p, "the machine panicked" if b"KERNEL" in out else "never loaded"))
            time.sleep(1.5)                          # the layout after the script
            if b"KERNEL" in out:
                bad.append(p + ": " + bytes(out[-260:]).decode("latin1").strip())
                return notes, bad
            shot = os.path.join(ROOT, "build", "shots", "hostile-%s.ppm" % p)
            cmd("screendump " + shot, 0.4)
            cutl = b"page cut" in bytes(out[here:])
            # what no machine this small can hold must say that it is not whole
            if p in ("hcells", "hspans") and int(RAM) <= 128 and not cutl:
                bad.append(p + ": cut without a word")
            notes.append("%s %.1fs%s" % (p, time.time() - t0, " cut" if cutl else ""))
        cmd("sendkey alt-f4", 0.8)
        after = used()
        if before is None or after is None:
            bad.append("no mem line (before %s, after %s)" % (before, after))
        elif after > before + SLACK:
            bad.append("%d KiB used after the pages, %d before" % (after, before))
        else:
            notes.append("mem %d -> %d KiB" % (before, after))
        return notes, bad
    finally:
        q.kill()
        q.wait()


BROWSER = 3


def main():
    want = sys.argv[1:] or PAGES
    os.makedirs(os.path.join(ROOT, "build", "shots"), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hostile-") as d:
        subprocess.run([sys.executable, os.path.join(ROOT, "test", "webhostile_pages.py"), d],
                       check=True, stdout=subprocess.DEVNULL)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=d))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        half = [want[0::2], want[1::2]]
        with ThreadPoolExecutor(2) as ex:
            done = list(ex.map(lambda w: machine(w, srv.server_port, d), [h for h in half if h]))
        srv.shutdown()
    bad = []
    for notes, b in done:
        print("hostilepages: " + "; ".join(notes))
        bad += b
    for b in bad:
        print("hostilepages: FAILED " + b)
    if not bad:
        print("hostilepages: passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
