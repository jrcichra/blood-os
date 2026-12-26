#!/bin/sh
# Boots the kernel headless, sends QEMU monitor commands from a file, and saves the
# screen as PNG. Usage: sh test/shot.sh NAME [MONITOR_FILE]
#
# MONITOR_FILE defaults to test/NAME.mon: one QEMU monitor command per line. A line
# starting with `sleep` waits that many seconds instead of sending a command; a bare
# `screendump` saves the screen (the path is filled in for the environment, so the
# same file works with a local QEMU and with Docker). Each screendump saves one image:
# build/shots/NAME.png, then NAME-2.png, NAME-3.png, ...
#
# Uses a local qemu-system-x86_64 when there is one, else the bloodos-qemu Docker
# image (built on demand, like `make run`).
cd "$(dirname "$0")/.." || exit 1
name=${1:?usage: sh test/shot.sh NAME [monitor-file]}
script=${2:-test/$name.mon}
[ -f "$script" ] || { echo "shot: no such monitor file: $script"; exit 1; }
mkdir -p build/shots
rm -f build/shots/${name:?}.ppm build/shots/${name:?}-[0-9]*.ppm build/shots/${name:?}.log

kvm=""
accel=tcg
cpu="-cpu max"
if [ -w /dev/kvm ]; then
    kvm="--device /dev/kvm"
    g=$(stat -c %g /dev/kvm 2>/dev/null)
    [ -n "$g" ] && kvm="$kvm --group-add $g"
    accel=kvm
    # HTTPS needs RDRAND, so the shot needs a CPU that has it.
    cpu="-cpu host,model-id=QEMU-CPU"
fi
# A network card: the browser loads real pages.
net="-netdev user,id=net0 -device e1000,netdev=net0"

# Runs QEMU with its monitor on stdin; the monitor script is fed in with small gaps.
n=$(grep -c '^[[:space:]]*screendump[[:space:]]*$' "$script")
feed() {
    shots=0
    g2=0.15
    {
        sleep 2
        while IFS= read -r l; do
            case $l in
                sleep*)
                    n2=${l#sleep}
                    n2=${n2# }
                    [ -n "$n2" ] && sleep "$n2"
                    ;;
                screendump)
                    shots=$((shots + 1))
                    if [ $shots = 1 ]; then out=build/shots/$name.ppm; else out=build/shots/$name-$shots.ppm; fi
                    printf 'screendump %s\n' "$out"
                    sleep 0.3
                    ;;
                ''|'#'*) ;;
                waitword*)
                    # A line of its own: stand until the machine's own line
                    # stands on the serial log, up to a limit in seconds, so
                    # the next address is typed over a page that stands loaded.
                    w=${l#waitword}
                    w=${w# }
                    lim=${w##* }
                    w=${w% *}
                    i=0
                    n2=$((lim * 5))
                    while [ $i -lt $n2 ]; do
                        grep -q "$w" "build/shots/$name.log" 2>/dev/null && break
                        sleep 0.2
                        i=$((i + 1))
                    done
                    ;;
                gap*)
                    # A line of its own that changes the gap after a command.
                    g2=${l#gap}
                    g2=${g2# }
                    ;;
                *) printf '%s\n' "$l"; sleep ${g2:-0.15} ;;
            esac
        done < "$script"
        # A quit sent right behind a big screendump can be swallowed, so leave the
        # monitor a moment and ask once more.
        sleep 1
        printf 'quit\n'
        sleep 1
    }
}
if command -v qemu-system-x86_64 >/dev/null; then
    feed | timeout "${SHOT_TIMEOUT:-180}" qemu-system-x86_64 -m "${SHOT_MEM:-128}" -kernel build/bloodos.elf -no-reboot \
        -display none -serial file:build/shots/$name.log -monitor stdio $net -accel $accel $cpu \
        >/dev/null 2>&1
else
    command -v docker >/dev/null || { echo "shot: no qemu and no docker"; exit 1; }
    docker image inspect bloodos-qemu >/dev/null 2>&1 ||
        printf 'FROM alpine:3\nRUN apk add --no-cache qemu-system-x86_64\n' | docker build -q -t bloodos-qemu - >/dev/null
    feed | timeout "${SHOT_TIMEOUT:-180}" docker run --rm -i --user $(id -u):$(id -g) $kvm \
        -v "$PWD/build:/build" -w / bloodos-qemu \
        qemu-system-x86_64 -m "${SHOT_MEM:-128}" -kernel /build/bloodos.elf -no-reboot \
        -display none -serial file:/build/shots/$name.log -monitor stdio $net -accel $accel $cpu \
        >/dev/null 2>&1
fi

ok=0
i=1
while [ $i -le $n ]; do
    if [ $i = 1 ]; then ppm=build/shots/$name.ppm; else ppm=build/shots/$name-$i.ppm; fi
    if [ ! -f "$ppm" ]; then echo "shot: missing $ppm"; exit 1; fi
    if command -v magick >/dev/null; then magick "$ppm" "${ppm%.ppm}.png"
    elif command -v convert >/dev/null; then convert "$ppm" "${ppm%.ppm}.png"
    else ok=1; fi
    echo "shot: ${ppm%.ppm}.png"
    i=$((i + 1))
done
[ $n -gt 0 ] || { echo "shot: no screendump was taken"; exit 1; }
exit $ok