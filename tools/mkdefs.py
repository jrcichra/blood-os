#!/usr/bin/env python3
"""Write the loader's geometry file (build/DIR/loader_defs.inc).

The loader and stage 1 need to know where the kernel lives and what it sums
to, and stage 1 needs the loader's own size. All of it is computed here from
the built kernel image, so the numbers can never drift from the binaries.

  mkdefs.py <bloodos64.elf> <bloodos.bin> <kernel-lba> <out.inc> [loader-sectors]
"""
import os
import subprocess
import sys


def main() -> None:
    elf, binpath, lba, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    loader_sectors = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    data = open(binpath, "rb").read()
    sectors = (len(data) + 511) // 512
    # The checksum covers the whole sectors the loader reads; the padding past
    # the end of the file is zero in both image builders, and the loader sums
    # exactly these bytes.
    padded = data + b"\x00" * (sectors * 512 - len(data))
    total = 0
    for i in range(0, len(padded), 2):
        total = (total + int.from_bytes(padded[i:i + 2], "little")) & 0xFFFFFFFF
    nm = subprocess.run(["nm", elf], capture_output=True, text=True).stdout
    start = end = None
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == "_start":
            start = int(parts[0], 16)
        if len(parts) == 3 and parts[2] == "__kernel_end":
            end = int(parts[0], 16)
    if start is None or end is None:
        sys.exit("mkdefs: _start or __kernel_end not found in the kernel")
    entry = start - 0x100000
    image = end - 0x100000
    if image < sectors * 512 or (image - sectors * 512) % 2:
        sys.exit("mkdefs: kernel image geometry is wrong")
    bss_words = (image - sectors * 512) // 2
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(
            ".set KERNEL_LBA, %d\n"
            ".set KERNEL_SECTORS, %d\n"
            ".set KERNEL_SUM, %d\n"
            ".set KERNEL_ENTRY, %d\n"
            ".set BSS_WORDS, %d\n"
            ".set LOADER_SECTORS, %d\n"
            % (lba, sectors, total, entry, bss_words, loader_sectors)
        )


if __name__ == "__main__":
    main()