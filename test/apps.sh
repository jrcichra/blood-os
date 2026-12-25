#!/bin/sh
# The apps test: Calculator and Mines as programs, side by side, trapping with
# a message and a code that is not zero while the desktop keeps both windows.
set -eu
cd "$(dirname "$0")/.."
python3 test/apps.py
