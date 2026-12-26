#!/usr/bin/env python3
"""Checks a recording test/sound.sh made. The recording only holds samples
while the card sounds, so the sounds follow one another without silence
between: with --segments the sounds are checked in windows of the length each
was asked for, starting at the first loud sample. Each window is checked for
its frequency (zero crossings), for holding sound throughout (no hole), and
the whole sounding part for its length; what follows the last sound must be
silent. Without --segments the sounds are split where silence longer than
100 ms falls instead.

QEMU's poweroff path never closes the audio voice, so the header's length
fields stay zero and the sizes are worked out from the file, and the file's
own rate is used because the wav backend resamples to 44.1 kHz.

Usage: soundcheck.py FILE EXPECT_MS [--freq F] [--segments a,b,c]
       [--rising] [--silent] [--volume]
  --freq      the hertz every sound must hold, within 1 per cent (440)
  --segments  the length in ms of each sound, in order
  --rising    each sound must rise: its frequency grows across it, so a lap
              played twice shows up as the rise happening twice
  --silent    the recording must hold no sound at all
  --volume    three sounds of one tone at three volumes: the first must be
              louder than the second, the third silent
"""
import array
import struct
import sys

Loud = 400        # a sample above this counts as sound
Hole_ms = 30      # silence longer than this inside a sound is a hole


def read_mono(path):
    with open(path, "rb") as f:
        blob = f.read()
    if len(blob) < 44 or blob[0:4] != b"RIFF" or blob[8:12] != b"WAVE":
        print("soundcheck: not a WAVE file")
        sys.exit(1)
    fmt = struct.unpack("<HHIIHH", blob[20:36])
    chans, rate, bits = fmt[1], fmt[2], fmt[5]
    if bits != 16:
        print("soundcheck: %d-byte samples, want 2" % (bits // 8))
        sys.exit(1)
    if chans != 2:
        print("soundcheck: %d channels, want 2" % chans)
        sys.exit(1)
    frames = (len(blob) - 44) // (2 * chans)
    a = array.array("h")
    a.frombytes(blob[44:44 + frames * 2 * chans])
    if sys.byteorder != "little":
        a.byteswap()
    return a[0::2], rate


def first_loud(mono):
    for i, v in enumerate(mono):
        if abs(v) > Loud:
            return i
    return None


def last_loud(mono):
    for i in range(len(mono) - 1, -1, -1):
        if abs(mono[i]) > Loud:
            return i
    return None


def gap_intervals(mono, rate):
    out = []
    start = None
    run = 0
    gap = int(0.1 * rate)
    for i, v in enumerate(mono):
        if abs(v) > Loud:
            if start is None:
                start = i
            run = 0
        elif start is not None:
            run += 1
            if run > gap:
                out.append((start, i - run))
                start = None
                run = 0
    if start is not None:
        out.append((start, len(mono) - 1))
    return out


def class_of(v):
    if abs(v) > 4000:
        return 2
    if abs(v) > Loud:
        return 1
    return 0


def class_windows(mono, rate):
    # One window per run of samples of a single loudness class, held for at
    # least a tenth of a second, so a tone and a hole in it are one window
    # and a dip in a sine is never a window.
    min_run = rate // 10
    out = []
    # The first sample of a recording can be a sine's own dip: the opening
    # class is the one the first window mostly holds, not the first sample's.
    tally = [0, 0, 0]
    for x in mono[:min(min_run, len(mono))]:
        tally[class_of(x)] += 1
    cur = tally.index(max(tally))
    start = 0
    dip = 0
    ign = 0
    for i in range(1, len(mono)):
        c = class_of(mono[i])
        if c == cur:
            dip = 0
            ign = 0
        elif c == 0 and cur != 0:
            # Quiet after a tone: a sine's own dip near its zero crossings is
            # short and is not news, but quiet held for a tenth of a second
            # is the next window beginning.
            ign += 1
            if ign > min_run:
                if i - ign - start >= min_run:
                    out.append((start, i - ign))
                start = i - ign + 1
                cur = 0
                dip = 0
        else:
            ign = 0
            dip += 1
            if dip > min_run:
                if i - dip - start >= min_run:
                    out.append((start, i - dip))
                start = i - dip + 1
                cur = c
                dip = 0
    if len(mono) - start >= min_run:
        out.append((start, len(mono) - 1))
    return out


def freq_of(mono, lo, hi, rate):
    # Pitch is measured over the samples that hold sound, not over the window:
    # a hole in the recording cuts cycles at its edges, and counting them as
    # slow sound would fail a pitch complaint off a hole the desk lane is
    # meant to excuse on its own.
    if hi - lo < 2:
        return 0.0
    cross = 0
    prev = mono[lo]
    for v in mono[lo + 1:hi]:
        if prev <= 0 and v > 0:
            cross += 1
        prev = v
    # The quiet dips a sine makes near zero crossings are not silence; a run
    # of quiet longer than any dip can make is a hole, and a hole's samples
    # carry no cycles, so its samples leave the pitch's denominator too.
    sil = 0
    run = 0
    for v in mono[lo:hi]:
        if abs(v) <= Loud:
            run += 1
        else:
            if run > 32:
                sil += run
            run = 0
    if run > 32:
        sil += run
    dur = hi - lo - sil
    if dur < 2:
        return 0.0
    return cross / (dur / rate)


def peak_of(mono, lo, hi):
    p = 0
    for v in mono[lo:hi]:
        if abs(v) > p:
            p = abs(v)
    return p


def hole_of(mono, lo, hi, hole):
    # The longest quiet spell in the window, not the first moment one grows
    # past the threshold: the desk lane excuses a hole only up to a size, and
    # a size it cannot measure is a size it cannot excuse.
    run = 0
    worst = 0
    for v in mono[lo:hi]:
        if abs(v) <= Loud:
            run += 1
            if run > worst:
                worst = run
        else:
            run = 0
    return worst if worst > hole else 0


def main():
    path = sys.argv[1]
    expect = float(sys.argv[2])
    freq_want = 440.0
    segments = None
    rising = silent = volume = False
    args = sys.argv[3:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--freq":
            i += 1
            freq_want = float(args[i])
        elif a == "--segments":
            i += 1
            segments = [float(x) for x in args[i].split(",")]
        elif a == "--rising":
            rising = True
        elif a == "--silent":
            silent = True
        elif a == "--volume":
            volume = True
        i += 1
    mono, rate = read_mono(path)
    if silent:
        if first_loud(mono) is not None:
            print("soundcheck: a sound where silence was wanted")
            return 1
        print("soundcheck: silent")
        return 0
    lo = first_loud(mono)
    if lo is None:
        print("soundcheck: no sound in the recording")
        return 1
    hi = last_loud(mono)
    hole = int(Hole_ms * rate / 1000.0)
    if segments is None:
        segments = [1000.0]
        ivs = gap_intervals(mono, rate)
        if not ivs:
            print("soundcheck: no sound in the recording")
            return 1
        lo, hi = ivs[0][0], ivs[0][1]
        windows = ivs
    elif volume:
        # The recording's tones are not cut on a fixed clock: the card resamples
        # 48 kHz into the 44.1 kHz file, so each tone lands a few milliseconds
        # long or short of its name and a fixed cut from the first loud sample
        # catches the next tone's tail in the last window -- a hole-free
        # recording of a silent third tone then reads "volume 0 is not
        # silent". The windows are the tones themselves: a run of samples of
        # one loudness class, held long enough that a sine's own dips near its
        # zero crossings cannot cut it.
        windows = class_windows(mono, rate)
    else:
        windows = []
        t = lo
        for want in segments:
            n = int(want * rate / 1000.0)
            windows.append((t, min(t + n, len(mono))))
            t += n
    # Each window: holds sound throughout, no hole, and its frequency.
    for n, (a, b) in enumerate(windows):
        if volume:
            continue
        if b - a < 2:
            print("soundcheck: sound %d is missing" % n)
            return 1
        h = hole_of(mono, a, b, hole)
        if h:
            print("soundcheck: a hole of %.0f ms inside sound %d"
                  % (h / rate * 1000.0, n))
            return 1
        loud_in = sum(1 for v in mono[a:b] if abs(v) > Loud)
        if loud_in * 20 < (b - a) * 19:
            print("soundcheck: sound %d holds no sound for %d of %d samples"
                  % (n, b - a - loud_in, b - a))
            return 1
        if rising:
            t3 = (b - a) // 3
            f1 = freq_of(mono, a, a + t3, rate)
            f2 = freq_of(mono, a + t3, a + 2 * t3, rate)
            f3 = freq_of(mono, a + 2 * t3, b, rate)
            if not f1 < f2 < f3:
                print("soundcheck: sound %d does not rise (%.0f, %.0f, %.0f)"
                      % (n, f1, f2, f3))
                return 1
        else:
            f = freq_of(mono, a, b, rate)
            if abs(f - freq_want) > 0.01 * freq_want:
                print("soundcheck: frequency %.1f Hz in sound %d, want %.0f "
                      "within 1%%" % (f, n, freq_want))
                return 1
    if volume:
        if len(windows) != 3:
            print("soundcheck: %d sounds, want 3" % len(windows))
            return 1
        p1 = peak_of(mono, *windows[0])
        p2 = peak_of(mono, *windows[1])
        p3 = peak_of(mono, *windows[2])
        if not p1 > p2:
            print("soundcheck: volume 20 not quieter than 80 (%d vs %d)"
                  % (p2, p1))
            return 1
        if p3 > Loud:
            print("soundcheck: volume 0 is not silent (%d)" % p3)
            return 1
        print("soundcheck: volume ok (%d > %d, then silent)" % (p1, p2))
        return 0
    # Nothing sounding after the last sound.
    if any(abs(v) > Loud for v in mono[hi + 1:]):
        print("soundcheck: sound after the last one")
        return 1
    total = (hi - lo + 1) / rate * 1000.0
    if abs(total - expect) > 0.05 * expect:
        print("soundcheck: length %.0f ms of sound, want %.0f within 5%%"
              % (total, expect))
        return 1
    print("soundcheck: ok (%.0f ms of sound, %d sounds, no holes)"
          % (total, len(windows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())