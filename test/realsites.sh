#!/bin/sh
# The real-sites check: twelve addresses over the real network — plain http,
# https, a TLS 1.2 only site, the four bad certificates that must be refused,
# a redirect, and three pages — fetched by the kernel's own `get`, and two of
# them drawn by the browser through test/shot.sh.
cd "$(dirname "$0")/.." || exit 1
sh test/boot.sh realsites 150 > build/realsites.log 2>&1
rc=$?
grep -q "boot test passed: realsites" build/realsites.log || rc=1
# the refusals must name their fault, not merely fail
n_ref=$(grep -c "^get: " build/realsites.log)
[ "$n_ref" -ge 4 ] || { echo "realsites: only $n_ref refusals, wanted 4"; rc=1; }
grep -q "certificate refused" build/realsites.log || { echo "realsites: no certificate reason in the refusals"; rc=1; }
[ $rc = 0 ] && echo "realsites: passed ($n_ref refusals)"
exit $rc
