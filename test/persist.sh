#!/bin/sh
# Persistence boot tests. Each scenario gets its own disk image and its own log
# files, and the scenarios run at the same time; a scenario ends as soon as its
# machine is off (QEMU exits on poweroff, so the timeout is only a backstop).
# The checks are the same as before and every result is reported. Works with or
# without a local QEMU. Uses throwaway images under build/persist so it never
# touches the disk `make run` keeps.
cd "$(dirname "$0")/.." || exit 1
kvm=$([ -w /dev/kvm ] && echo 1)
ACC=${kvm:+-accel kvm}
D=build/persist
rm -rf "$D"
mkdir -p "$D"
trap 'rm -rf "$D"' EXIT
fails=0

S1=1048576          # byte offset of slot 1 (2048 sectors * 512)
P1=1049088          # byte offset of slot 1's first payload byte

# bootd <disk> <logfile> <seconds> <command>...
# Boots the kernel against a disk image, types the commands over serial and
# returns when the machine is off (or the timeout hits). Between commands it
# waits for the prompt to come back (a condition, not a fixed sleep), so a busy
# machine is given time instead of desynchronising the session. A command of the
# form WAIT:<text> types nothing and waits for <text> anywhere in the log: that
# is how the one question the shell asks without a '> ' prompt (format's YES) is
# answered when it appears, however long the machine takes. WAITMAX raises the
# ceiling of the prompt wait for a session that prints a lot; the default suits
# the small ones.
bootd() {
    disk=$1; log=$2; secs=$3; shift 3
    cmds=$#
    {
        i=0
        until grep -qa '^> ' "$log" 2>/dev/null || [ $i -gt 400 ]; do sleep 0.05; i=$((i + 1)); done
        idx=0
        # The byte the log had reached when the boot prompt came up. A wait
        # starts from the byte just before its command was typed, so the boot's
        # own prompt can never be mistaken for the answer, and a command that
        # answers faster than this shell can read the log is not missed.
        at=$(wc -c <"$log" 2>/dev/null || echo 0)
        for c in "$@"; do
            idx=$((idx + 1))
            case $c in
                WAIT:*) wait_text "$log" "${c#WAIT:}" 2000 ;;
                *)
                    printf '%s\r' "$c"
                    if [ $idx -lt $cmds ]; then wait_prompt "$log" "$at" "${WAITMAX:-200}"; fi ;;
            esac
            at=$(wc -c <"$log" 2>/dev/null || echo 0)
        done
        sleep 0.3
    } | timeout "$secs" qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -monitor none -serial stdio -drive file=$disk,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >"$log" 2>&1
}
# wait_prompt <logfile> <from_byte> <max_polls>: wait until the log grows past
# <from_byte> and shows a fresh '> ' prompt in the new bytes (command done).
# Variable names are prefixed so they never clobber the caller's loop counters.
wait_prompt() {
    wp_log=$1; wp_at=$2; wp_max=$3; wp_j=0
    while [ $wp_j -lt $wp_max ]; do
        sleep 0.05
        wp_now=$(wc -c <"$wp_log" 2>/dev/null || echo 0)
        if [ "$wp_now" -gt "$wp_at" ] && tail -c +$((wp_at + 1)) "$wp_log" | grep -qa '^> '; then return 0; fi
        wp_j=$((wp_j + 1))
    done
    return 1
}
# wait_text <logfile> <text> <max_polls>: wait until <text> is in the log. The
# whole file is searched, because the text may already have been written by the
# time this is called; it appears once per boot, so there is nothing to confuse
# it with.
wait_text() {
    wt_log=$1; wt_text=$2; wt_max=$3; wt_j=0
    while [ $wt_j -lt $wt_max ]; do
        if grep -qaF -- "$wt_text" "$wt_log" 2>/dev/null; then return 0; fi
        sleep 0.05
        wt_j=$((wt_j + 1))
    done
    return 1
}
want()   { if grep -qF -- "$2" "$1"; then return 0; fi; echo "MISSING in ${1##*/}: $2"; return 1; }
nowant() { if grep -qF -- "$2" "$1"; then echo "UNEXPECTED in ${1##*/}: $2"; return 1; fi; return 0; }
flip()   { python3 -c "import sys;f=sys.argv[1];o=int(sys.argv[2]);d=bytearray(open(f,'rb').read());d[o]^=0xFF;open(f,'wb').write(d)" "$1" "$2"; }
sum()    { md5sum "$1" | cut -d' ' -f1; }
report() { if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fi; return "$2"; }
foreign() {
    python3 -c "
import sys
d=bytearray(16*1024*1024)
for i in range(1024, 8192): d[i]=0xA5
open(sys.argv[1],'wb').write(d)
" "$1"
}

# bigpy <mode> <path>: the data and the checks of the big scenario.
#   build <img>   write an image whose slot 0 holds four 64 KiB files
#   image <img>   the newest valid slot must decode to exactly those bytes
#   log <file>    the serial log must hold /blk0 read back byte for byte
# A file is 128 blocks of 512 bytes and every block carries its own index and
# filler character, so a driver that repeats, shifts or drops a block, or that
# mixes up two sectors of one command, cannot pass. The shell cannot type this
# much (a line is 70 characters at most), so the image is built here.
bigpy() {
    python3 - "$@" <<'PY'
import struct, sys, zlib

FILES = [b'/blk%d' % i for i in range(4)]
SIZE = 65536                     # the file system's maximum, so 4 files are 256 KiB
SLOT = 2048 * 512                # bytes per disk slot

def content(i):
    out = bytearray()
    for b in range(SIZE // 512):
        head = ('F%d.%03d ' % (i, b)).encode()
        out += (head + bytes([0x61 + (i * 131 + b) % 26]) * 512)[:512]
    return bytes(out)

def node(kind, path, text=None):
    b = struct.pack('<BI', kind, len(path)) + path
    if text is not None: b += struct.pack('<I', len(text)) + text
    return b

def payload():
    p = struct.pack('<Q', len(FILES) + 1) + node(1, b'/')
    for i, n in enumerate(FILES): p += node(0, n, content(i))
    return p

def head(seq, pl):
    h = struct.pack('<IIQQI', 0x534F4C42, 1, seq, len(pl), zlib.crc32(pl) & 0xFFFFFFFF)
    return h + b'\x00' * (512 - len(h))

def decode(pl):
    (n,) = struct.unpack_from('<Q', pl, 0)
    at = 8
    out = {}
    for _ in range(n):
        kind = pl[at]; at += 1
        (m,) = struct.unpack_from('<I', pl, at); at += 4
        path = pl[at:at + m]; at += m
        if kind == 0:
            (k,) = struct.unpack_from('<I', pl, at); at += 4
            out[path] = pl[at:at + k]; at += k
    return out

def differs(got, want):
    if len(got) != len(want): return 'length %d, want %d' % (len(got), len(want))
    for k in range(len(want)):
        if got[k] != want[k]: return 'byte %d' % k
    return None

mode, arg = sys.argv[1], sys.argv[2]
if mode == 'build':
    pl = payload()
    img = head(1, pl) + pl
    img += b'\x00' * (SLOT - len(img))      # pad slot 0 to a whole slot
    img += b'\x00' * SLOT                   # slot 1 blank
    open(arg, 'wb').write(img)
    print('built %s: %d files, %d bytes' % (arg, len(FILES), SIZE * len(FILES)))
elif mode == 'image':
    d = open(arg, 'rb').read()
    best = None
    for slot in (0, 1):
        off = slot * SLOT
        magic, ver, seq, length, crc = struct.unpack_from('<IIQQI', d, off)
        if magic != 0x534F4C42 or ver != 1:
            print('slot%d: no header of ours' % slot); continue
        pl = d[off + 512: off + 512 + length]
        if len(pl) != length or (zlib.crc32(pl) & 0xFFFFFFFF) != crc:
            sys.exit('slot%d: header and payload disagree' % slot)
        if best is None or seq > best[0]: best = (seq, decode(pl))
    if best is None: sys.exit('no valid slot in the image')
    got = best[1]
    if sorted(got) != sorted(FILES): sys.exit('file list is %s' % sorted(got))
    for n in FILES:
        bad = differs(got[n], content(FILES.index(n)))
        if bad: sys.exit('%s differs at %s' % (n.decode(), bad))
    print('image: slot with seq %d holds all %d files, %d bytes, every block right'
          % (best[0], len(FILES), SIZE * len(FILES)))
elif mode == 'log':
    d = open(arg, 'rb').read()
    mark = b'> cat /blk0\r\n'
    at = d.find(mark)
    if at < 0: sys.exit('the log has no cat of /blk0')
    at += len(mark)
    # The file holds no carriage return, so the first one ends its output.
    got = d[at:d.find(b'\r', at)]
    bad = differs(got, content(0))
    if bad: sys.exit('/blk0 read back differs at %s' % bad)
    print('log: /blk0 read back over serial, %d bytes, every block right' % len(got))
else:
    sys.exit('bigpy: unknown mode %s' % mode)
PY
}

# --- A: a fresh disk is empty; write, off, boot again, read back
scen_a() {
    f=0
    truncate -s 16M $D/a.img
    bootd $D/a.img $D/a1.log 30 "write /persist.txt hello disk" "off"
    bootd $D/a.img $D/a2.log 30 "cat /persist.txt" "off"
    want $D/a2.log "restored files from disk" || f=1
    want $D/a2.log "hello disk" || f=1
    report a $f
}
# --- B: the newest slot (slot 1) is damaged; the older slot must still load
scen_b() {
    f=0
    cp $D/base.img $D/b.img
    flip $D/b.img $P1            # corrupt slot 1's payload (crc now fails)
    bootd $D/b.img $D/b1.log 30 "cat /a.txt" "off"
    want $D/b1.log "restored files from disk" || f=1
    want $D/b1.log "ALPHA" || f=1   # fell back to slot 0
    nowant $D/b1.log "BETA" || f=1
    report b $f
}
# --- C: slot 0's header is torn but slot 1 is fine; load slot 1 and still save
scen_c() {
    f=0
    cp $D/base.img $D/c.img
    flip $D/c.img 0              # corrupt slot 0's magic
    bootd $D/c.img $D/c1.log 30 "cat /a.txt" "sync" "off"
    want $D/c1.log "restored files from disk" || f=1
    want $D/c1.log "BETA" || f=1    # loaded the intact slot 1
    want $D/c1.log "sync: saved" || f=1   # and a later save still works
    report c $f
}
# --- D: both slots damaged; nothing may be overwritten (checksum unchanged)
scen_d() {
    f=0
    cp $D/base.img $D/d.img
    flip $D/d.img 512            # slot 0 payload
    flip $D/d.img $P1            # slot 1 payload
    before=$(sum $D/d.img)
    bootd $D/d.img $D/d1.log 30 "off"
    want $D/d1.log "disk is damaged" || f=1
    after=$(sum $D/d.img)
    [ "$before" = "$after" ] || { echo "FAIL: damaged disk was overwritten"; f=1; }
    report d $f
}
# --- E: an ext4-like image (first 1024 bytes zero, data after) is foreign
scen_e() {
    f=0
    foreign $D/e.img
    before=$(sum $D/e.img)
    bootd $D/e.img $D/e1.log 30 "off"
    want $D/e1.log "foreign disk" || f=1
    after=$(sum $D/e.img)
    [ "$before" = "$after" ] || { echo "FAIL: foreign disk was overwritten"; f=1; }
    report e $f
}
# --- F: a disk too small for two slots is reported and left alone
scen_f() {
    f=0
    truncate -s 1M $D/f.img
    bootd $D/f.img $D/f1.log 30 "off"
    want $D/f1.log "disk is too small" || f=1
    report f $f
}
# --- G: format takes a foreign disk over after an explicit YES. The question has
# no '> ' prompt, so WAIT: waits for it instead of answering on a schedule.
scen_g() {
    f=0
    foreign $D/g.img
    bootd $D/g.img $D/g1.log 60 "format" "WAIT:Type YES to take over:" "YES" "write /f.txt taken over" "off"
    want $D/g1.log "foreign disk" || f=1
    want $D/g1.log "format: disk taken over" || f=1
    bootd $D/g.img $D/g2.log 30 "cat /f.txt" "off"
    want $D/g2.log "restored files from disk" || f=1
    want $D/g2.log "taken over" || f=1
    report g $f
}
# --- H: format on a disk that already holds files must not let the old slot win.
# Change a file, format, off, boot again: the new content must be there. With the
# bug, format wrote slot 0 with seq 1 while slot 1 kept a higher sequence, so the
# old files came back on the next boot.
scen_h() {
    f=0
    cp $D/base.img $D/h.img
    bootd $D/h.img $D/h1.log 60 "write /a.txt GAMMA" "format" "WAIT:Type YES to take over:" "YES" "off"
    bootd $D/h.img $D/h2.log 30 "cat /a.txt" "off"
    want $D/h2.log "GAMMA" || f=1
    nowant $D/h2.log "BETA" || f=1
    report h $f
}
# --- desk: save a file in the desktop editor by mouse and keyboard, power off
# from the menu, boot again, and cat shows it. Driven through the QEMU monitor
# (sendkey / mouse_move / mouse_button) like test/shot.sh and test/mouse.mon.
# Instead of a fixed schedule it waits on conditions: the boot prompt before
# typing, and the saved tree reaching the disk image after the Save click, so a
# busy machine is given time. The machine powers off from the menu.
scen_desk() {
    f=0
    img=$D/desk.img
    truncate -s 16M $img
    # Run 1: desktop, open the Editor, type a line, click Save, power off.
    {
        i=0
        until grep -qa '^> ' $D/desk1.log 2>/dev/null || [ $i -gt 400 ]; do sleep 0.05; i=$((i + 1)); done
        for k in d e s k t o p; do printf "sendkey $k\n"; sleep 0.06; done
        printf 'sendkey ret\n'; sleep 2.5               # desktop init has no serial signal
        printf 'sendkey esc\n'; sleep 0.3               # menu
        printf 'sendkey down\n'; sleep 0.12             # Editor is the 3rd entry
        printf 'sendkey down\n'; sleep 0.12
        printf 'sendkey ret\n'; sleep 0.6
        for k in h e l l o; do printf "sendkey $k\n"; sleep 0.06; done
        printf 'sendkey spc\n'; sleep 0.06
        for k in d i s k; do printf "sendkey $k\n"; sleep 0.06; done
        sleep 0.3
        # the pointer starts at 512,384; walk it to the Save button (223,220)
        printf 'mouse_move -100 -100\n'; sleep 0.1
        printf 'mouse_move -100 -64\n'; sleep 0.1
        printf 'mouse_move -89 0\n'; sleep 0.2
        printf 'mouse_button 1\n'; sleep 0.15
        printf 'mouse_button 0\n'
        # condition: wait for the saved tree (with the marker) to reach the disk
        i=0
        until grep -qa "hello disk" $img 2>/dev/null || [ $i -gt 300 ]; do sleep 0.1; i=$((i + 1)); done
        sleep 0.3
        # power off from the menu
        printf 'sendkey esc\n'; sleep 0.3
        for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do printf 'sendkey down\n'; sleep 0.1; done   # stops at the last entry, Power off
        sleep 0.2
        printf 'sendkey ret\n'; sleep 1
    } | timeout 90 qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -serial file:$D/desk1.log -monitor stdio -drive file=$img,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >/dev/null 2>&1
    # Run 2: boot again and read the file back from the shell.
    bootd $img $D/desk2.log 30 "cat /scratch.txt" "off"
    want $D/desk2.log "restored files from disk" || f=1
    want $D/desk2.log "hello disk" || f=1
    report desk $f
}

# --- big: more than 200 KiB of files whose contents differ in every block, saved,
# rebooted and compared byte for byte. The image is built host side with four
# files at the file system's 64 KiB maximum (256 KiB); every 512-byte block
# carries its own index, so a driver that repeats, shifts or drops a block, or
# that mixes up two sectors of one command, cannot pass. Boot 1 loads that slot
# and saves the tree to the other one; boot 2 cats a file back over the serial
# line and saves again. Every byte of every file is then compared, in the image
# and in the log.
scen_big() {
    f=0
    # The cat of a 64 KiB file takes tens of seconds on the serial line, so this
    # session waits for prompts with a longer ceiling than the small sessions.
    WAITMAX=2000
    img=$D/big.img
    bigpy build $img || f=1
    bootd $img $D/big1.log 120 "sync" "off"
    want $D/big1.log "sync: saved" || f=1
    bigpy image $img || f=1
    bootd $img $D/big2.log 240 "cat /blk0" "sync" "off"
    want $D/big2.log "restored files from disk" || f=1
    bigpy log $D/big2.log || f=1
    bigpy image $img || f=1
    report big $f
}

# Wave 1: the scenarios that do not need the shared base image, run alongside
# building that base image (two valid slots: slot0=ALPHA seq1, slot1=BETA seq2).
scen_a > $D/a.out 2>&1 & pa=$!
scen_e > $D/e.out 2>&1 & pe=$!
scen_f > $D/f.out 2>&1 & pf=$!
scen_g > $D/g.out 2>&1 & pg=$!
scen_desk > $D/desk.out 2>&1 & pd=$!
scen_big > $D/big.out 2>&1 & pbig=$!

truncate -s 16M $D/base.img
bootd $D/base.img $D/base.log 30 "write /a.txt ALPHA" "write /a.txt BETA" "off"
base_ok=1
python3 -c "
import struct, sys
d=open(sys.argv[1],'rb').read()
for name,off in [('slot0',0),('slot1',2048*512)]:
    m,v=struct.unpack_from('<II',d,off)
    assert m==0x534F4C42 and v==1, name+' magic'
" "$D/base.img" 2>/dev/null || base_ok=0

# Wave 2: the scenarios that copy the base image.
pb=""; pc=""; pdd=""; ph=""
if [ $base_ok = 1 ]; then
    scen_b > $D/b.out 2>&1 & pb=$!
    scen_c > $D/c.out 2>&1 & pc=$!
    scen_d > $D/d.out 2>&1 & pdd=$!
    scen_h > $D/h.out 2>&1 & ph=$!
else
    echo "base image preparation failed" > $D/base.out
    for n in b c d h; do echo "FAIL $n: no base image" > $D/$n.out; fails=1; done
fi

wait $pa || fails=1
wait $pe || fails=1
wait $pf || fails=1
wait $pg || fails=1
wait $pd || fails=1
wait $pbig || fails=1
[ -n "$pb" ] && { wait $pb || fails=1; }
[ -n "$pc" ] && { wait $pc || fails=1; }
[ -n "$pdd" ] && { wait $pdd || fails=1; }
[ -n "$ph" ] && { wait $ph || fails=1; }

for n in a b c d e f g h desk big; do cat $D/$n.out 2>/dev/null; done
[ -f $D/base.out ] && cat $D/base.out
# The exit status must not depend on a scenario remembering to return nonzero:
# a report of FAIL in any scenario's output fails the run, so a scenario that
# prints FAIL can no longer leave the script exiting 0.
for n in a b c d e f g h desk big; do
    grep -q '^FAIL' $D/$n.out 2>/dev/null && fails=1
done
[ $fails = 0 ] && echo "boot test passed: persist"
exit $fails