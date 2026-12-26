#!/usr/bin/env python3
"""No packet from the network may halt the machine.

The machine's card is wired to this script, which plays the whole network: ARP,
DHCP, DNS, TCP and a web server. First it plays fair, until `get` prints a page;
without that nothing counts. Then every `get` is served in the middle of broken
frames: real frames with bytes, lengths and numbers bent, the checksums put
right again so that they pass the first door. Last come web servers that lie.
After it all a fair `get` must work, and the memory must be where it was.

    python3 test/badnet.py [TRIES [SEED]]     three machines at once, KVM
"""
import os, random, re, socket, struct, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KVM = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
PMAC, MMAC, ALL = b"\x52\x54\0\xaa\xbb\xcc", b"\x52\x54\0\x12\x34\x56", b"\xff" * 6
PIP, MIP = bytes([10, 9, 0, 1]), bytes([10, 9, 0, 2])
EDGE = [0, 1, 2, 3, 4, 5, 0x3f, 0x40, 0x7f, 0x80, 0xc0, 0xfe, 0xff]
SLACK = 64                       # live blocks: names and connections the machine keeps


def csum(b):
    b += b"\0" * (len(b) % 2)
    s = sum(struct.unpack(">%dH" % (len(b) // 2), b))
    while s >> 16: s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff


def ip(proto, body, dst=MIP):
    h = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(body), 7, 0, 64, proto, 0, PIP, dst)
    return MMAC + PMAC + b"\x08\0" + h[:10] + struct.pack(">H", csum(h)) + h[12:] + body


def fix(f):
    """The checksums of a bent frame put right, as far as its lengths allow."""
    f = bytearray(f)
    if len(f) < 34 or f[12:14] != b"\x08\0": return bytes(f)
    ihl = (f[14] & 15) * 4
    if ihl >= 20 and 14 + ihl <= len(f):
        f[24:26] = b"\0\0"; f[24:26] = struct.pack(">H", csum(bytes(f[14:14 + ihl])))
    total = struct.unpack(">H", f[16:18])[0]
    seg = f[14 + ihl:min(len(f), 14 + max(total, ihl))]
    at = {6: 16, 17: 6}.get(f[23])
    if at and len(seg) >= at + 2:
        seg[at:at + 2] = b"\0\0"
        c = csum(bytes(f[26:34]) + struct.pack(">BBH", 0, f[23], len(seg)) + bytes(seg)) or 0xffff
        f[14 + ihl + at:16 + ihl + at] = struct.pack(">H", c)
    return bytes(f)


def udp(sp, dp, body, dst=MIP):
    return fix(ip(17, struct.pack(">HHHH", sp, dp, 8 + len(body), 0) + body, dst))


def tcp(sp, dp, seq, ack, flags, body=b"", win=60000):
    return fix(ip(6, struct.pack(">HHIIBBHHH", sp, dp, seq & 0xffffffff, ack & 0xffffffff, 0x50, flags, win, 0, 0) + body))


def page(name):
    b = b"fair page " + name.encode() + b"\n"
    return b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(b) + b


OK = b"HTTP/1.1 200 OK\r\n"
LIES = [OK + b"Content-Length: " + b"9" * 30 + b"\r\n\r\nx", OK + b"Content-Length: -5\r\n\r\nx",
        OK + b"Content-Length: 18446744073709551615\r\n\r\nx", OK + b"Content-Length: 4294967296\r\n\r\nx",
        OK + b"Transfer-Encoding: chunked\r\n\r\n" + b"f" * 30 + b"\r\nx", OK + b"Transfer-Encoding: chunked\r\n\r\nffffffffffffffff\r\nx\r\n0\r\n\r\n",
        OK + b"Transfer-Encoding: chunked\r\n\r\n-1\r\nx\r\n0\r\n\r\n", OK + b"Transfer-Encoding: chunked\r\n\r\n\r\n\r\n",
        OK + b"X: " + b"a" * 300000, OK + b"A: b\r\n" * 60000, b"HTTP/1.1 " + b"9" * 40 + b" OK\r\n\r\nx",
        b"HTTP/1.1\r\n\r\n", b"\r\n\r\n", b"\0" * 5000, b"HTTP/9999999999999999999999.1 200\r\n\r\n", b"",
        b"HTTP/1.1 302 F\r\nLocation: http://" + b"a" * 5000 + b"/\r\n\r\n", b"HTTP/1.1 302 F\r\nLocation: \r\n\r\n",
        b"HTTP/1.1 302 F\r\nLocation: http://a.test:99999999999999999999999/\r\n\r\n",
        b"HTTP/1.1 302 F\r\nLocation: http://999999999999999999999.1.1.1/\r\n\r\n",
        OK + b"Content-Encoding: gzip\r\nContent-Length: 12\r\n\r\n\x1f\x8b\x08\xff\xff\xff\xff\xff\xff\xff\xff\xff"]


class Peer:
    def __init__(self, s, to, rng):
        self.s, self.to, self.rng = s, to, rng
        self.bend = 0            # broken frames put before every fair one
        self.lie = None          # a raw answer in place of the fair page
        self.conns, self.seen, self.sent = {}, set(), 0
        threading.Thread(target=self.run, daemon=True).start()

    def out(self, f):
        self.s.sendto(f.ljust(60, b"\0"), self.to); self.sent += 1

    def broken(self, f):
        r, b = self.rng, bytearray(f)
        for _ in range(r.choice((1, 1, 1, 2, 4))):
            k = r.randrange(6)
            if k == 0: del b[r.randrange(len(b) + 1):]
            elif k == 1: b += bytes(r.choice(EDGE) for _ in range(r.randrange(1, 200)))
            elif len(b) > 44:
                at = r.choice((14, 16, 17, 20, 21, 23, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43)) if k < 4 else r.randrange(14, len(b))
                b[at] = r.choice(EDGE) if k != 4 else r.randrange(256)
                if k == 3 and len(b) > 54:   # sequence numbers, data offset, flags
                    at = r.choice((38, 42, 46)); 
                    if at < 46: b[at:at + 4] = struct.pack(">I", r.choice((0, 1, 2**31, 2**32 - 1, r.getrandbits(32))))
                    else: b[46] = r.choice(EDGE); b[47] = r.randrange(256)
        b = bytes(b[:1514])
        return fix(b) if r.random() < 0.85 else b

    def send(self, f, fair=True):
        for _ in range(self.bend): self.out(self.broken(f))
        if fair: self.out(f)

    def run(self):
        while True:
            try: f = self.s.recv(4096)
            except OSError: return
            try: self.take(f)
            except (IndexError, struct.error): pass

    def take(self, f):
        if f[12:14] == b"\x08\x06":
            if f[20:22] == b"\0\1" and f[38:42] == PIP:
                self.send(MMAC + PMAC + b"\x08\x06\0\1\x08\0\6\4\0\2" + PMAC + PIP + MMAC + MIP)
            return
        if f[12:14] != b"\x08\0": return
        n = struct.unpack(">H", f[16:18])[0]; p = f[14 + (f[14] & 15) * 4:14 + n]
        if f[23] == 17:
            sp, dp = struct.unpack(">HH", p[:4]); q = p[8:]
            if dp == 67: self.dhcp(q)
            if dp == 53:
                end = q.index(b"\0", 12) + 5
                self.send(udp(53, sp, q[:2] + b"\x81\x80\0\1\0\1\0\0\0\0" + q[12:end] + b"\xc0\x0c\0\1\0\1\0\0\0\1\0\4" + PIP))
        if f[23] == 6: self.tcp(p)

    def dhcp(self, q):
        o, at = {}, 240
        while q[at] != 255:
            if q[at] == 0: at += 1; continue
            o[q[at]] = q[at + 2:at + 2 + q[at + 1]]; at += 2 + q[at + 1]
        say = {1: 2, 3: 5}.get(o[53][0])
        if not say: return
        self.seen.add(say)
        opts = b"\x35\1" + bytes([say]) + b"\1\4\xff\xff\xff\0\3\4" + PIP + b"\6\4" + PIP + b"\x36\4" + PIP + b"\x33\4\0\1\0\0\xff"
        self.send(udp(67, 68, b"\2\1\6\0" + q[4:8] + b"\0" * 8 + MIP + b"\0" * 8 + q[28:34] + b"\0" * 202 + b"\x63\x82\x53\x63" + opts, ALL[:4]))

    def tcp(self, p):
        sp, dp, seq, ack, off, fl, win = struct.unpack(">HHIIBBH", p[:16])
        body = p[(off >> 4) * 4:]; c = self.conns.get(sp)
        if fl & 4: self.conns.pop(sp, None); return
        if fl & 2:
            iss = self.rng.choice((2**32 - 1, 2**32 - 30, 2**31 - 5, 0, self.rng.getrandbits(32)))
            self.conns[sp] = c = {"rcv": seq + 1 & 0xffffffff, "iss": iss, "req": b"", "ans": None, "nxt": 0, "fin": False}
            return self.send(tcp(dp, sp, iss, c["rcv"], 0x12))
        if not c: return
        if body and seq == c["rcv"]:
            c["rcv"] = seq + len(body) & 0xffffffff; c["req"] += body
        if c["ans"] is None and b"\r\n\r\n" in c["req"]:
            name = c["req"].split()[1].decode("latin1")
            c["ans"] = page(name) if self.lie is None else self.lie
        if fl & 1: c["rcv"] = seq + len(body) + 1 & 0xffffffff
        if body or fl & 1: self.send(tcp(dp, sp, c["iss"] + 1 + c["nxt"], c["rcv"], 0x10))
        if c["ans"] is None: return
        una = ack - c["iss"] - 1 & 0xffffffff
        if una > len(c["ans"]) + 1: una = 0
        while c["nxt"] < len(c["ans"]) and c["nxt"] - una + 1400 <= max(win, 1400):
            d = c["ans"][c["nxt"]:c["nxt"] + 1400]
            self.send(tcp(dp, sp, c["iss"] + 1 + c["nxt"], c["rcv"], 0x18, d)); c["nxt"] += len(d)
        if c["nxt"] == len(c["ans"]) and not c["fin"]:
            c["fin"] = True; self.send(tcp(dp, sp, c["iss"] + 1 + c["nxt"], c["rcv"], 0x11))


def machine(n, tries, seed, say):
    rng = random.Random(seed * 100 + n); d = tempfile.mkdtemp(prefix="badnet-")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0))
    t = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); t.bind(("127.0.0.1", 0)); mport = t.getsockname()[1]; t.close()
    inet = "local.type=inet,local.host=127.0.0.1,local.port=%d,remote.type=inet,remote.host=127.0.0.1,remote.port=%d" % (mport, s.getsockname()[1])
    q = subprocess.Popen(["qemu-system-x86_64", "-m", "128", "-no-reboot", "-display", "none", "-monitor", "none",
                          "-kernel", os.path.join(ROOT, "build", "bloodos.elf"), "-serial", "unix:%s/s,server=on,wait=off" % d,
                          "-netdev", "dgram,id=n0," + inet, "-device", "e1000,netdev=n0,mac=52:54:00:12:34:56"] + KVM, stderr=subprocess.DEVNULL)
    out, what = bytearray(), "start"
    try:
        end = time.time() + 10
        while True:
            try: c = socket.socket(socket.AF_UNIX); c.connect(d + "/s"); break
            except OSError:
                if time.time() > end: raise
                time.sleep(0.05)

        def drain():
            try:
                while True:
                    b = c.recv(65536)
                    if not b: return
                    out.extend(b)
            except OSError: pass
        threading.Thread(target=drain, daemon=True).start()
        peer = Peer(s, ("127.0.0.1", mport), rng)

        def line(text, limit=30):
            """Types a line, waits for the next prompt, answers what was said."""
            here = len(out); c.sendall(text.encode() + b"\n"); end = time.time() + limit
            while time.time() < end:
                got = bytes(out[here:])
                if b"KERNEL" in got or b"trap:" in got or b"halted" in got or q.poll() is not None: break
                if got.endswith(b"\n> ") or got.endswith(b"\r> "): return got.decode("latin1")
                time.sleep(0.01)
            raise RuntimeError("no answer to %r: %r" % (text, bytes(out[-400:]).decode("latin1")))

        def fair(k):
            peer.bend, peer.lie = 0, None
            if "fair page /%s" % k not in line("get http://a.test/%s" % k): raise RuntimeError("the fair page did not come: %r" % bytes(out[-400:]))

        end = time.time() + 20
        while not out.endswith(b"> ") and time.time() < end: time.sleep(0.05)
        peer.bend = 60 if n else 0               # machine 0 first shows that the peer plays well
        what = "address"; got = line("net")
        if not {2, 5} <= peer.seen or "10.9.0.2" not in got: raise RuntimeError("no address: %r" % got)
        what = "fair start"
        for k in range(3): fair("a%d" % k)
        live = lambda: int(re.search(r"(\d+) live blocks", line("mem")).group(1))
        before, came = live(), 0
        for k in range(tries):
            what = "broken frames, try %d" % k; peer.bend = rng.choice((1, 3, 10, 30))
            came += "fair page" in line("get http://a.test/b%d" % k)
        lies = LIES[n::3]
        for k, lie in enumerate(lies):
            what = "lie %r" % lie[:70]; peer.bend, peer.lie = 0, lie
            line("get http://a.test/l%d" % k, 60)
        what = "fair end"; line("echo ok"); time.sleep(1)
        for k in range(3): fair("z%d" % k)
        after = live()
        if after > before + SLACK: raise RuntimeError("%d live blocks before, %d after" % (before, after))
        say.append((True, "machine %d: %d frames, %d of %d pages came through the broken ones, %d lies, blocks %d -> %d" % (n, peer.sent, came, tries, len(lies), before, after)))
    except Exception as e:
        say.append((False, "machine %d: FAILED at %s: %s" % (n, what, e)))
    finally:
        q.kill(); q.wait(); s.close()
        for f in os.listdir(d): os.unlink(os.path.join(d, f))
        os.rmdir(d)


def main():
    tries, seed = (int(a) for a in (sys.argv[1:] + ["40", "1"][len(sys.argv) - 1:])[:2])
    say, ts = [], []
    for n in range(3):
        ts.append(threading.Thread(target=machine, args=(n, tries, seed, say))); ts[-1].start()
    for t in ts: t.join()
    for ok, text in sorted(say, key=lambda x: x[1]): print("badnet: " + text)
    good = all(ok for ok, _ in say) and len(say) == 3
    print("badnet: %s" % ("passed" if good else "FAILED"))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
