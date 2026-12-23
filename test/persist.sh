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
# returns when the machine is off (or the timeout hits).
bootd() {
    disk=$1; log=$2; secs=$3; shift 3
    {
        i=0
        until grep -q '^> ' "$log" 2>/dev/null || [ $i -gt 200 ]; do sleep 0.05; i=$((i + 1)); done
        for c in "$@"; do printf '%s\r' "$c"; sleep 0.15; done
        sleep 0.6
    } | timeout "$secs" qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -monitor none -serial stdio -drive file=$disk,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >"$log" 2>&1
}
want()   { if grep -qF -- "$2" "$1"; then return 0; fi; echo "MISSING in ${1##*/}: $2"; return 1; }
nowant() { if grep -qF -- "$2" "$1"; then echo "UNEXPECTED in ${1##*/}: $2"; return 1; fi; return 0; }
flip()   { python3 -c "import sys;f=sys.argv[1];o=int(sys.argv[2]);d=bytearray(open(f,'rb').read());d[o]^=0xFF;open(f,'wb').write(d)" "$1" "$2"; }
sum()    { md5sum "$1" | cut -d' ' -f1; }
report() { if [ "$2" = 0 ]; then echo "PASS $1"; else echo "FAIL $1"; fi; }
foreign() {
    python3 -c "
import sys
d=bytearray(16*1024*1024)
for i in range(1024, 8192): d[i]=0xA5
open(sys.argv[1],'wb').write(d)
" "$1"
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
# --- G: format takes a foreign disk over after an explicit YES
scen_g() {
    f=0
    foreign $D/g.img
    bootd $D/g.img $D/g1.log 30 "format" "YES" "write /f.txt taken over" "off"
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
    bootd $D/h.img $D/h1.log 30 "write /a.txt GAMMA" "format" "YES" "off"
    bootd $D/h.img $D/h2.log 30 "cat /a.txt" "off"
    want $D/h2.log "GAMMA" || f=1
    nowant $D/h2.log "BETA" || f=1
    report h $f
}
# --- desk: save a file in the desktop editor by mouse and keyboard, power off
# from the menu, boot again, and cat shows it. Driven through the QEMU monitor
# (sendkey / mouse_move / mouse_button) like test/shot.sh and test/mouse.mon.
scen_desk() {
    f=0
    img=$D/desk.img
    truncate -s 16M $img
    # Run 1: desktop, open the Editor, type a line, click Save, power off.
    {
        sleep 1.5
        for k in d e s k t o p; do printf "sendkey $k\n"; sleep 0.08; done
        printf 'sendkey ret\n'; sleep 2.2
        printf 'sendkey esc\n'; sleep 0.4               # menu
        printf 'sendkey down\n'; sleep 0.15             # Editor is the 3rd entry
        printf 'sendkey down\n'; sleep 0.15
        printf 'sendkey ret\n'; sleep 0.8
        for k in h e l l o; do printf "sendkey $k\n"; sleep 0.08; done
        printf 'sendkey spc\n'; sleep 0.08
        for k in d i s k; do printf "sendkey $k\n"; sleep 0.08; done
        sleep 0.4
        # the pointer starts at 512,384; walk it to the Save button (223,220)
        printf 'mouse_move -100 -100\n'; sleep 0.1
        printf 'mouse_move -100 -64\n'; sleep 0.1
        printf 'mouse_move -89 0\n'; sleep 0.2
        printf 'mouse_button 1\n'; sleep 0.15
        printf 'mouse_button 0\n'; sleep 0.5
        # power off from the menu
        printf 'sendkey esc\n'; sleep 0.4
        for i in 1 2 3 4 5 6; do printf 'sendkey down\n'; sleep 0.12; done
        sleep 0.3
        printf 'sendkey ret\n'; sleep 1.5
    } | timeout 45 qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -serial file:$D/desk1.log -monitor stdio -drive file=$img,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >/dev/null 2>&1
    # Run 2: boot again and read the file back from the shell.
    { sleep 1.5; printf 'cat /scratch.txt\r'; sleep 0.5; printf 'off\r'; sleep 0.8; } | \
        timeout 30 qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
          -monitor none -serial stdio -drive file=$img,format=raw,if=ide,index=0,media=disk \
          $ACC -accel tcg >$D/desk2.log 2>&1
    want $D/desk2.log "restored files from disk" || f=1
    want $D/desk2.log "hello disk" || f=1
    report desk $f
}

# Wave 1: the scenarios that do not need the shared base image, run alongside
# building that base image (two valid slots: slot0=ALPHA seq1, slot1=BETA seq2).
scen_a > $D/a.out 2>&1 & pa=$!
scen_e > $D/e.out 2>&1 & pe=$!
scen_f > $D/f.out 2>&1 & pf=$!
scen_g > $D/g.out 2>&1 & pg=$!
scen_desk > $D/desk.out 2>&1 & pd=$!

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
[ -n "$pb" ] && { wait $pb || fails=1; }
[ -n "$pc" ] && { wait $pc || fails=1; }
[ -n "$pdd" ] && { wait $pdd || fails=1; }
[ -n "$ph" ] && { wait $ph || fails=1; }

for n in a b c d e f g h desk; do cat $D/$n.out 2>/dev/null; done
[ -f $D/base.out ] && cat $D/base.out
[ $fails = 0 ] && echo "boot test passed: persist"
exit $fails