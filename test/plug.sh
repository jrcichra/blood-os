#!/bin/sh
# Pulls the plug ROUNDS times (default 100) while files are written.
# Usage: sh test/plug.sh [ROUNDS]
cd "$(dirname "$0")/.." || exit 1
exec python3 test/plug.py "${1:-100}"
