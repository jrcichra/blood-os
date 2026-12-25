#!/usr/bin/env python3
"""The console queue under volume: 5000 numbered lines reach the serial port
once each and in order, from two writers. The shell's own `cat` prints a file
that `lines` wrote, `lines -` writes the numbers from a program's serial
side, and `lines +` writes them with the last line open, which the queue
closes at the end of the write. Every line is checked: none lost, none
doubled, none out of order."""
import os, re, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SER = os.path.join(ROOT, "build", "lines.ser")
MON = os.path.join(ROOT, "build", "lines.mon")
COUNT = 5000


def unlink_all():
    for f in (SER, MON):
        try:
            os.unlink(f)
        except OSError:
            pass


def main():
    unlink_all()
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-kernel",
                          os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot",
                          "-display", "none",
                          "-serial", "unix:%s,server,nowait" % SER,
                          "-monitor", "unix:%s,server,nowait" % MON],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ser = None
    for _ in range(40):
        try:
            ser = socket.socket(socket.AF_UNIX)
            ser.connect(SER)
            break
        except Exception:
            ser = None
            time.sleep(0.25)
    if ser is None:
        print("lines: the machine never came up", flush=True)
        q.kill()
        return 1
    ser.settimeout(0.5)
    sout = bytearray()
    fails = []

    def pump(t):
        end = time.time() + t
        while time.time() < end:
            try:
                b = ser.recv(65536)
            except socket.timeout:
                continue
            except Exception:
                return
            if not b:
                return
            sout.extend(b)

    def command(line, limit, why):
        """Sends a line and waits for the next prompt: the command is done.
        Returns the offset in the transcript where the command's output starts."""
        mark = len(sout)
        ser.sendall(line.encode() + b"\n")
        end = time.time() + limit
        while time.time() < end:
            pump(0.2)
            if sout[mark:].count(b"> ") >= 1 and sout.endswith(b"> "):
                return mark
        fails.append("timeout: %s (%s)" % (line, why))
        return None

    def check(name, mark):
        text = bytes(sout[mark:]).replace(b"\r", b"").decode("latin-1")
        got = [ln for ln in text.split("\n") if re.fullmatch(r"\d+", ln)]
        want = [str(k) for k in range(1, COUNT + 1)]
        if got == want:
            print("lines: %s: all %d lines once, in order" % (name, COUNT), flush=True)
            return
        seen = set()
        dup = [g for g in got if g in seen or seen.add(g)]
        have = set(got)
        missing = [w for w in want if w not in have]
        pos = next((i for i, (g, w) in enumerate(zip(got, want)) if g != w),
                   min(len(got), len(want)))
        fails.append("%s: got %d lines, want %d; first difference at line %d; "
                     "%d duplicates, %d missing"
                     % (name, len(got), len(want), pos + 1, len(dup), len(missing)))
        k = text.find("\n10\n")
        fails.append("%s: raw after 10: %r" % (name, text[k:k + 80] if k >= 0 else text[:80]))
        fails.append("%s: first missing %s; around the gap %s" % (name, missing[:6], got[max(0, pos - 4):pos + 4]))

    pump(2.0)
    if b"> " not in sout:
        print("lines: no prompt", flush=True)
        q.kill()
        return 1

    if command("run lines /numbered.txt", 60, "the file is written") is not None:
        mark = command("cat /numbered.txt", 120, "cat prints the file")
        if mark is not None:
            check("cat of the file", mark)
    mark = command("run lines -", 120, "the program writes to the serial line")
    if mark is not None:
        check("the program's own writes", mark)
    mark = command("run lines +", 120, "the program writes with its last line open")
    if mark is not None:
        # the last line stands open on the port: its bytes go out raw, right
        # after 4999's newline, and get no newline of their own
        text = bytes(sout[mark:]).replace(b"\r", b"").decode("latin-1")
        closed = [ln for ln in text.split("\n") if re.fullmatch(r"\d+", ln)]
        want = [str(k) for k in range(1, COUNT)]
        if closed != want:
            fails.append("lines +: got %d closed lines, want %d; first difference at line %d"
                         % (len(closed), len(want),
                            next((i + 1 for i, (g, w) in enumerate(zip(closed, want)) if g != w),
                                 min(len(closed), len(want)) + 1)))
        elif not re.search(r"\n4999\n5000", text):
            fails.append("lines +: the open last line never reached the port")
        elif text.split("\n4999\n5000", 1)[1].startswith("\n"):
            fails.append("lines +: the open last line got a newline of its own")
        else:
            print("lines: the program's writes without a closing newline: all %d lines "
                  "once, in order, the last standing open" % COUNT, flush=True)

    ser.sendall(b"off\n")
    pump(1.0)
    q.kill()
    unlink_all()
    if fails:
        for f in fails:
            print("lines: " + f, flush=True)
        return 1
    print("lines: passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
