#!/usr/bin/env python3
"""The mouse drags the picture in Pictures: as far as the pointer goes, along
the window's edge when the pointer leaves it, and no further once let go."""
import functools, http.server, sys, tempfile, threading, time

import numpy as np
from PIL import Image
import tenwindows as tw

fails = []

def ok(name, got, want):
    good = got is not None and abs(got - want) <= 1
    print("%s %s: %s%s" % ("ok  " if good else "FAILED", name, got, "" if good else ", not %d" % want))
    if not good: fails.append(name)

www = tempfile.mkdtemp(prefix="picpan-")
im = Image.new("RGB", (300, 200), (200, 30, 40)); im.paste((255, 255, 255), (150, 0, 160, 200)); im.save(www + "/p.png")
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()

m = tw.Machine("pn", extra=["-netdev", "user,id=net0", "-device", "e1000,netdev=net0"])
try:
    m.say("mkdir /pics", 0.4)
    m.say("get http://10.0.2.2:%d/p.png /pics/p.png" % srv.server_port, 0.5)
    for _ in range(40):
        if any("longest step" in l for l in m.lines()): break
        m.pump(0.25)
    m.say("run pictures /pics/p.png &", 2.0); m.say("desktop", 2.5)
    def stripe():
        """The first white point in the row through the window's middle."""
        m.move(700, 650); m.pump(0.8)
        a = np.array(tw.ppm(m.shot("/tmp/pn.ppm"))[2]).astype(int)
        w = np.where(a[320, 104:658].min(axis=1) > 240)[0]
        return int(w[0]) + 104 if len(w) else None
    def drag(x0, x1, y1=330):
        m.move(x0, 330); time.sleep(0.2)
        m.m.sendall(b"mouse_button 1\n"); time.sleep(0.2)
        m.move(x1, y1); time.sleep(0.2)
        m.m.sendall(b"mouse_button 0\n"); time.sleep(0.2)
    s = stripe()
    ok("the picture stands in the middle", s, 380)
    drag(380, 440); ok("60 to the right", stripe(), s + 60)
    drag(400, 300); ok("100 to the left", stripe(), s - 40)
    drag(560, 760); e = stripe()                          # let go outside: as far as the edge
    ok("out of the window: as far as its edge", e, s - 40 + 660 - 560)
    m.move(300, 330); m.move(500, 330); ok("let go is let go", stripe(), e or -1)
finally:
    m.kill()
print("picpan: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)
