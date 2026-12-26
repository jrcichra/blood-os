#!/bin/sh
# Opens a page in the desktop's browser that needs a style sheet and a picture
# from the network, and looks for the colours of both on the screen: the sheet
# makes the page green, the picture is a blue block. Usage: sh test/sheet.sh
cd "$(dirname "$0")/.." || exit 1
command -v magick >/dev/null || { echo "SKIPPED: sheet: no ImageMagick in the box"; exit 77; }
srv=$(mktemp -d) || exit 1
magick -size 60x60 xc:'#0000ff' "$srv/blue.png" || exit 1
echo 'body{background:#00ff00}' > "$srv/page.css"
echo '<!doctype html><link rel=stylesheet href=page.css><p>text<p><img src=blue.png>' > "$srv/index.html"
python3 -I -m http.server 8962 --directory "$srv" --bind 127.0.0.1 >/dev/null 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; rm -rf "${srv:?}"' EXIT
sh test/shot.sh sheet >/dev/null || { echo "sheet: no picture of the screen"; exit 1; }
count() { magick build/shots/sheet.png -fill black +opaque "$1" -fill white -opaque "$1" -format '%[fx:int(mean*w*h+0.5)]' info:; }
g=$(count '#00ff00') b=$(count '#0000ff')
[ "$g" -gt 100000 ] || { echo "sheet: FAIL: the style sheet was not used ($g green pixels)"; exit 1; }
[ "$b" -ge 3600 ] || { echo "sheet: FAIL: the picture is missing ($b blue pixels)"; exit 1; }
echo "sheet: passed"
