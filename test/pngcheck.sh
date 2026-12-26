#!/bin/sh
# Checks kernel/png_out.blood against ImageMagick: the driver script (png_out
# plus test/pngcheck_driver.blood) encodes random and structured pictures of
# many sizes into build/pngcheck, and here every .png is identified and its
# pixels compared with the raw bytes the encoder claims they are.
cd "$(dirname "$0")/.." || exit 1
BLOOD=${BLOOD:-$(command -v blood || echo "$HOME/.blood/bin/blood")}
[ -n "$BLOOD" ] && [ -x "$BLOOD" ] || { echo "pngcheck: no blood"; exit 1; }
command -v magick >/dev/null || command -v convert >/dev/null || { echo "SKIPPED: pngcheck: no ImageMagick in the box"; exit 77; }
M=$(command -v magick || command -v convert)
D=build/pngcheck
G=${TMPDIR:-/tmp}/bloodos-pngcheck-gen.blood
rm -rf "${D:?}"
mkdir -p "$D"
{ cat kernel/png_out.blood; grep -v "^namespace bloodos.pngcheck$" test/pngcheck_driver.blood; } > "$G"
"$BLOOD" run "$G" || { echo "pngcheck: the encoder script failed"; exit 1; }
fails=0
n=0
for f in "$D"/img-*.png; do
    n=$((n + 1))
    raw="${f%.png}.rgb"
    if ! "$M" identify "$f" >/dev/null 2>&1; then echo "pngcheck: magick cannot read $f"; fails=$((fails + 1)); continue; fi
    if ! "$M" "$f" rgb:- 2>/dev/null | cmp -s - "$raw"; then echo "pngcheck: pixels differ in $f"; fails=$((fails + 1)); fi
done
if [ $n -eq 0 ]; then echo "pngcheck: no pictures were written"; exit 1; fi
if [ $fails -gt 0 ]; then echo "pngcheck: $fails of $n failed"; exit 1; fi
echo "pngcheck: $n pictures match ImageMagick"
