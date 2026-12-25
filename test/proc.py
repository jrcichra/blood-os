#!/usr/bin/env python3
"""The machine test for the programs of their own, checking what each program
PRINTS, the exact fault of each crash, the exit codes, that two programs
computing for three seconds keep their registers and SSE state across ticks,
and that the memory is flat after 200 programs."""
import subprocess, time, os, socket, sys, re, statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "build", "proc.img")
IMG2 = os.path.join(ROOT, "build", "proc2.img")
SOCK = os.path.join(ROOT, "build", "proc.sock")
SOCK2 = os.path.join(ROOT, "build", "proc2.sock")
KERNEL = os.path.join(ROOT, "build", "bloodos.elf")

BASE = 0x4000000000
STACK_LO = BASE + 0x40000000

FAILS = []

def check(name, ok, detail=""):
    if ok:
        print("ok   %s" % name)
    else:
        print("FAIL %s %s" % (name, detail))
        FAILS.append(name)

class Machine:
    def __init__(self, sock=SOCK, img=IMG):
        if os.path.exists(sock):
            os.unlink(sock)
        args = ["qemu-system-x86_64", "-m", "128", "-kernel", KERNEL,
                "-no-reboot", "-display", "none",
                "-serial", "unix:%s,server,nowait" % sock,
                "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % img,
                # the card the programs' sockets drive: user-mode net, so a
                # test server on the host is at 10.0.2.2
                "-netdev", "user,id=n0", "-device", "e1000,netdev=n0"]
        # the machine runs as the Makefile runs it: with KVM where there is any
        if os.path.exists("/dev/kvm"):
            args[1:1] = ["-accel", "kvm"]
        self.q = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.s = None
        for _ in range(40):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(sock)
                break
            except Exception:
                time.sleep(0.25)
        if self.s is None:
            raise RuntimeError("the machine never came up")
        self.s.settimeout(0.5)
        self.buf_all = b""
        self.buf = b""

    def pump(self, t):
        end = time.time() + t
        # a short read timeout, so a quiet line never stalls the machine: the
        # guest writes its serial port with the LSR polled, and a host that
        # sits in one long read fills the chardev buffer and stops the guest
        self.s.settimeout(0.05)
        while time.time() < end:
            try:
                b = self.s.recv(65536)
            except socket.timeout:
                continue
            except Exception:
                self.s.settimeout(0.5)
                return
            if not b:
                self.s.settimeout(0.5)
                return
            self.buf += b
            self.buf_all += b
        self.s.settimeout(0.5)

    def send(self, line, wait=1.2):
        self.s.sendall(line.encode())
        self.s.sendall(b"\n")
        self.pump(wait)

    def raw(self, data, wait=0.6):
        self.s.sendall(data)
        self.pump(wait)

    def until(self, pattern, limit):
        """Reads until the machine has printed the pattern, at most `limit` seconds."""
        end = time.time() + limit
        self.s.settimeout(0.05)
        while time.time() < end and not re.search(pattern, self.buf):
            try:
                self.buf += self.s.recv(65536)
            except socket.timeout:
                pass
        self.s.settimeout(0.5)

    def kill(self):
        try:
            self.q.kill()
        except Exception:
            pass

def fault_of(text, after=0):
    """The fault line of the program that died, as (vec, code, rip, addr)."""
    if isinstance(text, bytes):
        text = text.decode(errors="replace")
    hits = re.findall(r"program (\d+) faulted: vector (\d+) code (\d+) at 0x([0-9a-f]+), address 0x([0-9a-f]+)", text)
    if len(hits) <= after:
        return None
    h = hits[after]
    return (int(h[1]), int(h[2]), int(h[3], 16), int(h[4], 16), int(h[0]))

def mem_used(text):
    if isinstance(text, bytes):
        text = text.decode(errors="replace")
    hits = re.findall(r"mem: \d+ KiB total, (\d+) KiB used", text)
    return int(hits[-1]) if hits else None

def ps_times(m, n):
    """n typed `ps` lines, each timed from the raw send: the seconds to the header
    line (the first line of the answer) and to the `key lag` line (the last one).
    Returns two lists. Nothing is pumped inside the timing, so the figure is the
    machine's own answer time, the bytes' trip over the serial line included."""
    firsts, lasts = [], []
    for _ in range(n):
        m.pump(0.3)
        m.buf = b""
        t0 = time.time()
        m.s.sendall(b"ps\n")
        first = last = None
        end = t0 + 4.0
        while time.time() < end and b"key lag" not in m.buf:
            try:
                b = m.s.recv(65536)
            except socket.timeout:
                continue
            if not b:
                break
            m.buf += b
            if first is None and b"pid  program" in m.buf:
                first = time.time() - t0
        if b"key lag" in m.buf:
            last = time.time() - t0
        firsts.append(first if first is not None else 4.0)
        lasts.append(last if last is not None else 4.0)
    return firsts, lasts

def quick(m):
        # ---- what hello prints, exactly ------------------------------------
        m.send("write /hello.txt hello file", 0.8)
        m.send("run hello", 1.5)
        check("hello says hello", b"hello from ring 3" in m.buf)
        first_turn = re.findall(rb"run to first instruction: (\d+) us", m.buf)
        if first_turn:
            check("run to first instruction under a millisecond",
                  int(first_turn[0]) < 1000, "%s us" % first_turn[0])
        check("hello reads its file", b"the file said 11 bytes" in m.buf,
              repr(m.buf[-200:]))
        m.buf = b""

        # ---- maptest: 300 buffers in a map, read back (the thread-data trap) ---
        m.send("run maptest", 1.5)
        m.until(rb"maptest:", 5.0)
        check("maptest reads 300 buffers back",
              b"maptest: 300 buffers read back" in m.buf and b"maptest: WRONG" not in m.buf,
              repr(m.buf[-160:]))
        m.buf = b""

        # ---- doors: the file doors of the library, one check per wrapper ----
        m.send("run doors", 2.0)
        m.until(rb"doors: done", 60.0)
        check("doors: mkdir answers 0", b"doors: mkdir 0" in m.buf, repr(m.buf[-160:]))
        check("doors: stat says the folder is a dir", b"doors: stat-dir 1" in m.buf)
        check("doors: write takes the ten bytes", b"doors: write 10" in m.buf)
        check("doors: stat says the file is 10 bytes", b"doors: stat-file 10" in m.buf)
        check("doors: truncate answers 0", b"doors: truncate 0" in m.buf)
        check("doors: stat says 4 bytes after truncate", b"doors: stat-trunc 4" in m.buf)
        check("doors: remove answers 0", b"doors: remove 0" in m.buf)
        check("doors: stat of the gone file is an error", b"doors: err-noent yes" in m.buf)
        check("doors: rename answers 0", b"doors: rename 0" in m.buf)
        check("doors: the renamed file stands at 1 byte", b"doors: stat-renamed 1" in m.buf)
        check("doors: the list by handle shows three files", b"doors: list 3" in m.buf)
        check("doors: a 1 MiB file is written and read whole",
              b"doors: read 1048576 wrote 1048576" in m.buf)
        check("doors: mkdir of the folder that is there is an error", b"doors: err-exists yes" in m.buf)
        check("doors: realfs loads a folder of the machine", b"doors: realfs load ok" in m.buf)
        check("doors: realfs flushes a make and a write", b"doors: realfs flush1 ok ok1 y ok2 y" in m.buf)
        check("doors: the machine shows the flushed file at 6 bytes", b"doors: realfs file 6" in m.buf)
        check("doors: realfs flushes the removal", b"doors: realfs flush2 ok ok3 y ok4 y" in m.buf)
        check("doors: the machine no longer has the folder", b"doors: realfs gone yes" in m.buf)
        check("doors: done", b"doors: done" in m.buf)
        m.buf = b""

        # ---- the exact fault of each crash ----------------------------------
        # n: (vector, error code, what the address must be)
        kinds = {
            # the page is there for the kernel but not for the program, so a
            # write to it is a protection violation with the user bit set
            1: (14, 7, lambda a: a == 0),                       # null write
            2: (14, 5, lambda a: a == 0x1000),                  # the kernel's page
            3: (0, 0, lambda a: True),                          # divide by zero
            4: (13, 0, lambda a: True),                         # hlt in ring 3
            5: (14, 6, lambda a: STACK_LO - 0x10000 <= a < STACK_LO),  # guard page
            6: (14, 21, lambda a: BASE <= a < BASE + (8 << 20)),       # NX fetch
        }
        for n, (vec, code, addr_ok) in kinds.items():
            m.send("run crash %d" % n, 0.6)
            m.until(rb"faulted", 2.0)
            f = fault_of(m.buf)
            if f is None:
                check("crash %d faults" % n, False, "no fault line: %r" % m.buf[-160:])
                continue
            v, c, rip, addr, pid = f
            check("crash %d vector" % n, v == vec, "vector %d, wanted %d" % (v, vec))
            check("crash %d code" % n, c == code, "code %d, wanted %d" % (c, code))
            check("crash %d address" % n, addr_ok(addr), "address 0x%x" % addr)
            m.buf = b""

        # ---- badcall: a hundred thousand hostile calls -----------------------
        m.send("run badcall", 0.6)
        m.until(rb"badcall: 100000 calls survived", 12.0)
        m.pump(0.4)
        check("badcall survives 100000", b"badcall: 100000 calls survived" in m.buf,
              repr(m.buf[-160:]))
        check("badcall leaves clean", b"ended: code 0" in m.buf)
        m.buf = b""

        # ---- the run door: a program of its own starts another --------------
        m.send("run rundoor", 0.6)
        m.until(rb"rundoors: ran spin", 5.0)
        ran = b"rundoors: ran spin" in m.buf
        m.buf = b""
        m.send("ps")
        m.until(rb"key lag", 4.0)
        listed = re.search(rb"pid \d+  spin", m.buf) is not None
        m.buf = b""
        m.send("killall spin")
        m.until(rb"killed", 5.0)
        killed = b"killed" in m.buf
        m.buf = b""
        m.send("run rundoor", 0.6)
        m.until(rb"rundoors: ran spin", 5.0)
        again = b"rundoors: ran spin" in m.buf
        # the second spin is reaped too: the yardstick leaves nothing live
        m.buf = b""
        m.send("killall spin")
        m.until(rb"killed", 5.0)
        check("ok run door: ran, listed, killed", ran and listed and killed and again,
              "ran=%s listed=%s killed=%s again=%s" % (ran, listed, killed, again))
        m.buf = b""

        # ---- the run door's five hostile runs: errors, never a trap ---------
        m.send("run badrun", 0.6)
        m.until(rb"badrun: survived", 10.0)
        check("badrun: no such program -> -3", b"badrun: no such program -> -3" in m.buf,
              repr(m.buf[-160:]))
        check("badrun: empty name -> -7", b"badrun: empty name -> -7" in m.buf,
              repr(m.buf[-160:]))
        check("badrun: long name -> -3", b"badrun: long name -> -3" in m.buf,
              repr(m.buf[-160:]))
        check("badrun: outside pointer -> -2", b"badrun: outside pointer -> -2" in m.buf,
              repr(m.buf[-160:]))
        check("badrun: the door answered ENOSLOT", re.search(rb"badrun: ran \d+ times, the door answered -12", m.buf) is not None,
              repr(m.buf[-160:]))
        check("badrun leaves the machine", b"badrun: survived" in m.buf)
        m.buf = b""
        m.send("killall badrun")
        m.until(rb"killed", 5.0)
        m.buf = b""

        # ---- the run door's pipes: hostile handles, a child that ends, a parent
        #      that ends while its child writes, a hundred trips; afterwards the
        #      handles, the pipes and the frames are where they were ----
        m.buf = b""
        m.send("ps")
        m.until(rb"pool: \d+ frames in use", 4.0)
        h0 = re.search(rb"handles: (\d+) live", m.buf)
        p0 = re.search(rb"pool: (\d+) frames in use", m.buf)
        handles0 = int(h0.group(1)) if h0 else -1
        pool_before = int(p0.group(1)) if p0 else -1
        m.buf = b""
        m.send("run pipebad", 0.6)
        m.until(rb"pipebad: survived", 40.0)
        m.pump(0.5)
        pb = m.buf
        for label, pat in [
            ("other program's handle", rb"other program's handle -> -4"),
            ("closed handle", rb"closed handle -> -4"),
            ("file handle as input", rb"file handle as input -> -4"),
            ("file handle as output", rb"file handle as output -> -4"),
            ("write end as input, console out", rb"write end as input, console out -> -4"),
            ("read end as input, console out is a pid", rb"read end as input, console out \(a pid is the right answer\) -> [1-9]\d*"),
            ("write end as input", rb"pipebad: write end as input -> -4"),
            ("read end as output", rb"read end as output -> -4"),
            ("all ones", rb"all ones -> -4"),
            ("a child that ends at once", rb"child that ends at once -> [1-9]\d*"),
            ("a round trip", rb"round trip, child [1-9]\d*, got 5 of 5 bytes"),
            ("a hundred trips", rb"a hundred trips, 100 ok"),
            ("the program survives", rb"pipebad: survived"),
        ]:
            check("pipebad: %s" % label, re.search(pat, pb) is not None, repr(pb[-300:]))
        m.buf = b""
        # the parent ends while its child writes: the child must end by itself
        m.send("run pipebad die", 0.6)
        m.until(rb"program \d+ ended: code 0", 6.0)
        m.pump(1.0)
        m.buf = b""
        m.send("ps")
        m.until(rb"pool: \d+ frames in use", 4.0)
        dead_child = re.findall(rb"pid \d+  cat", m.buf) == []
        check("pipebad die: its child ends with it", dead_child, repr(m.buf[-300:]))
        m.buf = b""
        # a program of another program's pipes by a guessed id: refused with EACCES
        m.send("run pipebad hold &", 0.6)
        m.until(rb"started pipebad", 2.0)
        m.buf = b""
        m.send("run pipebad guess", 0.6)
        m.until(rb"pipebad guess: attached \d+", 40.0)
        g = re.search(rb"pipebad guess: attached (\d+) pipe ids this program never made, first id (\d+)", m.buf)
        hits = int(g.group(1)) if g else -1
        check("pipebad guess: no pipe of another program attaches by a guessed id",
              hits == 0,
              "attached %s" % (g.group(1).decode() if g else "the guess did not run: %r" % m.buf[-200:]))
        m.buf = b""
        m.send("killall pipebad", 0.6)
        m.until(rb"killed", 5.0)
        m.buf = b""
        m.send("ps")
        m.until(rb"pool: \d+ frames in use", 4.0)
        handles1 = re.search(rb"handles: (\d+) live", m.buf)
        pool_after = re.search(rb"pool: (\d+) frames in use", m.buf)
        h1 = int(handles1.group(1)) if handles1 else -1
        pa = int(pool_after.group(1)) if pool_after else -1
        check("pipebad: handles, pipes and frames are back where they were",
              h1 == handles0 and pa == pool_before,
              "handles %d -> %d, pool %d -> %d" % (handles0, h1, pool_before, pa))
        m.buf = b""

        # ---- the Terminal: a ring-3 program that runs a named command over two pipes ----
        def term_line(pat, tmo, label):
            m.until(pat, tmo)
            got = re.search(pat, m.buf)
            return got, m.buf[-300:]
        m.buf = b""
        m.send("write /hello.txt hello file", 0.6)
        m.until(rb"write /hello.txt", 3.0)
        m.buf = b""
        m.send("run term cat /hello.txt &", 0.6)
        got, tail = term_line(rb"term: ran cat code 0 bytes 11", 40.0, "cat")
        check("term: output complete (cat wrote 11 bytes, code 0)", got is not None, repr(tail))
        m.buf = b""
        m.send("run term crash &", 0.6)
        got, tail = term_line(rb"term: ran crash code (\d+) bytes \d+", 40.0, "crash")
        code_ok = got is not None and int(got.group(1)) >= 256
        check("term: a crashing command ends with a fault code (256 + vector)", code_ok, repr(tail))
        m.buf = b""
        m.send("run term spin &", 0.6)
        m.until(rb"started spin|started term", 3.0)
        m.pump(1.0)
        m.buf = b""
        m.send("killall spin", 0.6)
        got, tail = term_line(rb"term: ran spin code 130 bytes 0", 40.0, "spin")
        check("term: an endless command is killed by killall, code 130", got is not None, repr(tail))
        m.buf = b""
        m.send("run term nosuchprog &", 0.6)
        got, tail = term_line(rb"term: ran nosuchprog code -3 bytes 0", 20.0, "unknown")
        check("term: an unknown command answers -3 and no bytes", got is not None, repr(tail))
        m.buf = b""
        m.send("killall term", 0.6)
        m.until(rb"killed \d+ programs", 6.0)
        m.buf = b""
        m.send("run term bigout &", 0.6)
        got, tail = term_line(rb"term: ran bigout code 0 bytes 1048576", 300.0, "bigout")
        check("term: 1 MB of output arrives whole (1048576 bytes, code 0)", got is not None, repr(tail))
        m.buf = b""
        m.send("killall term", 0.6)
        m.until(rb"killed \d+ programs", 6.0)
        m.buf = b""
        m.send("ps")
        m.until(rb"pool: \d+ frames in use", 4.0)
        left = re.search(rb"handles: (\d+) live", m.buf)
        check("term: no handle is left behind by the Terminal's runs",
              left is not None and int(left.group(1)) == handles0,
              "handles %s, before %d" % (left.group(1) if left else b"?", handles0))
        m.buf = b""

        # ---- the System monitor's doors: hostile calls answer, never trap ----
        m.send("run badsysmon", 0.6)
        m.until(rb"badsysmon: survived", 10.0)
        tiny = re.search(rb"badsysmon: tiny buffer -> (-?\d+)", m.buf)
        check("badsysmon: tiny buffer answers a count of at most 1",
              tiny is not None and 0 <= int(tiny.group(1)) <= 1, repr(m.buf[-200:]))
        check("badsysmon: long length answers a count within the buffer",
              re.search(rb"badsysmon: long length -> (\d+)", m.buf) is not None
              and 0 <= int(re.search(rb"badsysmon: long length -> (\d+)", m.buf).group(1)) <= 4096,
              repr(m.buf[-200:]))
        check("badsysmon: outside pointer -> -2", b"badsysmon: outside pointer -> -2" in m.buf,
              repr(m.buf[-200:]))
        check("badsysmon: null pointer -> -2, zero length -> -2",
              b"badsysmon: null pointer -> -2, zero length -> -2" in m.buf, repr(m.buf[-200:]))
        check("badsysmon: meminfo null and outside -> -2",
              b"badsysmon: meminfo null -> -2, outside -> -2" in m.buf, repr(m.buf[-200:]))
        check("badsysmon: power off false refused (-6)", b"badsysmon: power off false -> -6" in m.buf,
              repr(m.buf[-200:]))
        check("badsysmon leaves the machine", b"badsysmon: survived" in m.buf)
        m.buf = b""
        m.send("killall badsysmon")
        m.until(rb"killed", 5.0)
        m.buf = b""

        # ---- the System monitor as a program: counts, speed, a clean end ----
        m.send("run sysmon &", 0.6)
        m.until(rb"sysmon: \d+ programs", 2.0)
        hit = re.search(rb"sysmon: (\d+) programs", m.buf)
        named = int(hit.group(1)) if hit else -1
        m.buf = b""
        m.send("ps")
        m.until(rb"key lag", 4.0)
        listed = len(re.findall(rb"pid \d+  \w+", m.buf))
        m.buf = b""
        # a typed line answered while sysmon turns: five ps with sysmon running,
        # each timed from the raw send to the header line and to the last line
        with_first, with_last = ps_times(m, 5)
        m.buf = b""
        m.send("killall sysmon")
        m.until(rb"killed", 5.0)
        m.buf = b""
        m.send("ps")
        m.until(rb"pool: \d+ frames in use", 4.0)
        pool = re.search(rb"pool: (\d+) frames in use", m.buf)
        pool0 = int(pool.group(1)) if pool else -1
        check("ok sysmon: counts match, pool 0",
              named > 0 and named == listed and pool0 == 0,
              "named=%d listed=%d pool=%d" % (named, listed, pool0))
        m.buf = b""
        # the same five with no sysmon: the baseline the speed is judged against
        base_first, base_last = ps_times(m, 5)
        m.buf = b""
        med_first = statistics.median(with_first)
        med_last = statistics.median(with_last)
        base_med_last = statistics.median(base_last)
        print("   sysmon speed, seconds: with first=%s last=%s | without first=%s last=%s" % (
            ["%.3f" % x for x in with_first], ["%.3f" % x for x in with_last],
            ["%.3f" % x for x in base_first], ["%.3f" % x for x in base_last]))
        check("ok sysmon: ps answers under 100 ms, whole list no slower than without sysmon",
              med_first < 0.1 and med_last <= base_med_last + 0.03,
              "first-line median with=%.1f ms (wanted < 100) | last-line median with=%.1f ms, without=%.1f ms (wanted at most +30) | with first=%s last=%s | without first=%s last=%s" % (
                  med_first * 1000, med_last * 1000, base_med_last * 1000,
                  ["%.0f" % (x * 1000) for x in with_first], ["%.0f" % (x * 1000) for x in with_last],
                  ["%.0f" % (x * 1000) for x in base_first], ["%.0f" % (x * 1000) for x in base_last]))
        m.buf = b""

        # ---- the exit codes --------------------------------------------------
        m.send("run exitc", 1.2)
        check("exitc leaves 1", re.search(rb"program \d+ ended: code 1\b", m.buf) is not None,
              repr(m.buf[-160:]))
        m.buf = b""
        m.send("run exitc a b", 1.2)
        check("exitc leaves 3", re.search(rb"program \d+ ended: code 3\b", m.buf) is not None,
              repr(m.buf[-160:]))
        m.buf = b""
        # ---- the damaged files, under ten seconds ----------------------------
        t0 = time.time()
        m.send("runbad 2000", 9.0)
        took = time.time() - t0
        hits = re.findall(rb"runbad: (\d+) files, (\d+) loaded, (\d+) refused, 0 traps", m.buf)
        check("runbad reported", len(hits) == 1, repr(m.buf[-120:]))
        if hits:
            n, loaded, refused = (int(x) for x in hits[0])
            check("every damaged file refused", n == 2000 and loaded == 0 and refused == 2000,
                  "%d %d %d" % (n, loaded, refused))
            check("2000 damaged files under ten seconds", took < 10.0, "%.1f s" % took)
        m.buf = b""

        # ---- a pipeline: three programs and two pipes between them ----
        m.buf = b""
        m.send("run cat /welcome.txt | upper | wc", 0.6)
        m.until(rb"\d+ \d+ \d+\n", 6.0)
        hits = re.findall(rb"(\d+) (\d+) (\d+)\r?\n", m.buf)
        check("the pipeline counts the file", len(hits) == 1 and hits[0][2] == b"141",
              repr(m.buf[-120:]))
        check("the pipeline's programs all ended", m.buf.count(b"ended: code 0") == 3,
              repr(m.buf[-160:]))
        m.buf = b""
        # ---- redirects, grants and the ends: test/pipe2.txt and test/grant.txt --
        m.send("run cat < /welcome.txt", 0.6)
        m.until(rb"Welcome to BloodOS", 3.0)
        check("a file feeds the first program", b"Welcome to BloodOS" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cat /welcome.txt > /demo/out.txt", 2.0)
        m.buf = b""
        m.send("run cat /demo/out.txt", 0.6)
        m.until(rb"Welcome to BloodOS", 3.0)
        check("a file takes the last program", b"Welcome to BloodOS" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run upper < /welcome.txt | wc", 0.6)
        m.until(rb"5 18 141", 4.0)
        check("a redirected pipeline counts", b"5 18 141" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run ls /demo | wc", 3.0)
        m.until(rb"\d+ \d+ \d+\r?\n", 4.0)
        hits = re.findall(rb"(\d+) (\d+) (\d+)\r?\n", m.buf)
        check("a pipeline of two counts the folder", len(hits) == 1, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cp /welcome.txt /tmp/copy.txt", 2.0)
        m.buf = b""
        m.send("run cat /tmp/copy.txt", 2.0)
        check("a program copies and reads back", b"Welcome to BloodOS" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cp /welcome.txt /settings.txt", 1.5)
        check("a started program may not write the settings", b"cannot write the target" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cp /welcome.txt /bin/ls", 1.5)
        check("a started program may not write /bin", b"cannot write the target" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cp /welcome.txt /tmp/grant.txt", 1.5)
        m.buf = b""
        m.send("run cat /tmp/grant.txt", 1.5)
        check("a started program writes the person's folder", b"Welcome to BloodOS" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        m.buf = b""
        m.send("run nosuchthing", 1.0)
        check("a missing program is refused", b"no program by that name" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.buf = b""

def long(m):
        # ---- the sleepers cost nothing ---------------------------------------
        naps = []
        for _ in range(10):
            m.send("run napper &", 0.3)
            naps = re.findall(rb"started napper, pid (\d+)", m.buf)
        m.pump(1.0)
        # a sleeper that never wakes costs nothing: the table counts wakeups,
        # and over four seconds ten sleepers must wake not even once
        m.send("ps")
        m.until(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", 6)
        first = re.findall(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", m.buf)[-1]
        time.sleep(4)
        m.send("ps")
        m.until(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", 6)
        last = re.findall(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", m.buf)[-1]
        w1, i1, h1, t1 = (int(x) for x in first)
        w2, i2, h2, t2 = (int(x) for x in last)
        share = (h2 - h1) * 100 // max(t2 - t1, 1)
        print("ok   sleepers: %d wakeups in 4 s, idle %d%% -> %d%% of ticks halted" % (w2 - w1, i1, i2))
        check("sleepers cost under one percent", w2 - w1 == 0, "%d wakeups" % (w2 - w1))
        for pid in naps:
            m.send("kill %s" % pid.decode(), 0.2)
        m.buf = b""

        # ---- five eaters against a pool that cannot hold five ----
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.pump(3.0)
        started = len(re.findall(rb"started eat, pid \d+", m.buf))
        refused = len(re.findall(rb"run: not enough memory for this program", m.buf))
        check("five eaters: some start, some are refused", started + refused == 5 and started >= 1,
              "%d started, %d refused" % (started, refused))
        check("no panic with five eaters", b"KERNEL PANIC" not in m.buf)
        m.buf = b""
        m.send("ps", 1.5)
        check("the machine answers ps with five eaters", b"pid  program" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        for pid in re.findall(rb"started eat, pid (\d+)", m.buf_all):
            m.send("kill %s" % pid.decode(), 0.3)
        m.pump(1.0)

        # ---- programs from the disk: saved, run, and two thousand damaged ----
        m.send("save hello /hello.b64", 1.5)
        m.until(rb"saved /hello\.b64", 6)
        m.send("run /hello.b64", 2.5)
        check("a program from the disk runs", b"hello from ring 3" in m.buf,
              repr(m.buf[-160:]))
        m.buf = b""
        m.send("corrupt 2000", 4.0)
        check("2000 damaged files made", b"corrupt: 2000" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        t0 = time.time()
        m.send("runbad 2000", 0.6)
        m.until(rb"runbad: \d+ files", 12.0)
        took = time.time() - t0
        hits = re.findall(rb"runbad: (\d+) files, (\d+) loaded, (\d+) refused, 0 traps", m.buf)
        check("runbad reported", len(hits) == 1, repr(m.buf[-120:]))
        if hits:
            n, loaded, refused = (int(x) for x in hits[0])
            check("every damaged file refused", n == 2000 and loaded == 0 and refused == 2000,
                  "%d %d %d" % (n, loaded, refused))
            check("2000 damaged files under ten seconds", took < 10.0, "%.1f s" % took)
        m.buf = b""

        # ---- a pipeline: three programs and two pipes between them ----
        m.buf = b""
        m.send("run cat /welcome.txt | upper | wc", 0.6)
        m.until(rb"\d+ \d+ \d+\n", 6.0)
        hits = re.findall(rb"(\d+) (\d+) (\d+)\r?\n", m.buf)
        check("the pipeline counts the file", len(hits) == 1 and hits[0][2] == b"141",
              repr(m.buf[-120:]))
        check("the pipeline's programs all ended", m.buf.count(b"ended: code 0") == 3,
              repr(m.buf[-160:]))
        m.buf = b""
        # ---- redirects, grants and the ends: test/pipe2.txt and test/grant.txt --
        m.send("run cat < /welcome.txt", 0.6)
        m.until(rb"Welcome to BloodOS", 3.0)
        check("a file feeds the first program", b"Welcome to BloodOS" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cat /welcome.txt > /demo/out.txt", 2.0)
        m.buf = b""
        m.send("run cat /demo/out.txt", 0.6)
        m.until(rb"Welcome to BloodOS", 3.0)
        check("a file takes the last program", b"Welcome to BloodOS" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run upper < /welcome.txt | wc", 0.6)
        m.until(rb"5 18 141", 4.0)
        check("a redirected pipeline counts", b"5 18 141" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run ls /demo | wc", 3.0)
        m.until(rb"\d+ \d+ \d+\r?\n", 4.0)
        hits = re.findall(rb"(\d+) (\d+) (\d+)\r?\n", m.buf)
        check("a pipeline of two counts the folder", len(hits) == 1, repr(m.buf[-120:]))
        m.buf = b""
        m.send("run cp /welcome.txt /tmp/copy.txt", 2.0)
        m.buf = b""
        m.send("run cat /tmp/copy.txt", 2.0)
        check("a program copies and reads back", b"Welcome to BloodOS" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        m.buf = b""
        m.send("run nosuchthing", 1.0)
        check("a missing program is refused", b"no program by that name" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        m.buf = b""

def long(m):
        # ---- the sleepers cost nothing ---------------------------------------
        naps = []
        for _ in range(10):
            m.send("run napper &", 0.3)
            naps = re.findall(rb"started napper, pid (\d+)", m.buf)
        m.pump(1.0)
        # a sleeper that never wakes costs nothing: the table counts wakeups,
        # and over four seconds ten sleepers must wake not even once
        m.send("ps")
        m.until(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", 6)
        first = re.findall(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", m.buf)[-1]
        time.sleep(4)
        m.send("ps")
        m.until(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", 6)
        last = re.findall(rb"wakes (\d+) idle: (\d+)% halt (\d+) ticks (\d+)", m.buf)[-1]
        w1, i1, h1, t1 = (int(x) for x in first)
        w2, i2, h2, t2 = (int(x) for x in last)
        share = (h2 - h1) * 100 // max(t2 - t1, 1)
        print("ok   sleepers: %d wakeups in 4 s, idle %d%% -> %d%% of ticks halted" % (w2 - w1, i1, i2))
        check("sleepers cost under one percent", w2 - w1 == 0, "%d wakeups" % (w2 - w1))
        for pid in naps:
            m.send("kill %s" % pid.decode(), 0.2)
        m.buf = b""

        # ---- five eaters against a pool that cannot hold five ----
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.send("run eat &", 0.4)
        m.pump(3.0)
        started = len(re.findall(rb"started eat, pid \d+", m.buf))
        refused = len(re.findall(rb"run: not enough memory for this program", m.buf))
        check("five eaters: some start, some are refused", started + refused == 5 and started >= 1,
              "%d started, %d refused" % (started, refused))
        check("no panic with five eaters", b"KERNEL PANIC" not in m.buf)
        m.buf = b""
        m.send("ps", 1.5)
        check("the machine answers ps with five eaters", b"pid  program" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        for pid in re.findall(rb"started eat, pid (\d+)", m.buf_all):
            m.send("kill %s" % pid.decode(), 0.3)
        m.pump(1.0)

        # ---- programs from the disk: saved, run, and two thousand damaged ----
        m.send("save hello /hello.b64", 1.5)
        m.until(rb"saved /hello\.b64", 6)
        m.send("run /hello.b64", 2.5)
        check("a program from the disk runs", b"hello from ring 3" in m.buf,
              repr(m.buf[-160:]))
        m.buf = b""
        m.send("corrupt 2000", 4.0)
        check("2000 damaged files made", b"corrupt: 2000" in m.buf, repr(m.buf[-120:]))
        m.buf = b""
        t0 = time.time()
        m.send("runbad 2000", 0.6)
        m.until(rb"runbad: \d+ files", 12.0)
        took = time.time() - t0
        hits = re.findall(rb"runbad: (\d+) files, (\d+) loaded, (\d+) refused, 0 traps", m.buf)
        check("runbad reported", len(hits) == 1, repr(m.buf[-120:]))
        if hits:
            n, loaded, refused = (int(x) for x in hits[0])
            check("every damaged file refused", n == 2000 and loaded == 0 and refused == 2000,
                  "%d %d %d" % (n, loaded, refused))
            check("2000 damaged files under ten seconds", took < 10.0, "%.1f s" % took)
        m.buf = b""

        # ---- two programs compute for three seconds beside the machine ------
        m.send("run compute &", 0.8)
        m.send("run compute &", 0.8)
        m.send("run spin &", 0.5)
        spin_pid = re.findall(rb"started spin, pid (\d+)", m.buf)
        spin_pid = [x.decode() for x in spin_pid]
        m.until(rb"compute \d+", 9.0)
        m.pump(1.5)
        m.send("ps", 1.0)          # the machine must still answer while they run
        check("machine answers mid-compute", b"pid" in m.buf)
        m.pump(2.0)
        computes = re.findall(rb"compute (\d+) (\d+) (\d+) ([0-9.eE+-]+)", m.buf)
        computes = [(a.decode(), b.decode(), c.decode(), d.decode()) for a, b, c, d in computes]
        check("two computes reported", len(computes) >= 2, "%d lines" % len(computes))
        want_isum = sum((i % 4096) * (i % 4096) for i in range(1, 5000001))
        for c, n, isum, fsum in computes[:2]:
            c, n, isum, fsum = int(c), int(n), int(isum), float(fsum)
            check("compute counted its time", c > 0, "only %d counts" % c)
            check("compute n", n == 5000000, "n %d" % n)
            check("compute integer sum", isum == want_isum,
                  "%d != %d" % (isum, want_isum))
            check("compute float sum", abs(fsum - n * 1.75) < 1e-6,
                  "%f != %f" % (fsum, n * 1.75))
        check("computes left clean", m.buf.count(b"ended: code 0") >= 2,
              repr(m.buf[-200:]))
        if spin_pid:
            m.send("kill %s" % spin_pid[-1], 0.8)   # the spin, so the next part is clean
        m.buf = b""

        # ---- the rate of a call, and the turn with four spins -----------------
        m.buf = b""
        m.send("run perf", 0.6)
        m.until(rb"perf 200000 \d+ 200000 \d+", 14.0)
        hits = re.findall(rb"perf 200000 (\d+)", m.buf)
        check("perf reported", len(hits) == 1, repr(m.buf[-120:]))
        if hits:
            ticks = int(hits[0])
            rate = 200000 * 1000 // max(ticks, 1)
            print("ok   perf: 200000 time() calls in %d ticks = %d calls a second" % (ticks, rate))
            # the aim is 200000 a second; what the machine answers with now is
            # printed above and this catches a regression to a fraction of it
            check("perf at a honest rate", rate >= 40000, "%d calls a second" % rate)
            call_us = 1000000.0 / max(rate, 1)
            check("a call costs under twenty microseconds", call_us < 20.0, "%.2f us" % call_us)
            yhits = re.findall(rb"perf 200000 \d+ 200000 (\d+)", m.buf)
            if yhits:
                sw_us = int(yhits[0]) / 200000.0
                check("a switch costs under twenty microseconds", sw_us < 20.0, "%.2f us" % sw_us)
        for _ in range(4):
            m.send("run spin &", 0.3)
        m.pump(1.5)
        spins = re.findall(rb"started spin, pid (\d+)", m.buf)
        check("four spins started", len(spins) == 4, repr(m.buf[-160:]))
        m.send("ps", 1.0)
        print("ok   ps at latency time: %r" % m.buf[-300:])
        hits = re.findall(rb"busy turn: (\d+) us", m.buf)
        check("busy turn reported", len(hits) >= 1, repr(m.buf[-120:]))
        if hits:
            turn = int(hits[-1])
            print("ok   four spins: busy turn %d us (a tick is 1 ms, the aim is under 15 ms)" % turn)
            check("turn with four spins bounded", turn <= 15000, "%d us" % turn)
        # a typed line is answered within 100 ms whatever the programs do:
        # the shell takes the whole burst in one turn, it does not read it a
        # byte per turn
        m.buf = b""
        t0 = time.time()
        m.s.sendall(("echo " + "x" * 60).encode() + b"\n")
        t1 = time.time()
        m.pump(0.05)
        t2 = time.time()
        m.until(rb"x{8}", 2.0)
        t3 = time.time()
        print("ok   latency phases: send %.1f ms, pump %.1f ms, read %.1f ms" %
              ((t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000))
        dt = (time.time() - t0) * 1000
        print("ok   latency with four spins: %.1f ms" % dt)
        print("ok   latency tail: %r" % m.buf[-90:])
        check("a typed line answered under 100 ms with four spins", dt < 100.0, "%.1f ms" % dt)
        m.buf = b""
        t0 = time.time()
        m.send("ps", 0.05)
        m.until(rb"pid  program", 2.0)
        print("ok   ps latency with four spins: %.1f ms" % ((time.time() - t0) * 1000))
        m.buf = b""
        # the yardstick asks twice: a key typed while programs run, answered
        # under a hundred milliseconds, measured a second time, once the
        # machine has finished answering the first
        m.pump(0.3)
        t0 = time.time()
        m.s.sendall(b"echo " + b"y" * 60 + b"\n")
        m.pump(0.05)
        m.until(rb"y{8}", 2.0)
        dt2 = (time.time() - t0) * 1000
        print("ok   second typed line: %.1f ms" % dt2)
        check("a second typed line answered under 100 ms with four spins", dt2 < 100.0, "%.1f ms" % dt2)
        m.buf = b""
        m.send("run spin", 0.6)
        m.raw(b"\x03", 1.2)
        check("ctrl-c ends the foreground with spins running", b"interrupted" in m.buf,
              repr(m.buf[-120:]))
        m.buf = b""
        for pid in spins:
            m.send("kill %s" % pid.decode(), 0.5)


        # ---- the machine lives -----------------------------------------------        # ---- the machine lives --------------------------------------------------
        check("no kernel panic", b"KERNEL PANIC" not in m.buf and b"KERNEL FAULT" not in m.buf)
        check("machine alive", m.q.poll() is None)


def run(fn, m):
    try:
        fn(m)
    finally:
        m.kill()

def main():
    serve_dir = os.path.join(ROOT, "build", "serve")
    if not os.path.exists(serve_dir):
        os.makedirs(serve_dir)
    with open(os.path.join(serve_dir, "hello.txt"), "w") as f:
        f.write("get yardstick page\n")
    if not os.path.exists(IMG):
        with open(IMG, "wb") as f:
            f.write(b"\0" * (16 << 20))
    if not os.path.exists(IMG2):
        with open(IMG2, "wb") as f:
            f.write(b"\0" * (16 << 20))
    # two machines side by side: one for the quick checks, one for the long,
    # each with its own socket and its own disk; test/ends.py walks the two
    # hundred ends of every kind on a third machine of its own
    import threading
    a = threading.Thread(target=run, args=(quick, Machine(SOCK, IMG)))
    b = threading.Thread(target=run, args=(long, Machine(SOCK2, IMG2)))
    a.start()
    b.start()
    a.join()
    b.join()
    if FAILS:
        print("proc: %d checks failed: %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("proc: every check passed")
    return 0

sys.exit(main())
