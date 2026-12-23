#!/bin/sh
# Thin wrapper so `sh test/bootiso.sh` and `make test` run the Python boot test.
cd "$(dirname "$0")/.." || exit 1
exec python3 test/bootiso.py
