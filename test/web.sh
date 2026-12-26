#!/bin/sh
# Works the ten pages of test/web in the machine: each page stands loaded, its
# "go" button stands clicked at a fixed place, and the page says its own result
# with console.log to the serial port. This driver reads those lines from the
# log -- no check by eye. Everything stands in under a minute.
cd "$(dirname "$0")/.." || exit 1
port=8945
mkdir -p build/shots
( cd test/web && exec python3 -I -m http.server $port --bind 127.0.0.1 </dev/null >/dev/null 2>&1 ) &
SRV1=$!
trap 'kill $SRV1 2>/dev/null; wait $SRV1 2>/dev/null' EXIT INT TERM
sleep 1

type_chars() {
    # Types a word key by key, quick enough for a minute to stand.
    i=0
    while [ $i -lt ${#1} ]; do
        c=$(printf '%s' "$1" | cut -c$((i + 1)))
        case $c in
            a|b|c|d|e|f|g|h|i|j|k|l|m|n|o|p|q|r|s|t|u|v|w|x|y|z|0|1|2|3|4|5|6|7|8|9)
                echo "sendkey $c" ;;
            " ") echo "sendkey spc" ;;
            /) echo "sendkey slash" ;;
            .) echo "sendkey dot" ;;
            :) echo "sendkey shift-semicolon" ;;
            =) echo "sendkey equal" ;;
            -) echo "sendkey minus" ;;
            *) echo "SKIPPED: no key name for '$c' in the typed text" >&2; echo "# skip $c" ;;
        esac
        i=$((i + 1))
    done
}

M=build/shots/web-drive.mon
{
    echo "sleep 1"
    # the console's own doors, one word to a line: the settings file takes
    # one field to a line and the programs' menu would open the browser of
    # this tree, while these fixed clicks were measured against the built-in
    type_chars "settings js 1"
    echo "gap 0.06"
    echo "sendkey ret"
    echo "sleep 0.2"
    type_chars "apps builtin"
    echo "gap 0.06"
    echo "sendkey ret"
    echo "sleep 0.2"
    echo "gap 0.06"
    echo "sendkey ret"
    echo "sleep 0.4"
    echo "sendkey d"
    for k in e s k t o p; do echo "sendkey $k"; done
    echo "sendkey ret"
    echo "sleep 1.5"
    echo "sendkey esc"
    echo "sleep 0.2"
    echo "sendkey down"
    echo "sendkey down"
    echo "sendkey down"
    echo "sleep 0.2"
    echo "sendkey ret"
    echo "sleep 0.8"
    # The pointer stands at 512,384: up to the address bar at 558,100.
    echo "mouse_move 46 0"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -100"
    echo "mouse_move 0 -84"
    echo "sleep 0.3"
    i=0
    for page in anim bubbling clock counter fetch form storage table tabs todo jq2; do
        i=$((i + 1))
        # The pointer stands back at the address bar between pages.
        if [ $i -gt 1 ]; then
            echo "mouse_move 403 0"
            echo "mouse_move 0 -37"
            echo "sleep 0.1"
        fi
        echo "mouse_button 1"
        echo "mouse_button 0"
        echo "sleep 0.15"
        echo "gap 0.05"
        type_chars "http://10.0.2.2:$port/$page.html"
        echo "gap 0.15"
        echo "sleep 0.08"
        echo "sendkey ret"
        echo "sleep 1.2"
        # The go button stands fixed at 300,225: the pointer walks there.
        echo "mouse_move -403 0"
        echo "mouse_move 0 37"
        echo "sleep 0.1"
        echo "mouse_button 1"
        echo "mouse_button 0"
        echo "sleep 0.35"
    done
    echo "sleep 0.5"
    echo "screendump"
    echo "sleep 0.3"
    echo "quit"
} > "$M"

sh test/shot.sh web-drive "$M" || exit 1

fail=0
for want in "anim ready" "anim tick 3" "anim go" \
            "bubbling ready" "bub inner" "bub go" \
            "clock ready" "clock tick" "clock go" \
            "counter ready" "counter 1" \
            "fetch ready" "fetch pending" "fetch go" \
            "form ready" "form x" "form go" \
            "storage ready" "store vt" \
            "table ready" "table sorted" \
            "tabs ready" "tab Panel B" \
            "todo ready" "todo 1" \
            "jq2 ready" "jq2 count 2" "jq2 each 1" "jq2 css red" "jq2 text boxed" \
            "jq2 appended 1" "jq2 removed 0" "jq2 val v1" "jq2 sel b" "jq2 done"; do
    grep -aq "$want" build/shots/web-drive.log || { echo "web: missing: $want"; fail=1; }
done
grep -aq "KERNEL FAULT\|KERNEL PANIC" build/shots/web-drive.log && { echo "web: the kernel faulted"; fail=1; }
exit $fail