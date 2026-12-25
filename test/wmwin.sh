#!/bin/sh
# The pointer test: the menu rows by click, drags and raises with several
# windows up, a covered window's visible strip.
set -eu
cd "$(dirname "$0")/.."
python3 test/wmwin.py
