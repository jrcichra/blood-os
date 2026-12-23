#!/bin/sh
# Serves one PNG, one JPEG and twenty damaged ones from a local directory and
# boots the kernel to fetch them into /demo with `get`, which must keep the
# bytes whole through the text-only file system. Usage: sh test/getnet.sh
cd "$(dirname "$0")/.." || exit 1
srv=${TMPDIR:-/tmp}/bloodos-getnet-srv
rm -rf "${srv:?}"; mkdir -p "$srv"
magick -size 40x30 gradient:red-blue "$srv/one.png" || exit 1
magick -size 40x30 gradient:blue-yellow -quality 85 "$srv/two.jpg" || exit 1
python3 - "$srv" <<'PY'
import os, random, sys
d = sys.argv[1]
base = open(os.path.join(d, 'one.png'), 'rb').read()
rnd = random.Random(7)
for k in range(20):
    cut = len(base) // 2
    bad = base[:cut] + bytes([rnd.randrange(256)]) + base[cut:]
    if k % 4 == 3: bad = base[:cut]
    open(os.path.join(d, 'bad%02d.bin' % k), 'wb').write(bad)
PY
python3 -m http.server 8961 --directory "$srv" --bind 127.0.0.1 >/dev/null 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null; rm -rf "${srv:?}"' EXIT
sleep 1
sh test/boot.sh getnet 40
