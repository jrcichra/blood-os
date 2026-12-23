#!/bin/sh
# One-off crash-consistency check for disk saving. NOT part of `make test`.
#
# In a loop over random moments it kills the QEMU process (kill -9, standing in
# for a power cut) while a save is in flight, then boots from that image: the
# marker file must come back as the old or the new content, never garbage, and
# the disk must never be reported "empty", "damaged" or "foreign". Several
# images are checked at once.
#
# Each worker owns one disk image, pre-populated (host-side) with one valid slot
# holding a marker plus enough payload to make the save long. Usage:
#   sh test/crashsave.sh [MOMENTS] [WORKERS]
cd "$(dirname "$0")/.." || exit 1
MOMENTS=${1:-200}
WORKERS=${2:-8}
PER=$((MOMENTS / WORKERS))
[ $PER -lt 1 ] && PER=1
kvm=$([ -w /dev/kvm ] && echo 1)
if [ -n "$kvm" ]; then ACC="-accel kvm -cpu host"; else ACC="-accel tcg"; fi
D=build/crashsave
rm -rf "$D"
mkdir -p "$D"
trap 'rm -rf "$D"' EXIT
QEMU="qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none -monitor none"
BIG=716800   # bytes of payload: a save of the tree runs over a second under KVM,
             # a wide kill window. Spread over files of 65536 bytes, the file
             # system's maximum: one file that large would be rejected.

# wait_prompt <logfile> <max_polls>: wait for a boot/command prompt in the log.
# Variable names are prefixed so they never clobber the caller's loop counters.
wait_prompt() {
    wp_log=$1; wp_max=$2; wp_i=0
    until grep -qa '^> ' "$wp_log" 2>/dev/null || [ $wp_i -gt $wp_max ]; do sleep 0.05; wp_i=$((wp_i + 1)); done
}
# wait_prompt_after <logfile> <from_byte> <max_polls>: wait for a fresh prompt
# in the bytes written after <from_byte> (a command finished).
wait_prompt_after() {
    wa_log=$1; wa_at=$2; wa_max=$3; wa_j=0
    while [ $wa_j -lt $wa_max ]; do
        sleep 0.05
        wa_now=$(wc -c <"$wa_log" 2>/dev/null || echo 0)
        if [ "$wa_now" -gt "$wa_at" ] && tail -c +$((wa_at + 1)) "$wa_log" | grep -qa '^> '; then return 0; fi
        wa_j=$((wa_j + 1))
    done
    return 1
}
# Builds a disk image holding one valid slot: / (dir), /marker ("gen0"), then as
# many payload files as BIG needs at the file system's 65536-byte maximum, with
# sequence 1; the second slot is blank. The payload is many files on purpose: one
# file cannot hold BIG (the file system refuses more than 65536 bytes and would
# reject the whole slot as damaged), and a payload of that size makes the save
# long enough under KVM that a random kill lands mid-write.
make_image() {
    python3 -c "
import struct, sys, zlib
path, total = sys.argv[1], int(sys.argv[2])
chunk = 65536
def node(kind, p, text=None):
    b = struct.pack('<BI', kind, len(p)) + p
    if text is not None: b += struct.pack('<I', len(text)) + text
    return b
nodes = [node(1, b'/'), node(0, b'/marker', b'gen0')]
left, i = total, 0
while left > 0:
    n = min(chunk, left)
    nodes.append(node(0, ('/f%02d' % i).encode(), b'x' * n))
    left -= n
    i += 1
payload = struct.pack('<Q', len(nodes))
for n in nodes: payload += n
head = struct.pack('<IIQQI', 0x534F4C42, 1, 1, len(payload), zlib.crc32(payload) & 0xFFFFFFFF)
head += b'\x00' * (512 - len(head))
slot = head + payload
slot += b'\x00' * ((2048 * 512) - len(slot))
img = slot + b'\x00' * ((2 * 2048 * 512) - len(slot))
open(path, 'wb').write(img)
" "$1" "$BIG"
}

worker() {
    w=$1
    img=$D/w$w.img
    fifo=$D/in$w
    mkfifo $fifo
    exec 3<>$fifo
    make_image $img
    truncate -s 4M $img
    f=0; moments=0; olds=0; news=0
    i=1
    while [ $i -le $PER ]; do
        gen=$(( (w - 1) * PER + i ))
        new="gen$gen"
        log1=$D/w$w-$i.a.log
        log2=$D/w$w-$i.b.log
        # Boot 1: read the old marker, start a write (its autosave writes the
        # big tree), then kill -9 at a random moment while that save is running.
        # No timeout wrapper here: $! must be QEMU's own pid so the kill below
        # lands on QEMU (a timeout child would be orphaned).
        rm -f $log1
        $QEMU -serial stdio -drive file=$img,format=raw,if=ide,index=0,media=disk $ACC <$fifo >$log1 2>&1 &
        qpid=$!
        wait_prompt $log1 400
        printf 'cat /marker\r' >&3
        at=$(wc -c <"$log1" 2>/dev/null || echo 0)
        wait_prompt_after $log1 "$at" 200
        old=$(tr -d '\r' <"$log1" | grep -a '^gen[0-9]' | head -1)
        printf 'write /marker %s\r' "$new" >&3
        r=$(od -An -N2 -tu2 /dev/urandom | tr -d ' ')
        ms=$(( 100 + r % 1901 ))                       # 0.100 .. 2.000 s
        sleep $(printf '%d.%03d' $((ms / 1000)) $((ms % 1000)))
        kill -9 $qpid 2>/dev/null
        wait $qpid 2>/dev/null
        # Boot 2: the machine must come back with the old or the new marker and
        # a healthy disk verdict.
        rm -f $log2
        timeout 40 $QEMU -serial stdio -drive file=$img,format=raw,if=ide,index=0,media=disk $ACC <$fifo >$log2 2>&1 &
        qpid2=$!
        wait_prompt $log2 400
        printf 'cat /marker\r' >&3
        at=$(wc -c <"$log2" 2>/dev/null || echo 0)
        wait_prompt_after $log2 "$at" 200
        printf 'off\r' >&3
        wait $qpid2 2>/dev/null
        got=$(tr -d '\r' <"$log2" | grep -a '^gen[0-9]' | head -1)
        moments=$((moments + 1))
        if grep -qa 'restored files from disk' $log2 && ! grep -qaE 'damaged|empty|foreign|too small' $log2; then
            if [ "$got" = "$old" ]; then olds=$((olds + 1))
            elif [ "$got" = "$new" ]; then news=$((news + 1))
            else echo "worker $w iter $i: garbage marker '$got' (old='$old' new='$new')"; f=1
            fi
        else
            echo "worker $w iter $i: bad disk verdict (got='$got')"; f=1
        fi
        i=$((i + 1))
    done
    exec 3>&-
    echo "worker $w: moments=$moments old=$olds new=$news fail=$f" > $D/w$w.out
    echo "$moments $olds $news $f" > $D/w$w.count
    [ $f = 0 ] && [ $moments -eq $PER ]
}

pids=""
w=1
while [ $w -le $WORKERS ]; do
    worker $w &
    pids="$pids $!"
    w=$((w + 1))
done
fails=0
for pid in $pids; do wait $pid || fails=1; done

echo "=== crash-save results ==="
tm=0; to=0; tn=0
for cf in $D/w*.count; do
    [ -f "$cf" ] || continue
    read cm co cn cfl < "$cf"
    tm=$((tm + cm)); to=$((to + co)); tn=$((tn + cn))
    [ "$cfl" != 0 ] && fails=1
done
cat $D/w*.out 2>/dev/null
echo "TOTAL moments=$tm old=$to new=$tn"
if [ $fails = 0 ] && [ $tm -eq $MOMENTS ]; then
    echo "crash-save check passed: $tm moments, all old or new, none garbage"
    exit 0
fi
echo "crash-save check FAILED"
exit 1