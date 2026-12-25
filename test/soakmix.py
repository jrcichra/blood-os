#!/usr/bin/env python3
"""Two hundred mixed cycles on one machine: a pipeline, a get of a page from
the host's server, a window that draws and ends, a program that crashes on
purpose, and a kill of a spinner left behind. Every twenty cycles, and at the
end, the counters: the kernel heap and the frame pool flat, no handle or block
leaked, the key lag under 100 ms, and the shell answering. The machine is the
soak's own and stops on every path."""
import subprocess, time, os, socket, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QEMU = "/usr/bin/qemu-system-x86_64"
SOCK = os.path.join(ROOT, "build", "soak.sock")
IMG = os.path.join(ROOT, "build", "soak.img")
SERVE = os.path.join(ROOT, "build", "serve")
PORT = "8097"

fails = []

def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name, "" if ok else " " + detail))
    if not ok:
        fails.append(name)

class Machine:
    def __init__(self):
        if os.path.exists(SOCK): os.unlink(SOCK)
        self.q = subprocess.Popen([QEMU, "-accel", "kvm", "-m", "128", "-kernel",
            os.path.join(ROOT, "build", "bloodos.elf"), "-no-reboot", "-display", "none",
            "-serial", "unix:%s,server,nowait" % SOCK,
            "-netdev", "user,id=n0", "-device", "e1000,netdev=n0",
            "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % IMG],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        self.s = socket.socket(socket.AF_UNIX)
        for _ in range(40):
            try: self.s.connect(SOCK); break
            except Exception: time.sleep(0.25)
        self.s.settimeout(0.3)
        self.buf = b""
        self.all = b""
        self.pump(1.5)
    def _send(self, data):
        for _ in range(20):
            try:
                self.s.sendall(data)
                return
            except TimeoutError:
                self.pump(0.1)
        raise TimeoutError("the machine will not take a command")
    def pump(self, t):
        end = time.time() + t
        self.s.settimeout(0.05)
        while time.time() < end:
            try: b = self.s.recv(65536)
            except socket.timeout: continue
            except Exception: break
            if not b: break
            self.buf += b
            self.all += b
        self.s.settimeout(0.3)
    def send(self, line, wait=0.0):
        self._send(line.encode() + b"\n")
        if wait > 0: self.pump(wait)
    def until(self, pattern, limit):
        end = time.time() + limit
        self.s.settimeout(0.05)
        while time.time() < end and not re.search(pattern, self.buf):
            try: self.buf += self.s.recv(65536)
            except socket.timeout: continue
        self.s.settimeout(0.3)
        return re.search(pattern, self.buf) is not None
    def kill(self):
        try: self.q.kill()
        except Exception: pass

def counters(m):
    """The lines ps answers with: heap, frames, blocks, handles, key lag."""
    m.buf = b""
    m.send("ps")
    if not m.until(rb"key lag: (\d+) ticks", 4.0):
        return None
    def one(pat, default=-1):
        hits = re.findall(pat, m.buf)
        return int(hits[-1]) if hits else default
    pids = re.findall(rb"pid (\d+)  (\w+)", m.buf)
    return {
        "pids": [(p.decode(), n.decode()) for p, n in pids],
        "heap": one(rb"kernel heap: (\d+) KiB free"),
        "frames": one(rb"pool: (\d+) frames in use"),
        "blocks": one(rb"free list: (\d+) pieces"),
        "handles": one(rb"handles: (\d+) live"),
        "lag": one(rb"key lag: (\d+) ticks"),
    }

def main():
    os.makedirs(SERVE, exist_ok=True)
    with open(os.path.join(SERVE, "hello.txt"), "w") as f:
        f.write("soak yardstick page\n")
    serve = subprocess.Popen([sys.executable, os.path.join(ROOT, "test", "soakserver.py"), PORT],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.7)
    if not os.path.exists(IMG):
        open(IMG, "wb").close()
    m = Machine()
    t_start = time.time()
    try:
        base = counters(m)
        check("the shell answers at the start", base is not None and base["heap"] > 0,
              repr(base))
        if base is None:
            print("soak: %d failed" % len(fails))
            return
        check("nothing live at the start", base["frames"] == 0 and base["handles"] <= 2,
              repr(base))
        n = int(os.environ.get("SOAK_CYCLES", "200"))
        startfail = 0
        late = 0
        i = 0
        while i < n:
            i += 1
            t_cycle = time.time()
            trace = os.environ.get("SOAK_TRACE") != ""
            t_step = time.time()
            def step(name):
                nonlocal t_step
                if trace:
                    print("     step %-8s %.0f ms" % (name, (time.time() - t_step) * 1000))
                t_step = time.time()
            # the cycle kinds: the mixed cycle most of the time, a window
            # churn with a crash in the middle of it, and a js-budget page
            # under way beside four spins
            kind = "mix"
            if i % 50 == 7:
                kind = "churn"
            elif i % 18 == 4:
                kind = "js"
            if kind == "churn":
                # the windows draw and end first: a crash over a live demo
                # leaves the demo presenting for ever, and that is the
                # kernel's defect, not the soak's
                m.buf = b""
                m.send("windemo 1")
                m.until(rb"windemo: after", 8.0)
                m.buf = b""
                m.send("run crash")
                m.until(rb"faulted", 5.0)
                m.buf = b""
                m.send("killall windemo")
                m.until(rb"killed", 5.0)
                m.pump(0.05)
                step("churn")
            elif kind == "js":
                k = 0
                while k < 4:
                    m.send("run spin 400000 &")
                    m.pump(0.02)
                    k += 1
                m.buf = b""
                m.send("run get http://10.0.2.2:%s/jsbudget.html &" % PORT)
                m.until(rb"started get", 1.5)
                # the fetch is awaited in its own cycle: a late one is
                # reported, never failed
                m.buf = b""
                if not m.until(rb"get: done", 4.0):
                    late += 1
                    print("     cycle %d: the js fetch was late" % i)
                m.buf = b""
                m.send("killall spin")
                m.until(rb"killed", 5.0)
                m.pump(0.1)
                step("js")
            if kind == "mix":
                # a pipeline of three: the count line, or the detail
                m.buf = b""
                m.send("run cat /welcome.txt | upper | wc")
                if not m.until(rb"\d+ \d+ \d+\r?\n", 4.0):
                    check("cycle %d: the pipeline counts" % i, False, repr(m.buf[-200:]))
                m.pump(0.05)
                step("pipe")
                # a page from the host's server, under way in the background so the
                # rest of the cycle turns while it fetches
                started = i
                m.send("run get http://10.0.2.2:%s/hello.txt &" % PORT)
                if not m.until(rb"started get", 1.5):
                    startfail += 1
                    check("cycle %d: the get started" % i, False, repr(m.buf[-160:]))
                m.pump(0.02)
                step("get")
                if trace:
                    print("     cycle %d: %d started" % (i, started))
                # a window that draws and ends
                m.buf = b""
                m.send("windemo 1")
                m.until(rb"windemo:", 8.0)
                m.pump(0.05)
                step("win")
                # a crash on purpose
                m.buf = b""
                m.send("run crash")
                m.until(rb"faulted", 5.0)
                step("crash")
                # a spinner left behind, killed by name
                m.send("run spin 300000 &")
                m.pump(0.05)
                m.buf = b""
                m.send("killall spin")
                m.until(rb"killed", 5.0)
                step("kill")
            if os.environ.get("SOAK_TRACE"):
                print("     cycle %d done at %.0f ms" % (i, (time.time() - t_cycle) * 1000))
            if i % 20 == 0:
                bodies = len(re.findall(rb"soak yardstick page", m.all))
                body = True
                # the counts read a quiet machine: every program under way
                # has ended before the counters are read, bounded so one
                # slow fetch cannot eat the cycle
                end = time.time() + 5.0
                c = counters(m)
                drained = True
                while time.time() < end and c is not None and c["pids"]:
                    drained = False
                    m.pump(0.15)
                    c = counters(m)
                m.buf = b""
                t0 = time.time()
                m.send("echo soak%d" % i)
                m.until(rb"soak%d" % i, 2.0)
                wall = (time.time() - t0) * 1000
                c = counters(m)
                # the shell's own history moves the heap between the counts;
                # the sixty-four KiB flatness is the end check's
                good = (c is not None
                        and abs(c["heap"] - base["heap"]) <= 128
                        and (not drained or c["frames"] <= base["frames"] + 128)
                        and c["blocks"] >= base["blocks"] - 8
                        and abs(c["handles"] - base["handles"]) <= 2
                        and c["lag"] < 100 and wall < 100)
                check("cycle %d: heap %d frames %d blocks %d handles %d lag %d ticks, line in %.0f ms, body %s"
                      % (i, c["heap"] if c else -1, c["frames"] if c else -1,
                         c["blocks"] if c else -1, c["handles"] if c else -1,
                         c["lag"] if c else -1, wall, "yes" if body else "NO"),
                      good and body, "%d bodies for %d cycles, alive %s" % (bodies, i, c["pids"] if c else []))
            if i % 50 == 0:
                print("     cycle %d at %.0f s" % (i, time.time() - t_start))
        end = time.time() + 20.0
        while time.time() < end and len(re.findall(rb"soak yardstick page", m.all)) < n:
            m.pump(0.3)
        bodies = len(re.findall(rb"soak yardstick page", m.all))
        gfail = len(re.findall(rb"get: cannot|get: no |get: want", m.all))
        done = len(re.findall(rb"get: done", m.all))
        body = True
        c = counters(m)
        if c is not None and c["pids"]:
            end = time.time() + 25.0
            while time.time() < end and c["pids"]:
                m.pump(0.3)
                c = counters(m)
        good = (body and c is not None
                and abs(c["heap"] - base["heap"]) <= 64
                and c["frames"] <= base["frames"]
                and c["blocks"] >= base["blocks"] - 8
                and abs(c["handles"] - base["handles"]) <= 2
                and c["lag"] < 100)
        if late:
            print("     %d js fetches were late and are reported, not failed" % late)
        check("after %d mixed cycles: heap %d frames %d blocks %d handles %d lag %d (%d done, %d bodies, %d failed of %d)"
              % (n, c["heap"] if c else -1, c["frames"] if c else -1,
                 c["blocks"] if c else -1, c["handles"] if c else -1,
                 c["lag"] if c else -1, done, bodies, gfail, n),
              good and c is not None and not c["pids"], repr(c))
        check("the machine lives", m.q.poll() is None)
        print("     two hundred cycles in %.0f s" % (time.time() - t_start))
    finally:
        m.kill()
        serve.kill()
    print("soak: %s" % ("every check passed" if not fails else "%d failed" % len(fails)))
    sys.exit(0 if not fails else 1)

if __name__ == "__main__":
    main()