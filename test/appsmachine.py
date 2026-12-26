#!/usr/bin/env python3
"""The five apps (and term, sysmon) seen in the machine, one result line each.

One machine at a time. First a console machine: files prints its names with
`--names` and the test compares them with what `ls` lists, every app is run,
presented, killed and answered, and the machine is then put on the desktop for
a base shot with no window on it. Then, one machine per app, the desktop is
started with the app's window already open and the shot is compared with the
base: the inside of the window has more than one colour and is not the desktop
behind it. Pictures is launched with a file path on purpose: the viewer must
find the picture's folder and show it, not list the file as a folder.
"""
import os, re, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = ["settings", "files", "paint", "pictures", "editor", "term", "sysmon"]
fails = []

class Mon:
    def __init__(self):
        self.sock = "/tmp/appsm.sock"
        self.img = "/tmp/appsm.img"
        self.log = "/tmp/appsm.log"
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
        time.sleep(0.5)

    def kill(self):
        self.q.kill()
        for p in (self.sock, self.img, self.log):
            try: os.remove(p)
            except OSError: pass

def check(name, ok, detail=""):
    print(("ok  " if ok else "FAIL") + " " + name + ((" | " + detail) if detail and not ok else ""))
    if not ok: fails.append(name)

def pixels(path):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    return im, list(im.getdata())

def compare(base, withwin, app):
    """The window's inside has more than one colour and is not the desktop."""
    b, bp = pixels(base)
    w, wp = pixels(withwin)
    if b.size != w.size:
        return False, "shot sizes differ"
    diff = [i for i in range(len(bp)) if bp[i] != wp[i]]
    if len(diff) < 20000:
        return False, "only %d pixels differ: no window on the desktop" % len(diff)
    # the window's own rows and columns: a row or column of the diff with at
    # least 100 differing pixels belongs to the window, not to a ticking clock
    W, H = b.size
    rowc = [0] * H
    colc = [0] * W
    for i in diff:
        rowc[i // W] += 1
        colc[i % W] += 1
    # contiguous runs of rows, then of columns inside the largest row run
    rows = [y for y in range(H) if rowc[y] >= 100]
    rruns = []
    for y in rows:
        if rruns and y == rruns[-1][1] + 1: rruns[-1][1] = y
        else: rruns.append([y, y])
    if not rruns: return False, "no window rows found"
    y0, y1 = max(rruns, key=lambda r: sum(rowc[r[0]:r[1] + 1]))
    colc2 = [0] * W
    for i in diff:
        y = i // W
        if y0 <= y <= y1: colc2[i % W] += 1
    cols = [x for x in range(W) if colc2[x] >= 30]
    if not cols: return False, "no window columns found"
    x0, x1 = min(cols), max(cols)
    # inside: below the title bar and clear of the borders
    ix0, iy0 = min(x0 + 10, W - 20), min(y0 + 40, H - 20)
    ix1, iy1 = max(x1 - 10, ix0 + 20), max(y1 - 10, iy0 + 20)
    ix1, iy1 = min(ix1, W - 1), min(iy1, H - 1)
    inner_w = [wp[j * b.size[0] + k] for j in range(iy0, iy1) for k in range(ix0, ix1)]
    if len(set(inner_w)) <= 1:
        return False, "the window inside is one colour (%s)" % app
    same = sum(1 for j in range(iy0, iy1) for k in range(ix0, ix1)
               if bp[j * b.size[0] + k] == wp[j * b.size[0] + k])
    total = (iy1 - iy0) * (ix1 - ix0)
    if same * 2 > total:
        return False, "the window inside is the desktop behind it (%d/%d equal)" % (same, total)
    return True, "box %d,%d..%d,%d colours %d" % (x0, y0, x1, y1, len(set(inner_w)))

# the console machine: files against ls, every app in and out, then the base shot
m = Mon()
before = len(m.read())
m.send("ls /", 0.8)
m.until(b"> ", 6)
tail = m.read()[before:].decode("utf-8", "replace")
ls_names = set(l.strip().split()[0].rstrip("/") for l in tail.splitlines()
               if l.strip() and not l.strip().startswith(">") and "ls /" not in l
               and len(l.strip().split()) > 0)
before = len(m.read())
m.send("run files --names", 0.8)
m.until(b"> ", 6)
tail = m.read()[before:].decode("utf-8", "replace")
file_names = set(l.strip().split()[0] for l in tail.splitlines()
                 if l.strip() and not l.strip().startswith(">") and "run files" not in l
                 and "ended" not in l and "instruction" not in l)
check("files lists what ls lists", ls_names == file_names and len(ls_names) > 3,
      "ls=%d files=%d only-ls=%s only-files=%s" % (len(ls_names), len(file_names),
      sorted(ls_names - file_names)[:4], sorted(file_names - ls_names)[:4]))

for app in APPS:
    m.send("run %s &" % app, 0.6)
    ok = m.until(("started %s" % app).encode() if app in ("term", "sysmon")
                 else ("%s: presented" % app).encode(), 8)
    m.send("killall %s" % app, 0.4)
    killed = m.until(b"killed", 5)
    m.send("ps", 0.3)
    answered = m.until(b"frames in use", 6)
    check("app %s opens, presents and leaves the machine cleanly" % app,
          ok and killed and answered,
          "presented=%s killed=%s answered=%s" % (ok, killed, answered))

m.send("desktop", 0.5)
time.sleep(2.5)
base = "/tmp/appsm-base.ppm"
m.dump(base)
m.kill()

# one machine per app: the desktop with the window open, against the base
for app in APPS:
    m = Mon()
    # a file path, not a folder: the viewer shows the picture the path names
    arg = " /demo/view.png" if app == "pictures" else ""
    m.send("run %s%s &" % (app, arg), 0.8)
    m.send("desktop", 0.5)
    time.sleep(2.5)
    shot = "/tmp/appsm-%s.ppm" % app
    m.dump(shot)
    m.kill()
    ok, detail = compare(base, shot, app)
    check("app %s on the desktop: inside of the window is its own" % app, ok, detail)

print("appsmachine: %d checks failed" % len(fails))
sys.exit(1 if fails else 0)