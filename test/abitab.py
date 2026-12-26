#!/usr/bin/env python3
"""The docs' tables against kernel/abi.blood, so they cannot drift.

WIN-ABI.md and PROC-ABI.md carry the calls as tables; kernel/abi.blood carries
them as constants. This walks the two against each other in both directions:
every row of both tables must stand in the list under the same number and the
same name, a number may stand in both tables but under one name only, and
every call of the list must stand in a table - except the name sockets 20 to
25, which 64 to 72 stand over and no program line speaks. The errnos of
PROC-ABI's own list must equal the constants too. A table with no rows in it
is a failure, so this cannot pass by reading nothing.

    python3 test/abitab.py
"""
import re
import sys

ROOT = __file__.rsplit("/", 2)[0]
ABI = ROOT + "/kernel/abi.blood"
DOCS = [ROOT + "/WIN-ABI.md", ROOT + "/PROC-ABI.md"]

# Numbers the list carries that no table stands: the name sockets, stood over
# by the net calls of 64 to 72, with no program line speaking them (test/abi.py
# keeps the same reason in its ledger).
NOT_IN_DOCS = dict((n, "name sockets, the browser's world; the net calls 64 to 72 stand over them")
                   for n in range(20, 26))


def canon(name):
    n = name
    for pre in ("SYS_", "NET_", "net_"):
        if n.startswith(pre):
            n = n[len(pre):]
    return n.lower()


def main():
    calls = {}
    errnos = {}
    for line in open(ABI):
        m = re.match(r"pub const (SYS_[A-Z0-9_]+|NET_[A-Z0-9_]+): u64 = (\d+)", line)
        if m:
            calls[int(m.group(2))] = canon(m.group(1))
            continue
        m = re.match(r"pub const (E[A-Z]+): u64 = 0x([0-9A-F_]+)(?: - (\d+))?", line)
        if m:
            v = int(m.group(2).replace("_", ""), 16) - int(m.group(3) or 0)
            if v >= 1 << 63:
                v -= 1 << 64
            errnos[m.group(1)] = v
    fails = []
    seen = {}
    rows = 0
    for doc in DOCS:
        got = 0
        for line in open(doc):
            m = re.match(r"\|\s*(\d+)\s*\|\s*([a-zA-Z_0-9]+)\s*\|", line)
            if not m:
                continue
            got += 1
            rows += 1
            num, name = int(m.group(1)), canon(m.group(2))
            if num in seen and seen[num] != name:
                fails.append("number %d stands under two names: %s and %s" % (num, seen[num], name))
            seen[num] = name
            if num not in calls:
                fails.append("%s lists %d but kernel/abi.blood does not" % (doc, num))
            elif calls[num] != name:
                fails.append("%s calls %d %s, kernel/abi.blood calls it %s" % (doc, num, name, calls[num]))
        if got == 0:
            fails.append("%s has no table rows at all" % doc)
    for num, name in sorted(calls.items()):
        if num in seen:
            continue
        if num in NOT_IN_DOCS:
            continue
        fails.append("kernel/abi.blood lists %d (%s) and no table stands it" % (num, name))
    doc_errnos = {}
    for line in open(DOCS[1]):
        for num, name in re.findall(r"-(\d+) (E[A-Z]+)", line):
            doc_errnos[name] = -int(num)
    if not doc_errnos:
        fails.append("PROC-ABI lists no errnos at all")
    for name, v in sorted(doc_errnos.items()):
        if name not in errnos:
            fails.append("PROC-ABI lists %s and kernel/abi.blood does not" % name)
        elif errnos[name] != v:
            fails.append("PROC-ABI says %s is %d, kernel/abi.blood says %d" % (name, v, errnos[name]))
    for name, v in sorted(errnos.items()):
        if name not in doc_errnos:
            fails.append("kernel/abi.blood lists %s and PROC-ABI does not" % name)

    print("abitab: %d rows over %d docs, %d calls listed, %d errnos listed"
          % (rows, len(DOCS), len(calls), len(errnos)))
    if fails:
        for f in fails:
            print("FAIL", f)
        return 1
    print("abitab: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())