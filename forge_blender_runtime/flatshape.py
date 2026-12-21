"""Flat rounded parts (pure Python): where a grid point of a flat superellipsoid lies, so it reaches its full width.

``PartMesh.superellipsoid`` spreads a cube grid over the surface by direction: each grid point's direction from the centre
is followed out to the surface. That keeps a head or a body evenly meshed. On a flat part it fails: almost every direction
meets the top or the bottom within a few centimetres, and none of the sampled ones runs exactly sideways, so the rim never
reaches the part's width. A 6 m pond came out 0.42 m across, and aprons and cap brims a fraction of their size (2026-12-21).

A flat part instead takes the cube point onto the unit superellipsoid first and then scales it by the radii: the cube's
side faces become the rim, its top and bottom the two flat sides, and the part is exactly as wide as asked.
"""

from __future__ import annotations

from collections.abc import Sequence

FLAT = 0.2  # a part thinner than this share of its largest radius counts as flat


def is_flat(radii: Sequence[float]) -> bool:
    return min(radii) < FLAT * max(radii)


def flat_surface_point(c: Sequence[float], radii: Sequence[float], p: float) -> tuple[float, float, float]:
    """The surface point of cube point *c* (each coordinate in -1..1, one of them +-1) on the superellipsoid
    ``|x/rx|^p + |y/ry|^p + |z/rz|^p = 1``."""
    norm = (abs(c[0]) ** p + abs(c[1]) ** p + abs(c[2]) ** p) ** (1.0 / p)
    return (c[0] / norm * radii[0], c[1] / norm * radii[1], c[2] / norm * radii[2])


__all__ = ["FLAT", "flat_surface_point", "is_flat"]
