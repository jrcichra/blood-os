#!/bin/sh
# The hostile-server check: one boot per server that misbehaves on purpose
# (test/evilhttp.py), one get each, three at a time. Every answer must be
# judged with a word and the session must end by itself; none may hang the
# machine, halt it or be obeyed.
cd "$(dirname "$0")/.." || exit 1
if [ $# = 2 ]; then
    m=$1 port=$2 log=build/evil-$1-run.log
    python3 test/evilhttp.py "$m" "$port" 60 </dev/null > "build/evil-$m.log" 2>&1 &
    pid=$!
    trap 'kill $pid 2>/dev/null; wait $pid 2>/dev/null; rm -f test/evil-${m:?}.txt test/evil-${m:?}.expect' EXIT
    printf 'cd /demo\nget http://10.0.2.2:%s/\necho still here\noff\n' "$port" > "test/evil-$m.txt"
    echo "still here" > "test/evil-$m.expect"
    bad() { echo "evil: $m: $1"; exit 1; }
    sh test/boot.sh "evil-$m" 70 > "$log" 2>&1 || bad "the session failed (see $log)"
    grep -qiE 'panic|out of memory: wanted|halted' "$log" && bad "the machine halted"
    if [ "$m" = liesmall ]; then
        # The counted body, and nothing past it.
        grep -q xxxxx "$log" || bad "did not end at the counted body"
        grep -q xxxxxyyyyy "$log" && bad "obeyed past the counted body"
    elif [ "$m" = drip ]; then
        # Slow, but honest: a byte a second, all thirty-six of them.
        grep -q 'abcdefghijklmnopqrstuvwxyz0123456789' "$log" || bad "lost the slow answer"
    else
        grep -q '^get: ' "$log" || bad "ended without a word"
    fi
    echo "evil: $m: ok"
    exit 0
fi
mkdir -p build
port=19100
for m in drip headers chunks bigchunk liebig liesmall gzbomb cookies loop cut; do
    port=$((port + 1))
    echo "$m $port"
done | xargs -P 3 -L 1 sh test/evil.sh && echo "evil: passed"
