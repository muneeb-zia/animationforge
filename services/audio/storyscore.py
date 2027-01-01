"""Original music written to a film's own cuts, played by real recorded instruments (VSCO 2 CE, CC0) over soft pads.

A film gives its sections, ``{"t0", "t1", "style"}``, and each one gets a whole number of bars: the tempo bends a little so
that a bar always starts on the cut. The tune goes on from one section to the next; only its dress changes. The pieces:

* ``snowflake``: a waltz in G for a storybook. ``snowfall``, ``meet``, ``dance``, ``slide``, ``night``, ``melt``, ``goodbye``, ``wait``, ``bloom``;
* ``first_flight``: a small march in C that learns to fly. ``strut``, ``count``, ``flop``, ``friend``, ``try``, ``evening``, ``soar``, ``giggle``, ``home``;
* ``moonlight``: a lullaby in F that falls apart and is left alone until it is whole. ``moonrise``, ``tiptoe``, ``broken``, ``muddle``, ``hush``, ``still``, ``whole``, ``two``, ``goodnight``;
* ``open_road``: a minor engine note in D that turns major. ``spark``, ``drive``, ``tick``, ``stop``, ``line``, ``triumph``.

``silence`` rests in any of them. ``rise`` on a section sweeps a harp up into its first beat.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from services.audio import orchestra
from services.audio.lullaby import CELESTA, HARP, _hall, _pad, _tone

SR = 44100

WALTZ = {  # (root, the triad around middle C)
    "tune": ((43, 62, 67, 71), (40, 64, 67, 71), (48, 64, 67, 72), (50, 62, 66, 69), (43, 62, 67, 71), (40, 64, 67, 71), (50, 60, 66, 69), (43, 62, 67, 71)),
    "melt": ((40, 64, 67, 71), (48, 64, 67, 72), (45, 60, 64, 69), (47, 63, 66, 71)),
    "goodbye": ((48, 64, 67, 72), (43, 62, 67, 71), (45, 60, 64, 69), (50, 62, 67, 69)),
}
TUNE = (((74, 2), (79, 1)), ((83, 2), (81, 1)), ((79, 2), (76, 1)), ((78, 3),), ((74, 2), (79, 1)), ((83, 2), (86, 1)), ((84, 1), (81, 1), (78, 1)), ((79, 3),))
SAD = (((79, 2), (76, 1)), ((79, 1), (76, 2)), ((76, 2), (72, 1)), ((75, 3),))

ROAD = {
    "minor": ((38, 62, 65, 69), (46, 62, 65, 70), (41, 60, 65, 69), (36, 60, 64, 67)),   # Dm Bb F C
    "major": ((38, 62, 66, 69), (43, 62, 67, 71), (47, 62, 66, 71), (45, 61, 64, 69)),   # D G Bm A
}
HOOK = ((74, 1.5), (77, 0.5), (76, 1), (72, 1)), ((74, 3), (69, 1)), ((72, 1.5), (74, 0.5), (77, 1), (81, 1)), ((79, 3), (76, 1))
ANTHEM = ((74, 1.5), (78, 0.5), (81, 2)), ((83, 1.5), (81, 0.5), (79, 2)), ((78, 1.5), (79, 0.5), (81, 1), (78, 1)), ((76, 3), (73, 1))

WINGS = ((36, 60, 64, 67), (41, 60, 65, 69), (45, 60, 64, 69), (43, 59, 62, 67))  # C F Am G
FLIGHT = (((67, 1), (72, 1), (76, 2)), ((77, 1), (76, 0.5), (74, 0.5), (72, 2)), ((69, 1), (76, 1), (81, 2)), ((79, 1), (77, 0.5), (76, 0.5), (74, 2)))

LULL = ((41, 60, 65, 69), (38, 62, 65, 69), (46, 62, 65, 70), (36, 60, 64, 67))  # F Dm Bb C
CRADLE = (((72, 2), (69, 1)), ((74, 2), (69, 1)), ((70, 1), (72, 1), (74, 1)), ((67, 3),), ((72, 2), (77, 1)), ((74, 2), (77, 1)), ((79, 1), (77, 1), (74, 1)), ((77, 3),))

STYLES = {"moonlight": ("moonrise", "tiptoe", "broken", "muddle", "hush", "still", "whole", "two", "goodnight", "silence"),
          "first_flight": ("strut", "count", "flop", "friend", "try", "evening", "soar", "giggle", "home", "silence"),
          "snowflake": ("snowfall", "meet", "dance", "slide", "night", "melt", "goodbye", "wait", "bloom", "silence"),
          "open_road": ("spark", "drive", "tick", "stop", "line", "triumph", "silence")}
BEATS = {"moonlight": 3, "first_flight": 4, "snowflake": 3, "open_road": 4}
BPM = {"snowfall": 92, "meet": 104, "dance": 152, "slide": 176, "night": 72, "melt": 84, "goodbye": 72, "wait": 116, "bloom": 100,
       "strut": 126, "count": 100, "flop": 90, "friend": 104, "try": 152, "evening": 84, "soar": 88, "giggle": 138, "home": 80,
       "moonrise": 84, "tiptoe": 112, "broken": 76, "muddle": 168, "hush": 80, "still": 60, "whole": 84, "two": 112, "goodnight": 72,
       "spark": 116, "drive": 116, "tick": 116, "stop": 116, "line": 116, "triumph": 120, "silence": 100}


class _Desk:
    """The page the notes are written on: two channels and a player for every instrument."""

    def __init__(self, seconds: float, library: Path, seed: int) -> None:
        self.buf = np.zeros((int((seconds + 6.0) * SR), 2))
        self.dry = np.zeros_like(self.buf)  # what stays close: drums and bass
        self.rng = np.random.default_rng(seed)
        self.library = library
        self.count = 0

    def lay(self, x: np.ndarray, at: float, gain: float, pan: float = 0.0, *, close: bool = False) -> None:
        s = max(0, int(at * SR))
        buf = self.dry if close else self.buf
        e = min(buf.shape[0], s + len(x))
        if e > s:
            buf[s:e, 0] += x[: e - s] * gain * np.cos((pan + 1) * np.pi / 4)
            buf[s:e, 1] += x[: e - s] * gain * np.sin((pan + 1) * np.pi / 4)

    def play(self, instrument: str, midi: int, at: float, gain: float, pan: float = 0.0, *, loud: bool = False, length: float | None = None) -> None:
        self.count += 1
        x = orchestra.note(self.library, instrument, int(midi), loud=loud, seed=self.count, length=length)
        peak = float(np.abs(x).max())
        if peak > 1e-4:  # the pack's instruments were recorded at very different levels
            self.lay(x / peak, at + float(self.rng.uniform(-0.007, 0.007)), gain * float(self.rng.uniform(0.88, 1.06)), pan)

    def chime(self, midi: float, at: float, gain: float, pan: float = 0.0, ring: float = 2.4) -> None:
        self.lay(_tone(midi, ring, 0.8, CELESTA), at, gain, pan)

    def pluck(self, midi: float, at: float, gain: float, pan: float = 0.0, ring: float = 2.2) -> None:
        self.lay(_tone(midi, ring, 0.75, HARP), at, gain, pan)

    def pad(self, notes: Sequence[float], at: float, seconds: float, gain: float, bright: float = 0.3) -> None:
        self.lay(_pad(tuple(notes), seconds, self.rng, bright), max(0.0, at), gain)

    def sweep(self, chord: Sequence[int], into: float, gain: float, octaves: int = 3) -> None:
        """A harp runs up and arrives on *into*."""
        run = [n + 12 * o for o in range(octaves) for n in chord[1:]]
        for i, n in enumerate(run):
            at = into - 0.055 * (len(run) - i)
            if at >= 0:
                self.play("harp", n, at, gain * (0.45 + 0.55 * i / len(run)), -0.5 + i / len(run))


def _waltz(d: _Desk, style: str, t0: float, bar: float, k: int, last: bool) -> None:
    beat = bar / 3
    chords = WALTZ["melt" if style == "melt" else "goodbye" if style in ("goodbye", "wait") else "tune"]
    chord = chords[k % len(chords)]
    root, a, b, c = chord
    tune = (SAD if style == "melt" else TUNE)[k % (4 if style == "melt" else 8)]
    if style == "snowfall":  # flakes: high notes that fall, here and there
        d.pad((root + 12, a, b), t0 - 0.2, bar + 1.6, 0.055, 0.1)
        for i, n in enumerate((c + 24, b + 24, a + 24, b + 12, c + 12, a + 12)):
            if d.rng.random() < 0.72:
                d.chime(n, t0 + i * beat / 2, 0.055 + 0.03 * d.rng.random(), float(d.rng.uniform(-0.6, 0.6)))
        d.play("harp", root + 12, t0, 0.14, -0.2)
        return
    if style == "night":
        d.pad((root, root + 12, a, b), t0 - 0.3, bar + 2.2, 0.10, 0.15)
        at = t0
        for n, beats in tune:
            d.chime(n - 12, at, 0.12, 0.1, 3.2)
            at += beats * beat
        d.play("harp", root + 12, t0, 0.13, -0.3)
        d.play("harp", b, t0 + beat, 0.07, 0.1)
        return
    if style == "melt":
        d.pad((root + 12, a, b), t0 - 0.2, bar + 1.8, 0.10, 0.25)
        at = t0
        for n, beats in tune:
            d.play("harp", n, at, 0.17, 0.05)
            at += beats * beat
        d.play("harp", root + 12, t0, 0.12, -0.3)
        d.chime(c + 24, t0 + 2.5 * beat, 0.035, 0.5)  # a drip
        return
    if style == "goodbye":
        d.pad((root, a, b, c), t0 - 0.3, bar + 2.4, 0.13, 0.2)
        d.play("harp", c, t0, 0.13, 0.0)
        if not last:
            d.play("harp", b, t0 + 1.5 * beat, 0.09, 0.1)
        return
    if style == "wait":  # the days tick by, and each one is a little lighter
        d.pad((root + 12, a, b), t0 - 0.2, bar + 1.4, 0.07 + 0.012 * min(k, 6), 0.2)
        for i, n in enumerate((root + 24, a, b, c, b, a)):
            d.play("pizz", n if 55 <= n <= 86 else n + 12, t0 + i * beat / 2, 0.10 + 0.012 * min(k, 5), -0.3 + 0.1 * i, length=0.5)
        d.chime((c, b, a)[k % 3] + 24, t0, 0.05 + 0.008 * min(k, 6), 0.4)
        return
    at = t0
    for n, beats in tune:  # meet, dance, slide, bloom: the tune itself
        if style in ("dance", "slide"):
            d.play("flute", n, at, 0.20, 0.15, length=0.45)
            d.play("glock", n + 12, at, 0.060, 0.3)
            d.play("pizz", n, at, 0.11, -0.1, length=0.5)
        elif style == "bloom":
            d.play("harp", n, at, 0.24, 0.05)
            d.chime(n + 12, at, 0.085, 0.2)
            d.play("glock", n + 12, at, 0.045, 0.3)
        else:
            d.chime(n, at, 0.16, 0.1)
            d.play("harp", n - 12, at, 0.10, -0.1)
        at += beats * beat
    if style in ("dance", "slide"):  # oom-pah-pah
        d.play("harp", root + 12, t0, 0.22, -0.3)
        d.play("bassoon", root + 12, t0, 0.13, -0.35, length=0.35)
        for i in (1, 2):
            for n in (a, b):
                d.play("pizz", n, t0 + i * beat, 0.10, -0.2 + 0.4 * (n == b), length=0.35)
        d.pad((root + 12, a, b), t0 - 0.1, bar + 0.8, 0.07, 0.3)
        if style == "slide":
            for i, n in enumerate((c + 12, b + 12, a + 12, c, b, a)):  # tumbling down
                d.play("marimba", n, t0 + i * beat / 2, 0.10, 0.4 - 0.13 * i)
        return
    for i, n in enumerate((root + 12, a, b)):
        d.play("harp", n, t0 + i * beat, 0.15 if i == 0 else 0.09, -0.35 + 0.3 * i)
    d.pad((root + 12, a, b, c), t0 - 0.25, bar + 1.8, 0.10 if style == "meet" else 0.17, 0.3)
    if style == "bloom":
        d.pad((root, root + 12), t0 - 0.25, bar + 1.8, 0.13, 0.5)


def _wings(d: _Desk, style: str, t0: float, bar: float, k: int, last: bool) -> None:
    beat = bar / 4
    root, a, b, c = WINGS[k % 4]
    tune = FLIGHT[k % 4]
    if style == "count":  # one, two, three: on tiptoe, each step a little higher
        for i in range(8):
            d.play("pizz", 60 + (0, 0, 2, 2, 4, 4, 5, 6)[i] + 2 * (k % 4), t0 + i * beat / 2, 0.09 + 0.012 * i, -0.3 + 0.08 * i, length=0.3)
        d.play("bassoon", root + 12, t0, 0.10, -0.3, length=0.4)
        return
    if style == "flop":  # two sorry notes, and a bird thinking it over
        d.play("bassoon", 48, t0 + 0.4 * beat, 0.17, -0.2, length=0.5)
        d.play("bassoon", 47, t0 + 1.4 * beat, 0.15, -0.2, length=0.9)
        d.play("pizz", 55, t0 + 3 * beat, 0.09, 0.2, length=0.4)
        return
    if style in ("friend", "home"):
        d.pad((root + 12, a, b, c), t0 - 0.25, bar + 1.8, 0.11, 0.25)
        for i, n in enumerate((root + 24, a, b, c)):
            d.play("harp", n if n < 84 else n - 12, t0 + i * beat, 0.12 if i == 0 else 0.075, -0.4 + 0.2 * i)
        at = t0
        for n, beats in tune:
            d.chime(n + (12 if style == "home" else 0), at, 0.11, 0.15, 2.8)
            if style == "friend":
                d.play("clarinet", n, at, 0.10, -0.1, length=0.5)
            at += beats * beat
        return
    if style == "evening":
        d.pad((root, root + 12, a, b), t0 - 0.3, bar + 2.2, 0.12, 0.12)
        d.play("harp", root + 24, t0, 0.12, -0.3)
        d.chime((c, b, a, b)[k % 4] + 12, t0 + 2 * beat, 0.07, 0.3, 3.0)
        return
    if style == "soar":  # the tune at last, as wide as the sky
        d.pad((root, root + 12, a, b, c), t0 - 0.3, bar + 2.0, 0.21, 0.42)
        for i, n in enumerate((root + 12, root + 24, a, b, c, a + 12, b + 12, c + 12)):
            d.play("harp", n, t0 + i * beat / 2, 0.13 if i == 0 else 0.095, -0.5 + 0.13 * i)
        at = t0
        for n, beats in tune:
            d.play("flute", n + 12, at, 0.13, 0.15, length=0.6)
            d.chime(n + 12, at, 0.12, 0.1, 3.0)
            d.play("glock", n + 12, at, 0.05, 0.35)
            d.play("harp", n, at, 0.17, 0.0)
            at += beats * beat
        if k % 2 == 0:
            d.lay(orchestra.timpani(d.library, 48, loud=False), t0, 0.16)
        return
    # strut, try, giggle: a small bird with a large plan. The bass walks, the strings answer off the beat
    lift = 2 * (k % 4) if style == "try" else 0  # every try starts a step higher than the one before
    chord = [n + lift for n in (WINGS[0] if style == "try" else (root, a, b, c))]
    for i in range(4):
        d.play("bassoon" if style != "giggle" else "pizz", chord[0] + (12 if i % 2 == 0 else 19), t0 + i * beat, 0.13, -0.35, length=0.32)
        for n in chord[1:3]:
            d.play("pizz", n, t0 + (i + 0.5) * beat, 0.085, 0.25, length=0.25)
    if style == "try":
        for i, n in enumerate((0, 2, 3, 2, 3, 2, 3, 1)):
            d.play("marimba", chord[1 + n % 3] + (12 if n == 3 else 0), t0 + i * beat / 2, 0.12, -0.2 + 0.06 * i)
        d.lay(_shaker(d.rng, 0.04), t0 + beat, 0.10, 0.4, close=True)
        d.lay(_shaker(d.rng, 0.04), t0 + 3 * beat, 0.10, 0.4, close=True)
        return
    at = t0
    for n, beats in tune:
        d.play("clarinet" if style == "strut" else "glock", n if style == "strut" else n + 12, at, 0.15 if style == "strut" else 0.07, 0.1, length=0.42)
        d.play("marimba", n, at, 0.09, -0.1)
        at += beats * beat


def _lull(d: _Desk, style: str, t0: float, bar: float, k: int, last: bool) -> None:
    beat = bar / 3
    root, a, b, c = LULL[k % 4]
    tune = CRADLE[k % 8]
    if style == "tiptoe":  # one foot, and then the other
        for i, n in enumerate((root + 24, b, c, a + 12, c, b)):
            d.play("pizz", n, t0 + i * beat / 2, 0.11 - 0.008 * i, -0.3 + 0.12 * i, length=0.3)
        d.play("bassoon", root + 12, t0, 0.08, -0.3, length=0.35)
        if last:  # a held breath before he touches it
            d.pad((root + 12, a + 1, b), t0, bar + 0.4, 0.05, 0.2)
        return
    if style == "broken":  # the same tune, its notes fallen on the floor
        d.pad((38, 50, 57, 65), t0 - 0.1, bar + 1.8, 0.10, 0.12)
        for i, (n, _beats) in enumerate(tune):
            d.chime(n + 12 - (1 if i == 1 else 0), t0 + i * beat * 0.72 + float(d.rng.uniform(0, 0.10)), 0.075, float(d.rng.uniform(-0.7, 0.7)), 3.4)
        if k == 0:
            for i, n in enumerate((96, 93, 89, 86, 84, 81, 77, 74, 72, 69)):  # it breaks: a run of glass, downwards
                d.chime(n, t0 + 0.075 * i, 0.085 - 0.005 * i, -0.6 + 0.13 * i, 1.6)
        return
    if style == "muddle":  # busier and busier, and no better
        up = min(k, 7)
        for i, n in enumerate((root + 24, a, b, c, b, a)):
            d.play("pizz", n + up, t0 + i * beat / 2, 0.11, -0.4 + 0.15 * i, length=0.22)
            if i % 2 == 0:
                d.play("marimba", n + 12 + up, t0 + i * beat / 2, 0.085, 0.3)
        d.play("bassoon", root + 12 + up, t0, 0.14, -0.3, length=0.3)
        d.play("clarinet", c + up + (1 if k % 2 else 0), t0 + 2 * beat, 0.085, 0.2, length=0.28)
        return
    if style == "hush":  # a frog has an idea
        d.pad((root + 12, a, c), t0 - 0.2, bar + 1.6, 0.060, 0.12)
        d.play("bassoon", (53, 50, 46, 48)[k % 4], t0, 0.085, -0.2, length=1.0)
        d.play("pizz", c, t0 + 2 * beat, 0.055, 0.2, length=0.4)
        return
    if style == "still":  # almost nothing: one low chord, and a star now and then
        d.pad((root, root + 12, a, b), t0 - 0.4, bar + 2.8, 0.085, 0.08)
        d.chime((c + 12, a + 24, b + 12, c + 24)[k % 4], t0 + 1.5 * beat, 0.050, 0.4 - 0.25 * (k % 4), 4.0)
        return
    full = style in ("whole", "two")
    d.pad((root, root + 12, a, b, c) if full else (root + 12, a, b), t0 - 0.3, bar + 2.0, 0.17 if full else 0.095, 0.34 if full else 0.15)
    at = t0
    for n, beats in tune:
        d.chime(n, at, 0.15, 0.1, 3.2)
        if full:
            d.play("harp", n, at, 0.20, 0.0)
            d.play("flute", n + 12, at, 0.085, 0.2, length=0.6)
        if style == "two":  # and now there are two of everything
            d.play("glock", n + 12, at, 0.055, -0.4)
            d.play("glock", n + 12, at + beat / 2, 0.040, 0.4)
        at += beats * beat
    for i, n in enumerate((root + 12, a, b, c, b, a)):
        d.play("harp", n, t0 + i * beat / 2, (0.13 if i == 0 else 0.075) * (1.0 if full else 0.8), -0.4 + 0.14 * i)


def _kick(rng: np.random.Generator) -> np.ndarray:
    t = np.arange(int(0.32 * SR)) / SR
    return np.sin(2 * np.pi * (46 * t + 5.2 * (1 - np.exp(-t * 26)))) * np.exp(-t * 11) + 0.10 * rng.standard_normal(t.size) * np.exp(-t * 260)


def _shaker(rng: np.random.Generator, ring: float = 0.05) -> np.ndarray:
    t = np.arange(int(ring * 4 * SR)) / SR
    x = np.diff(rng.standard_normal(t.size + 1)) * np.minimum(1.0, t / 0.008) * np.exp(-t / ring)
    return x * 0.5


def _bass(midi: float, seconds: float) -> np.ndarray:
    """A round electric bass: a saw with its top taken off by a filter that closes."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = 440.0 * 2 ** ((midi - 69) / 12)
    out = np.zeros(n)
    for h in range(1, 9):
        out += np.sin(2 * np.pi * f * h * t) / h * np.exp(-t * (1.6 + 1.5 * h)) * np.exp(-0.18 * h)
    return out * np.minimum(1.0, t / 0.004) * np.minimum(1.0, (seconds - t) / 0.03)


def _road(d: _Desk, style: str, t0: float, bar: float, k: int, last: bool) -> None:
    beat = bar / 4
    major = style in ("line", "triumph")
    chord = ROAD["major" if major else "minor"][k % 4]
    root, a, b, c = chord
    if style == "stop":  # one low note, left to ring, and nothing moves
        d.pad((38, 50, 57), t0 - 0.1, bar + 1.6, 0.13, 0.4)
        d.play("harp", 50, t0, 0.16, 0.0)
        return
    if style in ("tick", "spark"):  # a clock in an office; or the same two notes before the engine catches
        for i in range(8):
            d.play("pizz", (62, 69, 65, 69)[i % 4] if style == "tick" else (62, 62, 69, 62)[i % 4], t0 + i * beat / 2, 0.13 if i % 4 == 0 else 0.08, -0.25 + 0.07 * i, length=0.28)
            d.lay(_shaker(d.rng, 0.02), t0 + i * beat / 2, 0.05, 0.4, close=True)
        d.pad((root, a, b), t0 - 0.1, bar + 1.0, 0.085, 0.3)
        d.lay(_bass(root, beat * 1.8), t0, 0.22, close=True)
        if style == "spark":
            d.lay(_kick(d.rng), t0, 0.34, close=True)
        return
    # drive, line, triumph: four on the floor, eighths in the bass, a hook on top
    big = style == "triumph"
    for i in range(4):
        d.lay(_kick(d.rng), t0 + i * beat, 0.40 if style != "line" else 0.30, close=True)
        d.lay(_shaker(d.rng, 0.03), t0 + (i + 0.5) * beat, 0.13, 0.35, close=True)
        if i % 2:
            d.lay(_shaker(d.rng, 0.075), t0 + i * beat, 0.17, -0.1, close=True)
    for i in range(8):
        d.lay(_bass(root + (12 if i % 4 == 3 else 0), beat * 0.48), t0 + i * beat / 2, 0.30 if i % 2 == 0 else 0.22, close=True)
    for i, n in enumerate((a, b, c, b) * 4):
        d.play("pizz", n, t0 + i * beat / 4, 0.075 if i % 4 else 0.11, -0.45 + 0.055 * i, length=0.22)
    d.pad((root + 12, a, b, c), t0 - 0.15, bar + 0.9, 0.13 if big else 0.10, 0.6)
    at = t0
    for n, beats in (ANTHEM if major else HOOK)[k % 4]:
        d.play("marimba", n, at, 0.17, 0.1)
        d.play("harp", n, at, 0.13, 0.2)
        if big:
            d.play("trumpet", n, at, 0.085, -0.2, length=min(0.5, beats * beat))
            d.play("glock", n + 12, at, 0.04, 0.35)
        at += beats * beat
    if big and k % 2 == 0:
        d.lay(orchestra.timpani(d.library, 38 if k % 4 == 0 else 45, loud=False), t0, 0.20)


def bars_in(piece: str, style: str, seconds: float) -> int:
    """How many whole bars a section holds: the tempo bends to fit, never by more than it must."""
    return max(1, int(round(seconds / (BEATS[piece] * 60.0 / BPM[style]))))


def check(piece: str, sections: Sequence[dict[str, Any]]) -> None:
    if piece not in STYLES:
        raise ValueError(f"unknown piece {piece!r}: {sorted(STYLES)}")
    if not sections:
        raise ValueError("a score needs sections")
    end = 0.0
    for s in sections:
        if s["style"] not in STYLES[piece]:
            raise ValueError(f"{piece} has no style {s['style']!r}: {', '.join(STYLES[piece])}")
        if float(s["t1"]) <= float(s["t0"]) or float(s["t0"]) < end - 1e-6:
            raise ValueError(f"section {s} overlaps the one before it or runs backwards")
        end = float(s["t1"])


def track(piece: str, sections: Sequence[dict[str, Any]], seconds: float, library: Path, seed: int = 3) -> np.ndarray:
    """The whole piece in stereo, ``(n, 2)``. Levels are the library music's, so it mixes the same way."""
    check(piece, sections)
    d = _Desk(seconds, library, seed)
    k = 0
    for s in sections:
        t0, t1, style = float(s["t0"]), float(s["t1"]), str(s["style"])
        if s.get("rise"):
            chord = {"snowflake": WALTZ["tune"][0], "first_flight": WINGS[0], "moonlight": LULL[0]}.get(piece, ROAD["major"][0])
            d.sweep(chord, t0, 0.17)
        if style == "silence":
            continue
        n = bars_in(piece, style, t1 - t0)
        bar = (t1 - t0) / n
        if s.get("from_the_top"):
            k = 0
        for i in range(n):
            {"snowflake": _waltz, "first_flight": _wings, "moonlight": _lull}.get(piece, _road)(d, style, t0 + i * bar, bar, k, i == n - 1)
            k += 1
    end = float(sections[-1]["t1"])
    home = {"snowflake": (43, 55, 62, 67, 71, 79), "first_flight": (48, 55, 60, 64, 67, 72), "moonlight": (41, 53, 60, 65, 69, 77)}.get(piece)
    story = home is not None
    if home:  # it comes to rest on the home chord
        for i, n in enumerate(home):
            d.play("harp", n, max(0.0, end - 1.6) + i * 0.09, 0.13, -0.4 + 0.15 * i)
    out = _hall(d.buf, d.rng, 2.6 if story else 1.4, 0.22 if story else 0.12) + d.dry
    out = out[: int(seconds * SR)]
    # a gentle hand on the loudest moments, so one bar never jumps out from under the voice
    size = int(0.4 * SR)
    total = np.concatenate([[0.0], np.cumsum((out**2).mean(axis=1))])  # a running average by sums: convolving took minutes
    at = np.arange(len(out))
    lo, hi = np.maximum(0, at - size // 2), np.minimum(len(out), at + size // 2)
    power = ((total[hi] - total[lo]) / (hi - lo)) ** 0.5
    wanted = float(np.percentile(power, 70)) or 1.0
    out = out * np.minimum(1.0, (wanted * 1.35 / np.maximum(power, 1e-6)) ** 0.7)[:, None]
    peak = float(np.abs(out).max()) or 1.0
    return (out / peak * 0.7).astype(np.float32)


__all__ = ["STYLES", "bars_in", "check", "track"]
