#!/usr/bin/env python3
"""Six hundred letters at a hundred keys a second, none lost, none swapped.

Three machines side by side type the same text into the Editor: at a person's
pace, at a hundred keys a second, and at a hundred a second while the whole
machine stands still for a second in the middle again and again, so the keys
pile up. All three must end with the same picture. QEMU holds a key for 100 ms
unless told otherwise, so every sendkey says how long.
"""
import os, signal, sys, threading, time

import tenwindows as tw

TEXT = ("the quick brown fox jumps over the lazy dog 0123456789 " * 12)[:600]
out = {}


def one(tag, gap, hold, jam):
    m = tw.Machine("fast" + tag)
    try:
        m.say("desktop", 1.8)
        m.key("esc", 0.4); m.key("down", 0.12); m.key("down", 0.12); m.key("ret", 2.5)
        if jam: m.m.sendall(b"info status\n")
        for i, c in enumerate(TEXT):
            m.m.sendall(b"sendkey %s %d\n" % ({" ": "spc"}.get(c, c).encode(), hold)); time.sleep(gap)
            if i % 50 == 49: m.m.sendall(b"sendkey ret %d\n" % hold); time.sleep(gap)
            if jam and i % 20 == 19:         # the host takes the processor away
                m.q.send_signal(signal.SIGSTOP); time.sleep(0.15); m.q.send_signal(signal.SIGCONT)
        m.pump(4)
        out[tag] = tw.ppm(m.shot("/tmp/fastkeys-%s.ppm" % tag))[2][60:480, 90:800].astype(int)
    except Exception as e:
        print("fastkeys: %s: %r" % (tag, e))
    finally:
        m.kill()


def main():
    ts = [threading.Thread(target=one, args=a) for a in
          (("calm", 0.05, 10, False), ("fast", 0.01, 4, False), ("jam", 0.01, 4, True))]
    for t in ts: t.start()
    for t in ts: t.join()
    if len(out) != 3: print("fastkeys: FAILED: a machine did not end"); return 1
    ink = int((out["calm"][90:].sum(axis=2) > 450).sum())       # the light points of the letters
    diff = {k: int((abs(out[k] - out["calm"]).sum(axis=2) > 30).sum()) for k in ("fast", "jam")}
    ok = ink > 3000 and all(v < 60 for v in diff.values())
    print("fastkeys: %d points of text, different: %s: %s" % (ink, diff, "passed" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
