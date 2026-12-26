#!/bin/sh
# The moving-GIFs page check: a server of its own on a port of its own, twenty
# small moving GIFs of its own making, and the real system driving them. It
# fails when a picture is missing, when two shots 300 ms apart stand the same
# (nothing moved), when a picture waited over a second for its
# answer (the server is next door), or when the
# whole run takes a minute.
cd "$(dirname "$0")/.." || exit 1
port=${GIFPAGE_PORT:-8981}
dir=build/gifpage
rm -rf -- "${dir:?}"
mkdir -p "${dir:?}" build/shots

# Twenty moving GIFs, 32 by 32, three frames each a different hue of the
# picture's own, 100 ms a frame, round and round.
i=0
while [ $i -lt 20 ]; do
    h1=$((i * 18 % 360))
    h2=$(( (i * 18 + 90) % 360 ))
    h3=$(( (i * 18 + 180) % 360 ))
    h4=$(( (i * 18 + 270) % 360 ))
    magick \( -size 32x32 xc:"hsl($h1,90%,50%)" \) \
           \( -size 32x32 xc:"hsl($h2,90%,50%)" \) \
           \( -size 32x32 xc:"hsl($h3,90%,50%)" \) \
           \( -size 32x32 xc:"hsl($h4,90%,50%)" \) \
           -delay 10 -loop 0 "${dir:?}/p$(printf %02d $i).gif" || exit 1
    i=$((i + 1))
done

# The page: a line to prove it is alive and the twenty pictures.
{
    printf '<title>gpage</title><p>ALIVE gpage</p>'
    i=0
    while [ $i -lt 20 ]; do
        printf '<img src="p%02d.gif" width=40 height=40>' $i
        i=$((i + 1))
    done
} > "${dir:?}/gpage.html"

# A server of its own: HTTP/1.1 that keeps the connection, so the page and all
# its pictures ride one connection and the pictures do not pay for a new one.
python3 - "$port" "$dir" <<'PY' &
import socket, sys, threading, os
port = int(sys.argv[1])
root = sys.argv[2]
TYPES = {".gif": "image/gif", ".html": "text/html"}
def serve(c):
    c.settimeout(60)
    buf = b""
    try:
        while True:
            while b"\r\n\r\n" not in buf:
                d = c.recv(65536)
                if not d:
                    return
                buf += d
            head, buf = buf.split(b"\r\n\r\n", 1)
            line = head.split(b"\r\n")[0].decode(errors="replace")
            parts = line.split(" ")
            path = parts[1] if len(parts) > 1 else "/"
            path = path.split("?")[0]
            full = os.path.join(root, path.lstrip("/"))
            if not os.path.isfile(full):
                body = b"not found"
                code = "404 Not Found"
            else:
                body = open(full, "rb").read()
                code = "200 OK"
            ext = os.path.splitext(full)[1]
            ctype = TYPES.get(ext, "application/octet-stream")
            resp = ("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n\r\n" % (code, ctype, len(body))).encode() + body
            c.sendall(resp)
    except OSError:
        pass
    finally:
        c.close()
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", port))
s.listen(16)
while True:
    c, a = s.accept()
    threading.Thread(target=serve, args=(c,), daemon=True).start()
PY
pid=$!
trap 'kill $pid 2>/dev/null; wait $pid 2>/dev/null' EXIT
# a port already taken by another server would test the wrong thing
if ss -tln 2>/dev/null | grep -q ":$port "; then echo "gifpage: FAIL: port $port is taken"; exit 1; fi
i=0
until curl -s -o /dev/null "http://127.0.0.1:$port/gpage.html" || [ $i -gt 50 ]; do sleep 0.1; i=$((i + 1)); done

# The monitor script: open the browser, type the address, wait for the page and
# its pictures, then take two shots 300 ms apart.
mon=build/shots/gifpage.mon
{
    echo "sleep 1"
    for k in d e s k t o p; do echo "sendkey $k"; done
    echo "sleep 0.3"
    echo "sendkey ret"
    echo "sleep 2"
    echo "sendkey esc"
    echo "sleep 0.3"
    echo "sendkey down"
    echo "sendkey down"
    echo "sendkey down"
    echo "sleep 0.2"
    echo "sendkey ret"
    echo "sleep 1"
    echo "mouse_move -100 0"
    echo "mouse_move -12 0"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -87"
    echo "sleep 0.3"
    echo "mouse_button 1"
    echo "mouse_button 0"
    echo "sleep 0.3"
    url="10.0.2.2:$port/gpage.html"
    n=${#url}
    j=0
    while [ $j -lt $n ]; do
        c=$(printf '%s' "$url" | cut -c$((j + 1)))
        case $c in
            .) echo "sendkey dot" ;;
            :) echo "sendkey shift-semicolon" ;;
            /) echo "sendkey slash" ;;
            *) echo "sendkey $c" ;;
        esac
        j=$((j + 1))
    done
    echo "sendkey ret"
    echo "sleep 8"
    echo "screendump"
    echo "sleep 0.3"
    echo "screendump"
} > "${mon:?}"

start=$(date +%s)
timeout 90 sh test/shot.sh gifpage "$mon" >/dev/null 2>&1
rc=$?
end=$(date +%s)
fails=0
log=build/shots/gifpage.log
grep -q "\[pics\] 20 pictures" "$log" || { echo "gifpage: FAIL: not all twenty pictures arrived"; fails=$((fails + 1)); }
pause=$(sed -n 's/.*longest pause \([0-9]*\) us.*/\1/p' "$log" | head -1)
if [ -z "$pause" ]; then
    echo "gifpage: FAIL: no picture pause was measured"
    fails=$((fails + 1))
elif [ "$pause" -gt 1000000 ]; then
    echo "gifpage: FAIL: a picture waited ${pause} us for its answer, over a second"
    fails=$((fails + 1))
fi
a=build/shots/gifpage.ppm
b=build/shots/gifpage-2.ppm
if [ ! -f "$a" ] || [ ! -f "$b" ]; then
    echo "gifpage: FAIL: the shots are missing"
    fails=$((fails + 1))
else
    diff=$(magick compare -metric AE "$a" "$b" null: 2>&1)
    if [ "$diff" = 0 ]; then
        echo "gifpage: FAIL: two shots 300 ms apart stand the same, nothing moved"
        fails=$((fails + 1))
    fi
fi
if [ $((end - start)) -ge 60 ]; then
    echo "gifpage: FAIL: the run took $((end - start)) s, a minute at least"
    fails=$((fails + 1))
fi
echo "gifpage: pause ${pause:-?} us, run $((end - start)) s, differing=${diff:-?}"
if [ $fails -gt 0 ]; then exit 1; fi
echo "gifpage: passed"