"""Continuity across cuts (pure Python): what a script supervisor checks between two set-ups of the same scene.

1. **Nobody jumps.** A character who is in both shots starts the second where they ended the first (within ``JUMP``):
   otherwise the cut reads as a body swapping places.
2. **Nobody swaps sides.** Two characters keep their left-right order on screen across the cut (the 180-degree rule):
   if they swap, the audience thinks they have changed places.

A deliberate change of place belongs in the action (a walk, a dash), where the audience sees it happen.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

JUMP = 0.35  # m between where someone ends one shot and starts the next


def _aim(key: Mapping[str, Any], where: Mapping[str, Sequence[float]]) -> tuple[float, float, float] | None:
    target = key.get("look_at")
    if isinstance(target, str) and target.startswith("at:"):
        x, y, z = (float(v) for v in target[3:].split(","))
        return x, y, z
    if isinstance(target, str) and target in where:
        return tuple(float(v) for v in where[target])  # type: ignore[return-value]
    if isinstance(target, (list, tuple)) and len(target) == 3:
        return tuple(float(v) for v in target)  # type: ignore[return-value]
    return None


def screen_order(key: Mapping[str, Any], where: Mapping[str, Sequence[float]]) -> list[str]:
    """Who is left to right in a camera key, among the characters at *where* (world positions)."""
    aim = _aim(key, where)
    if aim is None or not key.get("pos"):
        return []
    px, py = float(key["pos"][0]), float(key["pos"][1])
    fx, fy = aim[0] - px, aim[1] - py
    n = math.hypot(fx, fy) or 1.0
    rx, ry = fy / n, -fx / n  # the camera's right, on the floor
    return sorted(where, key=lambda c: (float(where[c][0]) - px) * rx + (float(where[c][1]) - py) * ry)


def check(shots: Sequence[Mapping[str, Any]]) -> list[str]:
    """*shots*: ``[{"id", "scene", "start": {who: xyz}, "end": {who: xyz}, "cam_first", "cam_last"}]`` in film order."""
    notes: list[str] = []
    for a, b in zip(shots, shots[1:], strict=False):
        if a.get("scene") is None or a.get("scene") != b.get("scene"):
            continue  # a new place (or one we were not told): anything goes
        both = sorted(set(a["end"]) & set(b["start"]))
        for who in both:
            d = math.dist(a["end"][who][:2], b["start"][who][:2])
            if d > JUMP:
                notes.append(f"{a['id']}->{b['id']}: {who} jumps {d:.2f} m across the cut")
        if len(both) >= 2 and a.get("cam_last") and b.get("cam_first"):
            before = [c for c in screen_order(a["cam_last"], {c: a["end"][c] for c in both}) if c in both]
            after = [c for c in screen_order(b["cam_first"], {c: b["start"][c] for c in both}) if c in both]
            if before and after and before != after:
                notes.append(f"{a['id']}->{b['id']}: {' and '.join(before)} swap sides of the screen across the cut ({before} then {after})")
    return notes


__all__ = ["JUMP", "check", "screen_order"]
