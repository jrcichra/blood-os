#!/usr/bin/env python3
"""Find the LBA the kernel file sits at inside a built ISO, and check the
whole file is there. The kernel binary is unique content in the image, so its
first sector locates it; sector alignment and the full copy are verified.

  findklba.py <bloodos.iso> <bloodos.bin>   -> prints the LBA
"""
import sys


def main() -> None:
    iso, binpath = sys.argv[1], sys.argv[2]
    data = open(iso, "rb").read()
    kernel = open(binpath, "rb").read()
    pos = data.find(kernel[:512])
    if pos < 0 or pos % 512:
        sys.exit("findklba: the kernel is not sector-aligned in the ISO")
    if data[pos:pos + len(kernel)] != kernel:
        sys.exit("findklba: the kernel copy in the ISO differs")
    print(pos // 512)


if __name__ == "__main__":
    main()