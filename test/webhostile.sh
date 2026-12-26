#!/bin/sh
# The hostile set of TASK10 point 5, in the machine: each page stands loaded
# in the browser, and after them all another page stands loaded -- the desktop
# alive through an endless loop, a promise storm, a million nodes, a string
# doubled forty times, a listener that pulls the floor, a recursion and a deep
# nesting. The one-megabyte script stands made here, host side. Usage:
# sh test/webhostile.sh
cd "$(dirname "$0")/.." || exit 1
dir=test/web
port=8943
mkdir -p build/shots
( cd test/web && exec python3 -I -m http.server 8943 --bind 127.0.0.1 </dev/null >/dev/null 2>&1 ) &
SRV1=$!
trap 'kill $SRV1 2>/dev/null; wait $SRV1 2>/dev/null' EXIT INT TERM
sleep 1
# The one-megabyte script: a million comments and a loop that never ends in
# itself, so the page's text stands big and its run stands cut by the turn.
{
    printf '<!doctype html>\n<html><head><title>evil8</title></head>\n<body><p id="log">log:</p>\n'
    printf '<script>document.body.append("evil8 "); console.log("evil8 loaded");</script>\n'
    printf '<script>\n'
    i=0
    while [ $i -lt 15000 ]; do
        printf '/* a megabyte of nothing at all, just so the script stands big */\n'
        i=$((i + 1))
    done
    printf 'var i = 0; for (var k = 0; k < 1000000; k++) { i = i + 1; }\n</script>\n</body></html>\n'
} > "$dir/evil8.html"

# The text page: 983077 bytes, one word with no space in it, after a script
# that says the page loaded. Its text is one run that the layout must break and
# shape, so a table growing with the text meets the same limit as the others.
{
    printf '<html><body><script>console.log("huge loaded");</script><div>'
    i=0
    while [ $i -lt 15 ]; do
        head -c 65536 /dev/zero | tr '\0' a
        i=$((i + 1))
    done
    printf '</div></body></html>\n'
} > "$dir/huge.html"

M=build/shots/web-hostile.mon
{
    echo "sleep 1"
    # The setting on, through the shell, as in test/webshot.sh.
    i=0
    wc="settings js 1"
    while [ $i -lt ${#wc} ]; do
        c=$(printf '%s' "$wc" | cut -c$((i + 1)))
        case $c in
            a|b|c|d|e|f|g|h|i|j|k|l|m|n|o|p|q|r|s|t|u|v|w|x|y|z|0|1|2|3|4|5|6|7|8|9)
                echo "sendkey $c" ;;
            " ") echo "sendkey spc" ;;
            /) echo "sendkey slash" ;;
            .) echo "sendkey dot" ;;
            =) echo "sendkey equal" ;;
            *) echo "# skip $c" ;;
        esac
        i=$((i + 1))
    done
    echo "sendkey ret"
    echo "sleep 0.5"
    # the console's own door: the program stands in /bin on this tree and the
    # menu would open it, while these pages were measured against the built-in
    for k in a p p s spc b u i l t i n; do echo "sendkey $k"; done
    echo "sendkey ret"
    echo "sleep 0.3"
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
    # The pointer stands at 558,100: the address bar, once over.
    echo "mouse_move 46 0"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -84"
    echo "sleep 0.3"
    # One page after another: click the address bar, type, and stand Enter.
    for page in evil2 evil3 evil4 evil5 evil6 evil7 evil8 evil9 evil10 huge js1 evil1; do
        echo "mouse_button 1"
        echo "mouse_button 0"
        echo "sleep 0.2"
        echo "gap 0.05"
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
                *) echo "# skip $c" ;;
            esac
            i=$((i + 1))
        done
        echo "sleep 0.1"
        echo "sendkey ret"
        echo "gap 0.15"
        echo "sleep 2"
        if [ "$page" = huge ]; then
            echo "sleep 3"
            # A person resizes the window by its right edge: the page over its
            # script limit stands laid out anew for the window, the machine
            # lives, and the page typed behind it stands loaded.
            echo "mouse_move 278 200"
            echo "mouse_button 1"
            echo "gap 0.1"
            echo "mouse_move 150 0"
            echo "mouse_button 0"
            echo "mouse_move -150 0"
            echo "mouse_move -278 -200"
            echo "sleep 3"
        fi
        # The churning pages leave the machine busy a while: the address stands
        # clicked and typed a second time, over whatever the first stood lost.
        case $page in
            evil8)
                # The megabyte of script stands parsed and run in its own time:
                # the page after it would only cancel the load.
                echo "sleep 8"
                ;;
            evil3|evil6|evil7)
                echo "sleep 0.2"
                echo "mouse_button 1"
                echo "mouse_button 0"
                echo "sleep 0.2"
                echo "gap 0.05"
                i=0
                while [ $i -lt ${#url} ]; do
                    c=$(printf '%s' "$url" | cut -c$((i + 1)))
                    case $c in
                        a|b|c|d|e|f|g|h|i|j|k|l|m|n|o|p|q|r|s|t|u|v|w|x|y|z|0|1|2|3|4|5|6|7|8|9)
                            echo "sendkey $c" ;;
                        /) echo "sendkey slash" ;;
                        .) echo "sendkey dot" ;;
                        :) echo "sendkey shift-semicolon" ;;
                        *) echo "# skip $c" ;;
                    esac
                    i=$((i + 1))
                done
                echo "gap 0.15"
                echo "sleep 0.1"
                echo "sendkey ret"
                echo "sleep 1"
                ;;
        esac
    done
    # With `second` as the argument, a second browser window stands open
    # beside the first when the drive ends: the budget stands per window,
    # and the two windows live or die apart.
    if [ "$1" = "second" ]; then
        echo "sendkey esc"
        echo "sleep 0.3"
        echo "sendkey down"
        echo "sendkey down"
        echo "sendkey down"
        echo "sleep 0.2"
        echo "sendkey ret"
        echo "sleep 2"
    fi
    echo "sleep 5"
    echo "screendump"
    echo "sleep 0.5"
    echo "quit"
} > "$M"

sh test/shot.sh web-hostile "$M"
rc=$?
grep -q "KERNEL FAULT\|KERNEL PANIC" build/shots/web-hostile.log && { echo "webhostile: the kernel faulted"; rc=1; }
# Every hostile page stands loaded, and the page after them all with it.
for page in evil2 evil3 evil4 evil5 evil6 evil7 evil8 evil9 evil10 huge js1 evil1; do
    grep -q "${page} loaded" build/shots/web-hostile.log || { echo "webhostile: missing: ${page} loaded"; rc=1; }
done
exit $rc