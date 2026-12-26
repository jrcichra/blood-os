#!/usr/bin/env python3
"""Pictures opens the picture it was asked for and steps through the folder:
Right and Left, over a folder and a text that lie between them."""
import functools, http.server, os, sys, tempfile, threading, time

import numpy as np
import tenwindows as tw

COL = {"a": (220, 30, 40), "b": (30, 180, 60), "c": (40, 60, 220)}
fails = []

def ok(name, got, want):
    print("%s %s: %s" % ("ok  " if got == want else "FAILED", name, got if got == want else "%s, not %s" % (got, want)))
    if got != want: fails.append(name)

from PIL import Image
www = tempfile.mkdtemp(prefix="picstep-")
for n, c in COL.items(): Image.new("RGB", (160, 120), c).save("%s/%s.png" % (www, n))
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()

m = tw.Machine("pt", extra=["-netdev", "user,id=net0", "-device", "e1000,netdev=net0"])
try:
    def get(n):
        k = len(m.lines())
        m.say("get http://10.0.2.2:%d/%s.png /pics/%s.png" % (srv.server_port, n, n), 0.5)
        for _ in range(40):
            if any("longest step" in l for l in m.lines()[k:]): return
            m.pump(0.25)
    def seen():
        """The picture in the middle of the window, or ? for none of them."""
        for _ in range(12):
            a = np.array(tw.ppm(m.shot("/tmp/pt.ppm"))[2]).astype(int)
            mid = a[290:320, 365:395].reshape(-1, 3).mean(axis=0)
            for n, c in COL.items():
                if np.abs(mid - c).max() < 12: return n
            m.pump(0.4)
        return "?"
    def key(k):
        m.key(k, 0.1); m.pump(1.5); return seen()
    m.say("mkdir /pics", 0.4); m.say("mkdir /pics/bb", 0.4); m.say("write /pics/bc.txt words", 0.4)
    for n in "abc": get(n)
    m.say("run pictures /pics/b.png &", 2.0); m.say("desktop", 2.5)
    m.move(700, 650)
    ok("the picture asked for stands", seen(), "b")
    ok("Right", key("right"), "c")
    ok("Left", key("left"), "b")
    ok("Left again", key("left"), "a")
    ok("Right again", key("right"), "b")
finally:
    m.kill()
print("picstep: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
