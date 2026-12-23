#!/bin/sh
# Boots the kernel headless, types a session file into the serial console,
# prints the transcript, and fails if any line of the matching expect file is
# missing. Usage: test/boot.sh [NAME [SECONDS]]   (test/NAME.txt and test/NAME.expect)
cd "$(dirname "$0")/.." || exit 1
name=${1:-session}
secs=${2:-30}                         # a crashed kernel never exits by itself
kvm=$([ -w /dev/kvm ] && echo 1)
q="qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none -monitor none -serial stdio ${kvm:+-accel kvm} -accel tcg"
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
  while IFS= read -r l; do printf '%s\r' "$l"; sleep 0.05; done <"test/$name.txt"
  sleep 1
} | timeout "$secs" $q >"$log" 2>&1
tr -d '\r' <"$log"
ok=0
while IFS= read -r want; do
  grep -qF -- "$want" "$log" || { echo "MISSING: $want"; ok=1; }
done <"test/$name.expect"
[ $ok = 0 ] && echo "boot test passed: $name"
exit $ok
