"""Royalty-free procedural background music (pure numpy, fully offline).

Generates a looping chord progression with bass, arpeggio and light percussion.
Because the music is synthesised from scratch there are no licensing concerns.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100

# mood -> (root MIDI note, scale intervals, chord progression as scale degrees, drums?, pluck density)
MOODS = {
    "upbeat": (60, [0, 2, 4, 5, 7, 9, 11], [0, 4, 5, 3], True, 2),
    "playful": (62, [0, 2, 4, 5, 7, 9, 11], [0, 3, 4, 0], True, 2),
    "calm": (57, [0, 2, 4, 5, 7, 9, 11], [0, 5, 3, 4], False, 1),
    "dramatic": (57, [0, 2, 3, 5, 7, 8, 10], [0, 5, 3, 4], True, 1),
    "mysterious": (55, [0, 2, 3, 5, 7, 8, 11], [0, 3, 6, 4], False, 1),
}


def _midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _note(freq: float, dur: float, kind: str = "pad") -> np.ndarray:
    n = int(SR * dur)
    t = np.arange(n) / SR
    if kind == "pad":
        w = (np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 2 * t)
             + 0.15 * np.sin(2 * np.pi * freq * 3 * t))
        a, r = min(0.25, dur / 3), min(0.4, dur / 3)
        env = np.minimum(1, t / a) * np.minimum(1, (dur - t) / r)
    elif kind == "bass":
        w = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * freq * 2 * t)
        env = np.exp(-t * 3.0) * np.minimum(1, t / 0.01)
    else:  # pluck
        w = np.sin(2 * np.pi * freq * t) + 0.4 * np.sin(2 * np.pi * freq * 2 * t) \
            + 0.2 * np.sin(2 * np.pi * freq * 3 * t)
        env = np.exp(-t * 7.0) * np.minimum(1, t / 0.004)
    return (w * env).astype(np.float32)


def _drum(kind: str) -> np.ndarray:
    if kind == "kick":
        n = int(SR * 0.22)
        t = np.arange(n) / SR
        f = 120 * np.exp(-t * 22) + 40
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 14)).astype(np.float32)
    n = int(SR * 0.06)
    t = np.arange(n) / SR
    rng = np.random.default_rng(7)
    return (rng.standard_normal(n) * np.exp(-t * 90) * 0.35).astype(np.float32)


def _add(buf: np.ndarray, start: int, sig: np.ndarray, gain: float) -> None:
    if start >= len(buf):
        return
    end = min(len(buf), start + len(sig))
    buf[start:end] += sig[: end - start] * gain


def generate_music(duration: float, mood: str = "upbeat", tempo: int = 110, seed: int = 1) -> np.ndarray:
    """Return mono float32 audio of *duration* seconds."""
    root, scale, prog, drums, density = MOODS.get(mood, MOODS["upbeat"])
    rng = np.random.default_rng(seed)
    total = int(SR * (duration + 0.5))
    buf = np.zeros(total, dtype=np.float32)
    beat = 60.0 / max(60, min(tempo, 170))
    bar = beat * 4
    n_bars = int(duration / bar) + 2

    def deg(d: int, octave: int = 0) -> float:
        return root + scale[d % 7] + 12 * (d // 7 + octave)

    for b in range(n_bars):
        chord = prog[b % len(prog)]
        t0 = b * bar
        s0 = int(t0 * SR)
        for third in (0, 2, 4):  # triad
            _add(buf, s0, _note(_midi(deg(chord + third)), bar * 1.02, "pad"), 0.11)
        _add(buf, s0, _note(_midi(deg(chord, -2)), beat * 1.5, "bass"), 0.30)
        _add(buf, s0 + int(2 * beat * SR), _note(_midi(deg(chord, -2)), beat * 1.5, "bass"), 0.24)
        steps = 8 * density
        for i in range(steps):
            if density == 1 and i % 2 == 1 and rng.random() < 0.4:
                continue
            note = deg(chord + [0, 2, 4, 7, 4, 2, 0, 2][i % 8], 0)
            _add(buf, s0 + int(i * bar / steps * SR), _note(_midi(note + 12), 0.4, "pluck"), 0.10)
        if drums:
            for k in range(4):
                _add(buf, s0 + int(k * beat * SR), _drum("kick"), 0.45 if k % 2 == 0 else 0.0)
            for k in range(8):
                _add(buf, s0 + int((k + 0.5) * beat / 2 * SR), _drum("hat"), 0.25)

    out = buf[: int(SR * duration)]
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.8).astype(np.float32)


def write_wav(path: Path, audio: np.ndarray, sr: int = SR) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        data = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32768
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr
