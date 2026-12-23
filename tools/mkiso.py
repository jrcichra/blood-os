#!/usr/bin/env python3
"""Build build/bloodos.iso and patch the El Torito structures in by hand.

The mkisofs around here insists that an attached boot image be a floppy's
worth (1.2, 1.44 or 2.88 Mb) and defaults it to hard-disk emulation; a
BloodOS CD wants "no emulation" and an image of exactly its own size. So the
ISO is built plain — the kernel and the boot image are ordinary files — and
then two small structures are written:

  - LBA 17: a type-0 (boot record) volume descriptor carrying the El Torito
    identifier and, at offset 0x47, the LBA of the boot catalog. This is the
    sector a BIOS reads first; SeaBIOS checks the identifier there and takes
    the catalog address from offset 0x47.
  - the catalog itself, in the padding file isoroot/boot/pad.bin: a validation
    entry (header 01, platform 00, the 55 AA key, a bootable default entry
    with media 00 = no emulation, the load segment, the load size in sectors
    and the boot image's LBA).

The BIOS loads the boot image (stage 1 plus the loader) to 0x7C00 and jumps
there; stage 1 jumps on to the loader at 0x8000.
"""
import subprocess
import sys

CATALOG_MARK = b"BLOODOS-CAT-PAD"


def sector_align(n: int) -> int:
    return (n + 511) // 512 * 512


def main() -> None:
    isoroot, out, stage1, loader = sys.argv[1:5]
    subprocess.run(
        ["xorriso", "-as", "mkisofs", "-quiet", "-o", out, "-V", "BLOODOS", isoroot],
        check=True,
    )
    data = bytearray(open(out, "rb").read())
    s1 = open(stage1, "rb").read()
    ld = open(loader, "rb").read()
    bootimg = s1 + ld
    bootimg += b"\x00" * (sector_align(len(bootimg)) - len(bootimg))
    if len(s1) != 1024:
        sys.exit("mkiso: stage 1 plus its padding must be exactly two sectors,"
                 " so that the loader lands at 0x8000")

    pos = bytes(data).find(bootimg)
    if pos < 0 or pos % 2048:
        sys.exit("mkiso: the boot image is not in the ISO, sector-aligned")
    img_lba = pos // 2048

    pos = bytes(data).find(CATALOG_MARK)
    if pos < 0 or pos % 2048:
        sys.exit("mkiso: the catalog padding file is not in the ISO")
    cat_lba = pos // 2048
    if img_lba < 18 or cat_lba < 18:
        sys.exit("mkiso: file data landed in the descriptor area")

    # LBA 17: the type-0 boot record descriptor pointing at the catalog.
    d17 = data[17 * 2048:18 * 2048]
    d17[0] = 0x00
    ident = b"CD001\x01EL TORITO SPECIFICATION"
    d17[1:1 + len(ident) + 1] = ident + b"\x00"
    d17[0x47:0x4B] = cat_lba.to_bytes(4, "little")
    data[17 * 2048:18 * 2048] = d17

    # The catalog, in the padding file's sector.
    cat = bytearray(2048)
    cat[0x00] = 0x01                      # validation entry header
    cat[0x01] = 0x00                      # platform: none
    cat[0x1E] = 0x55                      # the key
    cat[0x1F] = 0xAA
    cat[0x20] = 0x88                      # bootable default entry
    cat[0x21] = 0x00                      # media: no emulation
    cat[0x22:0x24] = (0).to_bytes(2, "little")   # load segment: 0x7C0 default
    cat[0x26:0x28] = (sector_align(len(bootimg)) // 512).to_bytes(2, "little")
    cat[0x28:0x2C] = img_lba.to_bytes(4, "little")
    data[cat_lba * 2048:(cat_lba + 1) * 2048] = cat

    with open(out, "wb") as f:
        f.write(data)
    print("mkiso: %s: boot image at LBA %d (%d sectors), catalog at LBA %d"
          % (out, img_lba, sector_align(len(bootimg)) // 512, cat_lba))


if __name__ == "__main__":
    main()