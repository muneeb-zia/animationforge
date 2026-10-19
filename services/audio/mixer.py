"""Audio mixing: voice clips + music with automatic ducking, limiter and fades."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from services.audio.music import SR, read_wav, write_wav


def _smooth(x: np.ndarray, win: int) -> np.ndarray:
    k = np.ones(win, dtype=np.float32) / win
    return np.convolve(x, k, mode="same")


def mix_audio(
    out_path: Path,
    duration: float,
    *,
    music: np.ndarray | None,
    voice_clips: list[dict[str, Any]],
    music_gain: float = 0.32,
    duck_gain: float = 0.12,
) -> Path:
    """Mix *voice_clips* (``{"path", "start"}``) over *music* into a mono WAV.

    The music is ducked under speech and everything is soft-limited so the mix
    never clips.
    """
    total = int(duration * SR)
    voice = np.zeros(total, dtype=np.float32)
    for clip in voice_clips:
        p = clip.get("path")
        if not p or not Path(p).exists():
            continue
        data, sr = read_wav(Path(p))
        if sr != SR:  # clips are normalised upstream; guard anyway
            idx = (np.arange(int(len(data) * SR / sr)) * sr / SR).astype(int)
            data = data[np.clip(idx, 0, len(data) - 1)]
        s = int(clip["start"] * SR)
        if s >= total:
            continue
        e = min(total, s + len(data))
        voice[s:e] += data[: e - s]

    mix = voice * 0.95
    if music is not None and len(music):
        m = np.zeros(total, dtype=np.float32)
        m[: min(total, len(music))] = music[:total]
        activity = _smooth((np.abs(voice) > 0.02).astype(np.float32), int(SR * 0.35))
        activity = np.clip(activity * 2.0, 0, 1)
        gain = music_gain + (duck_gain - music_gain) * activity
        mix = mix + m * gain

    # fades + soft limiter
    fi, fo = min(int(0.4 * SR), total // 4), min(int(0.8 * SR), total // 3)
    if fi:
        mix[:fi] *= np.linspace(0, 1, fi)
    if fo:
        mix[-fo:] *= np.linspace(1, 0, fo)
    mix = np.tanh(mix * 1.1) / np.tanh(1.1)
    return write_wav(out_path, mix.astype(np.float32))
