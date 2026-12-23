#!/bin/sh
# Boots the kernel headless, types a session file into the serial console,
# prints the transcript, and fails if any line of the matching expect file is
# missing. Usage: test/boot.sh [NAME [SECONDS]]   (test/NAME.txt and test/NAME.expect)
cd "$(dirname "$0")/.." || exit 1
name=${1:-session}
secs=${2:-30}                         # a crashed kernel never exits by itself
kvm=$([ -w /dev/kvm ] && echo 1)
# RDRAND (HTTPS randomness) needs a CPU model that has it: the host's with KVM, QEMU's max otherwise.
cpu=$([ -n "$kvm" ] && echo "-cpu host" || echo "-cpu max")
q="qemu-system-x86_64 -m 128 -kernel build/bloodos.elf -no-reboot -display none -monitor none -serial stdio -netdev user,id=net0 -device e1000,netdev=net0 ${kvm:+-accel kvm} $cpu -accel tcg"
if ! command -v qemu-system-x86_64 >/dev/null; then
  make -s qemu-image
  q="docker run --rm -i ${kvm:+--device /dev/kvm} -v $PWD/build:/build:ro -w / bloodos-qemu $q"
fi
log=$(mktemp)
fifo="$log.in"
mkfifo "$fifo"
trap 'rm -f "${log:?}" "${fifo:?}"' EXIT
# Type only once the prompt is up; end the session with `off` so QEMU exits.
$q <"$fifo" >"$log" 2>&1 &
qpid=$!
exec 9>"$fifo"                        # holds the write end open so QEMU sees no EOF
# The first byte written after QEMU opens its end can go missing, so a bare
# Enter absorbs it; if it survives, the shell answers with another prompt.
i=0
until [ "$(grep -c '^> ' "$log")" -ge 1 ] || [ $i -gt 100 ]; do sleep 0.1; i=$((i + 1)); done
printf '\r' >&9
i=0
until [ "$(grep -c '^> ' "$log")" -ge 2 ] || [ $i -gt 20 ]; do sleep 0.1; i=$((i + 1)); done
# Type each line; before a line, wait for the prompt the line before it earned.
# The target is counted, not read back after typing: a command that answers
# before the next line is read cannot race the wait, because the prompt it earns
# is already the one being waited for. A machine that has crashed or powered off
# will not answer again, so that ends the typing too.
want=2                             # the two prompts absorbed above
typed=0
while IFS= read -r l || [ -n "$l" ]; do
  if [ $typed = 1 ]; then
    want=$((want + 1))
    j=0
    while [ $j -lt 200 ]; do
      sleep 0.1
      if [ "$(grep -c '^> ' "$log")" -ge $want ] || grep -q "KERNEL FAULT\|KERNEL PANIC" "$log"; then break; fi
      j=$((j + 1))
    done
  fi
  typed=1
  printf '%s\r' "$l" >&9
done <"test/$name.txt"
# End as soon as every expected line is present and the machine has powered off
# or crashed; otherwise wait out the timeout, then stop QEMU.
i=0
while [ $i -lt $((secs * 10)) ]; do
  missing=0
  while IFS= read -r want; do
    grep -qF -- "$want" "$log" || missing=1
  done <"test/$name.expect"
  if [ $missing = 0 ]; then
    if ! kill -0 "$qpid" 2>/dev/null; then break; fi
    if grep -q "KERNEL FAULT\|KERNEL PANIC" "$log"; then
      # the machine halted: let the fault's last lines reach the log, then end
      j=0
      while [ $j -lt 10 ]; do sleep 0.1; j=$((j + 1)); done
      break
    fi
  fi
  sleep 0.1
  i=$((i + 1))
done
exec 9>&-
rm -f "${fifo:?}"
kill "$qpid" 2>/dev/null
wait "$qpid" 2>/dev/null
tr -d '\r' <"$log"
ok=0
while IFS= read -r want; do
  grep -qF -- "$want" "$log" || { echo "MISSING: $want"; ok=1; }
done <"test/$name.expect"
[ $ok = 0 ] && echo "boot test passed: $name"
exit $ok
