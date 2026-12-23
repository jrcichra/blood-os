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
# holding a marker plus enough payload to make the save long.
#
# A kill is only worth anything if it lands inside the save, so the script does
# not guess at a delay: it watches the first payload sector of both slots, waits
# for the first byte of a save to reach the image, and only then sleeps a random
# part of the save's measured length (one save per worker is timed up front).
# Every fourth kill is aimed at the very end, around the header write. Each kill
# is counted as before, during or after the save, the three are printed, and the
# run fails when fewer than half of them landed during the write.
#
# Usage: sh test/crashsave.sh [MOMENTS] [WORKERS]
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
             # a wide kill window. Spread over many files, because one file of
             # that size would be refused.

# now_ms: milliseconds since the epoch, for measuring a save.
now_ms() { date +%s%3N; }
# sleep_ms <milliseconds>
sleep_ms() { sleep $(printf '%d.%03d' $(( $1 / 1000 )) $(($1 % 1000))); }
# rand <upper>: a number from 0 to upper-1.
rand() { echo $(( $(od -An -N2 -tu2 /dev/urandom | tr -d ' ') % $1 )); }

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
# many payload files as BIG needs, with sequence 1; the second slot is blank.
# The payload files are named /z.. so that /marker sorts first: its text then
# sits in the very first payload sector, which is what the kill loop watches to
# see a save begin. The payload is many files because the file system refuses a
# single file larger than its own maximum, and because a payload of this size
# makes the save long enough that a kill lands inside it.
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
    nodes.append(node(0, ('/z%02d' % i).encode(), b'x' * n))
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
# first_probe <image> <snapshot>: remembers the first payload sector of both
# slots, the bytes a save rewrites first (the marker sorts into them).
first_probe() {
    python3 -c "
import sys
img, snap = sys.argv[1], sys.argv[2]
SLOT = 2048 * 512
with open(img, 'rb') as fh:
    out = b''
    for slot in (0, 1):
        fh.seek(slot * SLOT + 512)
        out += fh.read(512)
open(snap, 'wb').write(out)
" "$1" "$2"
}
# first_change <image> <snapshot> <limit_seconds>: waits until one of those two
# sectors differs from the snapshot, i.e. until the first byte of a save reaches
# the image. Exits 0 when it changed, 1 when the limit passed without a change.
first_change() {
    python3 -c "
import sys, time
img, snap, limit = sys.argv[1], sys.argv[2], float(sys.argv[3])
SLOT = 2048 * 512
want = open(snap, 'rb').read()
start = time.time()
while time.time() - start < limit:
    with open(img, 'rb') as fh:
        now = b''
        for slot in (0, 1):
            fh.seek(slot * SLOT + 512)
            now += fh.read(512)
    if now != want: sys.exit(0)
    time.sleep(0.002)
sys.exit(1)
" "$1" "$2" "$3"
}
# measure_save <worker>: one boot that writes and is allowed to finish, printing
# how many milliseconds the save took from its first byte on the disk to the
# prompt after it. The loop aims its kills at a span of that length.
measure_save() {
    m_w=$1; m_img=$2; m_log=$D/w$m_w.measure.log
    m_snap=$D/w$m_w.snap
    rm -f $m_log
    timeout 60 $QEMU -serial stdio -drive file=$m_img,format=raw,if=ide,index=0,media=disk $ACC <$fifo >$m_log 2>&1 &
    m_pid=$!
    wait_prompt $m_log 400
    first_probe $m_img $m_snap
    m_at=$(wc -c <"$m_log" 2>/dev/null || echo 0)
    printf 'write /marker measure\r' >&3
    m_t0=$(now_ms)
    first_change $m_img $m_snap 30
    m_t1=$(now_ms)
    wait_prompt_after $m_log "$m_at" 400
    m_t2=$(now_ms)
    printf 'off\r' >&3
    wait $m_pid 2>/dev/null
    echo $((m_t2 - m_t1))
}

worker() {
    w=$1
    img=$D/w$w.img
    fifo=$D/in$w
    snap=$D/w$w.snap
    mkfifo $fifo
    exec 3<>$fifo
    make_image $img
    truncate -s 4M $img
    f=0; moments=0; olds=0; news=0
    n_before=0; n_during=0; n_after=0
    # How long one save of this tree takes, measured with the same load as the
    # loop below. Kills are aimed at a fraction of it.
    save_ms=$(measure_save $w $img)
    case $save_ms in ''|*[!0-9]*) save_ms=1000 ;; esac
    i=1
    while [ $i -le $PER ]; do
        gen=$(( (w - 1) * PER + i ))
        new="gen$gen"
        log1=$D/w$w-$i.a.log
        log2=$D/w$w-$i.b.log
        # Boot 1: read the old marker, then start a write (its autosave writes
        # the big tree) and kill -9 while that save is in flight. No timeout
        # wrapper here: $! must be QEMU's own pid so the kill below lands on
        # QEMU (a timeout child would be orphaned).
        rm -f $log1
        $QEMU -serial stdio -drive file=$img,format=raw,if=ide,index=0,media=disk $ACC <$fifo >$log1 2>&1 &
        qpid=$!
        wait_prompt $log1 400
        printf 'cat /marker\r' >&3
        at=$(wc -c <"$log1" 2>/dev/null || echo 0)
        wait_prompt_after $log1 "$at" 200
        old=$(tr -d '\r' <"$log1" | grep -a '^gen[0-9]' | head -1)
        # Watch the first payload sectors, send the write, and wait for the
        # first byte of the save to reach the image before aiming the kill.
        first_probe $img $snap
        at_send=$(wc -c <"$log1" 2>/dev/null || echo 0)
        printf 'write /marker %s\r' "$new" >&3
        if first_change $img $snap 30; then
            changed=1
            # Every fourth kill aims at the very end of the save, where the
            # header is written; the rest land somewhere in the payload.
            if [ $((i % 4)) = 0 ]; then pct=$(( 93 + $(rand 8) )); else pct=$(rand 76); fi
            sleep_ms $(( save_ms * pct / 100 ))
        else
            changed=0
        fi
        kill -9 $qpid 2>/dev/null
        wait $qpid 2>/dev/null
        # Boot 2: the machine must come back with the old or the new marker and
        # a healthy disk verdict.
        rm -f $log2
        timeout 40 $QEMU -serial stdio -drive file=$img,format=raw,if=ide,index=0,media=disk $ACC <$fifo >$log2 2>&1 &
        qpid2=$!
        wait_prompt $log2 400
        printf 'cat /marker\r' >&3
        at2=$(wc -c <"$log2" 2>/dev/null || echo 0)
        wait_prompt_after $log2 "$at2" 200
        printf 'off\r' >&3
        wait $qpid2 2>/dev/null
        got=$(tr -d '\r' <"$log2" | grep -a '^gen[0-9]' | head -1)
        moments=$((moments + 1))
        # Where the kill landed: before the save wrote anything, inside it, or
        # after it had finished (the prompt after the write is the finish).
        if [ $changed = 0 ]; then n_before=$((n_before + 1)); cls=before
        elif tail -c +$((at_send + 1)) "$log1" 2>/dev/null | grep -qa '^> '; then n_after=$((n_after + 1)); cls=after
        else n_during=$((n_during + 1)); cls=during
        fi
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
    echo "worker $w: moments=$moments old=$olds new=$news before=$n_before during=$n_during after=$n_after save_ms=$save_ms fail=$f" > $D/w$w.out
    echo "$moments $olds $news $n_before $n_during $n_after $f" > $D/w$w.count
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
tm=0; to=0; tn=0; tb=0; td=0; ta=0
for cf in $D/w*.count; do
    [ -f "$cf" ] || continue
    read cm co cn cb cd ca cfl < "$cf"
    tm=$((tm + cm)); to=$((to + co)); tn=$((tn + cn))
    tb=$((tb + cb)); td=$((td + cd)); ta=$((ta + ca))
    [ "$cfl" != 0 ] && fails=1
done
cat $D/w*.out 2>/dev/null
echo "TOTAL moments=$tm old=$to new=$tn"
echo "TOTAL kills before=$tb during=$td after=$ta (of $tm)"
if [ $tm -gt 0 ] && [ $((td * 2)) -lt $tm ]; then
    echo "only $td of $tm kills landed during the write; half must"
    fails=1
fi
if [ $fails = 0 ] && [ $tm -eq $MOMENTS ]; then
    echo "crash-save check passed: $tm moments, $td during the write, all old or new, none garbage"
    exit 0
fi
echo "crash-save check FAILED"
exit 1