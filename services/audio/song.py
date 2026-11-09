"""A sung song laid into a film's sound, where nobody is talking.

An episode names the recording once, and each shot says which part of it to sing and when:

    "song": {"file": "audio/songs/goodnight.wav", "air_left": 0.35, "fx_left": 0.55,
             "asset": "song-goodnight", "license": {"class": "permissive", "spdx": "MIT", "engine": "ACE-Step 1.5"}}
    a shot: "sing": [{"src": [10.0, 19.6], "at": 7.6, "fade_in": 0.3, "fade_out": 0.6, "gain": 0.86}]

``src`` is seconds of the recording, ``at`` is seconds into the shot. The film's own music makes way for each piece
(``music_left``, default 0; ``"music_back": false`` keeps it away for the rest of the film). Under a sung piece the place's
air and the effects sink the way they do under speech, or crickets and footsteps cover the words. A piece with
``"sung": false`` (a last chord, an instrumental bar) leaves them alone.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from services.audio.shorts_audio import SR

RAMP_S = 0.5  # how fast the air and the effects go down and come back


def pieces_for(shots: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Every shot's ``sing`` pieces, with ``at`` turned into seconds of the film."""
    return [{**piece, "at": round(float(sh["start"]) + float(piece.get("at", 0.0)), 3)}
            for sh in shots for piece in sh.get("sing") or []]


def plan_for(song: Mapping[str, Any] | None, shots: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """What the mixer needs, or None when this film has no singing."""
    pieces = pieces_for(shots)
    if not song or not song.get("file") or not pieces:
        return None
    return {**{k: song[k] for k in ("file", "level", "air_left", "fx_left") if k in song}, "pieces": pieces}


def splice(bed: np.ndarray, ambience: np.ndarray | None, effects: Sequence[tuple[np.ndarray, float, float, float]],
           song: np.ndarray, plan: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray | None, list[tuple[np.ndarray, float, float, float]]]:
    """The music bed with the song in it, and the air and effects made room. ``song`` is stereo at the mix's rate."""
    total = len(bed)
    keep = np.ones(total, dtype=np.float32)
    add = np.zeros_like(bed)
    sung = np.zeros(total, dtype=np.float32)
    level = float(plan.get("level", 1.0))
    for piece in plan["pieces"]:
        a, b = piece["src"]
        part = song[int(a * SR): int(b * SR)].astype(np.float32).copy()
        if not len(part):
            continue
        fade_in = min(int(float(piece.get("fade_in", 0.5)) * SR), len(part))
        fade_out = min(int(float(piece.get("fade_out", 0.8)) * SR), len(part))
        if fade_in:
            part[:fade_in] *= np.sin(np.linspace(0, np.pi / 2, fade_in, dtype=np.float32))[:, None] ** 2
        if fade_out:
            part[-fade_out:] *= np.cos(np.linspace(0, np.pi / 2, fade_out, dtype=np.float32))[:, None] ** 2
        start = int(float(piece["at"]) * SR)
        end = min(total, start + len(part))
        if end <= start:
            continue
        span = end - start
        add[start:end] += part[:span] * level * float(piece.get("gain", 1.0))
        left = float(piece.get("music_left", 0.0))
        back = bool(piece.get("music_back", True))
        env = np.full(span, left, dtype=np.float32)
        if min(fade_in, span):
            env[:min(fade_in, span)] = np.linspace(1, left, min(fade_in, span), dtype=np.float32)
        if back and min(fade_out, span):
            env[-min(fade_out, span):] = np.linspace(left, 1, min(fade_out, span), dtype=np.float32)
        keep[start:end] = np.minimum(keep[start:end], env)
        if not back:
            keep[end:] = left
        if piece.get("sung", True):
            ramp = min(int(RAMP_S * SR), span // 2)
            room = np.ones(span, dtype=np.float32)
            if ramp:
                room[:ramp] = np.linspace(0, 1, ramp, dtype=np.float32)
                room[-ramp:] = np.linspace(1, 0, ramp, dtype=np.float32)
            sung[start:end] = np.maximum(sung[start:end], room)
    mixed = bed * keep[:, None] + add
    air_left, fx_left = float(plan.get("air_left", 1.0)), float(plan.get("fx_left", 1.0))
    if ambience is not None:
        ambience = ambience[:total].copy()
        ambience *= (1.0 - (1.0 - air_left) * sung[: len(ambience)])[:, None]
    softer = [(data, start, gain * (1.0 - (1.0 - fx_left) * float(sung[min(total - 1, max(0, int(start * SR)))])), pan)
              for data, start, gain, pan in effects]
    return mixed, ambience, softer


__all__ = ["pieces_for", "plan_for", "splice"]
