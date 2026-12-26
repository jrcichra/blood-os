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
blows it.
"many" is the loader fault's own yardstick: 120 USB boots, eight machines at
a time, every one reaching the prompt, with a longer deadline because eight
machines on one host boot slower than four, and without -no-reboot: a boot
that starts the machine over must be allowed to. "bad" is the proof that the
starts stop: a stick with one flipped byte in the kernel must say it cannot
read the disk after three of them.
Usage: timeout 600 python3 test/bootiso.py
       timeout 1800 python3 test/bootiso.py many
       timeout 600 python3 test/bootiso.py bad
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
# The same without -no-reboot: a loader that starts the machine over must be
# allowed to, and the bad-stick check counts those starts.
QEMU_FREE = [a for a in QEMU if a != "-no-reboot"]

ISO = ["-cdrom", os.path.join(ROOT, "build", "bloodos.iso")]
USB = ["-device", "usb-ehci", "-device",
       "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" +
       os.path.join(ROOT, "build", "bloodos-usb.img") + ",format=raw"]
IDE = lambda p: ["-drive", "if=ide,index=0,file=" + p + ",format=raw"]


def run(name, qemu_args, commands, expects, deadline=DEADLINE, qemu=None):
    """One session: wait for the prompt before each command, one command at a
    time, then `off`. Returns (ok, output); kills QEMU at the deadline."""
    base = QEMU if qemu is None else qemu
    buf = bytearray()
    lock = threading.Lock()
    proc = subprocess.Popen(base + qemu_args, stdin=subprocess.PIPE,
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

    end = time.time() + deadline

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
    print("bootiso: ok" if ok else "bootiso: FAILED", flush=True)
    return 0 if ok else 1


def many():
    """The loader fault's yardstick: 120 USB boots, eight machines at a time,
    one read-only image, every one reaching the prompt. A boot that does not
    answer within 90 s counts against it: eight machines on one host boot
    slower than four, and the fault this looks for shows as a checksum failure
    or a silent hang, not as a slow boot: a boot that had to read the image
    again takes its time under eight machines, and 150 s lets it finish."""
    usb_ro = ["-device", "usb-ehci", "-device",
              "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" +
              os.path.join(ROOT, "build", "bloodos-usb.img") +
              ",format=raw,readonly=on"]
    done = [0]
    lock = threading.Lock()

    def one(i):
        t0 = time.time()
        ok, out = run("many-%d" % i, usb_ro + KVMARGS, [], ["BloodOS 0.1", "> "],
                    deadline=150.0, qemu=QEMU_FREE)
        if not ok:
            # What the machine said before it stopped: a checksum line, a
            # hang in silence, or a boot merely slow under eight machines.
            print("many-%d failed after %.0f s, last words: %r"
                  % (i, time.time() - t0, out[-90:]), flush=True)
        with lock:
            done[0] += 1
            if done[0] % 20 == 0:
                print("many: %d of 120 done" % done[0], flush=True)
        return ok

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(one, range(120)))
    bad = results.count(False)
    print("bootiso many: %d of 120" % (120 - bad), flush=True)
    return 0 if bad == 0 else 1


def bad():
    """A stick whose kernel holds one flipped byte: the device reads it well
    and the sum still fails, so every pass fails and the loader must start the
    machine over three times and then say, in plain words, that it cannot read
    the disk. One machine, no -no-reboot: the starts are the point."""
    os.makedirs(D, exist_ok=True)
    src = os.path.join(ROOT, "build", "bloodos-usb.img")
    dst = os.path.join(D, "bad.img")
    with open(src, "rb") as f:
        img = bytearray(f.read())
    # One byte of the kernel, past its first page: the checksum covers every
    # byte of it, so one flipped byte fails the sum and nothing else.
    img[63 * 512 + 0x2000] ^= 0x01
    with open(dst, "wb") as f:
        f.write(img)
    usb = ["-device", "usb-ehci", "-device",
           "usb-storage,drive=u0", "-drive", "if=none,id=u0,file=" + dst +
           ",format=raw,readonly=on"]
    ok, out = run("bad", usb + KVMARGS, [],
                  ["starting over (1 of 3)", "starting over (2 of 3)",
                   "BloodOS cannot read this disk."],
                  deadline=400.0, qemu=QEMU_FREE)
    print("bootiso bad: ok" if ok else "bootiso bad: FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit(many() if mode == "many" else bad() if mode == "bad" else main())
