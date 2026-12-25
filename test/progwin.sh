# The windows of programs on the machine: open, draw, move by mouse, close,
# crash while open, kill while open, and a hundred programs one after another
# with the memory flat.
set -e
cd "$(dirname "$0")/.."
python3 test/progwin.py
echo "progwin: passed"