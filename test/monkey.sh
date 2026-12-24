#!/bin/sh
# Runs the monkey (test/monkey.py) in batches: at most two machines at a time,
# each machine under a minute.
#   sh test/monkey.sh short            30 s, seed 1: the make test version
#   sh test/monkey.sh SECS FROM TO     seeds FROM..TO in batches of two
#   sh test/monkey.sh SECS s1 s2 ...   the seeds given, in batches of two
# Prints the machine minutes covered at the end.
cd "$(dirname "$0")/.." || exit 1
if [ "$1" = short ]; then
    exec python3 test/monkey.py --seed 1 --seconds 30
fi
HEAVY=""
if [ "$1" = heavy ]; then
    HEAVY="--heavy"
    shift
fi
SECS=$1
shift
if [ $# -eq 2 ]; then
    FROM=$1
    TO=$2
    SEEDS=""
    i=$FROM
    while [ $i -le $TO ]; do SEEDS="$SEEDS $i"; i=$((i + 1)); done
elif [ $# -ge 1 ]; then
    SEEDS="$*"
else
    echo "usage: monkey.sh short | SECS FROM TO | SECS s1 s2 ..."
    exit 2
fi
rc=0
runs=0
pair=""
for s in $SEEDS; do
    pair="$pair $s"
    n=$(echo $pair | wc -w)
    if [ $n -ge 2 ]; then
        set -- $pair
        python3 test/monkey.py --seed $1 --seconds $SECS $HEAVY --quiet > build/monkey-$1.out 2>&1 & p1=$!
        python3 test/monkey.py --seed $2 --seconds $SECS $HEAVY --quiet > build/monkey-$2.out 2>&1 & p2=$!
        wait $p1; r1=$?
        wait $p2; r2=$?
        tail -1 build/monkey-$1.out
        tail -1 build/monkey-$2.out
        [ $r1 -ne 0 ] && rc=1
        [ $r2 -ne 0 ] && rc=1
        runs=$((runs + 2))
        pair=""
    fi
done
if [ -n "$pair" ]; then
    set -- $pair
    python3 test/monkey.py --seed $1 --seconds $SECS $HEAVY --quiet > build/monkey-$1.out 2>&1 & p1=$!
    wait $p1; r1=$?
    tail -1 build/monkey-$1.out
    [ $r1 -ne 0 ] && rc=1
    runs=$((runs + 1))
fi
echo "monkey: $((runs * SECS)) machine seconds covered"
exit $rc