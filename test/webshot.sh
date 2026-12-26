#!/bin/sh
# Serves a page over a local http server and takes a screenshot of it in the
# browser, with the JavaScript setting on. Usage: sh test/webshot.sh NAME [PAGE] [DIR]
# The page is DIR/NAME.html (test/web by default); the shot lands in
# build/shots/web-NAME.png. The setting stands on through the shell's
# `write /settings.txt js=1` before the desktop comes up.
cd "$(dirname "$0")/.." || exit 1
name=${1:?usage: sh test/webshot.sh NAME [PAGE] [DIR]}
page=${2:-$name}
dir=${3:-test/web}
port=8943
[ -f "$dir/$page.html" ] || { echo "webshot: no such page: $dir/$page.html"; exit 1; }
M=build/shots/web-$name.mon
mkdir -p build/shots

python3 -c '
import http.server, functools
class H(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", '"$port"'), functools.partial(H, directory="'"$dir"'")).serve_forever()
' >/dev/null 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null' EXIT
sleep 1

# The monitor script: the setting on through the shell, then the desktop, the
# Browser window from the menu, the address typed, and the screen once the
# page is in. The pointer starts at 512,384; the address bar centre sits at
# about 558,100 once the window stands at 120,60.
{
    echo "sleep 1"
    # The setting on, typed into the shell one key at a time: `write /settings.txt js=1`.
    i=0
    wc="write /settings.txt js=1"
    while [ $i -lt ${#wc} ]; do
        c=$(printf '%s' "$wc" | cut -c$((i + 1)))
        case $c in
            a|b|c|d|e|f|g|h|i|j|k|l|m|n|o|p|q|r|s|t|u|v|w|x|y|z|0|1|2|3|4|5|6|7|8|9)
                echo "sendkey $c" ;;
            " ") echo "sendkey spc" ;;
            /) echo "sendkey slash" ;;
            .) echo "sendkey dot" ;;
            =) echo "sendkey equal" ;;
            *) echo "SKIPPED: no key name for '$c' in the typed text" >&2; echo "# skip $c" ;;
        esac
        i=$((i + 1))
    done
    echo "sendkey ret"
    echo "sleep 0.5"
    echo "sendkey d"
    for k in e s k t o p; do echo "sendkey $k"; done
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
    echo "sleep 6"
    echo "screendump"
    echo "sleep 0.5"
    echo "quit"
} > "$M"

sh test/shot.sh "web-$name" "$M"