#!/bin/sh
# The console queue test: a program and the desktop write at once for the
# yardstick and every line in the log stands whole.
set -eu
cd "$(dirname "$0")/.."
python3 test/conline.py
