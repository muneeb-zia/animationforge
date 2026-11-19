"""The Flannan Isles' geography (pure Python): the ground's height and where everything stands, in metres, sea level z = 0, north +y.

``docisle`` builds the island in Blender from this, and the tests check it here: the box of ropes 33 m above the sea, the
landing stairs reaching the water, the lighthouse on the top.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

# ── the island's shape (metres, sea level z = 0, north +y) ────────────────────────────────────────────────────────────
A, B = 115.0, 78.0          # half lengths of the island
TOP = 40.0                  # the cliff tops
EAST = -0.32                # the angle of the gully the landing stairs climb
TOWER = (10.0, 22.0)
HOUSE = (2.0, 13.5, 16.0, 7.0)    # centre x, y, length, depth
WALL = (-14.0, 0.0, 22.0, 34.0)   # x0, y0, x1, y1
GATE = (2.0, 0.0)
WEST = math.pi + 0.14       # the west landing's bearing from the island's middle
BOX_HEIGHT = 33.0           # metres above the sea, from the inquiry


def _hash(ix: np.ndarray, iy: np.ndarray, seed: int) -> np.ndarray:
    h = np.sin(ix * 127.1 + iy * 311.7 + seed * 74.7) * 43758.5453
    return h - np.floor(h)


def _vnoise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b, c, d = _hash(ix, iy, seed), _hash(ix + 1, iy, seed), _hash(ix, iy + 1, seed), _hash(ix + 1, iy + 1, seed)
    return (a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy) * 2.0 - 1.0


def _fbm(x: np.ndarray, y: np.ndarray, seed: int, octaves: int = 5) -> np.ndarray:
    out, amp, f = np.zeros_like(x, dtype=float), 0.5, 1.0
    for i in range(octaves):
        out += amp * _vnoise(x * f, y * f, seed + i)
        amp, f = amp * 0.5, f * 2.03
    return out


def _step(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _edge(theta: np.ndarray) -> np.ndarray:
    return 1.0 + 0.08 * np.sin(3 * theta + 0.6) + 0.05 * np.sin(5 * theta + 2.1) + 0.03 * np.sin(9 * theta + 4.0)


def _ring(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(how far out, as a fraction of the cliff line; bearing)."""
    theta = np.arctan2(y / B, x / A)
    return np.sqrt((x / A) ** 2 + (y / B) ** 2) / _edge(theta) + 0.016 * _fbm(x / 9.0, y / 9.0, 3, 4), theta


def isle_z(x: Any, y: Any) -> Any:
    """Ground height anywhere: a grassy top, sheer cliffs, a gentler gully on the east where the landing stairs climb."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    r, theta = _ring(x, y)
    top = TOP + 6.0 * np.exp(-((x + 25) ** 2 + (y - 8) ** 2) / 3600.0) + 0.8 * _fbm(x / 22.0, y / 22.0, 7, 4)
    gully = np.exp(-(((theta - EAST + np.pi) % (2 * np.pi) - np.pi) / 0.09) ** 2)
    s = _step(0.925 - 0.36 * gully, 1.0, r)
    s = np.where(gully > 0.2, s, s ** 0.85)
    crags = (2.4 * _fbm(x / 5.0, y / 5.0, 21, 4) + 0.9 * _fbm(x / 1.7, y / 1.7, 23, 3)) * 4.0 * s * (1.0 - s)  # ledges and gullies on the faces only
    return top * (1.0 - s) - 9.0 * s + crags


def edge_point(theta: float, r: float = 0.93) -> tuple[float, float]:
    """A point at fraction *r* of the way to the cliff line, on bearing *theta* (no crag noise)."""
    e = float(_edge(np.array(theta)))
    return A * math.cos(theta) * e * r, B * math.sin(theta) * e * r


def anchors() -> dict[str, tuple[float, float, float]]:
    """Where things are, for cameras and people."""
    def at(x: float, y: float, up: float = 0.0) -> tuple[float, float, float]:
        return (round(x, 2), round(y, 2), round(float(isle_z(x, y)) + up, 2))

    wx, wy = edge_point(WEST, 0.905)
    ex, ey = edge_point(EAST, 0.5)
    shore = [edge_point(EAST, r) for r in np.linspace(1.1, 0.6, 251)]
    lx, ly = (float(v) for v in next(p for p in shore if float(isle_z(*p)) > 1.4))  # the jetty sits where the gully meets the sea
    ring = [edge_point(WEST + 0.07, r) for r in np.linspace(0.9, 1.0, 101)]
    bx, by = (float(v) for v in min(ring, key=lambda p: abs(float(isle_z(*p)) - BOX_HEIGHT)))  # the box was found 33 m above the sea
    return {"tower": at(*TOWER), "door": at(HOUSE[0], HOUSE[1] - HOUSE[3] / 2 - 0.1), "gate": at(*GATE), "west": at(wx, wy),
            "stairs_top": at(ex, ey), "stairs_foot": (round(lx, 2), round(ly, 2), 1.6), "box": at(bx, by), "middle": at(-10.0, 5.0)}


def path_points() -> list[tuple[float, float]]:
    w = anchors()["west"]
    return [(GATE[0], GATE[1] - 1.0), (-14.0, -9.0), (-40.0, -13.0), (-68.0, -11.0), (w[0] * 0.93, w[1] * 0.93 - 2.0), (w[0], w[1])]


def stairs_line(n: int = 120) -> list[tuple[float, float, float]]:
    """The landing stairs from the jetty to the top: on the gully's ground, smoothed so the steps rise evenly and never go down."""
    a = anchors()
    foot, top = a["stairs_foot"], a["stairs_top"]
    xs = np.linspace(foot[0], top[0], n + 1)
    ys = np.linspace(foot[1], top[1], n + 1)
    ground = np.maximum(isle_z(xs, ys), foot[2])
    k = 22
    smooth = np.convolve(np.pad(ground, k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    zs = np.maximum.accumulate(smooth) + 0.15
    zs += (ground[0] + 0.15 - zs[0]) * np.clip(1.0 - np.arange(n + 1) / 30.0, 0.0, 1.0)  # the first step starts on the jetty
    return [(float(x), float(y), float(z)) for x, y, z in zip(xs, ys, zs, strict=True)]


__all__ = ["A", "B", "BOX_HEIGHT", "EAST", "GATE", "HOUSE", "TOP", "TOWER", "WALL", "WEST", "anchors", "edge_point", "isle_z", "path_points", "stairs_line"]
