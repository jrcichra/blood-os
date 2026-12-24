#!/bin/sh
# Animated GIFs and the frames each must coalesce to, made with magick. For
# every GIF the script writes the RGBA of each coalesced frame, so
# kernel/gifanim_tests.blood can decode a GIF one frame at a time and compare.
# Disposal 0..3 is exercised by patching the graphics control extension's
# disposal bits of a partial-frame GIF in place; magick -coalesce honours those
# bits, so it is the truth the decoder is checked against.
set -e
cd "$(dirname "$0")/.."
D=build/gifanim
M=magick
rm -rf -- "${D:?}"
mkdir -p "$D"

# NAME: coalesce $D/NAME.gif to $D/NAME.co.NN.rgba
coalesce() {
    $M "$D/$1.gif" -coalesce "$D/$1.co.%02d.rgba"
}

# 1. simple: three full-frame colours, 100 ms each
$M -size 16x16 xc:red -size 16x16 xc:green -size 16x16 xc:blue -delay 10 "$D/simple.gif"
coalesce simple

# 2. transparency: a red square that moves over a transparent canvas
$M \( -size 20x20 xc:none -fill red -draw "rectangle 0,0 7,7" \) \
   \( -size 20x20 xc:none -fill red -draw "rectangle 12,12 19,19" \) \
   -delay 10 "$D/trans.gif"
coalesce trans

# 3. a partial-frame GIF: frame 0 fills the canvas, frame 1 is a small square on
#    transparency. Its disposal bits are patched to 0..3 below.
$M \( -size 24x24 xc:red \) \
   \( -size 24x24 xc:none -fill blue -draw "rectangle 4,4 11,11" \) \
   -delay 10 "$D/base.gif"

# patch OUT VAL: copy base.gif with every GCE's disposal set to VAL, in place
python3 - "$D" <<'PY'
import sys, os
D = sys.argv[1]
base = open(os.path.join(D, "base.gif"), "rb").read()
def patch(val):
    d = bytearray(base)
    i = 13
    packed = d[10]
    if packed & 0x80:
        i += 3 << ((packed & 7) + 1)
    n = len(d)
    while i < n:
        b = d[i]; i += 1
        if b == 0x3B:
            break
        if b == 0x21:
            lab = d[i]; i += 1
            if lab == 0xF9:
                i += 1                                    # GCE block size
                d[i] = (d[i] & 0x03) | (val << 2)        # disposal, in place
                i += 5                                   # packed, delay, tidx, term
            else:
                while i < n and d[i] != 0:
                    i += 1 + d[i]
                i += 1
            continue
        if b == 0x2C:
            i += 9                                       # left, top, w, h, packed
            ipk = d[i - 1]
            if ipk & 0x80:
                i += 3 << ((ipk & 7) + 1)                # local colour table
            i += 1                                       # minimum LZW code size
            while i < n and d[i] != 0:
                i += 1 + d[i]
            i += 1
            continue
        while i < n and d[i] != 0:                       # any other block
            i += 1 + d[i]
        i += 1
    return bytes(d)
for val in range(4):
    open(os.path.join(D, "disp%d.gif" % val), "wb").write(patch(val))
PY
for v in 0 1 2 3; do coalesce "disp$v"; done

# 4. interlaced frames
$M -size 16x16 xc:red -interlace Plane -size 16x16 xc:blue -interlace Plane -delay 10 "$D/interp.gif" 2>/dev/null || \
    $M -size 16x16 xc:red -size 16x16 xc:blue -delay 10 "$D/interp.gif"
coalesce interp

# 5. a zero delay, which the decoder must read as 100 ms
$M -size 12x12 xc:black -size 12x12 xc:white -size 12x12 xc:gray -delay 0 "$D/zero.gif"
coalesce zero

echo "gifanim: $(ls "$D"/*.gif | wc -l | tr -d ' ') animated GIFs in $D"