#!/usr/bin/env python3
"""The one list of calls: kernel/abi.blood owns the numbers, user/shim.c speaks
them, and no number is used twice. The walk runs in both directions: every
number the C side speaks — a sys() line in the shim, or a u_call() in a
program — is the one the list carries, and every number the list carries is
spoken by the C side: by its own line, by a u_call, or by a ledger entry below
that says why no line is needed today. A number that lands in the list with
neither a line nor a ledger entry fails here, which is what makes the step 4
numbers (43 to 48) land safe. Run after every change to either side."""
import re, sys, glob

abi = open("kernel/abi.blood").read()
shim = open("user/shim.c").read()

consts = re.findall(r"pub const (SYS_[A-Z_0-9]+|NET_[A-Z_0-9]+|E[A-Z]+): u64 = ([0-9A-F_x]+)", abi)
fails = []

def val(text):
    t = text.strip().replace("_", "")
    v = int(t, 16) if t.upper().startswith("0X") else int(t, 10)
    return v - 2**64 if v >= 2**63 else v

seen = {}
for name, num in consts:
    want = val(num)
    if want in seen:
        fails.append("number %d is used twice: %s and %s" % (want, seen[want], name))
    seen[want] = name

# what the C side speaks: the shim's own sys() lines, and the u_call literals
# the programs reach for the numbers the shim gives no line of its own
spoken = set(int(n) for n in re.findall(r"sys\((\d+),", shim))
# the programs' machine side speaks numbers too: a door a program of its own
# answers in C is spoken as truly as the shim's line
for path in glob.glob("user/*/machine.c"):
    spoken |= set(int(n) for n in re.findall(r"sys\((\d+),", open(path).read()))
for path in glob.glob("user/**/*.blood", recursive=True):
    spoken |= set(int(n) for n in re.findall(r"u_call\((\d+)", open(path).read()))

# the numbers the list carries that the C side speaks of no line today, each
# with the reason written down: a number enters this ledger only with its
# reason, and the day a line or a u_call appears for one, the entry is stale
# and fails. This is the gap step 4's numbers must not widen.
ledger = {}
# 13 to 17 left the ledger: the shim speaks them by its own lines now
for n in range(11, 19):
    if n in (13, 14, 15, 16, 17):
        continue
    ledger[n] = "file and folder ops handsys answers; programs reach them by u_call"
for n in range(20, 26):
    ledger[n] = "name sockets, the browser's world; no program line yet"
for n in (70, 71, 72):
    ledger[n] = "net helpers the kernel answers; the programs use 65, 68, 69 by u_call"

# the errnos are numbers too, but never called: only the list's calls pair
calls = dict((num, name) for num, name in seen.items() if not name.startswith("E"))

for n in sorted(spoken):
    if n not in seen:
        fails.append("the C side speaks %d, which kernel/abi.blood does not list" % n)
for n in sorted(calls):
    if n in spoken:
        continue
    if n not in ledger:
        fails.append("kernel/abi.blood lists %d (%s) with no line in user/shim.c, "
                     "no u_call and no ledger entry" % (n, calls[n]))
for n in sorted(ledger):
    if n not in seen:
        fails.append("the ledger holds %d, which the list no longer carries" % n)
    elif n in spoken:
        fails.append("the ledger holds %d (%s) but the C side now speaks it; drop the entry" % (n, calls[n]))

print("abi: %d numbers listed, %d spoken by the C side, %d in the ledger"
      % (len(seen), len(spoken), len(ledger)))
for n in sorted(spoken):
    print("  %2d %s" % (n, seen.get(n, "NOT LISTED")))
if fails:
    for f in fails:
        print("FAIL", f)
    sys.exit(1)
print("abi: every number once, every shim number listed, every listed number spoken or ledged")