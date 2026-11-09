"""Heavy sounds for documentaries, synthesised (pure numpy): blasts, rumbles, machinery, electricity, water. Nothing downloaded, nothing to license."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

TAGS = ("deep_boom", "rumble", "glass_burst", "riser", "sub_hit", "wind_gust", "page_tick", "whoosh_fire",
        "whoosh_cut", "impact_cine", "braam", "boom_far", "suck_in", "tick", "ratchet", "gear_grind", "clank", "drill", "rock_crack",
        "zap", "sparks", "morse", "hum", "sonar", "bubbles", "sea_swell", "heartbeat", "drone", "wave_crash", "solar_roar", "static", "pen_scratch", "wind_howl")


def _band(x: np.ndarray, sr: int, low: float, high: float) -> np.ndarray:
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    spec[(freqs < low) | (freqs > high)] = 0.0
    return np.fft.irfft(spec, len(x))


def _peak(x: np.ndarray) -> np.ndarray:
    """New effects are made to peak at 1, so a cue's gain says how loud it is."""
    return x / max(1e-9, float(np.abs(x).max()))


def _sweep(raw: np.ndarray, sr: int, f0: float, f1: float, steps: int = 16, q: float = 2.2) -> np.ndarray:
    """Noise heard through a filter that glides from *f0* to *f1*."""
    out = np.zeros_like(raw)
    for k in range(steps):
        a, b = int(k / steps * len(raw)), int((k + 1) / steps * len(raw))
        f = f0 * (f1 / f0) ** (k / max(1, steps - 1))
        out[a:b] = _band(raw, sr, f, f * q)[a:b]
    return out


def _partials(t: np.ndarray, freqs: Sequence[float], decays: Sequence[float], levels: Sequence[float]) -> np.ndarray:
    """Struck metal: tones that do not line up as harmonics, each dying at its own rate."""
    out = np.zeros_like(t)
    for f, d, a in zip(freqs, decays, levels, strict=True):
        out += a * np.sin(2 * np.pi * f * t) * np.exp(-t / d)
    return out


def _new(tag: str, rng: np.random.Generator, sr: int) -> np.ndarray:
    def noise(seconds: float) -> np.ndarray:
        return rng.normal(0.0, 1.0, int(seconds * sr))

    def clock(seconds: float) -> np.ndarray:
        return np.arange(int(seconds * sr)) / sr

    def fm(t: np.ndarray, hz: np.ndarray) -> np.ndarray:
        return np.sin(2 * np.pi * np.cumsum(hz) / sr) * np.minimum(1.0, t / 0.003)

    def scatter(seconds: float, per_second: float, make: object) -> np.ndarray:
        out = np.zeros(int(seconds * sr))
        when = 0.0
        while True:
            when += float(rng.exponential(1.0 / per_second))
            if when >= seconds:
                return out
            piece = make()  # type: ignore[operator]
            at = int(when * sr)
            n = min(len(piece), len(out) - at)
            out[at:at + n] += piece[:n]

    if tag == "whoosh_cut":
        t = clock(0.46)
        return _sweep(noise(0.46), sr, 260, 4200, 14) * np.sin(np.pi * t / 0.46) ** 2.2
    if tag == "impact_cine":
        t = clock(3.6)
        sub = fm(t, 26 + 58 * np.exp(-t / 0.1)) * np.exp(-t / 1.0)
        crack = _band(noise(3.6), sr, 700, 9000) * 0.7 * np.exp(-t / 0.028)
        ring = _partials(t, (183.0, 287.0, 441.0, 719.0, 1117.0, 1693.0), (1.1, 0.8, 0.55, 0.32, 0.2, 0.12), (0.5, 0.42, 0.3, 0.22, 0.14, 0.09))
        tail = _band(noise(3.6), sr, 180, 2200) * 0.4 * np.minimum(1.0, t / 0.03) * np.exp(-t / 0.85)
        return sub * 2.2 + crack + ring * 0.7 + tail
    if tag == "braam":
        t = clock(4.4)
        roots = (49.0, 73.6, 98.3)
        bright = 2.0 + 13.0 * np.minimum(1.0, t / 0.9)
        out = np.zeros_like(t)
        for f in roots:
            wob = 1.0 + 0.0024 * np.sin(2 * np.pi * 5.1 * t + f)
            phase = 2 * np.pi * np.cumsum(f * wob) / sr
            for n in range(1, 18):
                out += np.sin(phase * n) / n * np.clip(bright - n + 1.0, 0.0, 1.0)
        env = np.minimum(1.0, t / 0.09) * np.minimum(1.0, (4.4 - t) / 1.7) ** 1.4
        return np.tanh(out * 0.55) * env
    if tag == "boom_far":
        t = clock(5.0)
        dull = _band(noise(5.0), sr, 16, 110) * np.minimum(1.0, t / 0.05) * np.exp(-t / 0.9)
        low = fm(t, 21 + 26 * np.exp(-t / 0.22)) * np.exp(-t / 0.8)
        out = dull * 1.5 + low
        for delay, level in ((0.62, 0.34), (1.45, 0.16), (2.5, 0.07)):
            k = int(delay * sr)
            out[k:] += out[:-k] * level
        return out
    if tag == "suck_in":
        t = clock(1.2)
        return _band(noise(1.2), sr, 500, 7000) * (t / 1.2) ** 3.4 * np.minimum(1.0, (1.2 - t) / 0.012)
    if tag == "tick":
        t = clock(0.05)
        return _band(noise(0.05), sr, 1500, 7000) * np.exp(-t / 0.0035)
    if tag == "ratchet":
        t = clock(2.2)
        out = np.zeros_like(t)
        for k in np.arange(0.0, 2.1, 1 / 13):
            at = int(k * sr)
            n = int(0.05 * sr)
            tt = np.arange(n) / sr
            hit = _partials(tt, (2300.0, 3400.0, 5100.0), (0.012, 0.009, 0.006), (1.0, 0.7, 0.4)) * float(rng.uniform(0.5, 1.0))
            out[at:at + n] += hit[: len(out) - at]
        return out
    if tag == "gear_grind":
        t = clock(6.0)
        drive = _band(noise(6.0), sr, 35, 220) * (0.7 + 0.3 * np.sin(2 * np.pi * 2.3 * t))
        teeth = np.zeros_like(t)
        for k in np.arange(0.0, 5.9, 1 / 11):
            at = int(k * sr)
            n = int(0.09 * sr)
            tt = np.arange(n) / sr
            hit = _partials(tt, (760.0, 1310.0, 2040.0, 3100.0), (0.045, 0.03, 0.018, 0.012), (1.0, 0.8, 0.5, 0.3)) * float(rng.uniform(0.35, 0.9))
            teeth[at:at + n] += hit[: len(teeth) - at]
        return (drive * 0.9 + teeth) * np.minimum(1.0, t / 0.2) * np.minimum(1.0, (6.0 - t) / 0.4)
    if tag == "clank":
        t = clock(1.5)
        return _partials(t, (392.0, 655.0, 1120.0, 1860.0, 2700.0), (0.5, 0.34, 0.2, 0.11, 0.07), (1.0, 0.8, 0.55, 0.35, 0.2)) + _band(noise(1.5), sr, 1000, 8000) * 0.4 * np.exp(-t / 0.006)
    if tag == "drill":
        t = clock(7.0)
        wob = 1.0 + 0.015 * np.sin(2 * np.pi * 1.3 * t)
        phase = 2 * np.pi * np.cumsum(38.0 * wob) / sr
        motor = sum(np.sin(phase * n) / n ** 0.8 for n in range(1, 11))
        grind = _band(noise(7.0), sr, 220, 2600) * (0.6 + 0.4 * np.sign(np.sin(2 * np.pi * 19.0 * t)))
        return (motor * 0.5 + grind * 0.75) * np.minimum(1.0, t / 0.5) * np.minimum(1.0, (7.0 - t) / 0.5)
    if tag == "rock_crack":
        t = clock(2.0)
        out = _band(noise(2.0), sr, 28, 150) * 0.8 * np.exp(-t / 0.5)
        for at_s in rng.uniform(0.0, 0.7, 9):
            at, n = int(at_s * sr), int(0.04 * sr)
            tt = np.arange(n) / sr
            out[at:at + n] += _band(noise(0.04), sr, 500, 5000)[:n] * np.exp(-tt / 0.008) * float(rng.uniform(0.6, 1.3))
        return out
    if tag == "zap":
        t = clock(1.3)
        gate = (rng.random(int(1.3 * 240) + 2)[(t * 240).astype(int)] > 0.42).astype(float)
        gate = np.convolve(gate, np.ones(int(0.0015 * sr)) / int(0.0015 * sr), "same")  # a hard gate clicks
        arc = _band(noise(1.3), sr, 900, 11000) * gate
        hum = np.tanh(2.5 * np.sin(2 * np.pi * 120.0 * t)) * 0.3
        return (arc + hum) * np.minimum(1.0, t / 0.01) * np.minimum(1.0, (1.3 - t) / 0.2)

    def click() -> np.ndarray:
        n = int(rng.uniform(0.004, 0.02) * sr)
        return _band(rng.normal(0.0, 1.0, n), sr, 1800, 12000) * np.exp(-np.arange(n) / sr / 0.004) * float(rng.uniform(0.3, 1.0))

    if tag == "sparks":
        t = clock(3.6)
        return scatter(3.6, 55.0, click) * np.minimum(1.0, (3.6 - t) / 0.8)
    if tag == "morse":
        t = clock(3.2)
        out = np.zeros_like(t)
        when = 0.0
        for length in (0.1, 0.1, 0.1, 0.3, 0.3, 0.3, 0.1, 0.1, 0.1):  # S O S: telegraph sounders click down and clack up
            for moment, pitch in ((when, 1.0), (when + length, 0.72)):
                at, n = int(moment * sr), int(0.05 * sr)
                tt = np.arange(n) / sr
                hit = _partials(tt, (1600.0 * pitch, 2500.0 * pitch, 3900.0 * pitch), (0.012, 0.008, 0.005), (1.0, 0.6, 0.3))
                out[at:at + n] += hit[: len(out) - at]
            when += length + 0.1
        return out
    if tag == "hum":
        t = clock(6.0)
        out = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((60.0, 1.0), (120.0, 0.7), (180.0, 0.4), (240.0, 0.2)))
        return out * (0.85 + 0.15 * np.sin(2 * np.pi * 0.7 * t)) * np.minimum(1.0, t / 0.3) * np.minimum(1.0, (6.0 - t) / 0.4)
    if tag == "sonar":
        t = clock(3.0)
        ping = np.sin(2 * np.pi * 1180.0 * t) * np.minimum(1.0, t / 0.004) * np.exp(-t / 0.42)
        out = ping.copy()
        for delay, level in ((0.7, 0.3), (1.5, 0.13)):
            k = int(delay * sr)
            out[k:] += ping[:-k] * level
        return out
    if tag == "bubbles":
        def bubble() -> np.ndarray:
            n = int(rng.uniform(0.03, 0.1) * sr)
            tt = np.arange(n) / sr
            f = rng.uniform(280, 700)
            return np.sin(2 * np.pi * np.cumsum(f * (1 + 7 * tt)) / sr) * np.sin(np.pi * tt / tt[-1]) ** 2 * float(rng.uniform(0.3, 1.0))
        t = clock(3.4)
        return scatter(3.4, 16.0, bubble) * np.minimum(1.0, (3.4 - t) / 0.7)
    if tag == "sea_swell":
        t = clock(7.5)
        return _band(noise(7.5), sr, 90, 1700) * (0.3 + 0.7 * np.sin(np.pi * t / 3.2) ** 2) * np.minimum(1.0, t / 0.8) * np.minimum(1.0, (7.5 - t) / 1.2)
    if tag == "heartbeat":
        t = clock(1.7)
        out = np.zeros_like(t)
        for at_s, level in ((0.0, 1.0), (0.32, 0.72)):
            at = int(at_s * sr)
            tt = t[: len(t) - at]
            out[at:] += np.sin(2 * np.pi * np.cumsum(46 + 28 * np.exp(-tt / 0.03)) / sr) * np.minimum(1.0, tt / 0.004) * np.exp(-tt / 0.1) * level
        return out
    if tag == "drone":
        t = clock(7.9)
        out = sum(np.sin(2 * np.pi * f * t + p) * a for f, a, p in ((55.0, 1.0, 0.0), (55.7, 0.85, 1.0), (82.6, 0.5, 2.0), (110.9, 0.35, 0.4), (164.6, 0.14, 1.6)))
        air = _band(noise(7.9), sr, 300, 1500) * 0.1 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.23 * t))
        return (out + air) * np.minimum(1.0, t / 1.6) * np.minimum(1.0, (7.9 - t) / 1.8)
    if tag == "wave_crash":
        t = clock(5.5)
        roar = _band(noise(5.5), sr, 60, 5000) * np.minimum(1.0, t / 2.6) ** 2.2 * np.minimum(1.0, (5.5 - t) / 2.0)
        fizz = _band(noise(5.5), sr, 2500, 11000) * 0.5 * np.clip((t - 2.4) / 0.4, 0.0, 1.0) * np.exp(-np.clip(t - 2.4, 0.0, None) / 1.1)
        return roar + fizz
    if tag == "solar_roar":
        t = clock(7.5)
        body = _band(noise(7.5), sr, 28, 320) * (0.65 + 0.35 * np.sin(2 * np.pi * 0.4 * t))
        tone = sum(np.sin(2 * np.pi * f * t) * a for f, a in ((41.0, 0.55), (61.7, 0.35), (92.4, 0.2)))
        return (body * 1.3 + tone) * np.minimum(1.0, t / 1.0) * np.minimum(1.0, (7.5 - t) / 1.4)
    if tag == "static":
        t = clock(2.0)
        gate = 0.25 + 0.75 * (rng.random(len(t) // 700 + 1)[(t * 22).astype(int)] > 0.4)
        return _band(noise(2.0), sr, 700, 8000) * gate * np.minimum(1.0, (2.0 - t) / 0.2)
    if tag == "pen_scratch":
        t = clock(2.2)
        return _band(noise(2.2), sr, 1600, 7500) * (0.5 + 0.5 * np.abs(np.sin(2 * np.pi * 7.0 * t))) * np.minimum(1.0, t / 0.05) * np.minimum(1.0, (2.2 - t) / 0.2)
    t = clock(7.0)  # wind_howl: a gale finding the gaps
    howl = _sweep(noise(7.0), sr, 240, 720, 24, q=1.25) + _sweep(noise(7.0), sr, 620, 300, 24, q=1.3)
    return howl * (0.45 + 0.55 * np.sin(np.pi * t / 3.5) ** 2) * np.minimum(1.0, t / 1.0) * np.minimum(1.0, (7.0 - t) / 1.2)


FIRST_NEW = TAGS.index("whoosh_cut")


def make(tag: str, rng: np.random.Generator) -> np.ndarray:
    """One effect, mono."""
    from services.audio.shorts_audio import SR as sr

    if TAGS.index(tag) >= FIRST_NEW:
        return _peak(_new(tag, rng, sr))

    def noise(seconds: float) -> np.ndarray:
        return rng.normal(0.0, 1.0, int(seconds * sr))

    def clock(seconds: float) -> np.ndarray:
        return np.arange(int(seconds * sr)) / sr

    if tag == "deep_boom":
        t = clock(7.0)
        body = _band(noise(7.0), sr, 18, 150) * 3.2 * np.minimum(1.0, t / 0.012) * np.exp(-t / 1.7)
        sweep = np.sin(2 * np.pi * np.cumsum(24 + 46 * np.exp(-t / 0.8)) / sr) * np.exp(-t / 2.3)
        crack = _band(noise(7.0), sr, 900, 7000) * 0.9 * np.exp(-t / 0.05)
        tail = _band(noise(7.0), sr, 200, 900) * 0.25 * np.minimum(1.0, t / 0.2) * np.exp(-t / 1.4)
        return body + sweep * 1.4 + crack + tail
    if tag == "rumble":
        t = clock(6.0)
        return _band(noise(6.0), sr, 18, 95) * np.sin(np.pi * t / 6.0) ** 0.7
    if tag == "glass_burst":
        t = clock(1.6)
        out = _band(noise(1.6), sr, 2500, 11000) * 0.5 * np.exp(-t / 0.09)
        for _ in range(70):
            at = int(rng.uniform(0.0, 0.5) * sr)
            n = int(rng.uniform(0.05, 0.3) * sr)
            tt = np.arange(n) / sr
            out[at:at + n] += (np.sin(2 * np.pi * rng.uniform(2200, 9500) * tt) * np.exp(-tt / rng.uniform(0.02, 0.09)) * rng.uniform(0.1, 0.45))[: len(out) - at]
        return out
    if tag == "riser":
        t = clock(3.2)
        out = np.zeros_like(t)
        raw = noise(3.2)
        for k in range(16):
            a, b = int(k / 16 * len(t)), int((k + 1) / 16 * len(t))
            f = 120 * (40 ** (k / 16))
            out[a:b] = _band(raw, sr, f, f * 2.2)[a:b]
        return out * (t / 3.2) ** 2.2
    if tag == "sub_hit":
        t = clock(2.2)
        return np.sin(2 * np.pi * np.cumsum(30 + 42 * np.exp(-t / 0.09)) / sr) * np.minimum(1.0, t / 0.004) * np.exp(-t / 0.75)
    if tag == "wind_gust":
        t = clock(4.5)
        return _band(noise(4.5), sr, 180, 1300) * np.sin(np.pi * t / 4.5) ** 1.6
    if tag == "page_tick":
        t = clock(0.09)
        return _band(noise(0.09), sr, 1400, 7000) * np.exp(-t / 0.008)
    t = clock(3.4)  # whoosh_fire: a roar coming over and going away
    roar = _band(noise(3.4), sr, 60, 1500) * (np.minimum(1.0, t / 1.5) ** 1.8) * np.minimum(1.0, (3.4 - t) / 0.4)
    hiss = _band(noise(3.4), sr, 1500, 6500) * 0.35 * (t / 3.4) ** 3
    return roar + hiss


__all__ = ["TAGS", "make"]
