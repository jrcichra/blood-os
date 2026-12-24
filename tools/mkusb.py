#!/usr/bin/env python3
"""Assemble build/bloodos-usb.img: an MBR with the stage-1 loader, the stage-2
loader, the kernel, and one partition holding the BloodOS disk (the 16 MiB
image the shell saves files to). The partition starts at sector 131072 and the
kernel at sector 63, so nothing overlaps whatever size the disk is.

  mkusb.py <stage1-mbr.bin> <loader.bin> <bloodos.bin> <disk.img> <out.img>
"""
import struct
import sys

PART_LBA = 131072  # 64 MiB: room for the kernel and the programs packed in it
KERNEL_LBA = 63


def main() -> None:
    stage1, loader, kernel, disk, out = sys.argv[1:6]
    s1 = open(stage1, "rb").read()
    if len(s1) > 440:
        sys.exit("mkusb: stage 1 does not fit an MBR")
    ld = open(loader, "rb").read()
    kn = open(kernel, "rb").read()
    dk = open(disk, "rb").read()
    disk_sectors = len(dk) // 512
    if len(dk) % 512 or KERNEL_LBA + (len(kn) + 511) // 512 > PART_LBA:
        sys.exit("mkusb: the pieces do not fit before the partition")
    mbr = bytearray(512)
    mbr[0:len(s1)] = s1
    # One partition: type 0x83, LBA-only CHS fields, covering the disk.
    mbr[446:462] = (
        b"\x00" + b"\xfe\xff\xff" + b"\x83" + b"\xfe\xff\xff"
        + struct.pack("<II", PART_LBA, disk_sectors)
    )
    mbr[510:512] = b"\x55\xaa"
    img = bytearray((PART_LBA + disk_sectors) * 512)
    img[0:512] = mbr
    img[512:512 + len(ld)] = ld
    img[KERNEL_LBA * 512:KERNEL_LBA * 512 + len(kn)] = kn
    img[PART_LBA * 512:] = dk
    with open(out, "wb") as f:
        f.write(img)
    print("mkusb: %s: %d sectors, partition at %d (%d sectors)"
          % (out, PART_LBA + disk_sectors, PART_LBA, disk_sectors))


if __name__ == "__main__":
    main()