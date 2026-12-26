#!/bin/sh
# The engine's speed and robustness yardstick, TASK23. Two machines stand run.
# The first works test/web/speed.html: about half a megabyte of script over
# about six thousand DOM nodes, lexed, parsed and executed with the page's
# budget standing; its [speed] line carries the three times and must stand
# under the caps below, the page must end with its done marker, and the budget
# must not have stood hit. The first machine stands run at -m 256: this
# yardstick measures the engine's speed, not the memory a page takes, and a
# small machine would cut the speed page by its budget before the three times
# stand measured. The second machine works test/web/spill.html, a
# page past the budget: its scripts stand ended with the error line and the
# machine stands living after it, proved by a small page that loads behind it.
# The caps pass today with room to spare and stand under twice what today
# costs, so a doubling of any phase stands failed here.
cd "$(dirname "$0")/.." || exit 1
port=8948
mkdir -p build/shots
( cd test/web && exec python3 -I -m http.server $port --bind 127.0.0.1 </dev/null >/dev/null 2>&1 ) &
SRV1=$!
trap 'kill $SRV1 2>/dev/null; wait $SRV1 2>/dev/null' EXIT INT TERM
sleep 1

LEX_MAX=1200
PARSE_MAX=1200
EXEC_MAX=1300

type_chars() {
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

type_url() {
    # The pointer stands at the address bar; the word stands typed into it.
    echo "mouse_button 1"
    echo "mouse_button 0"
    echo "sleep 0.2"
    echo "gap 0.05"
    type_chars "$1"
    echo "sleep 0.1"
    echo "sendkey ret"
    echo "gap 0.15"
}

wake() {
    # js on, the desktop up, the browser window chosen, the pointer to the bar.
    echo "sleep 1"
    type_chars "settings js 1"
    echo "sendkey ret"
    echo "sleep 0.5"
    # the console's own door: the program stands in /bin on this tree and the
    # menu would open it, while this spill was measured against the built-in
    type_chars "apps builtin"
    echo "sendkey ret"
    echo "sleep 0.3"
    type_chars "desktop"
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
}

fail=0

# The first machine: the speed page alone.
M=build/shots/webspeed-a.mon
{
    wake
    type_url "http://10.0.2.2:$port/speed.html"
    echo "sleep 12"
    echo "screendump"
    echo "sleep 0.3"
    echo "quit"
} > "$M"
SHOT_MEM=256 sh test/shot.sh webspeed-a "$M" || exit 1

# The second machine: past the budget, then a small page behind it. It stands
# run on the hostile harness, which reads both sockets all the time, so neither
# the monitor nor the serial line can stall it, and it clicks the address bar
# where the hostile pages click it.
python3 test/webspeed_b.py "$port" || exit 1

A=build/shots/webspeed-a.log
B=build/shots/webspeed-b.log
grep -aq "speed done" "$A" || { echo "webspeed: the speed page stands not done"; fail=1; }
grep -aq "out of memory: the page stands full" "$A" && { echo "webspeed: the speed page stood cut by its budget"; fail=1; }
line=$(grep -a "\[speed\] lex=" "$A" | tail -1)
lex=$(printf '%s' "$line" | sed 's/.*lex=\([0-9]*\).*/\1/')
par=$(printf '%s' "$line" | sed 's/.*parse=\([0-9]*\).*/\1/')
exe=$(printf '%s' "$line" | sed 's/.*exec=\([0-9]*\).*/\1/')
[ -n "$lex" ] || { echo "webspeed: no speed line stood printed"; fail=1; }
if [ -n "$lex" ]; then
    [ "$lex" -le "$LEX_MAX" ] || { echo "webspeed: lex $lex stands over $LEX_MAX"; fail=1; }
    [ "$par" -le "$PARSE_MAX" ] || { echo "webspeed: parse $par stands over $PARSE_MAX"; fail=1; }
    [ "$exe" -le "$EXEC_MAX" ] || { echo "webspeed: exec $exe stands over $EXEC_MAX"; fail=1; }
    echo "webspeed: lex=$lex parse=$par exec=$exe"
fi
grep -aq "spill start" "$B" || { echo "webspeed: the spill page stands not begun"; fail=1; }
grep -aq "out of memory: the page stands full" "$B" || { echo "webspeed: the spill page stood not ended by its budget"; fail=1; }
grep -aq "spill end" "$B" && { echo "webspeed: the spill page stood ran past its budget"; fail=1; }
grep -aq "alive ok" "$B" || { echo "webspeed: the machine stood not living behind the spill"; fail=1; }
grep -aq "KERNEL FAULT\|KERNEL PANIC" "$A" "$B" && { echo "webspeed: the kernel faulted"; fail=1; }
[ $fail -eq 0 ] && echo "webspeed: passed"
exit $fail
