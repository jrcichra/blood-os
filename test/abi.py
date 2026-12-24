#!/usr/bin/env python3
"""The one list of calls: kernel/abi.blood owns the numbers, user/shim.c speaks
them, and no number is used twice. Run after every change to either side."""
import re, sys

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

used = sorted(set(int(n) for n in re.findall(r"sys\((\d+),", shim)))
for n in used:
    if n not in seen:
        fails.append("user/shim.c calls %d, which kernel/abi.blood does not list" % n)

print("abi: %d numbers listed, %d in user/shim.c" % (len(seen), len(used)))
for n in used:
    print("  %2d %s" % (n, seen[n]))
if fails:
    for f in fails:
        print("FAIL", f)
    sys.exit(1)
print("abi: every number once, every shim number listed")
