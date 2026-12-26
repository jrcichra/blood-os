"""TASK42's walk of the browser program, the simple way (NOTE42).
"""
import concurrent.futures
import gzip
import http.server
import os
import socket
import subprocess
import tempfile
import threading
import time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "build", "shots")
os.makedirs(SHOTS, exist_ok=True)
PORT = 18602
WWW = "/tmp/brwalkwww"
W, H = 802, 562               # the program's window as the desk stands it
WX, WY = 100, 60              # its place in the cascade's first slot
BAR = (WX + 300, WY + 40)     # the address bar
MID = (WX + W // 2, WY + 281)  # the middle pixel of the window
BACK = (WX + 29, WY + 40)
FWD = (WX + 75, WY + 40)
RELOAD = (WX + 127, WY + 40)
CLOSE = (WX + W - 14, WY + 12)
RED, GREEN, BLUE = (220, 30, 40), (30, 180, 60), (40, 60, 220)
KEYS = {"/": "slash", ".": "dot", ":": "shift-semicolon", " ": "spc", "-": "dash"}
FAILS = []
def fail(name, why):
    FAILS.append(name)
    print("FAILED %s: %s" % (name, why))
def page(colour, extra=""):
    return ('<html><head><style>body{background:rgb(%d,%d,%d)}</style></head>'
            '<body>%s</body></html>\n' % (colour[0], colour[1], colour[2], extra))
def write_www():
    os.makedirs(WWW, exist_ok=True)
    import zlib
    def chunk(tag, data):
        c = tag + data
        return len(data).to_bytes(4, "big") + c + zlib.crc32(c).to_bytes(4, "big")
    raw = b"".join(b"\x00" + bytes((220, 30, 40)) * 600 for _ in range(400))
    open(os.path.join(WWW, "dot.png"), "wb").write(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", (600).to_bytes(4, "big") + (400).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    link = ('<a href="/ok.html"><img width="600" height="400" src="/dot.png"></a>')
    open(os.path.join(WWW, "red.html"), "w").write(page(RED, link))
    open(os.path.join(WWW, "green.html"), "w").write(page(GREEN, link))
    open(os.path.join(WWW, "blue.html"), "w").write(page(BLUE, link))
    open(os.path.join(WWW, "ok.html"), "w").write(page(GREEN))
    open(os.path.join(WWW, "slow.html"), "w").write(page(BLUE))
    open(os.path.join(WWW, "cache.html"), "w").write(page(GREEN))
    open(os.path.join(WWW, "nostore.html"), "w").write(page(BLUE))
    open(os.path.join(WWW, "cookie.html"), "w").write(page(GREEN))
    open(os.path.join(WWW, "post.html"), "w").write(
        page(GREEN, '<form method=post action=/post><input name=x></form>'))
    open(os.path.join(WWW, "js.html"), "w").write(
        '<html><head><style>body{background:rgb(30,180,60)}</style></head><body>'
        '<p id=m>.</p><script>document.getElementById("m").innerHTML ='
        ' \'<div style="display:block;width:800px;height:500px;'
        'background:rgb(220,30,40)"></div>\'</script></body></html>\n')
    open(os.path.join(WWW, "gz.html"), "wb").write(gzip.compress(page(GREEN).encode()))
    # the picture case: one of each kind the window decodes, plus a moving gif
    import subprocess
    def mk(*args):
        subprocess.run(["magick"] + list(args), check=True)
    mk("-size", "60x60", "xc:rgb(40,60,220)", os.path.join(WWW, "a.png"))
    mk("-size", "60x60", "xc:rgb(30,180,60)", "-quality", "92", os.path.join(WWW, "a.jpg"))
    mk("-size", "60x60", "xc:rgb(220,30,40)", os.path.join(WWW, "a.webp"))
    mk("(", "-size", "60x60", "xc:rgb(240,120,0)", ")", "(", "-size", "60x60", "xc:rgb(0,200,200)", ")",
       "-delay", "15", "-loop", "0", os.path.join(WWW, "a.gif"))
    open(os.path.join(WWW, "imgs.html"), "w").write(
        '<!doctype html><title>imgs</title><body style="background:rgb(0,0,0)">'
        '<img src="/a.png" width="60" height="60">'
        '<img src="/a.jpg" width="60" height="60">'
        '<img src="/a.webp" width="60" height="60">'
        '<img src="/a.gif" width="60" height="60"></body></html>')
class Handler(http.server.BaseHTTPRequestHandler):
    LOG = None
    def _note(self, body=b""):
        self.LOG.append({"path": self.path.split("?")[0], "method": self.command,
                         "cookie": self.headers.get("Cookie"),
                         "ae": self.headers.get("Accept-Encoding"),
                         "body": body.decode(errors="replace")})
    def do_GET(self):
        self._note()
        path = self.path.split("?")[0]
        if path == "/slow.html":
            time.sleep(4)
        body = open(os.path.join(WWW, path.lstrip("/")), "rb").read()
        kind = "text/html"
        for suffix, want in ((".png", "image/png"), (".jpg", "image/jpeg"),
                             (".jpeg", "image/jpeg"), (".webp", "image/webp"),
                             (".gif", "image/gif")):
            if path.endswith(suffix):
                kind = want
        head = {"Content-Type": kind}
        if path == "/gz.html":
            body = gzip.compress(body)
            head["Content-Encoding"] = "gzip"
        if path == "/cache.html":
            head["Cache-Control"] = "max-age=60"
        if path == "/nostore.html":
            head["Cache-Control"] = "no-store"
        if path == "/cookie.html" and not self.headers.get("Cookie"):
            head["Set-Cookie"] = "w=1"
        self.send_response(200)
        for k, v in head.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self._note(body)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")
    def log_message(self, *a):
        pass
class Mon:
    def __init__(self, tag, port):
        self.tag, self.port = tag, port
        d = tempfile.mkdtemp(prefix="brwalk-")
        self.ser, self.mon = os.path.join(d, "ser"), os.path.join(d, "mon")
        self.p = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot",
                                   "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                                   "-display", "none", "-accel", "tcg",
                                   "-serial", "unix:%s,server,nowait" % self.ser,
                                   "-monitor", "unix:%s,server,nowait" % self.mon,
                                   "-netdev", "user,id=net0", "-device", "e1000,netdev=net0"])
        self.s = self.sock(self.ser)
        self.m = self.sock(self.mon)
        self.out, self.at, self.desk = [], [512, 384], False
        threading.Thread(target=self.pump, daemon=True).start()
        self.until("> ", 30)
    def sock(self, path):
        end = time.time() + 10
        while True:
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                return s
            except OSError:
                if time.time() > end:
                    raise
                time.sleep(0.1)
    def pump(self):
        while True:
            try:
                b = self.s.recv(4096)
            except OSError:
                return
            if not b:
                return
            self.out.append(b)
    def text(self):
        return b"".join(self.out).decode(errors="replace")
    def until(self, word, limit=10):
        end = time.time() + limit
        while time.time() < end:
            if word in self.text():
                return True
            time.sleep(0.1)
        return False
    def cmd(self, c, t=0.05):
        self.m.sendall(c.encode() + b"\n")
        time.sleep(t)
    def key(self, k, t=0.09):
        self.cmd("sendkey %s" % k, t)
    def say(self, line, t=0.5):
        # before the desk the shell stands on the serial line and the queue
        # behind the keyboard drops the tail of a long line
        if not self.desk:
            self.s.sendall(line.encode() + b"\n")
            time.sleep(t)
            return
        for ch in line:
            self.key(KEYS.get(ch, ch), 0.3)
        self.key("ret")
        time.sleep(t)
    def move(self, x, y):
        while self.at != [x, y]:
            dx = max(-100, min(100, x - self.at[0]))
            dy = max(-100, min(100, y - self.at[1]))
            self.cmd("mouse_move %d %d" % (dx, dy), 0.04)
            self.at[0] += dx
            self.at[1] += dy
    def click(self, x, y):
        self.move(x, y)
        self.cmd("mouse_button 1", 0.12)
        self.cmd("mouse_button 0", 0.25)
    def drag(self, x0, y0, x1, y1):
        self.move(x0, y0)
        self.cmd("mouse_button 1", 0.12)
        steps = max(abs(x1 - x0), abs(y1 - y0)) // 100 + 1
        for i in range(1, steps + 1):
            self.move(x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps)
        self.cmd("mouse_button 0", 0.2)
    def shot(self, name):
        path = os.path.join(SHOTS, "brwalk-%s-%s.ppm" % (self.tag, name))
        self.cmd("screendump %s" % path, 0.4)
        return open(path, "rb").read()
    def mid(self, name="mid"):
        self.move(40, 690)  # the arrow under the middle pixel stands as its colour
        time.sleep(0.3)
        raw = self.shot(name)
        d = raw[raw.index(b"\n", raw.index(b"\n", raw.index(b"\n") + 1) + 1) + 1:]
        i = (MID[1] * 1024 + MID[0]) * 3
        return (d[i], d[i + 1], d[i + 2])
    def kill(self):
        try:
            open(os.path.join(SHOTS, "brwalk-%s.ser.txt" % self.tag), "w").write(self.text())
        except Exception:
            pass
        self.p.terminate()
        self.p.wait(10)
    def start(self, url="about:home", desktop=True):
        for _ in range(3):  # a start the machine faulted walks again
            mark = len(self.out)
            self.say("run browser %s &" % url, 1.2)
            if self.until("win ", 4) or "faulted" in self.text()[mark:]:
                if "win " in self.text()[mark:]:
                    break
        if desktop:
            self.say("desktop", 2.0)
            self.desk = True
        time.sleep(1.0)
    def url(self, path):
        return "http://10.0.2.2:%d%s" % (self.port, path)
    def type_url(self, path):
        self.click(*BAR)
        for ch in self.url(path):
            self.key(KEYS.get(ch, ch), 0.3)
        self.key("ret", 0.3)
        time.sleep(5.0)  # the page stands drawn before the middle pixel is read


def red(m, name, why):
    fail(name, why)
    print("  the server saw for %s: %s" % (name, m.log))
def case_window(m):
    m.start(m.url("/red.html"))
    if not m.until("win ", 6):
        red(m, "window", "no window stood")
    elif m.mid() != RED:
        red(m, "window", "the middle pixel stood %s, the red page wanted %s" % (m.mid(), RED))
def shot_pixels(raw):
    return raw[raw.index(b"\n", raw.index(b"\n", raw.index(b"\n") + 1) + 1) + 1:]

def count_color(raw, col, tol=48):
    d = shot_pixels(raw)
    n = 0
    i = 0
    while i + 2 < len(d):
        if abs(d[i] - col[0]) <= tol and abs(d[i + 1] - col[1]) <= tol and abs(d[i + 2] - col[2]) <= tol:
            n += 1
        i += 3
    return n

def shot_diff(a, b):
    da, db = shot_pixels(a), shot_pixels(b)
    n = 0
    i = 0
    while i + 2 < len(da):
        if abs(da[i] - db[i]) > 24 or abs(da[i + 1] - db[i + 1]) > 24 or abs(da[i + 2] - db[i + 2]) > 24:
            n += 1
        i += 3
    return n

def case_imgs(m):
    m.start(m.url("/imgs.html"))
    time.sleep(4.0)
    m.move(40, 690)  # the arrow stands off the pictures
    a = m.shot("imgs-a")
    time.sleep(0.6)
    b = m.shot("imgs-b")
    paths = [e["path"] for e in m.log]
    for want in ("/a.png", "/a.jpg", "/a.webp", "/a.gif"):
        if want not in paths:
            red(m, "imgs", "the server never saw %s" % want)
            return
    for col, name in ((BLUE, "the png"), (GREEN, "the jpeg"), (RED, "the webp")):
        n = count_color(a, col)
        if n < 2500:
            red(m, "imgs", "%s stood %s pixels, the 60 by 60 block wanted 3600" % (name, n))
            return
    if shot_diff(a, b) < 800:
        red(m, "imgs", "the moving gif stood still between two shots 600 ms apart")
        return

def case_click(m):
    m.start()
    m.type_url("/red.html")
    n = len(m.log)
    for _ in range(3):  # a click lost to a busy turn stands nothing
        m.click(*MID)
        time.sleep(2.0)
        if any(e["path"] == "/ok.html" for e in m.log[n:]):
            break
    time.sleep(3.0)
    if not any(e["path"] == "/ok.html" for e in m.log[n:]):
        red(m, "click", "the click walked no link")
    elif m.mid("after") != GREEN:
        red(m, "click", "the middle pixel stood %s after the walk" % (m.mid("after"),))
def case_back_fwd(m):
    m.start()
    m.type_url("/red.html")
    m.click(*MID)
    time.sleep(1.5)
    m.click(*BACK)
    time.sleep(1.5)
    if m.mid("back") != RED:
        red(m, "back", "Back stood %s, the red page wanted" % (m.mid("back"),))
    m.click(*FWD)
    time.sleep(1.5)
    if m.mid("fwd") != GREEN:
        red(m, "forward", "Forward stood %s, the green page wanted" % (m.mid("fwd"),))
def case_reload(m):
    m.start()
    m.type_url("/red.html")
    n = sum(1 for e in m.log if e["path"] == "/red.html")
    m.click(*RELOAD)
    time.sleep(2.0)
    if sum(1 for e in m.log if e["path"] == "/red.html") <= n:
        red(m, "reload", "Reload asked nothing of the server")
def case_stop(m):
    m.start()
    m.type_url("/slow.html")
    time.sleep(1.0)
    m.click(*RELOAD)  # the toolbar stands Stop while the page loads
    time.sleep(1.0)
    if not any(e["path"] == "/slow.html" for e in m.log):
        red(m, "stop", "the server saw no request for the slow page")
def case_cookies(m):
    m.start()
    m.type_url("/cookie.html")
    m.click(*RELOAD)
    time.sleep(2.0)
    if not any(e["cookie"] for e in m.log if e["path"] == "/cookie.html"):
        red(m, "cookies", "the second load carried no cookie")
def case_cache(m):
    m.start()
    m.type_url("/cache.html")
    n = sum(1 for e in m.log if e["path"] == "/cache.html")
    m.type_url("/cache.html")
    if sum(1 for e in m.log if e["path"] == "/cache.html") > n:
        red(m, "cache", "a max-age page asked the server again")
    m.type_url("/nostore.html")
    n = sum(1 for e in m.log if e["path"] == "/nostore.html")
    m.type_url("/nostore.html")
    if sum(1 for e in m.log if e["path"] == "/nostore.html") < n + 1:
        red(m, "cache", "a no-store page stood in memory anyway")
def case_post(m):
    m.start()
    m.type_url("/post.html")
    for _ in range(2):
        m.key("tab", 0.3)
        m.say("hello", 0.3)
        m.key("ret", 0.3)
        time.sleep(2.0)
        if any(e["method"] == "POST" and "hello" in e["body"] for e in m.log):
            break
    if not any(e["method"] == "POST" and "hello" in e["body"] for e in m.log):
        red(m, "post", "the form sent nothing whole")
def case_gzip(m):
    m.start()
    m.type_url("/gz.html")
    time.sleep(1.5)
    if not any("gzip" in (e["ae"] or "") for e in m.log if e["path"] == "/gz.html"):
        red(m, "gzip", "the offer stood no gzip")
def case_scripts(m, js_on):
    if js_on:
        m.say("write /settings.txt js=1", 0.6)
    m.start()
    m.type_url("/js.html")
    time.sleep(1.5)
    want = RED if js_on else GREEN
    if m.mid() != want:
        red(m, "scripts", "the middle pixel stood %s, js_on=%s wanted %s" % (m.mid(), js_on, want))
def case_close_slow(m):
    m.start()
    m.type_url("/slow.html")
    time.sleep(1.0)
    m.click(*CLOSE)
    time.sleep(1.5)
    if m.mid("closed") == (245, 245, 245):
        red(m, "close-slow", "the window stood after it was closed mid-load")
def case_two(m):
    m.say("run browser %s &" % m.url("/red.html"), 1.2)
    m.say("run browser %s &" % m.url("/green.html"), 1.2)
    m.say("desktop", 2.0)
    m.desk = True
    time.sleep(1.5)
    paths = [e["path"] for e in m.log]
    if "/red.html" not in paths or "/green.html" not in paths:
        red(m, "two-windows", "the server saw only one of the two")
def case_bigpost(m):
    # the machine stands at the shell prompt and the program runs before the
    # desk, over the serial line: the hundred-kilo post is the door's own work
    time.sleep(1.0)  # the prompt stands before the line reader is ready
    m.say("run postbig 10.0.2.2:%d" % m.port, 2.0)
    if not m.until("postbig:", 20):
        red(m, "big-post", "the program never answered on the serial line")
        return
    time.sleep(2.0)
    posts = [e for e in m.log if e["method"] == "POST"]
    if not posts or len(posts[-1]["body"]) != 102400:
        red(m, "big-post", "the server read %s of the hundred-kilo post" %
            (len(posts[-1]["body"]) if posts else "nothing"))
def case_resize(m):
    m.start(m.url("/red.html"))
    m.drag(WX + W - 4, WY + H - 4, WX + W - 104, WY + H - 104)
    time.sleep(1.5)
    if m.mid("resized") != RED:
        red(m, "resize", "the page stood %s after the resize" % (m.mid("resized"),))
CASES = [case_window, case_imgs, case_click, case_back_fwd, case_reload, case_stop,
         case_cookies, case_cache, case_post, case_gzip, case_bigpost, case_resize,
         case_close_slow, case_two,
         lambda m: case_scripts(m, False), lambda m: case_scripts(m, True)]
def main():
    write_www()
    servers, logs = [], []
    for i in range(len(CASES)):
        log = []
        logs.append(log)
        cls = type("Handler%d" % i, (Handler,), {"LOG": log})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT + i), cls)
        servers.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    lock = threading.Lock()
    def one(pair):
        i, case = pair
        log = logs[i]
        m = Mon("c%02d" % i, PORT + i)
        m.log = log
        try:
            case(m)
        except Exception as e:
            with lock:
                fail("c%02d" % i, "it raised: %r" % (e,))
                print("  the server saw: %s" % log)
        finally:
            m.kill()
        with lock:
            print("  %s asked: %s" % (m.tag, [e["path"] for e in log]))
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, enumerate(CASES)))
    for srv in servers:
        srv.shutdown()
    print("brprog: %s" % ("FAILED " + ", ".join(FAILS) if FAILS else "every case stood"))
    return 1 if FAILS else 0
if __name__ == "__main__":
    raise SystemExit(main())