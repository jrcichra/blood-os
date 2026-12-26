#!/bin/sh
# Checks the brotli (RFC 7932) decoder against the brotli command: makes 100
# files of its own (empty, one byte, random, repeated, English text, HTML, UTF-8
# text with umlauts and Chinese, and 1 MiB), compresses each at a quality from 0
# to 11 and a window from 10 to 24, then runs the corpus test that decodes every
# one with the kernel decoder and compares it byte for byte with the original.
# Quality-11 text uses the static dictionary; the corpus test counts how many
# dictionary references it decodes and shows that they occur. It also leaves a
# 1 MiB stream and its source behind for the speed test to decode.
cd "$(dirname "$0")/.." || exit 1
BLOOD=${BLOOD:-$(command -v blood || echo "$HOME/.blood/bin/blood")}
[ -n "$BLOOD" ] && [ -x "$BLOOD" ] || { echo "brotlicheck: no blood"; exit 1; }
D=build/brotlicheck
rm -rf -- "${D:?}"
mkdir -p "$D"
HAVE_BROTLI=0
command -v brotli >/dev/null && HAVE_BROTLI=1
PYBROTLI=0
python3 -c "import brotli" 2>/dev/null && PYBROTLI=1
if [ "$HAVE_BROTLI" -eq 0 ] && [ "$PYBROTLI" -eq 0 ]; then
    echo "brotlicheck: no brotli command and no python3 brotli; the stored samples and the broken streams still stand"
fi

# A paragraph of English, an HTML page, and a UTF-8 line with umlauts and Chinese.
read -r -d '' ENG <<'TXT'
The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor
jugs. How vexingly quick daft zebras jump. Sphinx of black quartz, judge my vow.
The five boxing wizards jump quickly. Jived fox nymph grabs quick waltz. Great
elves remember moving quips dwarf contest. A quick brown fox is not as fast as
it sounds, but it is certainly more graceful when it runs across the open field
while the dogs bark and the children watch from the hillside above the river.
TXT
HTML='<!doctype html><html><head><title>Check</title></head><body><h1>Hello</h1><p>Some <b>bold</b> and <i>italic</i> text with a <a href="/x">link</a>.</p><ul><li>One</li><li>Two</li></ul></body></html>'
UTF8='Grüße aus München — 中文测试，你好世界。Ünïcödé tëxt with ä ö ü and ç. French: déjà vu, résumé. café naïve.'

# The 1 MiB text, built once: varied common words (so the stream is full of
# literals and dictionary references rather than one long copy), trimmed to
# exactly a mebibyte. The speed test decodes this, and the 1 MiB corpus files
# use it too.
ENG1M="$D/.eng1m"
awk 'BEGIN{
  srand(12345);
  n=split("the quick brown fox jumps over lazy dog pack my box with five dozen liquor jugs how vexingly daft zebras sphinx of black quartz judge vow five boxing wizards move springs prize hand cuff snob six year old oven splash colonel chautauque fine breeze embankment encampment doughnut vampire headquarters sweep disallow battlefield dexterity jazz icon quips dwarf contest a an and or but if when while for the of to in on at by with from as is are was were be been being have has had do does did will would can could shall should may might must", words, " ");
  total=0;
  while(total < 1100000){
    w = words[int(rand()*n)+1];
    printf "%s ", w;
    total += length(w) + 1;
  }
}' > "$ENG1M"
head -c 1048576 "$ENG1M" > "$ENG1M.t" && mv "$ENG1M.t" "$ENG1M"

if [ "$HAVE_BROTLI" -eq 0 ]; then
    # No brotli command: the stored samples in test/brsamples stand for the
    # corpus (text, UTF-8, empty, binary, one over 64 KiB that uses the
    # dictionary and distances, and a one-symbol stream), and the broken
    # streams answer an error and never fault.
    i=100
    for s in text utf8 empty bin big one; do
        base64 -d "test/brsamples/src-$s" > "$D/src-$i" || { echo "brotlicheck: sample $s missing"; exit 1; }
        base64 -d "test/brsamples/br-$s.br" > "$D/br-$i.br" || { echo "brotlicheck: sample $s missing"; exit 1; }
        i=$((i+1))
    done
    for b in cut window dist len; do
        base64 -d "test/brsamples/bad/bad-$b.br" > "$D/bad-$b.br" || { echo "brotlicheck: broken stream $b missing"; exit 1; }
    done
    if [ "$PYBROTLI" -eq 1 ]; then
        cp "$ENG1M" "$D/speed.src"
        python3 -c "
import brotli, sys
data = open(sys.argv[1], 'rb').read()
open(sys.argv[2], 'wb').write(brotli.compress(data, quality=9, lgwin=22))
" "$D/speed.src" "$D/speed.br" || { echo "brotlicheck: python brotli failed on speed"; exit 1; }
    fi
else
i=0
while [ "$i" -lt 100 ]; do
    kind=$((i % 8))
    q=$((i % 12))
    w=$((10 + (i % 15)))
    src="$D/src-$i"
    case "$kind" in
        0) : > "$src" ;;
        1) printf 'A' > "$src" ;;
        2) head -c 4096 /dev/urandom > "$src" ;;
        3) printf 'ab' > "$src"; j=0; while [ "$j" -lt 500 ]; do printf 'ab' >> "$src"; j=$((j+1)); done ;;
        4) printf '%s\n' "$ENG" > "$src" ;;
        5) printf '%s' "$HTML" > "$src" ;;
        6) printf '%s\n' "$UTF8" > "$src" ;;
        7) cp "$ENG1M" "$src" ;;
    esac
    brotli -c -q "$q" -w "$w" "$src" > "$D/br-$i.br" || { echo "brotlicheck: brotli failed on $i"; exit 1; }
    i=$((i+1))
done

# The speed stream: the 1 MiB text at quality 9, and its source for comparison.
cp "$ENG1M" "$D/speed.src"
brotli -c -q 9 -w 22 "$D/speed.src" > "$D/speed.br" || { echo "brotlicheck: brotli failed on speed"; exit 1; }

fi

echo "brotlicheck: made the streams, decoding with the kernel"
BLOOD_CPU=generic timeout 300 "$BLOOD" test -k "brotlicheck corpus" --fail-fast || { echo "brotlicheck: decoders disagree"; exit 1; }
BLOOD_CPU=generic timeout 300 "$BLOOD" test -k "broken streams" --fail-fast || { echo "brotlicheck: a broken stream did not answer an error"; exit 1; }
echo "brotlicheck: ok"