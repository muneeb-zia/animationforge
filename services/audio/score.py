"""One piece of human-composed music under a whole documentary Short: which piece, from where, and how loud.

A Short gets a single continuous track that suits its mood. No stems, no stings, no dropouts: that is what viewers said they wanted.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import yaml

CC_BY = "Licensed under Creative Commons: By Attribution 4.0. https://creativecommons.org/licenses/by/4.0/"
_ENGINE = re.compile(r"^(?P<who>[^,]+), '(?P<title>[^']+)' \((?P<site>[^)]+)\)")


def credit_for(record: dict[str, Any]) -> str:
    """The attribution line a CC-BY piece requires, built from its licence record. A piece with no parsable record gets no credit line, and is refused by catalogue()."""
    m = _ENGINE.match(str(record.get("license", {}).get("engine", "")))
    return f"Music: \"{m['title']}\" {m['who']} ({m['site']}). {CC_BY}" if m else ""


def catalogue(config: Path, library: Path) -> list[dict[str, Any]]:
    """The pieces a Short may use: human-composed, on disk, licensed for commercial use with a credit we know how to write."""
    doc = yaml.safe_load(config.read_text(encoding="utf-8"))
    out = []
    for r in doc.get("assets", []):
        if r.get("kind") != "music" or "documentary" not in (r.get("tags") or []):
            continue
        credit = credit_for(r)
        if not credit:
            continue
        path = next((p for p in (library / r["dest"], (library / r["dest"]).with_suffix(".wav")) if p.is_file()), None)
        if path is not None:
            out.append({"id": r["id"], "file": path.relative_to(library).as_posix(), "tags": list(r["tags"]), "credit": credit, "license": r["license"].get("spdx", "")})
    return out


def choose(tracks: Sequence[dict[str, Any]], mood: str, avoid: Sequence[str] = ()) -> dict[str, Any] | None:
    """The first piece tagged with the mood, preferring one the last films did not use."""
    match = [t for t in tracks if mood in t["tags"]]
    fresh = [t for t in match if t["id"] not in avoid]
    return (fresh or match or [None])[0]


def strong_start(mono: np.ndarray, sr: int, need: float) -> float:
    """Where the music has really begun: the first whole second near the piece's usual level, leaving ``need`` seconds to run."""
    hop = sr
    levels = np.array([np.sqrt(np.mean(mono[i:i + hop] ** 2)) for i in range(0, len(mono) - hop, hop)])
    if len(levels) == 0:
        return 0.0
    usual = float(np.median(levels))
    latest = max(0.0, len(mono) / sr - need)
    for second, level in enumerate(levels):
        if level >= 0.6 * usual:
            return float(min(second, latest))
    return 0.0


STEADY_FRAME = 0.5   # s per measurement of a track's loudness and brightness
STEADY_SWELL = 6.0   # dB above the window's usual level that counts as a sudden swell


def steady_start(mono: np.ndarray, sr: int, need: float) -> float:
    """Where in a track ``need`` seconds run with no sudden swell: no jump in loudness and no burst of high strings.

    "Long Note Four" opens on a low drone, then at 10 s high strings burst in, 25 dB louder and 40 dB brighter for ten
    seconds; ``strong_start`` began both Shorts at 0 s, straight into it, and the user heard "a sudden high violin". Every
    whole second is tried as a start; the one whose window rises least above its own usual level (overall and in the
    1.5-8 kHz band) wins, the earliest on a tie, and only where the music has really begun."""
    hop = int(sr * STEADY_FRAME)
    n = len(mono) // hop
    if n == 0:
        return 0.0
    frames = mono[: n * hop].reshape(n, hop) * np.hanning(hop)
    spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    freqs = np.fft.rfftfreq(hop, 1 / sr)
    level = 10 * np.log10(spec.sum(axis=1) + 1e-12)
    bright = 10 * np.log10(spec[:, (freqs > 1500) & (freqs < 8000)].sum(axis=1) + 1e-12)
    usual = float(np.median(level))
    span = int(np.ceil((need + 1.0) / STEADY_FRAME))  # the film and its fade-out
    per_second = int(round(1 / STEADY_FRAME))
    best: tuple[float, int] | None = None
    for first in range(0, max(1, n - span + 1), per_second):
        if level[first] < usual - 10:  # silence before the music begins is no start
            continue
        win_l, win_b = level[first:first + span], bright[first:first + span]
        swell = max(float(win_l.max() - np.median(win_l)), float(win_b.max() - np.median(win_b)) - 6.0)
        cost = swell + (100.0 if swell > STEADY_SWELL else 0.0)
        if best is None or cost < best[0] - 1e-9:
            best = (cost, first)
    if best is None:
        return strong_start(mono, sr, need)
    latest = max(0.0, len(mono) / sr - need)
    return float(min(best[1] * STEADY_FRAME, latest))


def under_voice_db(mono: np.ndarray, sr: int, lines: Sequence[tuple[float, float]]) -> dict[str, float]:
    """How far the music sits under the speech: level between the lines against level during them, in a finished mix."""

    def db(a: float, b: float) -> float:
        seg = mono[int(a * sr):int(b * sr)]
        return float(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)) if len(seg) else -120.0

    speech = [db(a + 0.1, b - 0.1) for a, b in lines if b - a > 0.3]
    gaps = [db(a[1] + 0.02, b[0] - 0.02) for a, b in zip(lines, lines[1:], strict=False) if b[0] - a[1] > 0.08]
    voice, music = float(np.median(speech)), float(np.median(gaps)) if gaps else -120.0
    return {"speech_db": round(voice, 1), "music_db": round(music, 1), "difference_db": round(voice - music, 1)}
