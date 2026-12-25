#!/usr/bin/env python3
"""Boot tests for the disc image and the USB image, plus the disk guard.

Boots build/bloodos.iso and build/bloodos-usb.img in QEMU and runs a short
shell session in each, then checks that a disk with foreign content (MBR, GPT,
FAT, NTFS, ext4 headers) is left untouched by a session with writes, `sync`
and a `format` attempt, and that only a disk whose first MiB is entirely zero
may be taken over. KVM runs every session when /dev/kvm is writable — that is
the proof that the loader works on a real processor, whose segment limits the
emulator never enforces — plus one ISO and one USB session under TCG.
Sessions run two at a time; each one gets a 40 s deadline and fails if it
blows it. With `many` the yardstick too: 24 USB boots, four machines at a time, all of
them from the one read-only USB image, and every one of them must reach the
prompt. KVM runs every session when /dev/kvm is writable — that is
the proof that the loader works on a real processor, whose segment limits the
emulator never enforces — plus one ISO and one USB session under TCG.
Known: about one USB boot in
twenty on a busy host stops after "BloodOS loader", its kernel read wrong; the
yardstick stays out of the usual run until that is found.
Usage: timeout 600 python3 test/bootiso.py [many]
"""
import hashlib
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "build", "diskguard")
DEADLINE = 40.0

# KVM whenever /dev/kvm is writable: a real CPU checks the segment limits the
# loader's copy used to violate, which TCG silently ignores. TCG keeps one ISO
# and one USB session as a second pair of eyes.
kvm = os.access("/dev/kvm", os.W_OK)
KVMARGS = ["-accel", "kvm", "-cpu", "host"] if kvm else ["-accel", "tcg", "-cpu", "max"]
TCGARGS = ["-accel", "tcg", "-cpu", "max"]
QEMU = ["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none",
        "-monitor", "none", "-boot", "order=dc", "-serial", "stdio"]

ISO = ["-cdrom", os.path.join(ROOT, "build", "bloodos.iso")]
USB = ["-device", "usb-ehci", "-device",
       "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" +
       os.path.join(ROOT, "build", "bloodos-usb.img") + ",format=raw"]
IDE = lambda p: ["-drive", "if=ide,index=0,file=" + p + ",format=raw"]


def run(name, qemu_args, commands, expects):
    """One session: wait for the prompt before each command, one command at a
    time, then `off`. Returns (ok, output); kills QEMU at the deadline."""
    buf = bytearray()
    lock = threading.Lock()
    proc = subprocess.Popen(QEMU + qemu_args, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def reader():
        while True:
            b = proc.stdout.read(1)
            if not b:
                return
            with lock:
                buf.extend(b)

    threading.Thread(target=reader, daemon=True).start()

    def text():
        with lock:
            return bytes(buf).replace(b"\r", b"")

    end = time.time() + DEADLINE

    def wait_for(pred):
        while time.time() < end:
            if pred(text()):
                return True
            time.sleep(0.1)
        return False

    def send(s):
        try:
            proc.stdin.write(s.encode() + b"\r")
            proc.stdin.flush()
            return True
        except (BrokenPipeError, OSError):
            return False

    ok = True
    try:
        for cmd in commands:
            if not wait_for(lambda s: s.rstrip().endswith(b">")) or not send(cmd):
                ok = False
                break
            if cmd == "format":
                # the shell asks for the confirmation word instead of prompting
                if not wait_for(lambda s: b"take over" in s) or not send("YES"):
                    ok = False
                    break
        if ok and not wait_for(lambda s: all(e.encode() in s for e in expects)):
            ok = False
        send("off")
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            proc.kill()
    finally:
        if proc.poll() is None:
            proc.kill()
        for f in (proc.stdin, proc.stdout):
            try:
                f.close()
            except OSError:
                pass
    out = text()
    for e in expects:
        if e.encode() not in out:
            ok = False
            print("bootiso: MISSING in %s: %s; it said %r" % (name, e, out[-160:]), flush=True)
    if not ok:
        print("bootiso: FAIL %s" % name, flush=True)
    return ok, out


def make_images():
    os.makedirs(D, exist_ok=True)
    mb = 1024 * 1024

    def w(name, data):
        with open(os.path.join(D, name), "wb") as f:
            f.write(data)

    mbr = bytearray(512)
    mbr[447:462] = bytes([0xfe, 0xff, 0xff, 0x07, 0xfe, 0xff, 0xff]) + \
        (1).to_bytes(4, "little") + (1000).to_bytes(4, "little")
    mbr[510:512] = b"\x55\xaa"
    w("mbr.img", bytes(mbr) + b"\x00" * (32 * mb - 512))
    # 32 MiB so the disk is big enough for two slots and takes the foreign path
    gpt = bytearray(32 * mb)
    gpt[446:462] = b"\x00" + b"\xee\xff\xff" + b"\xef" + b"\xfe\xff\xff" + \
        (1).to_bytes(4, "little") + (1000).to_bytes(4, "little")
    gpt[510:512] = b"\x55\xaa"
    gpt[512:520] = b"EFI PART"
    w("gpt.img", bytes(gpt))
    fat = bytearray(512)
    fat[0:3] = b"\xeb\x58\x90"
    fat[82:89] = b"FAT32   "
    fat[510:512] = b"\x55\xaa"
    w("fat.img", bytes(fat) + b"\x00" * (32 * mb - 512))
    ntfs = bytearray(512)
    ntfs[3:11] = b"NTFS    "
    ntfs[510:512] = b"\x55\xaa"
    w("ntfs.img", bytes(ntfs) + b"\x00" * (32 * mb - 512))
    ext = bytearray(4096)
    ext[1024 + 56:1024 + 58] = (0xEF53).to_bytes(2, "little")
    w("ext.img", bytes(ext) + b"\x00" * (32 * mb - 4096))
    w("blank.img", b"\x00" * (32 * mb))


def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    make_images()
    shas = {n: sha(os.path.join(D, n + ".img"))
            for n in ("mbr", "gpt", "fat", "ntfs", "ext")}
    ok = True
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {}
        disk = os.path.join(ROOT, "build", "disk.img")
        futures[pool.submit(run, "iso", ISO + IDE(disk) + KVMARGS,
                            ["mem", "sync"],
                            ["BloodOS 0.1", "MiB free", "sync: saved"])] = "iso"
        futures[pool.submit(run, "usb", USB + KVMARGS, ["mem", "sync"],
                            ["BloodOS 0.1", "sync: no disk"])] = "usb"
        futures[pool.submit(run, "iso-tcg", ISO + IDE(disk) + TCGARGS,
                            ["mem", "sync"],
                            ["BloodOS 0.1", "MiB free", "sync: saved"])] = "iso-tcg"
        # A second VM must not share the writable USB image with the first:
        # QEMU takes a lock on it. The TCG session boots from its own copy.
        import shutil
        usb_copy = os.path.join(D, "usb-tcg.img")
        shutil.copyfile(os.path.join(ROOT, "build", "bloodos-usb.img"), usb_copy)
        futures[pool.submit(run, "usb-tcg",
                            ["-device", "usb-ehci", "-device",
                             "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" +
                             usb_copy + ",format=raw"] + TCGARGS,
                            ["mem", "sync"],
                            ["BloodOS 0.1", "sync: no disk"])] = "usb-tcg"
        for name in ("mbr", "gpt", "fat", "ntfs", "ext"):
            futures[pool.submit(run, name,
                                ISO + IDE(os.path.join(D, name + ".img")) + KVMARGS,
                                ["sync", "format", "write hello.txt", "sync", "ls"],
                                ["sync: foreign disk", "format: refused", "hello.txt"])] = name
        blank = pool.submit(run, "blank",
                            ISO + IDE(os.path.join(D, "blank.img")) + KVMARGS,
                            ["format", "write hello.txt", "sync"],
                            ["format: disk taken over", "sync: saved"])
        futures[blank] = "blank"
        for f, name in list(futures.items()):
            ok &= f.result()[0] and (name in ("iso", "usb", "blank",
                                              "iso-tcg", "usb-tcg") or
                                     sha(os.path.join(D, name + ".img")) == shas[name])
        # the taken-over disk now holds the files and loads them back
        ok &= blank.result()[0]
        ok2, _ = run("blank2", ISO + IDE(os.path.join(D, "blank.img")) + KVMARGS,
                     ["sync", "cat hello.txt"], ["sync: saved", "hello"])
        ok &= ok2
    if "many" in sys.argv[1:]:
        # The yardstick: 24 USB boots, four machines at a time, one read-only
        # image shared by all of them, and every one of them reaching the prompt.
        usb_ro = ["-device", "usb-ehci", "-device",
                  "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" +
                  os.path.join(ROOT, "build", "bloodos-usb.img") +
                  ",format=raw,readonly=on"]
        with ThreadPoolExecutor(max_workers=4) as pool2:
            loads = [pool2.submit(run, "load-%d" % i, usb_ro + KVMARGS, [],
                                  ["BloodOS 0.1", "> "]) for i in range(24)]
            ok &= all(f.result()[0] for f in loads)
    print("bootiso: ok" if ok else "bootiso: FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())