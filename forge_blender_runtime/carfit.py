"""Making sense of a downloaded car model (pure Python): which pieces are its wheels, and which way it faces.

A model from the internet is a bag of triangles with no rig. Pieces of it that are not connected to each other are
*islands*. A tyre is an island with a giveaway shape: low down, near a corner, round from the side, and thin across the car.
Everything else that fits inside that tyre's circle (the rim, the bolts) turns with it. The front is the end with the
lower top surface, because a bonnet is lower than a boot or a fastback.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

Vec = tuple[float, float, float]
CORNERS = ("fl", "fr", "rl", "rr")


@dataclass(frozen=True)
class Island:
    key: tuple[int, int]  # (mesh index, island index): whatever lets the caller find its vertices again
    lo: Vec
    hi: Vec

    @property
    def centre(self) -> Vec:
        return ((self.lo[0] + self.hi[0]) / 2, (self.lo[1] + self.hi[1]) / 2, (self.lo[2] + self.hi[2]) / 2)

    def size(self, axis: int) -> float:
        return self.hi[axis] - self.lo[axis]


@dataclass(frozen=True)
class Wheel:
    corner: str
    centre: Vec
    radius: float
    width: float
    members: tuple[tuple[int, int], ...]


def bounds(islands: Sequence[Island]) -> tuple[Vec, Vec]:
    lo = tuple(min(i.lo[a] for i in islands) for a in range(3))
    hi = tuple(max(i.hi[a] for i in islands) for a in range(3))
    return lo, hi  # type: ignore[return-value]


def long_axis(lo: Vec, hi: Vec) -> int:
    """0 when the car lies along X, 1 along Y."""
    return 0 if hi[0] - lo[0] >= hi[1] - lo[1] else 1


def find_tyres(islands: Sequence[Island], along: int = 0) -> dict[tuple[int, int], Island]:
    """The best tyre at each corner, keyed by (sign along the car, sign across it)."""
    lo, hi = bounds(islands)
    across = 1 - along
    length, width, height = hi[along] - lo[along], hi[across] - lo[across], hi[2] - lo[2]
    mid_a, mid_c = (lo[along] + hi[along]) / 2, (lo[across] + hi[across]) / 2
    best: dict[tuple[int, int], Island] = {}
    for it in islands:
        tall, long_, thin = it.size(2), it.size(along), it.size(across)
        if not (0.2 * height <= tall <= 0.62 * height):  # a wheel is a large share of a car's height, not most of it
            continue
        if not (0.72 <= long_ / max(tall, 1e-6) <= 1.3):  # round from the side
            continue
        if thin > 0.34 * width or thin < 0.04 * width:  # a slice across the car, not a whole axle or a badge
            continue
        c = it.centre
        if c[2] > lo[2] + 0.42 * height:  # down at the road
            continue
        da, dc = c[along] - mid_a, c[across] - mid_c
        if abs(da) < 0.16 * length or abs(dc) < 0.22 * width:  # out at a corner
            continue
        corner = (1 if da > 0 else -1, 1 if dc > 0 else -1)
        if corner not in best or tall > best[corner].size(2):
            best[corner] = it
    return best


def find_wheels(islands: Sequence[Island], *, along: int = 0, forward: int = 1) -> list[Wheel] | None:
    """The four wheels with everything that turns with them, or None if it cannot find a clean set of four. *forward*
    is the sign of the car's front along *along*."""
    tyres = find_tyres(islands, along)
    if len(tyres) != 4:
        return None
    across = 1 - along
    out: list[Wheel] = []
    # the car's left is +Y when it faces +X. Turning it to face +X later keeps this right as long as we ask in its frame
    for (sa, sc), tyre in tyres.items():
        c = tyre.centre
        r = max(tyre.size(2), tyre.size(along)) / 2
        half = tyre.size(across) / 2
        members = []
        for it in islands:
            ic = it.centre
            inside = (abs(ic[along] - c[along]) + it.size(along) / 2 <= r * 1.06 and
                      abs(ic[2] - c[2]) + it.size(2) / 2 <= r * 1.06 and
                      abs(ic[across] - c[across]) + it.size(across) / 2 <= half * 1.25 + 0.01)
            if inside:
                members.append(it.key)
        left = sc * (1 if along == 0 else -1) * forward  # a car facing +Y has its left towards -X
        name = ("f" if sa == forward else "r") + ("l" if left > 0 else "r")
        out.append(Wheel(name, c, r, tyre.size(across), tuple(members)))
    return sorted(out, key=lambda w: CORNERS.index(w.corner))


def front_sign(points: Sequence[Vec], along: int, lo: Vec, hi: Vec) -> int:
    """+1 if the front is at the high end of *along*. Compares how tall the car is in a slice near each end."""
    length = hi[along] - lo[along]
    low_end = [p[2] for p in points if lo[along] + 0.08 * length <= p[along] <= lo[along] + 0.22 * length]
    high_end = [p[2] for p in points if hi[along] - 0.22 * length <= p[along] <= hi[along] - 0.08 * length]
    if not low_end or not high_end:
        return 1
    return 1 if max(high_end) <= max(low_end) else -1


def facing_from(setting: str) -> tuple[int, int] | None:
    """A ``car.json`` ``forward`` like ``"-y"`` as (axis, sign), or None if it should be worked out."""
    setting = str(setting or "").strip().lower()
    if setting in ("+x", "x"):
        return (0, 1)
    if setting == "-x":
        return (0, -1)
    if setting in ("+y", "y"):
        return (1, 1)
    if setting == "-y":
        return (1, -1)
    return None


__all__ = ["CORNERS", "Island", "Wheel", "bounds", "facing_from", "find_tyres", "find_wheels", "front_sign", "long_axis"]
