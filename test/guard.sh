#!/bin/sh
# The guard page stands proven: the test-only `guardprobe` command recurses
# past the kernel stack, and the fault stands a clean KERNEL FAULT line whose
# address stands inside the unmapped guard page -- not a reset.
cd "$(dirname "$0")/.." || exit 1
guard=$(nm build/bloodos64.elf 2>/dev/null | awk '$3 == "guard_page" { print $1 }' | head -1)
if [ -z "$guard" ]; then echo "guard: no guard_page symbol in the image"; exit 1; fi
base=$((0x$guard))
sh test/shot.sh guard test/guard.mon >/dev/null 2>&1
grep -aq "KERNEL FAULT" build/shots/guard.log || { echo "guard: no KERNEL FAULT line"; exit 1; }
addr=$(grep -ao "address 0x[0-9a-fA-F]*" build/shots/guard.log | head -1 | cut -d' ' -f2)
if [ -z "$addr" ]; then echo "guard: no fault address on the line"; exit 1; fi
v=$((addr))
hi=$((base + 4096))
if [ $v -lt $base ] || [ $v -ge $hi ]; then
    echo "guard: fault address $addr stands outside the guard page $guard"
    exit 1
fi
echo "guard: passed ($addr inside $guard)"
