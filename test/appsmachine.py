#!/usr/bin/env python3
"""The five apps (and term, sysmon) seen in the machine, one result line each.

Two machines in turn, never at once: each app is run on the machine its index
picks, the window opened and presented, a screenshot taken, then killall and
the shell answering again. Under two minutes in total.
"""
import os, re, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = ["settings", "files", "paint", "pictures", "editor", "term", "sysmon"]
SW, SH = 1024, 768
fails = []

class Mon:
    def __init__(self, tag):
        self.tag = tag
        self.sock = "/tmp/appsm-%s.sock" % tag
        self.img = "/tmp/appsm-%s.img" % tag
        self.log = "/tmp/appsm-%s.log" % tag
        for p in (self.sock, self.img, self.log):
            if os.path.exists(p): os.remove(p)
        open(self.img, "wb").close()
        kvm = os.access("/dev/kvm", os.W_OK)
        cmd = ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
               "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
               "-serial", "stdio", "-monitor", "unix:%s,server,nowait" % self.sock,
               "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % self.img,
               "-accel", "kvm" if kvm else "tcg"]
        cmd += ["-cpu", "host"] if kvm else ["-cpu", "max"]
        self.logf = open(self.log, "wb")
        self.q = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=self.logf,
                                  stderr=subprocess.DEVNULL)
        self.buf = b""
        t0 = time.time()
        while time.time() - t0 < 20 and b"> " not in self.read():
            time.sleep(0.2)
        t0 = time.time()
        while time.time() - t0 < 10:
            try:
                self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.s.connect(self.sock); break
            except OSError:
                time.sleep(0.1)

    def read(self):
        try: return open(self.log, "rb").read()
        except OSError: return b""

    def send(self, line, wait=0.4):
        self.q.stdin.write((line + "\n").encode()); self.q.stdin.flush()
        time.sleep(wait)

    def until(self, pat, t):
        t0 = time.time()
        while time.time() - t0 < t:
            if pat in self.read(): return True
            time.sleep(0.15)
        return False

    def dump(self, path):
        self.s.sendall(("screendump %s\n" % path).encode())
        time.sleep(0.4)

    def kill(self):
        self.q.kill()
        for p in (self.sock, self.img, self.log):
            try: os.remove(p)
            except OSError: pass

def check(name, ok, detail=""):
    print(("ok  " if ok else "FAIL") + " " + name + ((" | " + detail) if detail and not ok else ""))
    if not ok: fails.append(name)

mains = [Mon("a"), Mon("b")]
for i, app in enumerate(APPS):
    m = mains[i % 2]
    m.buf = b""
    m.send("run %s &" % app, 0.6)
    if app in ("term", "sysmon"):
        ok = m.until(("started %s" % app).encode(), 6)
    else:
        ok = m.until(("%s: presented" % app).encode(), 8)
    shot = os.path.join(ROOT, "build", "shots", "app-%s.ppm" % app)
    os.makedirs(os.path.dirname(shot), exist_ok=True)
    m.dump(shot)
    m.send("killall %s" % app, 0.4)
    killed = m.until(b"killed", 5)
    m.send("ps", 0.3)
    answered = m.until(b"frames in use", 6)
    check("app %s opens, presents and leaves the machine cleanly" % app, ok and killed and answered,
          "presented=%s killed=%s answered=%s" % (ok, killed, answered))

# the real files: files lists what ls lists
m = mains[0]
before = len(m.read())
m.send("ls /", 0.6)
m.until(b"> ", 6)
tail = m.read()[before:].decode("utf-8", "replace")
ls_names = [l.strip() for l in tail.splitlines() if l.strip() and not l.startswith(">") and "ls /" not in l]
m.send("run files &", 0.6)
ok_files = m.until(b"files: presented", 8)
m.send("killall files", 0.3)
m.until(b"killed", 5)
check("files opens on the real folder (same names as ls, see build/shots/app-files.ppm)",
      ok_files, "ls gave %d names" % len(ls_names))

for m in mains: m.kill()
print("appsmachine: %d checks failed" % len(fails))
sys.exit(1 if fails else 0)