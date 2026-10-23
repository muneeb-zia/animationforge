"""Faces (pure Python): visemes -> mouth shape-key weights, emotions -> mouth/brow targets.

The mouth has five shape keys (``open``, ``wide``, ``round``, ``smile``, ``frown``). Rhubarb Lip Sync emits
the nine classic Preston-Blair mouth shapes A–H and X; ``VISEMES`` maps each to a mix of those keys.

Animation-quality details:
* lips move ~1 frame *before* the sound (``LEAD_S``) — a mouth that lags its audio reads as dubbed;
* targets are smoothed with a first-order filter so consonants blend instead of snapping;
* with no viseme data (Rhubarb not installed) a text-timed "flap" is used so speech is never a frozen face.
"""

from __future__ import annotations

import math

SHAPES = ("open", "wide", "round", "smile", "frown")
LEAD_S = 0.04
SMOOTHING = 0.55  # per-frame blend factor at 24 fps (≈ 40 ms time constant)

VISEMES: dict[str, dict[str, float]] = {
    "A": {"open": 0.0, "wide": 0.25},                 # M B P — lips closed
    "B": {"open": 0.22, "wide": 0.55},                # K S T EE — slightly open, teeth
    "C": {"open": 0.5, "wide": 0.45},                 # EH AE — open
    "D": {"open": 0.88, "wide": 0.35},                # AA — wide open
    "E": {"open": 0.45, "wide": 0.05, "round": 0.55},  # AO ER — slightly rounded
    "F": {"open": 0.18, "round": 1.0},                # UW OW W — puckered
    "G": {"open": 0.12, "wide": 0.35},                # F V — teeth on lip
    "H": {"open": 0.4, "wide": 0.3},                  # L — tongue up
    "X": {},                                          # rest
}

# emotion -> (mouth base weights, brow (raise m, inner-tilt deg; + = inner end up))
EMOTIONS: dict[str, tuple[dict[str, float], tuple[float, float]]] = {
    "neutral": ({"smile": 0.18}, (0.0, 0.0)),
    "happy": ({"smile": 0.85}, (0.01, 2.0)),
    "excited": ({"smile": 1.0, "open": 0.18}, (0.018, 3.0)),
    "sad": ({"frown": 0.75}, (0.004, 13.0)),
    "surprised": ({"open": 0.35, "round": 0.55}, (0.026, 4.0)),
    "angry": ({"frown": 0.5, "wide": 0.25}, (-0.006, -14.0)),
    "afraid": ({"frown": 0.35, "open": 0.15, "wide": 0.3}, (0.02, 11.0)),
    "thinking": ({"smile": 0.05}, (0.012, 2.0)),
}


def emotion_targets(emotion: str) -> tuple[dict[str, float], tuple[float, float]]:
    return EMOTIONS.get(emotion, EMOTIONS["neutral"])


def cue_at(cues: list[tuple[float, str]], t: float) -> str:
    """Rhubarb cue active at *t* (cues are (start, shape), sorted, contiguous)."""
    shape = "X"
    for start, s in cues:
        if start <= t:
            shape = s
        else:
            break
    return shape


def flap(t: float, start: float, end: float, seed: int) -> dict[str, float]:
    """Fallback lip motion when no visemes exist: ~4.5 syllables/s with varied openness."""
    if not start <= t <= end:
        return {}
    syll = 0.5 + 0.5 * math.sin((t - start) * 4.5 * 6.283 - 1.2)
    vary = 0.65 + 0.35 * math.sin((t - start) * 1.3 * 6.283 + seed)
    edge = min(1.0, (t - start) / 0.08, (end - t) / 0.08)
    return {"open": 0.7 * syll * vary * edge, "wide": 0.3 * (1 - syll) * edge}


def speech_targets(t: float, lines: list[dict], seed: int) -> dict[str, float]:
    """Mouth weights from whichever of this character's *lines* is active at *t* (shot-relative)."""
    for ln in lines:
        start, end = ln["start"], ln["end"]
        if start - LEAD_S <= t <= end + 0.05:
            cues = ln.get("mouth")
            if cues:
                return dict(VISEMES.get(cue_at(cues, t - start + LEAD_S), {}))
            return flap(t, start, end, seed)
    return {}


def mouth_track(frames: int, fps: float, lines: list[dict], emotion: str, seed: int) -> dict[str, list[float]]:
    """Per-frame values for every mouth shape key: emotion base, overridden by speech, then smoothed."""
    base, _ = emotion_targets(emotion)
    out: dict[str, list[float]] = {s: [] for s in SHAPES}
    state = {s: base.get(s, 0.0) for s in SHAPES}
    k = 1 - (1 - SMOOTHING) ** (24.0 / fps)  # same feel at any frame rate
    for f in range(frames):
        t = f / fps
        speech = speech_targets(t, lines, seed)
        for s in SHAPES:
            if speech:
                # speaking keeps a little of the emotion (a happy character smiles while talking)
                target = speech.get(s, 0.0) + (0.4 * base.get(s, 0.0) if s in ("smile", "frown") else 0.0)
            else:
                target = base.get(s, 0.0)
            state[s] += (min(1.0, target) - state[s]) * k
            out[s].append(round(state[s], 4))
    return out
