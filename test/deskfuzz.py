#!/usr/bin/env python3
"""deskfuzz: value fuzzing on the living desk, while it draws.

One machine. The desk fuzzer opens a window on the desk and asks the doors
behind it with values of every odd shape -- titles cut mid-glyph, 256 bytes of
wide glyphs, nothing but control characters, 257 bytes the door must refuse;
presents with rects of every shape; timers 0, 1 and 2^63; the clipboard fed
NULs, 0xFF and control characters -- while the value fuzzer runs beside it
with a window of its own open. Then the desk's own programs are fed the
strange clipboard with Ctrl-V in Editor and in Terminal, keys typed beside
them, and every ask stands a judged line. The one thing that must never
happen is a halt: the serial keeps answering and the desk keeps turning.
"""
import importlib.util, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("tw", os.path.join(HERE, "tenwindows.py"))
tw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tw)

def main():
    fails = []
    m = tw.Machine("df")
    def judged(name, ok, detail=""):
        print("%s: %s%s" % (name, "ok" if ok else "FAIL", (" " + detail) if detail else ""))
        if not ok: fails.append(name)
    def quiet():
        # the desk answers with its turn lines, not with the shell's prompt:
        # the serial stands the desk's once it is on screen
        end = time.monotonic() + 8.0
        base = len(m.out)
        while time.monotonic() < end:
            if len(m.out) > base + 60: return True
            time.sleep(0.2)
        return False
    def text():
        return "".join(l + "\n" for l in m.lines())
    try:
        m.say("run deskfuzz &", 1.0)
        m.say("run valuefuzz 2 &", 0.5)
        m.say("run editor &", 1.0)
        m.say("run terminal &", 1.0)
        m.say("desktop", 3.0)
        judged("deskfuzz opens a window on the desk", m.wait(lambda: "DF open" in text(), 8.0))
        m.wait(lambda: "DF t3" in text(), 12.0)
        t = text()
        judged("title cut mid-glyph answered, no halt", "DF t0" in t)
        judged("title of 256 wide glyphs answered, no halt", "DF t1" in t)
        judged("title of control characters only taken", "DF t2 ok" in t)
        judged("title of 257 bytes refused", "DF t3" in t and "DF t3 ok" not in t,
               str([l for l in t.split("\n") if l.startswith("DF t3")][:1]))
        judged("present with odd rects taken", "DF p ok" in t)
        judged("timers 0, 1 and 2^63 taken", "DF m ok" in t)
        judged("clipboard of odd bytes taken", "DF c ok" in t)
        m.wait(lambda: "DF done" in text(), 20.0)
        judged("desk fuzzer ends clean", "DF done" in text())
        judged("value fuzzer ends clean on the desk", m.wait(lambda: "VF done" in text(), 120.0))
        import re as _re
        t = text()
        judged("value fuzzer's program ends code 0", bool(_re.search(r"program \d+ ended: code 0", t)))
        judged("no halt anywhere", "KERNEL FAULT" not in t and "halted" not in t.lower())
        # the strange clipboard into the desk's own programs, Ctrl-V and keys:
        # each window stands raised off its task button, then takes the paste
        scr = tw.raise_band(m, 2, 4, "/tmp/df-ed.ppm")
        judged("editor raises off its task button", scr is not None)
        m.key("ctrl+v", 0.6)
        for k in ("a", "b", "c"): m.key(k, 0.2)
        judged("editor takes the paste and the keys, no halt", quiet())
        scr = tw.raise_band(m, 3, 4, "/tmp/df-tm.ppm")
        judged("terminal raises off its task button", scr is not None)
        m.key("ctrl+v", 0.6)
        for k in ("x", "y", "z"): m.key(k, 0.2)
        judged("terminal takes the paste and the keys, no halt", quiet())
        t = text()
        judged("no halt after the pastes", "KERNEL FAULT" not in t and "halted" not in t.lower())
        judged("the desk still turns", quiet())
    finally:
        m.kill()
    print("deskfuzz: %d failure(s)" % len(fails))
    for f in fails: print("FAIL:", f)
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    main()
