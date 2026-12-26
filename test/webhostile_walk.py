#!/usr/bin/env python3
"""The hostile set of TASK10 point 5, in the machine: each page stands loaded
in the browser, and after them all another page stands loaded -- the desktop
alive through an endless loop, a promise storm, a million nodes, a string
doubled forty times, a listener that pulls the floor, a recursion and a deep
nesting. The one-megabyte script and the text page stand made by webhostile.sh.

The walk waits on the machine's own line -- "<page> loaded", or the memory
line of a page cut by its limit -- with a limit, and types the next address
only then; a typing the machine never took stands sent again, up to three
times, read back off the server. Usage: python3 -u test/webhostile_walk.py
[second]"""
import functools
import http.server
import importlib.util
import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("bp", os.path.join(HERE, "brprog.py"))
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

PAGES = ["evil2", "evil3", "evil4", "evil5", "evil6", "evil7", "evil8",
         "evil9", "evil10", "huge", "js1", "evil1"]
CHURN = {"evil1", "evil3", "evil4", "evil5", "evil6", "evil7", "evil8", "huge"}
RETYPE = {"evil3", "evil6", "evil7"}
PORT = 8943
WWW = os.path.join(HERE, "web")
LOG = []


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        LOG.append({"path": self.path, "method": "GET", "body": ""})
        http.server.SimpleHTTPRequestHandler.do_GET(self)


def fail(why, m=None):
    # The machine's log stands saved beside the news: a miss is read back off
    # what the machine said, not guessed at.
    if m is not None:
        try:
            open(os.path.join("build", "shots", "web-hostile.log"), "w").write(m.text())
        except Exception:
            pass
    print("webhostile: %s" % why)
    sys.exit(1)


def stood_from(m, mark, word, limit):
    # The machine's own line, after the mark the typing stood at: a page's
    # line already in the history is no news of this typing.
    end = time.time() + limit
    while time.time() < end:
        if word in m.text()[mark:]:
            return True
        time.sleep(0.2)
    return False


def open_builtin(m):
    mark = len(m.text())
    m.click(46, 750)
    m.click(89, 485)
    end = time.time() + 8
    while time.time() < end and "win " not in m.text()[mark:]:
        time.sleep(0.1)
    return "win " in m.text()[mark:]


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT),
                                          functools.partial(Handler, directory=WWW))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m = bp.Mon("wh", PORT)
    m.log = LOG
    if not m.until("BloodOS 0.1", 30):
        fail("the machine never stood up", m)
    m.say("settings js 1", 1.0)
    m.say("apps builtin", 0.5)
    m.say("desktop", 2.0)
    m.desk = True
    if not open_builtin(m):
        fail("the built-in window never stood", m)
    for page in PAGES:
        mark = len(m.text())
        for _ in range(3):
            m.type_url("/%s.html" % page, draw=False)
            if stood_from(m, mark, "%s loaded" % page, 45):
                break
        else:
            fail("missing: %s loaded" % page, m)
        if page in CHURN:
            # The memory line of the page cut by its limit stands waited on
            # with a limit: the next address goes over a page that is done.
            stood_from(m, mark, "not enough memory", 25)
        if page == "huge":
            # A person resizes the window by its right edge: the page over its
            # script limit stands laid out anew for the window, the machine
            # lives, and the page typed behind it stands loaded.
            m.drag(898, 300, 1018, 300)
            time.sleep(1)
        if page in RETYPE:
            # The churning pages leave the machine busy a while: the address
            # stands clicked and typed a second time, over whatever the first
            # stood lost.
            mark2 = len(m.text())
            m.type_url("/%s.html" % page, draw=False)
            if not stood_from(m, mark2, "%s loaded" % page, 45):
                fail("missing: %s loaded" % page, m)
    if "second" in sys.argv:
        # With `second` as the argument, a second browser window stands open
        # beside the first when the walk ends: the budget stands per window,
        # and the two windows live or die apart.
        if not open_builtin(m):
            fail("the second window never stood", m)
    if "KERNEL FAULT" in m.text() or "KERNEL PANIC" in m.text():
        fail("the kernel faulted", m)
    time.sleep(2)
    raw = m.shot("web-hostile")
    open(os.path.join("build", "shots", "web-hostile.ppm"), "wb").write(raw)
    for tool in ("magick", "convert"):
        if shutil.which(tool):
            os.system("%s build/shots/web-hostile.ppm build/shots/web-hostile.png" % tool)
            break
    open(os.path.join("build", "shots", "web-hostile.log"), "w").write(m.text())
    srv.shutdown()
    m.kill()
    print("webhostile: every page stood loaded")
    sys.exit(0)


main()