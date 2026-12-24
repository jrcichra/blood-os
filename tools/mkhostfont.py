#!/usr/bin/env python3
"""Generates vendor/hostfont-8x16.bin: the 8x16 pixel font the browser draws
page text with, made from the repo's own bundled TrueType (vendor/fonts,
SIL OFL) so the host stand-in needs no VGA plane. One byte per row, most
significant bit on the left, 256 glyphs of 16 bytes: 4096 bytes.

    python3 tools/mkhostfont.py
"""
from PIL import Image, ImageDraw, ImageFont
import sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "vendor", "fonts", "sans-regular.ttf")
OUT = os.path.join(ROOT, "vendor", "hostfont-8x16.bin")

W, H = 8, 16
SIZE = 13          # pixel size of the TrueType render
TOP = 1            # first row the glyph may light

def glyph_bits(ch, font):
    img = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(img)
    try:
        d.text((0, TOP - 3), ch, fill=1, font=font)
    except Exception:
        pass
    bits = bytearray(H)
    px = img.load()
    for y in range(H):
        row = 0
        for x in range(W):
            if px[x, y]:
                row |= 0x80 >> x
        bits[y] = row
    return bits

def main():
    font = ImageFont.truetype(SRC, SIZE)
    out = bytearray(256 * H)
    for cp in range(32, 127):
        bits = glyph_bits(chr(cp), font)
        out[cp * H:(cp + 1) * H] = bits
    with open(OUT, "wb") as f:
        f.write(out)
    print(f"wrote {OUT} ({len(out)} bytes)")
    # a quick look at 'A' so a human can check the shape
    a = out[65 * H:66 * H]
    for row in a:
        print("".join("#" if row & (0x80 >> x) else "." for x in range(W)))

if __name__ == "__main__":
    main()