"""Walk and run cycles (pure Python), keyed the way an animator keys them.

A cycle is two steps. Each joint has eight keys through it, for the left side (the right side is the same half a cycle
later): contact (heel strike), down (the weight lands, the knee absorbs it), passing (the free leg swings by under the
body), up (the body is at its highest, the heel peels off), then the same for the other foot. The keys come from the
classic walk: the sole meets the floor heel first and leaves toe last, the knee is almost straight at contact and bends
most mid-swing, the pelvis twists with the legs and the chest against them, the hips drop on the side of the free leg,
and the arms swing opposite the legs, clear of the body, the elbow bending more as the arm comes forward.

Angles are degrees in armature axes (``rig``): X = pitch, a hanging limb swings back for +X; for a foot, +X points the toes
down. The phase is a fraction of the cycle, from how far the body has really gone (one cycle per stride), so a foot on
the floor stays put; ``footlock`` removes what is left.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

Euler = tuple[float, float, float]

# left side, eight keys: contact, down, passing, up, (right) contact, down, passing, up
WALK = {
    "thigh": [-24.0, -16.0, 0.0, 12.0, 20.0, 2.0, -18.0, -28.0],
    "shin": [4.0, 16.0, 6.0, 8.0, 30.0, 55.0, 52.0, 18.0],
    "foot": [6.0, 0.0, -6.0, -12.0, -5.0, -22.0, -22.0, 0.0],
}
RUN = {
    "thigh": [-30.0, -12.0, 15.0, 28.0, 10.0, -30.0, -55.0, -45.0],
    "shin": [12.0, 30.0, 20.0, 40.0, 95.0, 110.0, 70.0, 25.0],
    "foot": [5.0, 0.0, -5.0, -15.0, -20.0, -25.0, -15.0, 0.0],
}
WALK_STRIDE = 0.72   # metres of floor per cycle for a body of scale 1
RUN_STRIDE = 1.5


def _periodic(keys: Sequence[float], u: float) -> float:
    """Catmull-Rom through evenly spaced keys that wrap: smooth, and it passes through every key."""
    n = len(keys)
    x = (u % 1.0) * n
    i = int(math.floor(x))
    t = x - i
    p0, p1, p2, p3 = keys[(i - 1) % n], keys[i % n], keys[(i + 1) % n], keys[(i + 2) % n]
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3)


def cycle(u: float, run: bool = False, arms: Mapping[str, float] | None = None) -> tuple[dict[str, Euler], tuple[float, float, float]]:
    """(joint offsets, hips offset in metres for scale 1) at fraction *u* of the cycle. *arms*: per side, how free the arm
    is to swing (0 while it holds something)."""
    keys = RUN if run else WALK
    arms = arms or {"L": 1.0, "R": 1.0}
    two = 2 * math.pi * u
    j: dict[str, Euler] = {}
    for side, shift in (("L", 0.0), ("R", 0.5)):
        v = u + shift
        j[f"thigh.{side}"] = (_periodic(keys["thigh"], v), 0.0, 0.0)
        j[f"shin.{side}"] = (_periodic(keys["shin"], v), 0.0, 0.0)
        j[f"foot.{side}"] = (_periodic(keys["foot"], v), 0.0, 0.0)
        sign = 1.0 if side == "L" else -1.0
        forward_leg = math.cos(2 * math.pi * (v - 0.03))  # +1 while this side's leg is forward: its arm is back
        swing = (44.0 if run else 20.0) * forward_leg * arms[side]
        bend = ((-80.0 if run else -14.0) - (10.0 if run else 14.0) * max(0.0, -forward_leg)) * arms[side]
        j[f"upper_arm.{side}"] = (swing, -sign * (10.0 if run else 6.0) * arms[side], 0.0)  # held out from the body
        j[f"forearm.{side}"] = (bend, 0.0, 0.0)
    lean = 12.0 if run else 3.0
    j["hips"] = (0.0, -3.0 * math.sin(two), -(6.0 if run else 5.0) * math.cos(two))
    j["spine"] = (lean, 1.5 * math.sin(two), (8.0 if run else 6.0) * math.cos(two))
    j["head"] = (-lean * 0.6, 0.0, -2.0 * math.cos(two))
    bob = (0.045 if run else 0.016) * math.cos(4 * math.pi * (u - 0.375))  # highest at "up", lowest at "down"
    sway = (0.006 if run else 0.012) * math.sin(two)                      # over the foot that carries the weight
    return j, (sway, 0.0, bob)


def blend_into(j: dict[str, Euler], offsets: Mapping[str, Euler], w: float, additive: Sequence[str] = ("hips", "spine", "head")) -> None:
    """Mix a cycle into a pose: legs and arms move towards the cycle by *w*, the trunk joints get it added."""
    for name, (ex, ey, ez) in offsets.items():
        x, y, z = j.get(name, (0.0, 0.0, 0.0))
        if name in additive:
            j[name] = (x + ex * w, y + ey * w, z + ez * w)
        else:
            j[name] = (x + (ex - x) * w, y + (ey - y) * w, z + (ez - z) * w)


__all__ = ["RUN_STRIDE", "WALK_STRIDE", "blend_into", "cycle"]
