#!/bin/sh
# Checks the WebP (lossless) and GIF decoders against ImageMagick: makes 100
# lossless WebP and 60 GIF files with magick covering the case list in TASK.md
# (sizes 1x1 to 700x500, odd sizes, noise, gradients, drawn shapes with text,
# transparency, alpha, methods 0-6, interlaced GIFs), writes the RGBA bytes the
# pixels must come to, then runs the corpus test that compares the kernel's
# decoded pixels with those bytes.
cd "$(dirname "$0")/.." || exit 1
BLOOD=${BLOOD:-$(command -v blood || echo "$HOME/.blood/bin/blood")}
[ -n "$BLOOD" ] && [ -x "$BLOOD" ] || { echo "webpcheck: no blood"; exit 1; }
command -v magick >/dev/null || { echo "SKIPPED: webpcheck: no ImageMagick in the box"; exit 77; }
M=$(command -v magick)
D=build/webpcheck
rm -rf -- "${D:?}"
mkdir -p "$D"

# the sizes: tiny, one-pixel wide and tall, prime-ish, odd, square, wide, big
SIZES="1x1 2x1 1x2 3x1 1x3 2x3 3x7 5x5 7x9 13x17 17x13 31x33 33x31 63x41 41x63
64x64 100x1 1x100 101x99 127x53 129x97 15x255 255x15 200x150 256x64 300x200
512x128 700x500 50x1 1x50"

# 100 lossless WebP: five contents, seven methods, sizes cycled.
i=0
for s in $SIZES; do
    for rep in 1 2 3 4 5 6 7; do
        [ $i -ge 100 ] && break 2
        kind=$((i % 5))
        method=$((i % 7))
        f="$D/w-$i-$s.webp"
        case $kind in
            0) src="$D/src.png"; $M -size "$s" gradient:red-blue "$src" ;;
            1) src="$D/src.png"; $M -size "$s" gradient:green-yellow -rotate 90 "$src" ;;
            2) src="$D/src.png"; $M -size "$s" plasma:fractal "$src" ;;
            3) src="$D/src.png"; $M -size "$s" xc:gray50 +noise Random -colorspace sRGB "$src" ;;
            4) src="$D/src.png"; W=${s%x*}; H=${s#*x}; $M -size "$s" xc:none -fill "rgba(200,30,30,220)" -draw "rectangle 0,0 $((W-1)),$((H-1))" -stroke blue -strokewidth 1 -fill none -draw "line 0,0 $((W-1)),$((H-1))" -font /usr/share/fonts/Adwaita/AdwaitaSans-Regular.ttf -pointsize 12 -fill black -annotate +4+14 "Abc" "$src" ;;
        esac
        $M "$src" -define webp:lossless=true -define webp:method=$method "$f" || { echo "webpcheck: magick failed on case $i"; exit 1; }
        $M "$f" "$f.out.rgba"
        i=$((i + 1))
    done
done

# 156 lossy WebP: opaque content only (no alpha, so no ALPH chunk), sizes and
# contents cycled; the corpus test decodes them through the same webp.decode.
LSIZES="1x1 3x1 1x3 5x5 7x9 9x7 13x17 17x13 16x16 32x32 31x33 33x31 48x48 63x41
41x63 64x64 96x96 100x1 1x100 101x99 127x53 129x97 200x150 150x200 256x64 300x200"
k=0
for s in $LSIZES; do
    for rep in 1 2 3 4 5 6; do
        [ $k -ge 156 ] && break 2
        kind=$((k % 6))
        W=${s%x*}; H=${s#*x}
        f="$D/l-$k-$s.webp"
        src="$D/lsrc.png"
        case $kind in
            0) $M -size "$s" gradient:red-blue "$src" ;;
            1) $M -size "$s" gradient:green-yellow -rotate 90 "$src" ;;
            2) $M -size "$s" plasma:fractal "$src" ;;
            3) $M -size "$s" xc:gray50 +noise Random -colorspace sRGB "$src" ;;
            4) $M -size "$s" xc:"rgb(30,120,200)" -fill yellow -draw "rectangle 0,0 $((W-1)),$((H/2))" -stroke white -strokewidth 1 -fill none -draw "line 0,0 $((W-1)),$((H-1))" "$src" ;;
            5) $M -size "$s" gradient:'#ff8800-#0088ff' -rotate 135 "$src" ;;
        esac
        $M "$src" -define webp:method=4 "$f" || { echo "webpcheck: magick lossy failed on case $k"; exit 1; }
        $M "$f" "$f.out.rgba" || { echo "webpcheck: magick cannot read lossy $f"; exit 1; }
        k=$((k + 1))
    done
done

# 24 lossy WebP with an alpha channel (VP8X + ALPH + VP8): the alpha lives in
# the green plane of a lossless stream, so this exercises the ALPH decode.
ASIZES="16x16 32x32 33x17 48x48 64x64 40x40 21x37 63x41 41x63 96x96 100x50 17x13"
m=0
for s in $ASIZES; do
    for rep in 1 2; do
        [ $m -ge 24 ] && break 2
        kind=$((m % 6))
        W=${s%x*}; H=${s#*x}
        f="$D/a-$m-$s.webp"
        src="$D/asrc.png"
        case $kind in
            0) $M -size "$s" "gradient:rgba(255,0,0,0)-rgba(255,0,0,255)" "$src" ;;
            1) $M -size "$s" "gradient:rgba(0,0,255,255)-rgba(0,0,255,0)" -rotate 90 "$src" ;;
            2) $M -size "$s" xc:none -fill "rgba(0,200,0,255)" -draw "rectangle 2,2 $((W-3)),$((H-3))" "$src" ;;
            3) $M -size "$s" xc:none -fill "rgba(255,255,0,128)" -draw "circle $((W/2)),$((H/2)) $((W-1)),$((H-1))" "$src" ;;
            4) $M -size "$s" "gradient:rgba(0,0,0,255)-rgba(255,255,255,0)" "$src" ;;
            5) $M -size "$s" xc:none -fill white -draw "rectangle 0,0 $((W-1)),$((H/2))" "$src" ;;
        esac
        $M "$src" -define webp:method=4 "$f" || { echo "webpcheck: magick alpha lossy failed on $m"; exit 1; }
        $M "$f" "$f.out.rgba" || { echo "webpcheck: magick cannot read alpha $f"; exit 1; }
        m=$((m + 1))
    done
done

# 60 GIFs: contents like above, some interlaced, some transparent.
j=0
for s in 1x1 3x1 1x5 5x3 9x7 7x9 17x13 13x17 31x33 63x41 64x64 100x1 1x100 127x53 200x150 301x97; do
    for rep in 1 2 3 4; do
        [ $j -ge 60 ] && break 2
        kind=$((j % 5))
        W=${s%x*}; H=${s#*x}
        f="$D/g-$j-$s.gif"
        case $kind in
            0) $M -size "$s" gradient:red-blue "$f" ;;
            1) $M -size "$s" gradient:red-blue -interlace Line "$f" ;;
            2) $M -size "$s" plasma:fractal "$f" ;;
            3) $M -size "$s" xc:none -fill red -draw "rectangle 1,1 $((W-1)),$((H-1))" -fill "rgba(0,0,255,128)" -draw "circle 3,3 $((W-1)),$((H-1))" "$f" ;;
            4) $M -size "$s" xc:gray +noise Random -colorspace sRGB "$f" ;;
        esac
        $M "$f" "$f.out.rgba" || { echo "webpcheck: magick cannot read $f"; exit 1; }
        j=$((j + 1))
    done
done

echo "webpcheck: $i lossless, $k lossy + $m alpha WebP and $j GIF files in $D"
BLOOD_CPU=generic timeout 90 "$BLOOD" test -k "webpcheck corpus" --fail-fast || { echo "webpcheck: decoders disagree"; exit 1; }
echo "webpcheck: all pictures match ImageMagick"