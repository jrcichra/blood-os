#!/bin/sh
# Serves test/style/ over a local http server and takes a screenshot of one
# page in the browser, through test/shot.sh. Usage: sh test/styleshot.sh NAME
# The page is test/style/NAME.html; the shot lands in build/shots/style-NAME.png.
cd "$(dirname "$0")/.." || exit 1
name=${1:?usage: sh test/styleshot.sh NAME}
page=${2:-$name}
[ -f "test/style/$page.html" ] || { echo "styleshot: no such page: test/style/$page.html"; exit 1; }
port=8941
M=build/shots/style-$name.mon
mkdir -p build/shots

python3 -c '
import http.server, functools
class H(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", '"$port"'), functools.partial(H, directory="test/style")).serve_forever()
' >/dev/null 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null' EXIT
sleep 1

# The monitor script: open the desktop, then the Browser window (it opens at
# 120,60 and the pointer starts at 512,384, so the address bar centre sits at
# about 558,100), type the address, and dump the screen once the page is in.
{
    echo "sleep 1"
    for k in d e s k t o p; do echo "sendkey $k"; done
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
    echo "mouse_move 46 0"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -84"
    echo "sleep 0.3"
    echo "mouse_button 1"
    echo "mouse_button 0"
    echo "sleep 0.3"
    # The address, one sendkey per character.
    url="http://10.0.2.2:$port/$page.html"
    i=0
    while [ $i -lt ${#url} ]; do
        c=$(printf '%s' "$url" | cut -c$((i + 1)))
        case $c in
            a|b|c|d|e|f|g|h|i|j|k|l|m|n|o|p|q|r|s|t|u|v|w|x|y|z|0|1|2|3|4|5|6|7|8|9|-|_)
                echo "sendkey $c" ;;
            :) echo "sendkey shift-semicolon" ;;
            /) echo "sendkey slash" ;;
            .) echo "sendkey dot" ;;
            *) echo "SKIPPED: no key name for '$c' in the typed text" >&2; echo "# skip $c" ;;
        esac
        i=$((i + 1))
    done
    echo "sleep 0.2"
    echo "sendkey ret"
    echo "sleep 3"
    for k in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do echo "sendkey down"; done
    echo "sleep 1"
    echo "screendump"
    echo "sleep 0.5"
    echo "quit"
} > "$M"

sh test/shot.sh "style-$name" "$M"
rc=$?
# The log says what the kernel did while the shot ran.
cp "build/shots/style-$name.log" "build/shots/style-$name.log" 2>/dev/null
exit $rc