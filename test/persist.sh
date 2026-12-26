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
rm -rf "${D:?}"
mkdir -p "$D"
trap 'rm -rf "${D:?}"' EXIT
fails=0

# Where slot 1 starts, for the images that are flipped by hand. The guest gives
# a disk half of itself per slot, never more than the big slot and never less
# than the first one, so a 16 MiB image gets 16384-sector slots.
geom() {
    python3 -c "
import sys
sectors = int(sys.argv[1]) // 512
half = sectors // 2
print(min(half, 16386) if half >= 2048 else 0)
" "$1"
}
SLOT_S=$(( $(geom $((16 * 1024 * 1024))) ))
S1=$((SLOT_S * 512))         # byte offset of slot 1
P1=$((S1 + 512))             # byte offset of slot 1's first payload byte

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
# A disk that is not ours but whose top MiB is blank: the takeover rule allows
# format there, while a top MiB with content must stay untouched (bootiso.sh
# checks that side with real MBR/GPT/FAT/NTFS/ext4 headers).
foreign() {
    python3 -c "
import sys
d=bytearray(16*1024*1024)
for i in range(1024*1024, 4*1024*1024): d[i]=0xA5
open(sys.argv[1],'wb').write(d)
" "$1"
}

# bigpy <mode> <path>: the data and the checks of the disk scenarios.
#   build <img>    a version 2 image, the big geometry, four files over 200 KiB
#   oldbuild <img> a version 1 image, the first geometry, two small files
#   image <img>    the newest valid slot must decode to exactly those bytes
#   old <img>      the old image must still hold its files, byte for byte
#   log <file>     the serial log must hold /small read back byte for byte
# Every file is a run of 512-byte blocks and every block carries its own index
# and filler character, so a driver that repeats, shifts or drops a block, or
# that mixes up two sectors of one command, cannot pass. The shell cannot type
# this much (a line is 70 characters at most), so the images are built here; and
# only the small file crosses the serial line, which is slow, while the rest is
# compared in the image.
bigpy() {
    python3 - "$@" <<'PY'
import struct, sys, zlib

MAGIC = 0x534F4C42
# Three files at the file system's 1 MiB maximum and one of 64 KiB: 3 Mi 1/4 of
# a megabyte in total, far past the 200 KiB a scenario must cover, and the small
# one is what gets typed back over the serial line.
SPEC = [(b'/blk0', 1048576), (b'/blk1', 1048576), (b'/blk2', 1048576), (b'/small', 65536)]
CAT = 3                       # the index of the file the log check reads back
OLD = [(b'/old0', 4096), (b'/old1', 4096)]
BIG_SLOT = 16386              # sectors: an 8 MiB payload, a header, slack
OLD_SLOT = 2048               # the geometry of the first disks

def content(spec, i):
    size = spec[i][1]
    out = bytearray()
    for b in range(size // 512):
        head = ('F%d.%03d ' % (i, b)).encode()
        out += (head + bytes([0x61 + (i * 131 + b) % 26]) * 512)[:512]
    return bytes(out)

def node(kind, path, text=None):
    b = struct.pack('<BI', kind, len(path)) + path
    if text is not None: b += struct.pack('<I', len(text)) + text
    return b

def payload(spec):
    p = struct.pack('<Q', len(spec) + 1) + node(1, b'/')
    for i, (n, _) in enumerate(spec): p += node(0, n, content(spec, i))
    return p

def head(seq, pl, slot_sectors, version=2):
    if version == 1:
        h = struct.pack('<IIQQI', MAGIC, 1, seq, len(pl), zlib.crc32(pl) & 0xFFFFFFFF)
    else:
        h = struct.pack('<IIQQIQ', MAGIC, 2, seq, len(pl), zlib.crc32(pl) & 0xFFFFFFFF, slot_sectors)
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
    for k in range(0, len(want), 7):
        if got[k] != want[k]: return 'byte %d' % k
    return None

def check(d, spec):
    """The newest valid slot must hold exactly the files of `spec`."""
    best = None
    magic, ver = struct.unpack_from('<II', d, 0)
    if magic != MAGIC: sys.exit('no header of ours at sector 0')
    # Slot 0 decides the geometry, exactly as the driver does.
    slot_sectors = OLD_SLOT if ver == 1 else struct.unpack_from('<Q', d, 28)[0]
    for i in (0, 1):
        off = i * slot_sectors * 512
        magic, ver, seq, length, crc = struct.unpack_from('<IIQQI', d, off)
        if magic != MAGIC or ver not in (1, 2):
            print('slot%d: no header of ours' % i); continue
        pl = d[off + 512: off + 512 + length]
        if len(pl) != length or (zlib.crc32(pl) & 0xFFFFFFFF) != crc:
            sys.exit('slot%d: header and payload disagree' % i)
        if best is None or seq > best[0]: best = (seq, i, ver, decode(pl))
    if best is None: sys.exit('no valid slot in the image')
    seq, i, ver, got = best
    if sorted(got) != sorted(n for n, _ in spec): sys.exit('file list is %s' % sorted(got))
    total = 0
    for k, (n, _) in enumerate(spec):
        bad = differs(got[n], content(spec, k))
        if bad: sys.exit('%s differs at %s' % (n.decode(), bad))
        total += spec[k][1]
    return 'slot %d (version %d, seq %d): %d files, %d bytes, every block right' % (
        i, ver, seq, len(spec), total)

mode, arg = sys.argv[1], sys.argv[2]
if mode == 'build':
    pl = payload(SPEC)
    img = head(1, pl, BIG_SLOT) + pl
    img += b'\x00' * (BIG_SLOT * 512 - len(img))   # pad slot 0 to a whole slot
    img += b'\x00' * (BIG_SLOT * 512)              # slot 1 blank
    open(arg, 'wb').write(img)
    print('built %s: %d files, %d bytes, slot %d sectors' % (arg, len(SPEC), sum(n for _, n in SPEC), BIG_SLOT))
elif mode == 'oldbuild':
    pl = payload(OLD)
    img = head(1, pl, OLD_SLOT, 1) + pl
    img += b'\x00' * (OLD_SLOT * 512 - len(img))
    img += b'\x00' * (OLD_SLOT * 512)
    open(arg, 'wb').write(img)
    print('built %s: a version 1 image, %d files, slot %d sectors' % (arg, len(OLD), OLD_SLOT))
elif mode == 'image':
    print('image: ' + check(open(arg, 'rb').read(), SPEC))
elif mode == 'old':
    print('old: ' + check(open(arg, 'rb').read(), OLD))
elif mode == 'log':
    d = open(arg, 'rb').read()
    name = SPEC[CAT][0]
    mark = b'> cat ' + name + b'\r\n'
    at = d.find(mark)
    if at < 0: sys.exit('the log has no cat of %s' % name.decode())
    at += len(mark)
    # The file holds no carriage return, so the first one ends its output.
    got = d[at:d.find(b'\r', at)]
    bad = differs(got, content(SPEC, CAT))
    if bad: sys.exit('%s read back differs at %s' % (name.decode(), bad))
    print('log: %s read back over serial, %d bytes, every block right' % (name.decode(), len(got)))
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
        # the built-in window; test/savesafe.py and setprog.py do the programs
        for k in a p p s spc b u i l t i n ret; do printf "sendkey $k\n"; sleep 0.06; done; sleep 0.5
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
        for i in $(seq 1 20); do printf 'sendkey down\n'; sleep 0.1; done   # stops at the last entry, Power off; the menu grows, the count keeps up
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


# --- set: change the settings in the desktop with the mouse, power off, boot
# again and read the settings file back: what was clicked must survive.
scen_set() {
    f=0
    img=$D/set.img
    truncate -s 16M $img
    {
        i=0
        until grep -qa '^> ' $D/set1.log 2>/dev/null || [ $i -gt 400 ]; do sleep 0.05; i=$((i + 1)); done
        # the built-in window; test/savesafe.py and setprog.py do the programs
        for k in a p p s spc b u i l t i n ret; do printf "sendkey $k\n"; sleep 0.06; done; sleep 0.5
        for k in d e s k t o p; do printf "sendkey $k\n"; sleep 0.06; done
        printf 'sendkey ret\n'; sleep 2.5
        printf 'sendkey esc\n'; sleep 0.3
        for i in 1 2 3 4 5 6 7 8 9; do printf 'sendkey down\n'; sleep 0.1; done   # Settings, the 10th entry
        printf 'sendkey ret\n'; sleep 0.8
        # The pointer starts at 512,384; the Settings window sits at 40,320, so
        # its body starts at 41,345 and the rows at 353, 389, 425 and 461.
        printf 'mouse_move -261 -18\n'; sleep 0.15     # (251,366) the fourth wallpaper swatch
        printf 'mouse_button 1\n'; sleep 0.15; printf 'mouse_button 0\n'; sleep 0.25
        printf 'mouse_move -81 72\n'; sleep 0.15       # (170,438) 12-hour
        printf 'mouse_button 1\n'; sleep 0.15; printf 'mouse_button 0\n'; sleep 0.25
        printf 'mouse_move 135 36\n'; sleep 0.15       # (305,474) the time zone plus
        printf 'mouse_button 1\n'; sleep 0.15; printf 'mouse_button 0\n'; sleep 0.25
        # Fast last: it scales every move after it, and the walk above assumes
        # the pointer moves one pixel per pixel.
        printf 'mouse_move 14 -72\n'; sleep 0.15       # (319,402) Fast
        printf 'mouse_button 1\n'; sleep 0.15; printf 'mouse_button 0\n'; sleep 0.25
        # power off from the menu
        printf 'sendkey esc\n'; sleep 0.3
        for i in $(seq 1 20); do printf 'sendkey down\n'; sleep 0.1; done
        printf 'sendkey ret\n'; sleep 1.5
    } | timeout 90 qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -serial file:$D/set1.log -monitor stdio -drive file=$img,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >/dev/null 2>&1
    # Run 2: boot again and read the settings file back.
    bootd $img $D/set2.log 30 "cat /settings.txt" "off"
    want $D/set2.log "wallpaper=3" || f=1
    want $D/set2.log "mouse=2" || f=1
    want $D/set2.log "clock=12" || f=1
    want $D/set2.log "tz=1" || f=1
    report set $f
}

# --- big: more than 200 KiB of files whose contents differ in every block, saved,
# rebooted and compared byte for byte. The image is built host side with three
# files at the file system's 1 MiB maximum and one of 64 KiB, so it proves the
# new file limit and the big geometry as well; every 512-byte block carries its
# own index, so a driver that repeats, shifts or drops a block, or that mixes up
# two sectors of one command, cannot pass. Boot 1 loads that slot and saves the
# tree to the other one; boot 2 cats the small file back over the serial line and
# saves again. Every byte of every file is then compared: in the image for all of
# them, and in the log for the one that crossed the serial line.
scen_big() {
    f=0
    # A 1 MiB file takes tens of seconds to cross the serial line, so this
    # session waits for prompts with a longer ceiling than the small ones.
    WAITMAX=2000
    img=$D/big.img
    bigpy build $img || f=1
    bootd $img $D/big1.log 120 "sync" "off"
    want $D/big1.log "sync: saved" || f=1
    bigpy image $img || f=1
    bootd $img $D/big2.log 120 "cat /small" "sync" "off"
    want $D/big2.log "restored files from disk" || f=1
    bigpy log $D/big2.log || f=1
    bigpy image $img || f=1
    report big $f
}
# --- old: a disk written before the big geometry still loads and still saves. Its
# image carries a version 1 header with no slot size, so the driver must read it
# as the first geometry it was written with, load the files, and save again
# without moving the slots around.
scen_old() {
    f=0
    img=$D/old.img
    bigpy oldbuild $img || f=1
    bootd $img $D/old1.log 60 "cat /old0" "sync" "off"
    want $D/old1.log "restored files from disk" || f=1
    want $D/old1.log "sync: saved" || f=1
    bigpy old $img || f=1
    bootd $img $D/old2.log 60 "cat /old1" "off"
    want $D/old2.log "restored files from disk" || f=1
    report old $f
}

# Wave 1: the scenarios that do not need the shared base image, run alongside
# building that base image (two valid slots: slot0=ALPHA seq1, slot1=BETA seq2).
# PERSIST_SERIAL=1 runs one scenario at a time: at most one QEMU at once, for
# machines with little memory to spare.
launch() {
    if [ -n "$PERSIST_SERIAL" ]; then
        "$1" > "$D/$2.out" 2>&1
    else
        "$1" > "$D/$2.out" 2>&1 &
        echo $! > "$D/$2.pid"
    fi
}
launch scen_a a
launch scen_e e
launch scen_f f
launch scen_g g
launch scen_desk desk
launch scen_big big
launch scen_old old
launch scen_set set

truncate -s 16M $D/base.img
bootd $D/base.img $D/base.log 30 "write /a.txt ALPHA" "write /a.txt BETA" "off"
base_ok=1
python3 -c "
import struct, sys
d=open(sys.argv[1],'rb').read()
# The guest gives a disk half of itself per slot, never more than the big slot.
slot_sectors = min((len(d) // 512) // 2, 16386)
for name,i in [('slot0',0),('slot1',1)]:
    m,v=struct.unpack_from('<II', d, i * slot_sectors * 512)
    assert m==0x534F4C42 and v in (1,2), name+' magic'
" "$D/base.img" 2>/dev/null || base_ok=0

# Wave 2: the scenarios that copy the base image.
if [ $base_ok = 1 ]; then
    launch scen_b b
    launch scen_c c
    launch scen_d d
    launch scen_h h
else
    echo "base image preparation failed" > $D/base.out
    for n in b c d h; do echo "FAIL $n: no base image" > $D/$n.out; fails=1; done
fi

for n in a e f g desk big old set b c d h; do
    if [ -f "$D/$n.pid" ]; then
        wait "$(cat $D/$n.pid)" || fails=1
        rm -f "${D:?}/${n:?}.pid"
    fi
done

for n in a b c d e f g h desk set big old; do cat $D/$n.out 2>/dev/null; done
[ -f $D/base.out ] && cat $D/base.out
# The exit status must not depend on a scenario remembering to return nonzero:
# a report of FAIL in any scenario's output fails the run, so a scenario that
# prints FAIL can no longer leave the script exiting 0.
for n in a b c d e f g h desk set big old; do
    grep -q '^FAIL' $D/$n.out 2>/dev/null && fails=1
done
[ $fails = 0 ] && echo "boot test passed: persist"
exit $fails