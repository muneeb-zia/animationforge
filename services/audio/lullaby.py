"""An original lullaby, written note by note and played by a music box (pure numpy): nothing downloaded, nothing to license.

A sixteen-bar waltz in C. The same tune in four dresses, so the score grows with the story without ever changing its melody:

* ``lullaby_soft``: the music box alone, over a breath of pad: the opening, when nothing has happened yet;
* ``curious``: plucked strings on tiptoe, the tune's harmony without its tune: something is in the flowers;
* ``lullaby``: music box, celesta an octave up, harp and a warm pad: walking up the hill, and the last scene;
* ``lullaby_grand``: all of it with low strings and a bell on every phrase: the heart in the sky lights up.
"""

from __future__ import annotations

import numpy as np

SR = 44100
BPM = 76.0
BEAT = 60.0 / BPM
BAR = 3 * BEAT
MOODS = ("lullaby_soft", "curious", "lullaby", "lullaby_grand")

CHORDS = ((48, 64, 67, 72), (45, 64, 69, 72), (41, 65, 69, 72), (43, 62, 67, 71),  # C Am F G
          (48, 64, 67, 72), (45, 64, 69, 72), (38, 62, 65, 69), (43, 62, 67, 71),  # C Am Dm G
          (41, 65, 69, 72), (48, 64, 67, 72), (43, 62, 67, 71), (45, 64, 69, 72),  # F C G Am
          (41, 65, 69, 72), (48, 64, 67, 72), (43, 62, 67, 71), (48, 64, 67, 72))  # F C G C
# (midi note, beats) per bar: it climbs for three phrases and comes home on the fourth
MELODY = (((76, 2), (79, 1)), ((81, 2), (84, 1)), ((84, 1), (81, 1), (77, 1)), ((79, 3),),
          ((76, 2), (79, 1)), ((81, 1), (79, 1), (76, 1)), ((77, 2), (74, 1)), ((74, 2), (79, 1)),
          ((81, 2), (84, 1)), ((88, 2), (84, 1)), ((86, 1), (83, 1), (79, 1)), ((81, 2), (76, 1)),
          ((77, 1), (81, 1), (84, 1)), ((76, 1), (79, 1), (84, 1)), ((83, 1), (81, 1), (79, 1)), ((84, 3),))
MUSIC_BOX = ((1.0, 1.0), (2.0, 0.28), (4.02, 0.2), (6.85, 0.07), (10.2, 0.03))
CELESTA = ((1.0, 1.0), (2.0, 0.1), (4.0, 0.42), (8.0, 0.1))
HARP = ((1.0, 1.0), (2.0, 0.42), (3.0, 0.14), (4.0, 0.05))
PLUCK = ((1.0, 1.0), (2.0, 0.34), (3.0, 0.16))


def _freq(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def _tone(midi: float, seconds: float, decay: float, partials: tuple[tuple[float, float], ...], attack: float = 0.002) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = _freq(midi)
    out = np.zeros(n)
    for ratio, amp in partials:
        if f * ratio < SR * 0.45:  # high partials die first: that is what makes it a struck thing
            out += amp * np.sin(2 * np.pi * f * ratio * t) * np.exp(-t * ratio ** 0.5 / decay)
    return out * np.minimum(1.0, t / attack)


def _pad(midi: tuple[float, ...], seconds: float, rng: np.random.Generator, bright: float) -> np.ndarray:
    """A soft sustained chord that swells and fades over its length, each voice breathing a little on its own."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for m in midi:
        f = _freq(m)
        for detune in (-0.0025, 0.0025):
            ph = rng.uniform(0, 6.28)
            vib = 0.0016 * np.sin(2 * np.pi * rng.uniform(3.6, 5.0) * t + ph)
            wave = np.sin(2 * np.pi * f * (1 + detune) * t * (1 + vib) + ph)
            wave += bright * 0.35 * np.sin(4 * np.pi * f * (1 + detune) * t + ph)
            out += wave
    fade = np.minimum(1.0, t / (seconds * 0.35)) * np.minimum(1.0, (seconds - t) / (seconds * 0.4))
    return out * fade / max(1, len(midi))


def _place(buf: np.ndarray, x: np.ndarray, at: float, gain: float, pan: float) -> None:
    s = max(0, int(at * SR))
    if s >= buf.shape[0]:
        return
    e = min(buf.shape[0], s + len(x))
    left, right = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    buf[s:e, 0] += x[: e - s] * gain * left
    buf[s:e, 1] += x[: e - s] * gain * right


def _hall(dry: np.ndarray, rng: np.random.Generator, seconds: float, wet: float) -> np.ndarray:
    """A big soft night: an exponentially fading noise tail, one per ear, so the notes bloom and overlap."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = dry.copy()
    size = dry.shape[0] + n
    for ch in range(2):
        tail = rng.standard_normal(n) * np.exp(-t * 6.9 / seconds)
        kernel = np.convolve(tail, np.ones(14) / 14.0, mode="same")
        kernel /= np.sqrt(np.sum(kernel ** 2)) + 1e-9
        spec = np.fft.rfft(dry[:, ch], size) * np.fft.rfft(kernel, size)
        out[:, ch] += wet * np.fft.irfft(spec, size)[: dry.shape[0]]
    return out


def _one_pass(mood: str, rng: np.random.Generator) -> np.ndarray:
    """One time through the sixteen bars."""
    total = 16 * BAR
    buf = np.zeros((int((total + 4.0) * SR), 2))
    for bar in range(16):
        t0 = bar * BAR
        chord = CHORDS[bar]
        root, a, b, c = chord
        if mood != "curious":  # the tune itself
            at = t0
            for note, beats in MELODY[bar]:
                human = rng.uniform(-0.008, 0.008)
                gain = 0.26 if mood == "lullaby_soft" else 0.25
                _place(buf, _tone(note, beats * BEAT + 2.6, 1.05, MUSIC_BOX), at + human, gain * rng.uniform(0.9, 1.05), rng.uniform(-0.12, 0.12))
                if mood in ("lullaby", "lullaby_grand"):
                    _place(buf, _tone(note + 12, beats * BEAT + 1.8, 0.7, CELESTA), at + human + 0.004, 0.07, rng.uniform(-0.3, 0.3))
                at += beats * BEAT
        if mood == "curious":  # plucks on tiptoe: root, then two chord tones, short and dry
            for i, m in enumerate((root + 12, a, b)):
                _place(buf, _tone(m, 0.5, 0.11, PLUCK), t0 + i * BEAT, 0.3 if i == 0 else 0.22, -0.25 + 0.25 * i)
            if bar % 2:
                _place(buf, _tone(c + 12, 0.6, 0.16, MUSIC_BOX), t0 + 2.5 * BEAT, 0.06, 0.3)
            continue
        if mood == "lullaby_soft":  # just the first note of each bar under it
            _place(buf, _tone(root + 24, BAR + 2.0, 0.9, HARP), t0, 0.11, -0.2)
            _place(buf, _pad((root + 12, a - 12, b - 12), BAR + 1.4, rng, 0.0), t0 - 0.2 if bar else 0.0, 0.042, 0.0)
            continue
        for i, m in enumerate((root + 12, a, b)):  # the harp's waltz
            _place(buf, _tone(m, BAR + 1.4, 0.75, HARP), t0 + i * BEAT, 0.17 if i == 0 else 0.11, -0.35 + 0.35 * i)
        _place(buf, _pad((root + 12, a, b, c), BAR + 1.6, rng, 0.4), t0 - 0.25 if bar else 0.0, 0.085 if mood == "lullaby" else 0.13, 0.0)
        if mood == "lullaby_grand":
            _place(buf, _pad((root, root + 12), BAR + 1.6, rng, 0.8), t0 - 0.25 if bar else 0.0, 0.14, 0.0)
            if bar % 4 == 0:
                _place(buf, _tone(root + 36, 5.0, 1.8, ((1.0, 1.0), (2.76, 0.4), (5.4, 0.18))), t0, 0.1, 0.0)
                for i, m in enumerate((a + 12, b + 12, c + 12, a + 24, b + 24, c + 24)):  # a harp sweeps up to the phrase
                    _place(buf, _tone(m, 2.2, 0.6, HARP), t0 - 0.5 + i * 0.075, 0.06 + 0.012 * i, -0.5 + 0.2 * i)
    return buf


def track(seconds: float, mood: str = "lullaby", seed: int = 0) -> np.ndarray:
    """*seconds* of the lullaby in stereo, repeating as long as it must. Levels are the library music's, so it mixes the same."""
    rng = np.random.default_rng(abs(hash_mood(mood)) + seed)
    one = _one_pass(mood, rng)
    wet = 0.0 if mood == "curious" else 0.24
    tail = 0.5 if mood == "curious" else 2.8
    one = _hall(one, rng, tail, wet if wet else 0.08)
    period = int(16 * BAR * SR)
    n = int((seconds + 1.0) * SR)
    out = np.zeros((n, 2))
    at = 0
    while at < n:  # the ring of each pass overlaps the next, like the music box going round
        e = min(n, at + one.shape[0])
        out[at:e] += one[: e - at]
        at += period
    peak = float(np.abs(out).max()) or 1.0
    return (out / peak * 0.7).astype(np.float32)[: int(seconds * SR)]


def hash_mood(mood: str) -> int:
    """A stable number per mood (Python's own ``hash`` changes between runs, and the film must not)."""
    return sum((i + 1) * ord(c) for i, c in enumerate(mood))


__all__ = ["MOODS", "track"]
