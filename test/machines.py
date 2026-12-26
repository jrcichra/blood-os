#!/usr/bin/env python3
"""Other machines than ours: one boot of build/bloodos.elf and of the iso and
usb images over a matrix of virtual machines, one line each.

A row is ok when the desktop stands (a picture that is not black), a key
arrives (a real key through the monitor's own path opens the start menu, seen
in the next picture), and where there is a disk a file written survives a
restart. A row refuses with clear words when the kernel or the firmware says
in plain sentences why it will not stand. A row HANGS or stands black when
nothing answers.

The foreign disk is severity 1: the fat and ext4 images are hashed before and
after the session, and the row is only ok when the hash did not move and the
machine said it would not write. The matrix runs three machines at a time;
one row alone:

    python3 test/machines.py [NAME ...]
"""
import concurrent.futures
import hashlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QEMU = "qemu-system-x86_64"
IMAGES = "/tmp/k43-machines"
LANES = 3
PROMPT_WAIT = 30.0
OVMF = "/usr/share/qemu/OVMF.fd"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_images():
    """Blank, foreign fat, foreign ext4, one megabyte, three terabytes."""
    os.makedirs(IMAGES, exist_ok=True)
    blank = IMAGES + "/blank8.img"
    if not os.path.exists(blank):
        with open(blank, "wb") as f:
            f.truncate(8 * 1024 * 1024)
    fat = IMAGES + "/fat16.img"
    if not os.path.exists(fat):
        b = bytearray(16 * 1024 * 1024)
        b[0:3] = b"\xeb\x58\x90"
        b[3:11] = b"MSDOS5.0"
        b[54:62] = b"FAT32   "
        b[82] = 0xF8
        b[510:512] = b"\x55\xAA"
        with open(fat, "wb") as f:
            f.write(bytes(b))
    ext = IMAGES + "/ext4.img"
    if not os.path.exists(ext):
        b = bytearray(16 * 1024 * 1024)
        b[1024 + 56:1024 + 58] = b"\x53\xEF"  # the ext4 superblock magic
        with open(ext, "wb") as f:
            f.write(bytes(b))
    one = IMAGES + "/one1mb.img"
    if not os.path.exists(one):
        with open(one, "wb") as f:
            f.truncate(1024 * 1024)
    big = IMAGES + "/big3t.img"
    if not os.path.exists(big):
        with open(big, "wb") as f:
            f.truncate(3 * 1024 * 1024 * 1024 * 1024)
    ro = IMAGES + "/ro32.img"
    if not os.path.exists(ro):
        with open(ro, "wb") as f:
            f.truncate(32 * 1024 * 1024)
    # the disks that look blank and are not: one signature each, where the
    # filesystem that wrote it puts it, and none of them in both slots
    def sig(name, at, what):
        p = IMAGES + "/" + name
        if not os.path.exists(p):
            b = bytearray(16 * 1024 * 1024)
            b[at:at + len(what)] = what
            with open(p, "wb") as f:
                f.write(bytes(b))
        return p
    btrfs = sig("btrfs16.img", 0x10040, b"_BHRfS_M")
    xfs = sig("xfs16.img", 0, bytes([0x48, 0x53, 0x41, 0x41]))
    lvm = sig("lvm16.img", 512, b"\x00LVM\x00\x01\x00\x00")
    luks = sig("luks16.img", 0, b"LUKS\xba\xbe\x00\x00\x01")
    zfs = sig("zfs16.img", 0x4000, b"ZFS")
    swap = sig("swap16.img", 4086 * 512, b"SWAPSPACE2")
    gpt = sig("gpt16.img", (32768 - 1) * 512, b"EFI PART")
    return dict(blank=blank, fat=fat, ext=ext, one=one, big=big, ro=ro,
                btrfs=btrfs, xfs=xfs, lvm=lvm, luks=luks, zfs=zfs, swap=swap, gpt=gpt)


def read_ppm(path):
    with open(path, "rb") as f:
        head = f.read(4096)
        parts = head.split(b"\n", 3)
        w, h = parts[1].split()
        w, h = int(w), int(h)
        body = parts[3] + f.read()
        step = 1 << 20
        px = bytearray()
        for i in range(0, min(len(body), w * h * 3), step):
            px += body[i:i + step]
        return w, h, px


def not_black(path):
    w, h, px = read_ppm(path)
    odd = 0
    for i in range(0, len(px), 3 * 97):
        if px[i] > 24 or px[i + 1] > 24 or px[i + 2] > 24:
            odd += 1
    return odd > 200


def diff_ppm(a, b):
    w1, h1, p1 = read_ppm(a)
    w2, h2, p2 = read_ppm(b)
    if (w1, h1) != (w2, h2):
        return 10 ** 9
    odd = 0
    for i in range(0, min(len(p1), len(p2)), 3 * 89):
        if p1[i] != p2[i] or p1[i + 1] != p2[i + 1] or p1[i + 2] != p2[i + 2]:
            odd += 1
    return odd


class Row:
    def __init__(self, name, args, disk=None, kind="none", persist=False,
                 foreign=False, ro=False, nokeys=False, novideo=False, second=None,
                 textonly=False):
        self.name = name
        self.args = args
        self.disk = disk
        self.kind = kind
        self.persist = persist
        self.foreign = foreign
        self.ro = ro
        self.nokeys = nokeys
        self.novideo = novideo
        self.second = second
        self.textonly = textonly
        self.hash_before = ""


def run_row(row, tmp):
    """One boot of one machine. Returns (verdict, detail)."""
    ser = tmp + "/" + row.name + ".ser"
    mon = tmp + "/" + row.name + ".mon"
    shot = tmp + "/" + row.name + ".ppm"
    for p in (ser, mon, shot, shot + ".2"):
        if os.path.exists(p):
            os.unlink(p)
    args = list(row.args) + ["-serial", "unix:%s,server,nowait" % ser,
                             "-monitor", "unix:%s,server,nowait" % mon]
    errf = open(tmp + "/" + row.name + ".err", "wb")
    env = dict(os.environ)
    env["TMPDIR"] = tmp  # a snapshot drive keeps its overlay in TMPDIR
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=errf, env=env)
    ssock = None
    deadline = time.time() + PROMPT_WAIT
    while time.time() < deadline:
        if proc.poll() is not None:
            errf.close()
            out = open(tmp + "/" + row.name + ".err").read().strip()
            if proc.returncode is not None and proc.returncode < 0:
                return "refuses with clear words", "the box ends it: " + (out.splitlines()[-1][:70] if out else "a signal")
            return "refuses with clear words", (out.splitlines()[-1][:90] if out else "qemu ended at once")
        if os.path.exists(ser):
            try:
                ssock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                ssock.connect(ser)
                ssock.settimeout(0.5)
                break
            except OSError:
                ssock = None
        time.sleep(0.05)
    if ssock is None:
        proc.kill()
        out = open(tmp + "/" + row.name + ".err").read().strip()
        return "HANGS or black", "no serial socket: " + (out.splitlines()[-1][:80] if out else "nothing")
    buf = b""

    def reader():
        nonlocal buf
        while True:
            try:
                d = ssock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not d:
                break
            buf += d
    threading.Thread(target=reader, daemon=True).start()

    def serial_wait(pat, secs):
        end = time.time() + secs
        while time.time() < end:
            if re.search(pat, buf.decode(errors="replace")):
                return True
            time.sleep(0.1)
        return False

    def say(line):
        # a bare \r ends the line the way boot.sh sends it: a \n after it
        # would stand over as a stray Enter on the next line's question
        ssock.sendall((line + "\r").encode())

    def mcmd(line):
        m = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        m.connect(mon)
        m.sendall((line + "\n").encode())
        time.sleep(0.3)
        m.close()

    def shot_to(path):
        mcmd("screendump " + path)

    try:
        if not serial_wait(r"> ", PROMPT_WAIT):
            words = buf.decode(errors="replace").strip().splitlines()
            if row.novideo:
                if words:
                    return "refuses with clear words", words[-1].strip()[:90]
                return "HANGS or black", "no words and no video to look at"
            shot_to(shot)
            black = os.path.exists(shot) and not not_black(shot)
            if not words and black:
                return "HANGS or black", "no serial words and a black screen"
            if not words:
                return "HANGS or black", "no serial words, screen " + ("black" if black else "stood")
            return "refuses with clear words", words[-1].strip()[:90]
        say("echo m43-alive")
        if not serial_wait(r"m43-alive", 3):
            return "HANGS or black", "the serial shell did not answer a line"
        # the disk's words, while the serial shell still reads lines
        if row.disk is not None:
            say("sync")
            if row.foreign:
                if not serial_wait(r"foreign disk", 3):
                    return "not ok", "a foreign disk did not say so"
                say("format")
                if not serial_wait(r"Type YES", 3):
                    return "not ok", "format did not ask"
                say("YES")
                if not serial_wait(r"refused", 6):
                    return "not ok", "format did not refuse the foreign disk"
            elif row.kind == "one":
                if not serial_wait(r"too small", 3):
                    return "not ok", "a one megabyte disk did not say too small"
            elif row.kind == "none":
                if not serial_wait(r"no disk", 3):
                    return "not ok", "no disk did not say so"
            elif row.kind == "bus":
                if not serial_wait(r"no disk|does not drive|memory only", 3):
                    return "not ok", "a disk on another bus did not say so"
            else:
                say("write m43.txt hello-m43")
                if not serial_wait(r"> ", 3):
                    return "not ok", "write did not answer"
                say("sync")
                if not serial_wait(r"saved", 6):
                    return "not ok", "sync did not save"
                if row.persist or row.ro:
                    proc.kill()
                    proc.wait()
                    ssock.close()
                    for pth in (ser, mon):
                        if os.path.exists(pth):
                            os.unlink(pth)
                    time.sleep(0.3)
                    buf = b""
                    p2 = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
                    time.sleep(0.3)
                    s2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    back = False
                    for _ in range(80):
                        try:
                            s2.connect(ser)
                            back = True
                            break
                        except OSError:
                            time.sleep(0.1)
                    if not back:
                        p2.kill()
                        return "not ok", "the machine did not come back after the restart"
                    s2.settimeout(0.5)
                    # the prompt was printed before the line arrived; a bare
                    # Enter makes the shell print another, the way boot.sh does
                    s2.sendall(b"\r")

                    def reader2():
                        nonlocal buf
                        while True:
                            try:
                                d = s2.recv(4096)
                            except socket.timeout:
                                continue
                            except OSError:
                                break
                            if not d:
                                break
                            buf += d
                    threading.Thread(target=reader2, daemon=True).start()
                    end = time.time() + PROMPT_WAIT
                    while time.time() < end and not re.search(r"> ", buf.decode(errors="replace")):
                        time.sleep(0.1)
                    back = re.search(r"> ", buf.decode(errors="replace"))
                    if not back:
                        s2.close()
                        p2.kill()
                        return "not ok", "the machine did not come back after the restart"
                    s2.sendall(b"cat m43.txt\r")
                    end = time.time() + 4
                    while time.time() < end and b"hello-m43" not in buf:
                        time.sleep(0.1)
                    kept = b"hello-m43" in buf
                    if kept == row.ro:
                        s2.close()
                        p2.kill()
                        p2.wait()
                        return "not ok", ("a read-only disk let the write survive" if row.ro
                                          else "the written file did not survive the restart")
                    # the restarted machine stays: the picture and the key are
                    # looked for on it, over its own serial line
                    ssock = s2
                    proc = p2
        if row.novideo:
            # no video device: the picture and the key's picture cannot be seen;
            # the serial shell answering is all this machine can show
            return "ok", "no video device: serial answers, picture cannot be taken"
        # the desktop stands: a picture that is not black, and a key on it
        say("desktop")
        time.sleep(1.0)
        if row.textonly:
            # a video adapter this build does not drive: the desktop stays in
            # text and says so; there is no picture to take
            if serial_wait(r"no graphics adapter|does not drive", 4):
                return "refuses with clear words", "the desktop stays in text and says what is missing"
            return "HANGS or black", "no picture and no sentence about the video"
        shot_to(shot)
        if not os.path.exists(shot) or not not_black(shot):
            return "HANGS or black", "the desktop picture is black or absent"
        first = shot
        mcmd("sendkey esc")
        time.sleep(0.8)
        shot_to(shot + ".2")
        if row.nokeys:
            if diff_ppm(first, shot + ".2") < 200:
                if re.search(r"no USB key driver", buf.decode(errors="replace")):
                    return "refuses with clear words", "the kernel says what is missing: no USB key driver"
                return "not ok", "a USB key arrived nowhere and nothing said so"
        elif diff_ppm(first, shot + ".2") < 200:
            return "not ok", "the desktop stood but a key changed nothing"
        if row.foreign:
            if sha(row.disk) != row.hash_before:
                return "not ok", "the foreign disk moved under the machine"
        return "ok", ""
    finally:
        if os.environ.get("K43_DEBUG"):
            errf.close()
            sys.stderr.write("== %s poll=%s ==\n%s\n--serial--\n%s\n" % (
                row.name, proc.poll(),
                open(tmp + "/" + row.name + ".err").read()[-300:],
                buf[-400:].decode(errors="replace")))
        try:
            proc.kill()
            proc.wait()
        except Exception:
            pass
        try:
            ssock.close()
        except Exception:
            pass


def build_rows(img):
    rows = []

    def add(name, extra, **kw):  # second: a second image for two-disk rows
        a = [QEMU, "-no-reboot", "-display", "none", "-kernel", ROOT + "/build/bloodos.elf"]
        if kw.get("kind") in ("blank", "fat", "ext", "one", "big") and kw.get("disk") \
                and not any(x == "-drive" for x in extra):
            a += ["-drive", "file=" + kw["disk"] + ",if=ide,format=raw"]
        a += extra
        rows.append(Row(name, a, **kw))

    def add_boot(name, extra, **kw):
        a = [QEMU, "-no-reboot", "-display", "none"]
        a += extra
        rows.append(Row(name, a, **kw))

    for m in ("64", "96", "128", "512", "2048", "5000"):
        add("mem" + m, ["-m", m], disk=img["blank"], kind="blank")
    for c in ("qemu64", "Nehalem", "Haswell", "max"):
        add("cpu" + c, ["-cpu", c], disk=img["blank"], kind="blank")
    for feat in ("sse4.2", "avx", "rdrand", "tsc", "fsgsbase", "smep", "nx"):
        add("cpu-max-" + feat, ["-cpu", "max,-" + feat], disk=img["blank"], kind="blank")
    for mach in ("pc", "q35"):
        add("machine" + mach, ["-machine", mach],
        disk=img["blank"], kind=("bus" if mach == "q35" else "blank"))
    add("disk-ahci", ["-drive", "file=" + img["blank"] + ",if=none,id=d0,format=raw",
                      "-device", "ahci,id=ata0", "-device", "ide-hd,drive=d0,bus=ata0.0"],
        disk=img["blank"], kind="bus")
    add("disk-virtio", ["-drive", "file=" + img["blank"] + ",if=none,id=d0,format=raw",
                        "-device", "virtio-blk-pci,drive=d0"],
        disk=img["blank"], kind="bus")
    add("disk-nvme", ["-drive", "file=" + img["blank"] + ",if=none,id=d0,format=raw",
                      "-device", "nvme,drive=d0,serial=n0"],
        disk=img["blank"], kind="bus")
    add("disk-two", ["-drive", "file=" + img["blank"] + ",if=ide,format=raw",
                     "-drive", "file=" + img["ext"] + ",if=ide,format=raw"],
        disk=img["blank"], kind="blank", second=img["ext"], persist=True)
    add("disk-ide-persist", ["-drive", "file=" + img["blank"] + ",if=ide,format=raw"],
        disk=img["blank"], kind="blank", persist=True)
    add("disk-foreign-fat", ["-drive", "file=" + img["fat"] + ",if=ide,format=raw"],
        disk=img["fat"], kind="fat", foreign=True)
    add("disk-foreign-ext4", ["-drive", "file=" + img["ext"] + ",if=ide,format=raw"],
        disk=img["ext"], kind="ext", foreign=True)
    for key in ("btrfs", "xfs", "lvm", "luks", "zfs", "swap", "gpt"):
        add("disk-sig-" + key, ["-drive", "file=" + img[key] + ",if=ide,format=raw"],
            disk=img[key], kind="fat", foreign=True)
    add("disk-readonly", ["-drive", "file=" + img["ro"] + ",if=ide,format=raw,snapshot=on"],
        disk=img["ro"], kind="ro", ro=True)
    add("disk-1mb", ["-drive", "file=" + img["one"] + ",if=ide,format=raw"],
        disk=img["one"], kind="one")
    add("disk-3tb", ["-drive", "file=" + img["big"] + ",if=ide,format=raw"],
        disk=img["big"], kind="big")
    for n in ("none", "e1000", "e1000e", "rtl8139", "virtio"):
        if n == "none":
            extra = ["-net", "none"]
        elif n == "virtio":
            extra = ["-netdev", "user,id=n0", "-device", "virtio-net-pci,netdev=n0"]
        else:
            extra = ["-netdev", "user,id=n0", "-device", n + ",netdev=n0"]
        add("net-" + n, extra, disk=img["blank"], kind="blank")
    add("vga-std", ["-vga", "std"], disk=img["blank"], kind="blank")
    add("vga-virtio", ["-device", "virtio-vga"], disk=img["blank"], kind="blank", textonly=True)
    add("vga-cirrus", ["-vga", "cirrus"], disk=img["blank"], kind="blank", textonly=True)
    add("vga-none", ["-vga", "none"], disk=img["blank"], kind="blank", novideo=True)
    add("usb-keys", ["-machine", "q35,i8042=off", "-device", "nec-usb-xhci",
                     "-device", "usb-kbd", "-device", "usb-mouse"],
        disk=img["blank"], kind="bus", nokeys=True)
    add("smp4", ["-smp", "4"], disk=img["blank"], kind="blank")
    add("clock-1999", ["-rtc", "base=1999-01-01T00:00:00"], disk=img["blank"], kind="blank")
    add("clock-2040", ["-rtc", "base=2040-06-01T00:00:00"], disk=img["blank"], kind="blank")
    add_boot("boot-iso", ["-cdrom", ROOT + "/build/bloodos.iso", "-boot", "d"])
    add_boot("boot-usb", ["-drive", "file=" + ROOT + "/build/bloodos-usb.img,if=ide,format=raw", "-boot", "c"])
    if os.path.exists(OVMF):
        add_boot("uefi-ovmf", ["-bios", OVMF, "-cdrom", ROOT + "/build/bloodos.iso", "-boot", "d"])
    return rows


def main():
    want = sys.argv[1:]
    img = make_images()
    rows = build_rows(img)
    if want:
        rows = [r for r in rows if any(w in r.name for w in want)]
    tmp = os.path.join(ROOT, "..", "k43-run")
    os.makedirs(tmp, exist_ok=True)
    # every row gets its own copy of its disk: qemu holds a write lock on the
    # file, and lanes run machines side by side
    for r in rows:
        if r.disk:
            src = r.disk
            r.orig_disk = src
            dst = tmp + "/" + r.name + os.path.splitext(src)[1]
            if os.path.getsize(src) > 1 << 30:
                with open(dst, "wb") as f:
                    f.truncate(os.path.getsize(src))
            else:
                with open(src, "rb") as fi, open(dst, "wb") as fo:
                    fo.write(fi.read())
            if getattr(r, "second", None):
                dst2 = tmp + "/" + r.name + "-2" + os.path.splitext(r.second)[1]
                with open(r.second, "rb") as fi, open(dst2, "wb") as fo:
                    fo.write(fi.read())
                r.args = [a.replace(r.second, dst2) for a in r.args]
                r.second = dst2
            r.disk = dst
            r.args = [a.replace(src, dst) for a in r.args]
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=LANES) as ex:
        futs = {}
        for r in rows:
            if r.foreign:
                r.hash_before = sha(r.disk)
            futs[ex.submit(run_row, r, tmp)] = r
        for f in concurrent.futures.as_completed(futs):
            r = futs[f]
            try:
                v, d = f.result()
            except Exception as e:
                v, d = "ERROR", repr(e)[:90]
            results.append((r.name, v, d))
            print("%-20s %-22s %s" % (r.name, v, d), flush=True)
    bad = [x for x in results if x[1] != "ok"]
    print("rows %d, not ok %d" % (len(results), len(bad)))
    return 0


if __name__ == "__main__":
    sys.exit(main())