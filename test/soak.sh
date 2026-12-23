#!/bin/sh
# The soak: one boot of BloodOS with 128 MiB, rounds of shell and desktop
# actions driven over the serial line and the QEMU monitor, and one `mem` per
# round; the used memory must come back to the same level. Not part of `make
# test`. Usage: sh test/soak.sh [MINUTES]   (at most 5; default 2)
#          SOAK_ACTION=name sh test/soak.sh   runs one action only
#          (window, drag, browse, get, basic, files, pictures, paint, editor,
#          settings)
cd "$(dirname "$0")/.." || exit 1
minutes=${1:-2}
case $minutes in (*[!0-9]*|'') minutes=2 ;; esac
[ "$minutes" -gt 5 ] && minutes=5          # a single soak run is at most 5
action=${SOAK_ACTION:-}
port=8975
D=build/soak
rm -rf "${D:?}"
mkdir -p "$D"
truncate -s 16M "$D/disk.img"

kvm=$([ -w /dev/kvm ] && echo 1)
cpu=$([ -n "$kvm" ] && echo "-cpu host" || echo "-cpu max")

# The pages the browse and get actions fetch, on the host behind 10.0.2.2.
python3 test/soak_pages.py "$port" "$D/pages" >"$D/pages.log" 2>&1 &
srvpid=$!
i=0
until python3 -c "import socket; socket.create_connection(('127.0.0.1', $port), 1)" 2>/dev/null || [ $i -gt 50 ]; do
    sleep 0.1; i=$((i + 1))
done
if ! kill -0 $srvpid 2>/dev/null; then
    echo "soak: the page server died:"; cat "$D/pages.log"; exit 1
fi

qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none \
    -serial unix:$D/serial.sock,server,nowait -monitor unix:$D/mon.sock,server,nowait \
    -drive file=$D/disk.img,format=raw,if=ide,index=0,media=disk \
    -netdev user,id=net0 -device e1000,netdev=net0 \
    ${kvm:+-accel kvm} $cpu -accel tcg >"$D/qemu.log" 2>&1 &
qpid=$!
trap 'kill $srvpid $qpid 2>/dev/null; wait 2>/dev/null; exit 1' INT TERM

# The driver has its own deadline; this timeout is only a backstop.
timeout $(( minutes * 60 + 150 )) python3 test/soak.py "$minutes" "$action" "$port" \
    "$D/serial.sock" "$D/mon.sock" "$D"
rc=$?
# Give the machine a moment to power off by itself, then stop it if it did not.
i=0
while kill -0 $qpid 2>/dev/null && [ $i -lt 10 ]; do sleep 0.5; i=$((i + 1)); done
kill $qpid 2>/dev/null
wait $qpid 2>/dev/null
kill $srvpid 2>/dev/null
exit $rc