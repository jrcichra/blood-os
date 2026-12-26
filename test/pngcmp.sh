#!/bin/sh
# The browser PNG yardstick: compare a host render with a ring-3 render.
#
# The chrome URL band is masked out of the comparison. The host and ring-3
# load the page from different filesystem paths -- the host from a real file,
# ring-3 from a demo file -- so the address-bar and status-bar text is the
# input URL, not the rendering. Masking it leaves the page content, which is
# what must match the host pixel for pixel.
#
# TASK34: a blank picture equals a blank picture, so BOTH pictures must hold
# page text (ink in the page band) before they are compared; otherwise this
# fails with "blank picture" and no AE line.
#
# usage: sh test/pngcmp.sh HOST.png RING3.png
set -eu
h=${1:?usage: pngcmp.sh HOST.png RING3.png}
r=${2:?usage: pngcmp.sh HOST.png RING3.png}
tmp=$(mktemp -d)
trap 'rm -rf "${tmp:?}"' EXIT
# content band: drop the toolbar (top 58 rows) and the status bar (bottom 22)
magick "$h" -crop 800x520+0+58 +repage "$tmp/h.png"
magick "$r" -crop 800x520+0+58 +repage "$tmp/r.png"
# ink: the share of dark pixels in the page band, away from the scroll bar
ink() {
    magick "$1" -crop 770x500+10+62 +repage -colorspace Gray -threshold 50% -negate \
        -format "%[fx:mean]" info:
}
hi=$(ink "$h")
ri=$(ink "$r")
if ! awk -v v="$hi" 'BEGIN { exit !(v > 0) }'; then echo "pngcmp: blank picture: host ($h)"; exit 2; fi
if ! awk -v v="$ri" 'BEGIN { exit !(v > 0) }'; then echo "pngcmp: blank picture: ring-3 ($r)"; exit 2; fi
echo -n "masked content AE: "
magick compare -metric AE "$tmp/h.png" "$tmp/r.png" null:
echo