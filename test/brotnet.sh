#!/bin/sh
# Boots the kernel to fetch pages from a local server that answers with
# Content-Encoding, and checks the browser opens them: one brotli page (the new
# `br`), one gzip page (the old road, still working) and one plain page. The
# server only answers a compressed page when the request asks for that
# encoding, so the test also stands for the `Accept-Encoding: gzip, br` header
# the browser sends. Usage: sh test/brotnet.sh
cd "$(dirname "$0")/.." || exit 1
BLOOD=${BLOOD:-$(command -v blood || echo "$HOME/.blood/bin/blood")}
HAVE_BROTLI=0
command -v brotli >/dev/null && HAVE_BROTLI=1
PYBROTLI=0
python3 -c "import brotli" 2>/dev/null && PYBROTLI=1
if [ "$HAVE_BROTLI" -eq 0 ] && [ "$PYBROTLI" -eq 0 ]; then
    echo "SKIPPED: brotnet: no brotli command and no python3 brotli in the box"
    exit 77
fi
br_enc() { # br_enc SRC OUT: the brotli command, or the python3 module
    if [ "$HAVE_BROTLI" -eq 1 ]; then
        brotli -c -q 9 "$1" > "$2"
    else
        python3 -c "
import brotli, sys
open(sys.argv[2], 'wb').write(brotli.compress(open(sys.argv[1], 'rb').read(), quality=9, lgwin=22))
" "$1" "$2"
    fi
}
command -v python3 >/dev/null || { echo "SKIPPED: brotnet: no python3 in the box"; exit 77; }
srv=${TMPDIR:-/tmp}/bloodos-brotnet-srv
rm -rf "${srv:?}"; mkdir -p "$srv"
printf 'BROTLI-DECODED-OK hello from the compressed page\n' > "$srv/br.src"
printf 'GZIP-DECODED-OK hello from the gzipped page\n' > "$srv/gz.src"
printf 'PLAIN-OK hello from the plain page\n' > "$srv/plain.txt"
br_enc "$srv/br.src" "$srv/br.body" || exit 1
gzip -c -9 "$srv/gz.src" > "$srv/gz.body" || exit 1
python3 - "$srv" <<'PY' &
import http.server, os, sys
d = sys.argv[1]
class H(http.server.BaseHTTPRequestHandler):
    def send_body(self, body, enc, ctype="text/plain"):
        self.send_response(200)
        if enc: self.send_header("Content-Encoding", enc)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        ae = self.headers.get("Accept-Encoding", "").lower()
        if self.path == "/br.txt":
            # only a page that asked for br gets the brotli body
            if "br" in ae:
                self.send_body(open(os.path.join(d, "br.body"), "rb").read(), "br")
            else:
                self.send_body(open(os.path.join(d, "plain.txt"), "rb").read(), "")
        elif self.path == "/gz.txt":
            if "gzip" in ae:
                self.send_body(open(os.path.join(d, "gz.body"), "rb").read(), "gzip")
            else:
                self.send_body(open(os.path.join(d, "plain.txt"), "rb").read(), "")
        elif self.path == "/plain.txt":
            self.send_body(open(os.path.join(d, "plain.txt"), "rb").read(), "")
        else:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer.allow_reuse_address = True
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8942), H)
srv.serve_forever()
PY
pid=$!
trap 'kill $pid 2>/dev/null; rm -rf "${srv:?}"' EXIT
sleep 1
sh test/boot.sh brotnet 40