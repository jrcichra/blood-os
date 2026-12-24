#!/bin/sh
# The keep-alive check: three gets to one host, and the server's own count says
# whether the kernel reused one connection for all of them. A pool that works
# answers all three on connection 1; one that does not opens three.
cd "$(dirname "$0")/.." || exit 1
stats=${TMPDIR:-/tmp}/bloodos-ka-stats.txt
rm -f "${stats:?}"
python3 test/ka_server.py "$stats" 18971 </dev/null >/dev/null 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; wait $pid 2>/dev/null' EXIT
i=0
until grep -q LISTEN "$stats" 2>/dev/null || [ $i -gt 50 ]; do sleep 0.1; i=$((i + 1)); done
grep -q LISTEN "$stats" 2>/dev/null || { echo "keepalive: FAIL: the test server did not start (port 18971 taken?)"; exit 1; }
sh test/boot.sh ka 60 > ${TMPDIR:-/tmp}/bloodos-ka-transcript.txt 2>&1
rc=$?
tail -3 ${TMPDIR:-/tmp}/bloodos-ka-transcript.txt
fails=0
grep -q "boot test passed: ka" ${TMPDIR:-/tmp}/bloodos-ka-transcript.txt || { echo "keepalive: the session failed"; fails=$((fails + 1)); }
reqs=$(grep -c "^REQ" "$stats")
conns=$(grep "^REQ" "$stats" | sed 's/conn=\([0-9]*\).*/\1/' | sort -u | wc -l)
echo "keepalive: $reqs requests on $conns distinct connection(s)"
# the two answers that asked for cookies are never kept, so both of their gets
# reach the server; the plain one is kept, and its second get comes from memory
[ "$reqs" = 4 ] || { echo "keepalive: FAIL: wanted 4 requests (the plain repeat came from the cache), got $reqs"; fails=$((fails + 1)); }
[ "$conns" = 1 ] || { echo "keepalive: FAIL: the gets did not share one connection"; fails=$((fails + 1)); }
plain=$(grep -c "path=/plain.txt" "$stats")
[ "$plain" = 1 ] || { echo "keepalive: FAIL: the plain answer was asked twice, got $plain"; fails=$((fails + 1)); }
grep -q "^COOKIE" "$stats" || { echo "keepalive: FAIL: the cookie did not ride the next request"; fails=$((fails + 1)); }
if [ $fails -gt 0 ]; then exit 1; fi
echo "keepalive: passed"
