#!/bin/sh
# The hostile set of TASK10 point 5, in the machine: each page stands loaded
# in the browser, and after them all another page stands loaded -- the desktop
# alive through an endless loop, a promise storm, a million nodes, a string
# doubled forty times, a listener that pulls the floor, a recursion and a deep
# nesting. The one-megabyte script stands made here, host side. Usage:
# sh test/webhostile.sh
cd "$(dirname "$0")/.." || exit 1
dir=test/web
mkdir -p build/shots
# The walk stands its own server on 8943 over test/web, as the driver of
# test/webhostile_walk.py does: the pages below stand made here, host side.
# The one-megabyte script: a million comments and a loop that never ends in
# itself, so the page's text stands big and its run stands cut by the turn.
{
    printf '<!doctype html>\n<html><head><title>evil8</title></head>\n<body><p id="log">log:</p>\n'
    printf '<script>document.body.append("evil8 "); console.log("evil8 loaded");</script>\n'
    printf '<script>\n'
    i=0
    while [ $i -lt 15000 ]; do
        printf '/* a megabyte of nothing at all, just so the script stands big */\n'
        i=$((i + 1))
    done
    printf 'var i = 0; for (var k = 0; k < 1000000; k++) { i = i + 1; }\n</script>\n</body></html>\n'
} > "$dir/evil8.html"

# The text page: 983077 bytes, one word with no space in it, after a script
# that says the page loaded. Its text is one run that the layout must break and
# shape, so a table growing with the text meets the same limit as the others.
{
    printf '<html><body><script>console.log("huge loaded");</script><div>'
    i=0
    while [ $i -lt 15 ]; do
        head -c 65536 /dev/zero | tr '\0' a
        i=$((i + 1))
    done
    printf '</div></body></html>\n'
} > "$dir/huge.html"

# The walk stands in Python: it waits on the machine's own line with a limit
# and sends a typing the machine never took again, which a monitor script of
# fixed sleeps cannot do.
python3 -u test/webhostile_walk.py "$1"
rc=$?
grep -q "KERNEL FAULT\|KERNEL PANIC" build/shots/web-hostile.log 2>/dev/null && { echo "webhostile: the kernel faulted"; rc=1; }
# Every hostile page stands loaded, and the page after them all with it. The
# walk itself says so on its own line; the grep stands as a second door over
# the machine's log, which the walk saves beside its picture.
if [ ! -f build/shots/web-hostile.log ]; then
    for page in evil2 evil3 evil4 evil5 evil6 evil7 evil8 evil9 evil10 huge js1 evil1; do
        grep -q "${page} loaded" build/shots/web-hostile.log 2>/dev/null || { echo "webhostile: missing: ${page} loaded"; rc=1; }
    done
fi
exit $rc
