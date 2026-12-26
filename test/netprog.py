#!/usr/bin/env python3
"""TASK10 points 2, 4 and 6 in the machine, in under 60 s, waiting for text.

Boots the kernel headless exactly as test/boot.sh does, then drives the serial
console from Python so a server can be started, a background load hung, and a
new prompt waited for after every line (lines typed while the machine is busy
are lost). Point 2 fetches a page from a local server and a hostile one; point
4 renders a page to a PNG; point 6 hangs a load in the background and checks
the shell still answers, `ps` shows it and `kill` ends it.
"""
import os
import re
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
BODY = b"hello from netprog\n"
FAIL = []


def note(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAIL.append(what)


class Server(threading.Thread):
    """serve answers with a fixed body; hang accepts and says nothing."""

    def __init__(self, hang):
        super().__init__(daemon=True)
        self.hang = hang
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.stop = False

    def run(self):
        self.sock.settimeout(0.5)
        while not self.stop:
            try:
                c, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if self.hang:
                continue
            try:
                c.settimeout(2)
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = c.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                head = ("HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n"
                        "Content-Length: %d\r\n\r\n" % len(BODY)).encode()
                c.sendall(head + BODY)
            except OSError:
                pass
            finally:
                c.close()

    def close(self):
        self.stop = True
        self.sock.close()


class Machine:
    def __init__(self):
        kvm = os.access("/dev/kvm", os.W_OK)
        cmd = ["qemu-system-x86_64", "-m", "128", "-kernel", "build/bloodos.elf",
               "-no-reboot", "-display", "none", "-monitor", "none", "-serial", "stdio",
               "-netdev", "user,id=net0", "-device", "e1000,netdev=net0"]
        cmd += (["-accel", "kvm", "-cpu", "host"] if kvm else ["-cpu", "max"]) + ["-accel", "tcg"]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
        self.text = ""
        self.lock = threading.Lock()
        self.last_pid = None
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            b = self.p.stdout.read(1)
            if not b:
                return
            with self.lock:
                self.text += b.decode("utf-8", "replace")

    def _count(self):
        with self.lock:
            return self.text.count("\n> ")

    def _wait_count(self, want, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if self._count() >= want:
                return True
            time.sleep(0.05)
        return False

    def wait_for(self, pat, timeout):
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                mo = re.search(pat, self.text)
                if mo:
                    if mo.lastindex:
                        self.last_pid = mo.group(1)
                    return True
            time.sleep(0.05)
        return False

    def send(self, line):
        self.p.stdin.write((line + "\r").encode())
        self.p.stdin.flush()

    def cmd(self, line, marker=None, timeout=30):
        """Type a line only once a prompt is up; wait for the marker and the prompt it earns."""
        base = self._count()
        self.send(line)
        ok = True
        if marker is not None:
            ok = self.wait_for(marker, timeout)
        return ok and self._wait_count(base + 1, timeout)

    def tail(self, n=600):
        with self.lock:
            return self.text[-n:]

    def close(self):
        try:
            self.send("off")
        except OSError:
            pass
        time.sleep(0.5)
        self.p.kill()
        self.p.wait()


def main():
    t0 = time.time()
    http = Server(hang=False)
    hang = Server(hang=True)
    http.start()
    hang.start()
    m = Machine()
    try:
        if not m._wait_count(1, 30):
            note(False, "machine reached the prompt")
            return 1
        m.send("")  # absorb the dropped first byte
        m._wait_count(2, 10)

        # point 2: a page from our own server, then a hostile one
        ok2 = m.cmd("run get http://10.0.2.2:%d/hello.txt" % http.port,
                    marker=re.escape(BODY.decode()), timeout=20)
        note(ok2, "point 2: get prints the page from the server")
        note(m.cmd("run badnet", timeout=20), "point 2: the hostile program ends, shell answers")
        note(m.cmd("socks", timeout=10), "point 2: socks answers after the hostile run")

        # point 4: the browser renders a page to a PNG in the machine
        ok4 = m.cmd("run browser file:///demo/color.html /out.png",
                    marker=r"browser\(machine\): /out\.png", timeout=45)
        note(ok4, "point 4: browser wrote /out.png")
        if not ok4:
            print("--- tail ---\n" + m.tail(700))

        # point 6: a load that never answers, in the background
        b6 = m._count()
        m.send("run get http://10.0.2.2:%d/x &" % hang.port)
        ok6a = m.wait_for(r"started get, pid (\d+)", 10)
        pid = m.last_pid if ok6a else None
        note(ok6a, "point 6: the hung load starts in the background")
        ok6b = m.cmd("ps", marker=r"\bget\b", timeout=10)
        note(ok6b, "point 6: ps shows the hung program while the shell answers")
        if pid:
            bk = m._count()
            m.send("kill %s" % pid)
            ok6c = m._wait_count(bk + 1, 10)
        else:
            ok6c = False
        note(ok6c, "point 6: kill ends it and the shell still answers")
        m.send("echo alive")
        note(m.wait_for(r"echo alive", 10), "point 6: a hung page stopped nothing")
    finally:
        http.close()
        hang.close()
        m.close()
    note(time.time() - t0 < 60, "under 60 s (%.1f)" % (time.time() - t0))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())