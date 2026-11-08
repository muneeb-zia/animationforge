"""Original drift music in the Eurobeat style (numpy): fast, minor, four on the floor, a supersaw hook, and a drop on the first slide.

The style is the ingredients every track in the genre shares: about 155 BPM, an off-beat octave bass, off-beat synth stabs, a running
arpeggio and a chord loop in a minor key. The melody below was written for this project, and no song is sampled or quoted. A style
is free to use, but a song is not, which is why this is not simply a track from the show.

The arrangement follows the film: the drop lands on the moment the car first breaks loose, and the last corner lifts the key.
"""

from __future__ import annotations

import numpy as np

SR = 44100
BPM = 156.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT
A4 = 440.0
# Am: F  G  Em  Am, one chord a bar. As semitones from A4.
CHORDS = ((-4, 0, 3), (-2, 2, 5), (-5, -2, 2), (-12, -5, 0))
ROOTS = (-16, -14, -17, -12)
# the hook, in eighth notes of an 8-bar phrase: (eighth, semitones from A4, length in eighths)
HOOK = ((0, 3, 2), (2, 7, 2), (4, 8, 1), (5, 7, 1), (6, 3, 2),
        (8, 5, 2), (10, 7, 1), (11, 10, 2), (13, 8, 1), (14, 7, 1), (15, 5, 1),
        (16, 2, 2), (18, 7, 2), (20, 10, 2), (22, 7, 1), (23, 3, 1),
        (24, 12, 3), (27, 10, 1), (28, 7, 2), (30, 3, 1), (31, 5, 1),
        (32, 3, 1), (33, 7, 1), (34, 8, 2), (36, 12, 2), (38, 10, 2),
        (40, 14, 2), (42, 10, 1), (43, 8, 2), (45, 7, 1), (46, 5, 1), (47, 7, 1),
        (48, 10, 2), (50, 14, 2), (52, 12, 1), (53, 10, 1), (54, 7, 2),
        (56, 12, 3), (59, 15, 1), (60, 12, 4))


def _hz(semi: float) -> float:
    return A4 * 2 ** (semi / 12)


def _saw(phase: np.ndarray) -> np.ndarray:
    return 2 * (phase % 1.0) - 1


def _supersaw(freq, n: int, rng: np.random.Generator, voices: int = 7, spread: float = 0.012) -> tuple[np.ndarray, np.ndarray]:
    """Detuned saws, spread across the stereo field: the wall of sound the genre is built on."""
    left, right = np.zeros(n), np.zeros(n)
    f = np.full(n, freq) if np.isscalar(freq) else freq
    inc = np.cumsum(f) / SR
    for v in range(voices):
        d = (v - (voices - 1) / 2) / ((voices - 1) / 2)
        wave = _saw(inc * (1 + spread * d) + rng.random())
        pan = 0.5 + 0.45 * d
        left += wave * np.sqrt(1 - pan)
        right += wave * np.sqrt(pan)
    return left / voices, right / voices


def _lp(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    n = x.shape[0]
    f = np.fft.rfftfreq(n, 1 / SR)
    g = 1 / np.sqrt(1 + (f / hz) ** (2 * order))
    return np.fft.irfft(np.fft.rfft(x, axis=0) * (g[:, None] if x.ndim == 2 else g), n=n, axis=0)


def _hp(x: np.ndarray, hz: float) -> np.ndarray:
    n = x.shape[0]
    f = np.fft.rfftfreq(n, 1 / SR)
    g = 1 - 1 / np.sqrt(1 + (f / hz) ** 4)
    return np.fft.irfft(np.fft.rfft(x, axis=0) * (g[:, None] if x.ndim == 2 else g), n=n, axis=0)


def _add(out: np.ndarray, s: int, x: np.ndarray) -> None:
    if s >= len(out) or s + len(x) <= 0:
        return
    a = max(0, -s)
    e = min(len(out), s + len(x))
    out[max(0, s):e] += x[a: a + e - max(0, s)]


def _kick(rng) -> np.ndarray:
    n = int(0.28 * SR)
    t = np.arange(n) / SR
    f = 46 + 150 * np.exp(-t / 0.028)
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.11) * np.minimum(1, t / 0.001)
            + 0.5 * rng.standard_normal(n) * np.exp(-t / 0.0022))


def _snare(rng, level: float = 1.0) -> np.ndarray:
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * 205 * t) * np.exp(-t / 0.05) * 0.7
    return (body + _hp(rng.standard_normal(n), 1500.0) * np.exp(-t / 0.07)) * level


def _hat(rng, decay: float) -> np.ndarray:
    n = int(max(0.03, decay * 4) * SR)
    t = np.arange(n) / SR
    return _hp(rng.standard_normal(n), 7000.0) * np.exp(-t / decay)


def _hit(root: float, rng) -> tuple[np.ndarray, np.ndarray]:
    """The orchestra stab that marks a new section: a big minor chord, gone fast."""
    n = int(0.75 * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for semi in (0, 7, 12, 15, 19, 24):
        f = _hz(root + semi)
        out += sum(np.sin(2 * np.pi * f * h * t + rng.random() * 6) / h for h in range(1, 7))
    env = np.minimum(1, t / 0.004) * np.exp(-t / 0.2)
    return out * env, out * env * 0.95


def _hall(x: np.ndarray, seconds: float, rng) -> np.ndarray:
    n = x.shape[0]
    size = n + int(seconds * SR)
    m = int(seconds * SR)
    tail = rng.standard_normal((m, 2)) * np.exp(-np.arange(m)[:, None] / SR / (seconds / 5))
    tail = _lp(_hp(tail, 400.0), 7000.0)
    tail /= np.sqrt((tail ** 2).sum(axis=0)).mean()
    wet = np.fft.irfft(np.fft.rfft(x, size, axis=0) * np.fft.rfft(tail, size, axis=0), n=size, axis=0)
    return wet[:n]


def _hush(out: np.ndarray, start: float, end: float, rng: np.random.Generator) -> None:
    """The score holds its breath from *start* to *end*: it thins to a dull pulse, then a rising roll and sweep lands on *end*."""
    n = out.shape[0]
    s0, s1 = int(start * SR), min(n, int(end * SR))
    if s1 <= s0:
        return
    dull = _lp(out, 240.0)
    t = np.arange(n) / SR
    k = np.clip((t - start) / 0.5, 0, 1) * np.clip((end - t) / 0.05, 0, 1)
    k = k[:, None]
    out[:] = out * (1 - k) + dull * k * 0.42
    length = s1 - s0
    u = np.arange(length) / length
    sweep = _hp(rng.standard_normal((length, 2)), 1600.0)
    rise = u ** 3.2
    out[s0:s1] += sweep * rise[:, None] * 0.16
    roll_from = max(start, end - 2 * BAR)
    at = roll_from
    snare = _snare(rng)
    while at < end - 1e-3:  # a roll that closes up towards the hit
        p = (at - roll_from) / max(end - roll_from, 1e-3)
        _add(out, int(at * SR), np.stack([snare, snare], axis=1) * (0.05 + 0.28 * p ** 2))
        at += BEAT / (1 if p < 0.5 else (2 if p < 0.8 else 4))


def track(duration: float, drop_at: float, lift_at: float | None = None, seed: int = 0, *, hit_at: float | None = None, hush: tuple[float, float] | None = None) -> np.ndarray:
    """Stereo music for a *duration*-second shot, with its drop at film time *drop_at* and a key change at *lift_at*. *hit_at*: lands an orchestra hit there and lifts the key from it,
    lining the bars up so the song's own downbeat falls on it. *hush*: the score holds its breath between these two times."""
    if hit_at is not None:  # slide the song so a bar line falls on the hit; the first drop moves by less than a bar
        bars = round((hit_at - drop_at) / BAR)
        drop_at = hit_at - bars * BAR
        if drop_at < 0:
            drop_at += BAR * int(np.ceil(-drop_at / BAR))
        lift_at = hit_at
    rng = np.random.default_rng(seed + 77)
    lead_bars = int(np.ceil(max(drop_at, BAR) / BAR))
    offset = lead_bars * BAR - drop_at  # how far into the song the film starts
    total_bars = int(np.ceil((duration + offset) / BAR)) + 2
    n = int(total_bars * BAR * SR)
    kick, drums, bass = np.zeros(n), np.zeros((n, 2)), np.zeros(n)
    stabs, arp, hits = np.zeros((n, 2)), np.zeros((n, 2)), np.zeros((n, 2))
    lift_bar = int(np.ceil((lift_at + offset) / BAR)) if lift_at is not None else total_bars + 1
    k, hat_c, hat_o, sn = _kick(rng), _hat(rng, 0.018), _hat(rng, 0.07), _snare(rng)
    lead_f, lead_gate = np.full(n, _hz(3)), np.zeros(n)

    for bar in range(total_bars):
        start = bar * BAR
        chord_i = (bar - lead_bars) % 4
        key = 2 if bar >= lift_bar else 0
        chord = [c + key for c in CHORDS[chord_i]]
        root = ROOTS[chord_i] + key
        full = bar >= lead_bars
        final_intro_bar = bar == lead_bars - 1

        for b in range(4):
            at = start + b * BEAT
            if full:
                _add(kick, int(at * SR), k)
                if b in (1, 3):
                    _add(drums, int(at * SR), np.stack([sn, sn], axis=1) * 0.5)
            elif bar >= lead_bars - 2:
                _add(kick, int(at * SR), k * 0.7)
            for s in range(4):
                when = int((at + s * BEAT / 4) * SR)
                h = hat_o if s == 2 else hat_c
                gain = (0.3 if s == 2 else 0.12) * (1.0 if full else 0.5)
                _add(drums, when, np.stack([h * gain * 0.9, h * gain * 1.1], axis=1))

        if final_intro_bar:  # the roll that says something is coming
            steps = [0, 1, 2, 3] + [4 + i * 0.5 for i in range(4)] + [6 + i * 0.25 for i in range(8)]
            for i, st in enumerate(steps):
                level = 0.14 + 0.5 * i / len(steps)
                _add(drums, int((start + st * BEAT / 2) * SR), np.stack([sn, sn], axis=1) * level)
            m = int(BAR * SR)
            t = np.arange(m) / m
            rise = _hp(rng.standard_normal((m, 2)), 2000.0) * (t ** 2.2)[:, None] * 0.22
            _add(drums, int(start * SR), rise)

        for e in range(8):  # eighths
            at = start + e * BEAT / 2
            if full or bar >= lead_bars - 2:
                d = int(BEAT / 2 * 0.86 * SR)
                f = _hz(root + (12 if e % 2 else 0))
                ph = np.cumsum(np.full(d, f)) / SR
                tone = (_saw(ph) + 0.55 * np.sign(np.sin(2 * np.pi * ph))) * np.exp(-np.arange(d) / SR / 0.14)
                _add(bass, int(at * SR), tone * (0.8 if e % 2 else 1.0) * (1.0 if full else 0.6))
            if full and e % 2:  # off-beat stabs
                d = int(BEAT / 2 * 0.72 * SR)
                env = np.minimum(1, np.arange(d) / SR / 0.003) * np.exp(-np.arange(d) / SR / 0.09)
                left, right = np.zeros(d), np.zeros(d)
                for note in chord:
                    a, b_ = _supersaw(_hz(note + 12), d, rng, voices=5)
                    left, right = left + a, right + b_
                _add(stabs, int(at * SR), np.stack([left * env, right * env], axis=1))

        for s in range(16):  # the running arpeggio
            at = start + s * BEAT / 4
            pattern = (0, 1, 2, 3, 2, 1)[s % 6]
            note = (chord + [chord[0] + 12])[pattern] + 12
            d = int(BEAT / 4 * 0.9 * SR)
            f = _hz(note)
            ph = np.cumsum(np.full(d, f)) / SR
            wave = _saw(ph) * np.exp(-np.arange(d) / SR / 0.055) * np.minimum(1, np.arange(d) / SR / 0.001)
            level = (0.6 if full else 0.25 + 0.5 * (bar / max(1, lead_bars)))
            _add(arp, int(at * SR), np.stack([wave * (0.6 if s % 2 else 1.0), wave * (1.0 if s % 2 else 0.6)], axis=1) * level)

        if full and (bar - lead_bars) % 8 == 0:
            a, b_ = _hit(root, rng)
            _add(hits, int(start * SR), np.stack([a, b_], axis=1))
        if full:  # the hook, written note by note into one continuous lead so it glides between notes
            phrase_bar = (bar - lead_bars) % 8
            for eighth, semi, length in HOOK:
                if eighth // 8 != phrase_bar:
                    continue
                at = start + (eighth % 8) * BEAT / 2
                s0, s1 = int(at * SR), int((at + length * BEAT / 2 * 0.92) * SR)
                s0, s1 = min(s0, n), min(s1, n)
                lead_f[s0:] = _hz(semi + key)
                lead_gate[s0:s1] = 1.0

    k_ = int(0.012 * SR)
    lead_f = np.convolve(lead_f, np.ones(k_) / k_, "same")  # a short glide
    t_all = np.arange(n) / SR
    lead_f = lead_f * (1 + 0.006 * np.sin(2 * np.pi * 5.6 * t_all))
    atk = int(0.006 * SR)
    lead_gate = np.convolve(lead_gate, np.ones(atk) / atk, "same")
    ll, lr = _supersaw(lead_f, n, rng, voices=9, spread=0.016)
    lead = np.stack([ll, lr], axis=1) * lead_gate[:, None]

    # filter sweep opens across the intro into the drop
    drop = int(lead_bars * BAR * SR)
    arp = _lp(arp, 6500.0)
    bass = _lp(bass, 1100.0, order=3)
    stabs = _lp(_hp(stabs, 280.0), 8000.0)
    lead = _lp(_hp(lead, 320.0), 9500.0)
    pump_k = np.exp(-np.arange(int(BEAT * SR)) / SR / 0.11)
    pump = np.ones(n)
    for bar in range(lead_bars, total_bars):
        for b in range(4):
            s = int((bar * BAR + b * BEAT) * SR)
            e = min(n, s + len(pump_k))
            pump[s:e] = 1 - 0.62 * pump_k[: e - s]
    pump = pump[:, None]
    send = 0.34 * lead + 0.16 * stabs + 0.14 * arp + 0.1 * drums
    wet = _hall(send, 1.6, rng)
    delay = int(BEAT * 0.75 * SR)
    echo = np.zeros((n, 2))
    echo[delay:] = lead[:-delay] * 0.22
    echo[:, 0], echo[:, 1] = echo[:, 0] * 0.4, echo[:, 1] * 1.0
    mix = (0.92 * kick[:, None] + 0.5 * bass[:, None] * pump + 0.3 * stabs * pump + 0.3 * arp * pump + 0.6 * drums +
           0.5 * lead * pump + echo * pump + 0.34 * hits * pump + 0.55 * wet)
    intro = np.ones(n)
    intro[:drop] = 0.74
    mix = mix * intro[:, None]
    mix = np.tanh(mix * 1.15)
    start = int(offset * SR)
    length = int(duration * SR)
    out = mix[start:start + length].copy()
    if hush is not None:
        _hush(out, hush[0], hush[1], rng)
    if hit_at is not None:
        a, b_ = _hit(ROOTS[0] + 14, rng)
        big = np.stack([a, b_], axis=1)
        _add(out, int(hit_at * SR), big * (0.75 / max(float(np.abs(big).max()), 1e-9)))
        _add(out, int(hit_at * SR), np.stack([_kick(rng), _kick(rng)], axis=1) * 0.9)
        out = np.tanh(out)  # the hit leans on the mix: it must not turn the rest of the song down
    tail = min(int(0.6 * SR), length)
    out[-tail:] *= np.linspace(1, 0, tail)[:, None]
    return (out * (0.92 / max(float(np.abs(out).max()), 1e-9))).astype(np.float32)


__all__ = ["BPM", "track"]
