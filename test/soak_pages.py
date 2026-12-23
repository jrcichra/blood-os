#!/usr/bin/env python3
"""The pages the soak's browse and get actions fetch: whole ones from 1 KB to
1 MB, a broken one, a 404, one cut off mid-body and one that dribbles in slowly
so a load can be cancelled. Usage: soak_pages.py PORT DIR (Ctrl-C to stop)."""
import functools
import http.server
import os
import sys
import time

PORT = int(sys.argv[1])
DIR = sys.argv[2]
os.makedirs(DIR, exist_ok=True)

PARA = b"<p>soak page: the quick brown fox jumps over the lazy dog. 0123456789</p>\n"


def whole(name, target):
    """A whole page of about `target` bytes: complete paragraphs only."""
    head = b"<html><head><title>" + name.encode() + b"</title></head><body>\n"
    body = bytearray(head)
    while len(body) + len(PARA) < target - 80:
        body += PARA
    body += b"</body></html>\n"
    with open(os.path.join(DIR, name + ".html"), "wb") as f:
        f.write(bytes(body))
    return len(body)


print("s.html", whole("s", 1024), "m.html", whole("m", 100 * 1024),
      "l.html", whole("l", 1000 * 1000), flush=True)
# broken.html: tags that never close, a stray less-than and a tag cut in half.
with open(os.path.join(DIR, "broken.html"), "wb") as f:
    f.write(b"<html><body><div><p>unclosed <b>bold<span>stuff << >> & &amp;"
            b"<table><tr><td>cells without an end</table><img src=\n"
            b"<div class=\"x\"<p>and a paragraph that stops here")
# missing.html is never made: the server answers 404 for it.


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/big.jpg":
            body = open("/tmp/big.jpg", "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/big.png":
            body = open("/tmp/big.png", "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/cut"):
            # A body that promises 500000 bytes and delivers a thousand.
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "500000")
            self.end_headers()
            try:
                self.wfile.write(b"<html><body>" + b"x" * 1000)
                self.wfile.flush()
            except OSError:
                pass
            self.close_connection = True
            return
        if self.path.startswith("/slow"):
            # A megabyte that takes seconds, so a load can be cancelled.
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "1000000")
            self.end_headers()
            for _ in range(100):
                try:
                    self.wfile.write(b"<p>" + b"s" * 9990 + b"</p>\n")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(0.05)
            return
        super().do_GET()

    def log_message(self, fmt, *args):
        pass


handler = functools.partial(Handler, directory=DIR)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
srv.serve_forever()