"""Overlap report for a shot (pure Python): characters walking through props or through each other.

Bodies are upright cylinders, each the size of its own character (``body_size``: a child is two thirds of an adult, a pet
smaller still). Props are the set as Blender builds it (``forge_blender_runtime.environments.set_layout``): where the
layout carries a prop's true footprint, the outline of its mesh band by band in height
(``forge_blender_runtime/footprint.py``), a body meets only the bands its own height reaches; otherwise the prop's
world-space box. A character overlaps a prop when its floor circle reaches into that outline; two characters overlap
when their circles interpenetrate. Overlaps shallower than ``MIN_DEPTH`` are tolerated (arms brushing a table is
blocking, not an error) and events separated by under ``MERGE_GAP`` seconds are one event.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

BODY_RADIUS = 0.30      # m: shoulder half-width 0.29 (rig) plus a hand's swing, at an adult's scale 1.12
BODY_HEIGHT = 1.75      # m: rig height 1.56 x character scale 1.12
RIG_RADIUS = BODY_RADIUS / 1.12  # the same, in rig units: a body of armature scale s is RIG_RADIUS * s wide
RIG_HEIGHT = 1.60       # rig units to the top of the head (the toon child's bigger head included)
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


def body_size(scale: float) -> tuple[float, float]:
    """(radius, height) in metres of a body at armature scale *scale* (``rig.body_scale``)."""
    return RIG_RADIUS * scale, RIG_HEIGHT * scale


def _box_depth(x: float, y: float, box: Mapping[str, Any], radius: float = BODY_RADIUS) -> float:
    """How far the body circle at (x, y) reaches into the box footprint; <= 0 when clear."""
    (x0, y0, _), (x1, y1, _) = box["min"], box["max"]
    if x0 <= x <= x1 and y0 <= y <= y1:  # centre inside: the radius plus the way out
        return radius + min(x - x0, x1 - x, y - y0, y1 - y)
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return radius - math.hypot(dx, dy)


def _segment_distance(p: tuple[float, float], a: Sequence[float], b: Sequence[float]) -> float:
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    vx, vy = bx - ax, by - ay
    length = vx * vx + vy * vy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((p[0] - ax) * vx + (p[1] - ay) * vy) / length))
    return math.hypot(p[0] - (ax + t * vx), p[1] - (ay + t * vy))


def _hull_depth(x: float, y: float, hull: Sequence[Sequence[float]], radius: float) -> float:
    """How far the circle reaches into a convex outline (counter-clockwise, as footprint.hull_2d gives it)."""
    if not hull:
        return -math.inf
    if len(hull) == 1:
        return radius - math.hypot(x - hull[0][0], y - hull[0][1])
    edges = list(zip(hull, list(hull[1:]) + [hull[0]], strict=True)) if len(hull) > 2 else [(hull[0], hull[1])]
    edge = min(_segment_distance((x, y), a, b) for a, b in edges)
    inside = len(hull) > 2 and all((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) >= 0 for a, b in edges)
    return radius + edge if inside else radius - edge


def _prop_depth(x: float, y: float, box: Mapping[str, Any], radius: float, height: float) -> float:
    """How far a body of this size at (x, y) reaches into the prop, at the heights it shares with it."""
    bands = box.get("bands")
    if bands is None:
        return _box_depth(x, y, box, radius) if _blocks(box, height) else -math.inf
    shared = [b for b in bands if b["z"][1] > CLEARANCE_BELOW and b["z"][0] < height]
    return max((_hull_depth(x, y, b["hull"], radius) for b in shared), default=-math.inf)


def _blocks(box: Mapping[str, Any], height: float = BODY_HEIGHT) -> bool:
    z0, z1 = box["min"][2], box["max"][2]
    return z1 > CLEARANCE_BELOW and z0 < height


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
                 *, shot: str, start: float = 0.0, sizes: Mapping[str, tuple[float, float]] | None = None) -> list[Overlap]:
    """All overlaps of one shot. *tracks*: per character, its floor position every *dt* seconds. *sizes*: per character,
    its (radius, height) in metres (``body_size``); a character not in it is an adult."""
    if len({len(v) for v in tracks.values()}) > 1:
        raise ValueError("every character track must have the same length")
    sizes = sizes or {}
    size = {cid: sizes.get(cid, (BODY_RADIUS, BODY_HEIGHT)) for cid in tracks}
    found: list[Overlap] = []
    solid = [b for b in boxes if _blocks(b, max((h for _, h in size.values()), default=BODY_HEIGHT))]
    for cid, path in tracks.items():
        radius, height = size[cid]
        for box in solid:
            depths = [_prop_depth(x, y, box, radius, height) for x, y in path]
            for i0, i1, deepest in _events(depths, MIN_DEPTH, dt):
                found.append(Overlap(shot, "character-prop", cid, box["name"], start + i0 * dt,
                                     start + (i1 + 1) * dt, deepest))
    ids = list(tracks)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            reach = size[a][0] + size[b][0]
            depths = [reach - math.dist(p, q) for p, q in zip(tracks[a], tracks[b], strict=True)]
            for i0, i1, deepest in _events(depths, MIN_DEPTH_CHARS, dt):
                found.append(Overlap(shot, "character-character", a, b, start + i0 * dt, start + (i1 + 1) * dt,
                                     deepest))
    return sorted(found, key=lambda o: (o.t0, o.kind, o.a, o.b))
