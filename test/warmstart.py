#!/usr/bin/env python3
"""The desktop comes up after a warm restart, with files on the disk.

A cold machine's memory is zero, a restarted one still holds the last run's
bytes: whatever the start forgets to set shows only here. A file is written,
the programs and the desktop have run, the machine is reset, and the same must
work again, three times over. Usage: python3 test/warmstart.py
"""
import os, socket, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg"]


def main():
    with tempfile.TemporaryDirectory(prefix="warm-") as d:
        img = os.path.join(d, "disk")
        with open(img, "wb") as f:
            f.truncate(16 << 20)
        q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-display", "none",
                              "-kernel", os.path.join(ROOT, "build", "bloodos.elf"),
                              "-serial", "unix:%s/s,server=on,wait=off" % d,
                              "-monitor", "unix:%s/m,server=on,wait=off" % d,
                              "-drive", "file=%s,format=raw,if=ide,index=0,media=disk" % img] + KVM,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out = bytearray()

        def link(path, keep):
            end = time.time() + 10
            while True:
                try:
                    s = socket.socket(socket.AF_UNIX)
                    s.connect(path)
                    break
                except OSError:
                    if time.time() > end:
                        raise
                    time.sleep(0.05)

            # read all the time: a full line stops the machine
            def drain():
                try:
                    while True:
                        b = s.recv(65536)
                        if not b:
                            return
                        if keep:
                            out.extend(b)
                except OSError:
                    pass
            threading.Thread(target=drain, daemon=True).start()
            return s

        def until(text, since, limit=15):
            end = time.time() + limit
            while time.time() < end:
                if b"KERNEL" in out[since:]:
                    return False
                if text in out[since:]:
                    return True
                time.sleep(0.05)
            return False

        try:
            ser, mon = link(d + "/s", True), link(d + "/m", False)
            here = 0
            for boot in range(4):
                steps = [(None, b"Type help"), (b"write /a boot%d\n" % boot, b"> "),
                         (b"run calc &\n", b"started calc"), (b"desktop\n", b"turn:")]
                for send, want in steps:
                    mark = here if send is None else len(out)
                    if send:
                        ser.sendall(send)
                    if not until(want, mark):
                        print("warmstart: FAILED at boot %d, %r: %r" % (boot, send, bytes(out[-300:])))
                        return 1
                    time.sleep(0.4)
                if boot and b"restored files from disk" not in out[here:]:
                    print("warmstart: FAILED boot %d did not find its files" % boot)
                    return 1
                here = len(out)
                mon.sendall(b"system_reset\n")
            print("warmstart: passed, three warm restarts")
            return 0
        finally:
            q.kill()
            q.wait()


if __name__ == "__main__":
    sys.exit(main())
