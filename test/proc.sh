# The programs of their own: every program of the stage runs on the machine,
# the machine lives afterwards, and its memory is as it was before.
set -e
cd "$(dirname "$0")/.."
python3 test/proc.py
echo "proc: passed"