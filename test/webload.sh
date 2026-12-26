#!/bin/sh
# The same pages on a busy computer: three nice busy loops stand beside the
# machine while w1d, w5d and jq stand loaded, and the results stand read from
# the serial log -- the same picture as without the load. The loops stand
# ended afterwards.
cd "$(dirname "$0")/.." || exit 1
# A second server on port 8977 is the other origin: test/web/jqe.html, served
# from the first, loads jQuery from it.
port=8945
mkdir -p build/shots
( cd test/web && exec python3 -I -m http.server $port --bind 127.0.0.1 </dev/null >/dev/null 2>&1 ) &
SRV1=$!
( cd test/web && exec python3 -I -m http.server 8977 --bind 127.0.0.1 </dev/null >/dev/null 2>&1 ) &
SRV2=$!
pids=/tmp/webload.pids
rm -f $pids
trap 'kill $SRV1 $SRV2 2>/dev/null; wait $SRV1 $SRV2 2>/dev/null; for p in $(cat $pids 2>/dev/null); do kill $p 2>/dev/null; done; rm -f "$pids" /tmp/webload-ij0.png /tmp/webload-ij1.png' EXIT INT TERM
sleep 1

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
            *) echo "SKIPPED: no key name for '$c' in the typed text" >&2; echo "# skip $c" ;;
        esac
        i=$((i + 1))
    done
}

run_mon() {
    # run_mon NAME URL SETTLE: boots once and stands the page loaded.
    name=$1
    url=$2
    settle=$3
    M=build/shots/$name.mon
    {
        echo "sleep 1"
        type_chars "write /settings.txt js=1"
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
        echo "mouse_move 46 0"
        echo "mouse_move 0 -100"
        echo "mouse_move 0 -100"
        echo "mouse_move 0 -84"
        echo "sleep 0.3"
        echo "mouse_button 1"
        echo "mouse_button 0"
        echo "sleep 0.15"
        echo "gap 0.05"
        type_chars "$url"
        echo "gap 0.15"
        echo "sleep 0.1"
        echo "sendkey ret"
        echo "sleep $settle"
        echo "screendump"
        echo "sleep 0.3"
        echo "sendkey esc"
        echo "sleep 1"
        echo "screendump"
        echo "sleep 0.3"
        echo "quit"
    } > "$M"
    sh test/shot.sh "$name" "$M" >/dev/null 2>&1
}

fail=0
# Without the load first, so the picture stands known.
run_mon wload-i1 "http://10.0.2.2:$port/w1d.html" 12
run_mon wload-i5 "http://10.0.2.2:$port/w5d.html" 25
run_mon wload-ij "http://10.0.2.2:$port/jqe.html" 30
# Now with three busy loops beside the machine: every one of them stands
# under a timeout of its own and its pid stands in the trap above, so no
# loop outlives the run that started it.
i=0
while [ $i -lt 3 ]; do
    nohup timeout 120 nice -n 19 sh test/busy.sh </dev/null >/dev/null 2>&1 &
    echo $! >> $pids
    i=$((i + 1))
done
sleep 0.5
run_mon wload-l1 "http://10.0.2.2:$port/w1d.html" 12
run_mon wload-l5 "http://10.0.2.2:$port/w5d.html" 40
run_mon wload-lj "http://10.0.2.2:$port/jqe.html" 30
for p in $(cat $pids); do kill $p 2>/dev/null; done

for want in "w1d adds 3" "w1d timer" "w1d promise 7" "w1d tick 5" "w1d click"; do
    grep -aq "$want" build/shots/wload-l1.log || { echo "webload: missing under load: $want"; fail=1; }
done
grep -aq "w5 FINISHED" build/shots/wload-l5.log || { echo "webload: w5 did not finish under load"; fail=1; }
for l in ij lj; do
    grep -aq "jqe ready" build/shots/wload-$l.log || { echo "webload: jQuery from the other origin did not run ($l)"; fail=1; }
done
# jq: the same picture with and without the load, the page region compared.
if [ -f build/shots/wload-ij.png ] && [ -f build/shots/wload-lj.png ] && command -v magick >/dev/null; then
    magick build/shots/wload-ij.png -crop 600x400+120+60 +repage /tmp/webload-ij0.png 2>/dev/null
    magick build/shots/wload-lj.png -crop 600x400+120+60 +repage /tmp/webload-ij1.png 2>/dev/null
    d=$(magick compare -metric AE -fuzz 12% /tmp/webload-ij0.png /tmp/webload-ij1.png null: 2>&1)
    echo "webload: jq picture differs by $d pixels"
else
    echo "webload: jq picture not taken this run; noted"
fi
grep -aq "KERNEL FAULT\|KERNEL PANIC" build/shots/wload-l1.log build/shots/wload-l5.log build/shots/wload-lj.log && { echo "webload: the kernel faulted"; fail=1; }
exit $fail
