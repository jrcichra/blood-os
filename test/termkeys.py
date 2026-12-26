#!/usr/bin/env python3
"""The Terminal program, used by hand: a command typed key by key on the desktop.

Its other checks hand it the command as an argument, and so never saw that
Enter did nothing. Here "lz", Backspace, an arrow key, "s" and Enter must run
`ls` and nothing else, in a window that was opened before the desktop.
"""
import re
import os, socket, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]


def main():
    d = tempfile.mkdtemp(prefix="termkeys-")
    ser, mon = os.path.join(d, "ser"), os.path.join(d, "mon")
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                          "-serial", "unix:%s,server=on,wait=off" % ser,
                          "-monitor", "unix:%s,server=on,wait=off" % mon] + KVM,
                         stderr=subprocess.DEVNULL)
    out = bytearray()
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

        s, m = link(ser), link(mon)

        # someone must read the console all the time: a full line stops the machine
        def drain(sock, keep):
            try:
                while True:
                    b = sock.recv(4096)
                    if not b:
                        return
                    if keep:
                        out.extend(b)
            except OSError:
                pass
        threading.Thread(target=drain, args=(s, True), daemon=True).start()
        threading.Thread(target=drain, args=(m, False), daemon=True).start()

        def until(needle, limit, what):
            end = time.time() + limit
            while time.time() < end:
                if needle in bytes(out):
                    return
                time.sleep(0.05)
            raise SystemExit("termkeys: FAILED, %s: %r" % (what, bytes(out[-300:])))

        until(b"> ", 20, "no prompt")
        s.sendall(b"run filldisk /home/big.txt 200\n")   # far over any small bound
        until(b"filldisk: wrote 200 KiB", 15, "no big file")
        s.sendall(b"run term &\n")
        until(b"win Terminal", 10, "no window")
        s.sendall(b"desktop\n")
        until(b"turn:", 10, "no desktop")
        for k in ("l", "z", "backspace", "up", "s", "ret"):
            m.sendall(("sendkey %s\n" % k).encode())
            time.sleep(0.15)
        until(b"term: ran ls code 0", 10, "the typed command did not run")
        # a file is read whole, by a path through a folder and however big it is
        names = {"/": "slash", ".": "dot", " ": "spc"}
        for line, least in (("cat demo/primes.bas", 20), ("cat /home/big.txt", 200 * 1024)):
            here = len(out)
            for c in line:
                m.sendall(("sendkey %s\n" % names.get(c, c)).encode())
                time.sleep(0.12)
            m.sendall(b"sendkey ret\n")
            end = time.time() + 20
            got = None
            while time.time() < end and not got:
                got = re.search(rb"term: ran cat code 0 bytes (\d+)", bytes(out[here:]))
                time.sleep(0.05)
            n = int(got.group(1)) if got else -1
            print("termkeys: %s gave %d bytes" % (line, n))
            if n < least:
                raise SystemExit("termkeys: FAILED, %s: %d bytes, at least %d wanted" % (line, n, least))
        print("termkeys: passed")
    finally:
        q.kill()
        q.wait()
        for p in (ser, mon):
            if os.path.exists(p):
                os.unlink(p)
        os.rmdir(d)


if __name__ == "__main__":
    sys.exit(main())
