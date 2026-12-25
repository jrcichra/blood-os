# The Terminal as a program's home on the machine: words in the window, keys
# from it, Ctrl-C, the flood, the hung program and the closed Terminal.
set -e
cd "$(dirname "$0")/.."
python3 test/termwin.py
echo "termwin: passed"
