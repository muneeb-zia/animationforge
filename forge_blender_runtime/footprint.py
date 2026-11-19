"""A prop's true footprint: the floor outline of the mesh itself, slice by slice in height (pure Python, no Blender).

A bounding box says a standing lamp is as wide at the floor as its shade, and a table as solid under its top as on it:
characters who stood behind the lamp's pole (E7's hiding gag) were reported walking through it. Here each height band of
the body (``BANDS``) gets the convex outline of the part of the mesh actually in that band, with the heights it really
spans, so a child shorter than a lamp's shade only meets the pole, and nobody meets the space under a table top.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

Point = tuple[float, float, float]
# Height bands, metres above the floor, 0.2 m each to 2.4 m: within one band a pole and a shade above it share one outline,
# so a band must be thin next to a child (1.2 m) and a pet (under 1 m).
BAND = 0.2
BANDS: tuple[tuple[float, float], ...] = tuple((round(i * BAND, 2), round((i + 1) * BAND, 2)) for i in range(12))


def _clip(poly: list[Point], z: float, keep_above: bool) -> list[Point]:
    """Sutherland-Hodgman against the plane at height *z*."""
    out: list[Point] = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        a_in = a[2] >= z if keep_above else a[2] <= z
        b_in = b[2] >= z if keep_above else b[2] <= z
        if a_in:
            out.append(a)
        if a_in != b_in:
            t = (z - a[2]) / (b[2] - a[2])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), z))
    return out


def hull_2d(points: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convex hull, counter-clockwise (Andrew's monotone chain). Two points or one come back as they are."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def bands_of(triangles: Iterable[Sequence[Point]], bands: Sequence[tuple[float, float]] = BANDS, digits: int = 3) -> list[dict]:
    """``[{"z": [lowest, highest], "hull": [[x, y], ...]}]``: per band the mesh occupies, its outline and the heights it
    really spans there. Bands the mesh never enters are left out."""
    found: list[list[Point]] = [[] for _ in bands]
    for tri in triangles:
        poly = [tuple(map(float, p)) for p in tri]
        lo, hi = min(p[2] for p in poly), max(p[2] for p in poly)
        for i, (z0, z1) in enumerate(bands):
            if hi < z0 or lo > z1:
                continue
            piece = _clip(_clip(poly, z0, True), z1, False)  # type: ignore[arg-type]
            found[i].extend(piece)
    out = []
    for pts in found:
        if not pts:
            continue
        hull = hull_2d((round(p[0], digits), round(p[1], digits)) for p in pts)
        out.append({"z": [round(min(p[2] for p in pts), digits), round(max(p[2] for p in pts), digits)], "hull": [list(p) for p in hull]})
    return out
