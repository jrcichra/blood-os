#!/bin/sh
# Boots the kernel headless, types a session file into the serial console,
# prints the transcript, and fails if any line of the matching expect file is
# missing. Usage: test/boot.sh [NAME [SECONDS]]   (test/NAME.txt and test/NAME.expect)
cd "$(dirname "$0")/.." || exit 1
name=${1:-session}
secs=${2:-30}                         # a crashed kernel never exits by itself
kvm=$([ -w /dev/kvm ] && echo 1)
q="qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none -monitor none -serial stdio -netdev user,id=net0 -device e1000,netdev=net0 ${kvm:+-accel kvm} -accel tcg"
if ! command -v qemu-system-x86_64 >/dev/null; then
  make -s qemu-image
  q="docker run --rm -i ${kvm:+--device /dev/kvm} -v $PWD/build:/build:ro -w / bloodos-qemu $q"
fi
log=$(mktemp)
trap 'rm -f "$log"' EXIT
# Type only once the prompt is up; end the session with `off` so QEMU exits.
{
  i=0
  until grep -q '^> ' "$log" || [ $i -gt 100 ]; do sleep 0.1; i=$((i + 1)); done
  # Type each line; before a line, wait for the previous command's prompt to
  # come back, so a slow command (like DHCP) does not lose the next line in
  # the serial FIFO. The last line needs no wait: it may power the machine off.
  waited=0
  while IFS= read -r l || [ -n "$l" ]; do
    if [ $waited = 1 ]; then
      at=$(wc -c <"$log")
      j=0
      while [ $j -lt 200 ]; do
        sleep 0.1
        now=$(wc -c <"$log")
        if [ "$now" -gt "$at" ] && tail -c +$((at + 1)) "$log" | grep -q '^> '; then break; fi
        j=$((j + 1))
      done
    fi
    waited=1
    printf '%s\r' "$l"
  done <"test/$name.txt"
  sleep 1
} | timeout "$secs" $q >"$log" 2>&1
tr -d '\r' <"$log"
ok=0
while IFS= read -r want; do
  grep -qF -- "$want" "$log" || { echo "MISSING: $want"; ok=1; }
done <"test/$name.expect"
[ $ok = 0 ] && echo "boot test passed: $name"
exit $ok
