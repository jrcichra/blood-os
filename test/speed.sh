#!/bin/sh
# The speed tests, by themselves: they measure time, so nothing else should run
# beside them. A busy computer gets three tries; a slow program fails them all.
cd "$(dirname "$0")/.." || exit 1
for try in 1 2 3; do
    BLOOD_CPU=generic "${BLOOD:-blood}" test --tag speed && exit 0
    sleep 5
done
exit 1
