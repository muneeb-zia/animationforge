"""Clip playback (pure Python): sample library clips at any time and cross-fade between them.

An actor's *motion block* (built by ``services.motion.planner`` and carried inside the shot spec, so the render
cache key covers the exact animation) is::

    {"clips": {"idle": <clip>, "pick_up": <clip>},
     "segments": [{"clip": "idle", "start": 0.0, "end": 1.3, "offset": 0.4},
                  {"clip": "pick_up", "start": 1.0, "end": 1.9},
                  {"clip": "idle", "start": 1.6, "end": 9.0, "offset": 1.2}],
     "fade": 0.3,
     "travel": {"end": 2.4, "turn": 0.8} | null,     # on the mark at *end*, turning over the last *turn* s
     "arms_busy": 0.0..1.0}

Segments overlap by ``fade`` seconds and are blended with smooth weights, so a one-shot ("pick up") grows out
of the idle and settles back into it with no pop. A segment may set its own ``fade_in`` / ``fade_out``, and a
travelling segment carries ``speed`` (world m/s along the body's forward axis): the body then moves at the
blended speed of whatever is playing (``speed_at``). A loop plays from ``offset`` and wraps; a one-shot holds its
last pose. Joint angles are interpolated linearly — they were unwrapped at ingest, so neighbouring samples are
always close and linear interpolation of Euler angles is indistinguishable from slerp at 24 fps.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

Euler = tuple[float, float, float]


def duration(clip: Mapping[str, Any]) -> float:
    """Length in seconds: a loop's period, or a one-shot's first-to-last sample."""
    n = clip["frames"]
    return (n if clip.get("loop") else max(1, n - 1)) / clip["fps"]


def sample(clip: Mapping[str, Any], t: float) -> tuple[dict[str, Euler], tuple[float, float, float]]:
    """Pose of *clip* at *t* seconds from its start (loops wrap; one-shots clamp to their ends)."""
    n = clip["frames"]
    f = t * clip["fps"]
    if clip.get("loop"):
        f %= n
        i0 = math.floor(f) % n
        i1 = (i0 + 1) % n
    else:
        f = min(max(f, 0.0), n - 1)
        i0 = math.floor(f)
        i1 = min(i0 + 1, n - 1)
    u = f - math.floor(f)
    r0, r1 = clip["rot"][i0], clip["rot"][i1]
    if clip.get("loop") and i1 == 0:
        r1 = _unwrapped(r1, r0)
    joints = {}
    for j, name in enumerate(clip["joints"]):
        a, b = 3 * j, 3 * j + 3
        joints[name] = tuple(x + (y - x) * u for x, y in zip(r0[a:b], r1[a:b], strict=True))
    h0, h1 = clip["hips"][i0], clip["hips"][i1]
    return joints, tuple(x + (y - x) * u for x, y in zip(h0, h1, strict=True))  # type: ignore[return-value]


def _unwrapped(row: list[float], near: list[float]) -> list[float]:
    """The loop's first frame expressed close to its last (angles may differ by 360 across the wrap)."""
    return [v + 360.0 * round((n - v) / 360.0) for v, n in zip(row, near, strict=True)]


def _smooth(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def weight(seg: Mapping[str, Any], t: float, fade: float) -> float:
    """Smooth 0->1->0 envelope over the segment, fading in over ``fade_in`` and out over ``fade_out`` seconds
    (default *fade*). Adjacent segments overlap by exactly their shared fade, so their weights sum to 1."""
    start, end = seg["start"], seg["end"]
    if t < start - 1e-9 or t > end + 1e-9:
        return 0.0
    f_in = fade if seg.get("fade_in") is None else float(seg["fade_in"])  # absent or null: the block's fade
    f_out = fade if seg.get("fade_out") is None else float(seg["fade_out"])
    w_in = 1.0 if start <= 0 else _smooth((t - start) / f_in) if f_in > 0 else 1.0
    w_out = 1.0 if seg.get("open_end") else _smooth((end - t) / f_out) if f_out > 0 else 1.0
    return w_in * w_out


def speed_at(block: Mapping[str, Any], t: float) -> float:
    """Body speed (world m/s) at *t*: the segments' ``speed`` blended with the same weights as their poses.

    Moving the body exactly as fast as the blended legs step is what keeps planted feet planted through every
    transition (run into walk into stand), the way game locomotion blend spaces do it."""
    fade = float(block.get("fade", 0.3))
    total = acc = 0.0
    for seg in block["segments"]:
        w = weight(seg, t, fade)
        total += w
        acc += w * float(seg.get("speed", 0.0))
    return acc / total if total > 0 else 0.0


def evaluate(block: Mapping[str, Any], t: float) -> tuple[dict[str, Euler], tuple[float, float, float]]:
    """Blended pose of the motion *block* at shot time *t*."""
    fade = float(block.get("fade", 0.3))
    acc: dict[str, list[float]] = {}
    ref: dict[str, Euler] = {}
    hips = [0.0, 0.0, 0.0]
    total = 0.0
    for seg in block["segments"]:
        w = weight(seg, t, fade)
        if w <= 0:
            continue
        clip = block["clips"][seg["clip"]]
        joints, h = sample(clip, t - seg["start"] + seg.get("offset", 0.0))
        for name, e in joints.items():
            if name not in acc:
                acc[name] = [0.0, 0.0, 0.0]
                ref[name] = e
            else:  # two clips may store one turn as 179 and -181 degrees: blend like with like
                e = tuple(v + 360.0 * round((r - v) / 360.0) for v, r in zip(e, ref[name], strict=True))
            a = acc[name]
            for i in range(3):
                a[i] += e[i] * w
        for i in range(3):
            hips[i] += h[i] * w
        total += w
    if total <= 0:  # before the first / after the last segment: hold the nearest one
        seg = min(block["segments"], key=lambda s: min(abs(t - s["start"]), abs(t - s["end"])))
        clip = block["clips"][seg["clip"]]
        return sample(clip, min(max(t, seg["start"]), seg["end"]) - seg["start"] + seg.get("offset", 0.0))
    return ({name: (a[0] / total, a[1] / total, a[2] / total) for name, a in acc.items()},
            (hips[0] / total, hips[1] / total, hips[2] / total))
