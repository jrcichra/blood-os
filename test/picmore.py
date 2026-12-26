#!/usr/bin/env python3
"""TASK40 item 3: a picture that stands 70th in the folder is still the one
shown when its name is on the command line, and a folder that is not there
says so."""
import functools, http.server, os, sys, tempfile, threading, time
import numpy as np
import tenwindows as tw
from PIL import Image

fails = []
def ok(name, got, want):
    print("%s %s: %s" % ("ok  " if got == want else "FAILED", name, got if got == want else "%s, not %s" % (got, want)))
    if got != want: fails.append(name)

C = (40, 60, 220)
www = tempfile.mkdtemp(prefix="picmore-")
Image.new("RGB", (160, 120), C).save("%s/z.png" % www)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()

def seen(m):
    for _ in range(12):
        a = np.array(tw.ppm(m.shot("/tmp/pm.ppm"))[2]).astype(int)
        mid = a[290:320, 365:395].reshape(-1, 3).mean(axis=0)
        if np.abs(mid - np.array(C)).max() < 12: return "blue"
        m.pump(0.4)
    return "?"

m = tw.Machine("pm", extra=["-netdev", "user,id=net0", "-device", "e1000,netdev=net0"])
try:
    m.say("mkdir /pics", 0.4)
    for i in range(69): m.say("write /pics/f%02d.txt words" % i, 0.02)
    k = len(m.lines())
    m.say("get http://10.0.2.2:%d/z.png /pics/z.png" % srv.server_port, 0.5)
    for _ in range(40):
        if any("longest step" in l for l in m.lines()[k:]): break
        m.pump(0.25)
    m.say("run pictures /pics/z.png &", 2.0); m.say("desktop", 2.5)
    m.move(700, 650)
    ok("the 70th picture stands when named", seen(m), "blue")
    m.say("run pictures /nosuch &", 2.0)
    m.pump(1.5)
    said = any("pictures:" in l for l in m.lines())
    ok("a folder that is not there says something", said, True)
finally:
    m.kill()
print("picmore: %s" % ("passed" if not fails else "FAILED " + "; ".join(fails)))
sys.exit(1 if fails else 0)