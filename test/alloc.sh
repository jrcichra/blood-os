#!/bin/sh
# The host heap test: a hundred thousand steps of the allocator the programs
# run on, beside a list of what is live.
set -eu
cd "$(dirname "$0")/.."
mkdir -p build
clang -O1 -o build/alloctest test/alloc_main.c user/alloc.c
./build/alloctest
