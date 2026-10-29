"""Overlap report for a shot (pure Python): characters walking through props or through each other.

Bodies are upright cylinders (``BODY_RADIUS`` x ``BODY_HEIGHT``), props are the world-space boxes of the set
(Blender's own layout, see ``forge_blender_runtime.environments.set_layout``). A character overlaps a prop when the
floor circle of the body reaches into the box's footprint *and* the box occupies the height the body does; two
characters overlap when their circles interpenetrate. Overlaps shallower than ``MIN_DEPTH`` are tolerated (arms
brushing a table is blocking, not an error) and events separated by under ``MERGE_GAP`` seconds are one event.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

BODY_RADIUS = 0.30      # m: shoulder half-width 0.29 (rig) plus a hand's swing
BODY_HEIGHT = 1.75      # m: rig height 1.56 x character scale 1.12
MIN_DEPTH = 0.05        # m of penetration before a character-prop overlap counts
MIN_DEPTH_CHARS = 0.15  # characters may stand close together (conversation, a hug); walking through each other is deeper
CLEARANCE_BELOW = 0.12  # props lower than this (rugs, cables) are stepped over
MERGE_GAP = 0.25        # s: a gap shorter than this joins two overlaps into one event


@dataclass
class Overlap:
    shot: str
    kind: str            # character-prop | character-character
    a: str
    b: str
    t0: float            # film time, seconds
    t1: float
    depth: float         # deepest penetration, metres

    def as_dict(self) -> dict[str, Any]:
        text = (f"{self.a} walks through {self.b}" if self.kind == "character-prop"
                else f"{self.a} and {self.b} overlap")
        return {"shot": self.shot, "kind": self.kind, "a": self.a, "b": self.b, "t0": round(self.t0, 3),
                "t1": round(self.t1, 3), "depth": round(self.depth, 3), "text": text}


def _box_depth(x: float, y: float, box: Mapping[str, Any]) -> float:
    """How far the body circle at (x, y) reaches into the box footprint; <= 0 when clear."""
    (x0, y0, _), (x1, y1, _) = box["min"], box["max"]
    if x0 <= x <= x1 and y0 <= y <= y1:  # centre inside: the radius plus the way out
        return BODY_RADIUS + min(x - x0, x1 - x, y - y0, y1 - y)
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return BODY_RADIUS - math.hypot(dx, dy)


def _blocks(box: Mapping[str, Any]) -> bool:
    z0, z1 = box["min"][2], box["max"][2]
    return z1 > CLEARANCE_BELOW and z0 < BODY_HEIGHT


def _events(depths: Sequence[float], threshold: float, dt: float) -> list[tuple[int, int, float]]:
    """Runs where depth exceeds the threshold, runs closer than MERGE_GAP joined: (first, last, deepest)."""
    runs: list[list[Any]] = []
    for i, d in enumerate(depths):
        if d > threshold:
            if runs and (i - runs[-1][1]) * dt <= MERGE_GAP + 1e-9:
                runs[-1][1], runs[-1][2] = i, max(runs[-1][2], d)
            else:
                runs.append([i, i, d])
    return [(a, b, m) for a, b, m in runs]


def analyze_shot(tracks: Mapping[str, Sequence[tuple[float, float]]], dt: float, boxes: Sequence[Mapping[str, Any]],
                 *, shot: str, start: float = 0.0) -> list[Overlap]:
    """All overlaps of one shot. *tracks*: per character, its floor position every *dt* seconds."""
    if len({len(v) for v in tracks.values()}) > 1:
        raise ValueError("every character track must have the same length")
    found: list[Overlap] = []
    solid = [b for b in boxes if _blocks(b)]
    for cid, path in tracks.items():
        for box in solid:
            depths = [_box_depth(x, y, box) for x, y in path]
            for i0, i1, deepest in _events(depths, MIN_DEPTH, dt):
                found.append(Overlap(shot, "character-prop", cid, box["name"], start + i0 * dt,
                                     start + (i1 + 1) * dt, deepest))
    ids = list(tracks)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            depths = [2 * BODY_RADIUS - math.dist(p, q) for p, q in zip(tracks[a], tracks[b], strict=True)]
            for i0, i1, deepest in _events(depths, MIN_DEPTH_CHARS, dt):
                found.append(Overlap(shot, "character-character", a, b, start + i0 * dt, start + (i1 + 1) * dt,
                                     deepest))
    return sorted(found, key=lambda o: (o.t0, o.kind, o.a, o.b))
