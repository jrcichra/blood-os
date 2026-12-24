#!/bin/sh
# TASK10 point 5: what does a machine with 64 MB and with 48 MB do? It may
# refuse, not halt. Each size runs the heavy monkey bag for 40 s: heavy pages
# over the network, big files fetched, edited and catted, the editor and the
# terminal growing; the machine must stay alive the whole time, because every
# large growth asks bloodos.mem first and a refusal is a normal result.
cd "$(dirname "$0")/.." || exit 1
rc=0
for m in 64 48; do
    python3 test/monkey.py --seed $((m / 8)) --seconds 40 --heavy --mem $m --quiet \
        > build/lowmem-$m.out 2>&1
    r=$?
    tail -1 build/lowmem-$m.out
    [ $r -ne 0 ] && rc=1
done
echo "lowmem: 64 MB and 48 MB done, rc=$rc"
exit $rc
