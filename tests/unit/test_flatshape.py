"""Flat rounded parts reach their full width (forge_blender_runtime/flatshape.py): a pond, an apron, a cap's brim."""

from __future__ import annotations

import itertools

import pytest

from forge_blender_runtime.flatshape import flat_surface_point, is_flat

pytestmark = pytest.mark.unit


def test_only_truly_flat_parts_change_layout_so_heads_bodies_and_ears_stay_as_they_were() -> None:
    assert is_flat((3.0, 1.8, 0.03))          # a pond
    assert is_flat((0.16, 0.018, 0.2))        # an apron
    assert is_flat((0.2, 0.15, 0.024))        # a cap's brim
    assert not is_flat((0.285, 0.265, 0.27))  # a round head
    assert not is_flat((0.065, 0.045, 0.21))  # a bunny's ear
    assert not is_flat((0.085, 0.05, 0.2))    # a pup's ear


def test_a_flat_part_is_as_wide_and_deep_as_asked_and_every_point_is_on_its_surface() -> None:
    radii, p = (3.0, 1.8, 0.03), 2.0 / 0.9
    n = 7  # cuts=6, the pond's grid: no grid direction runs exactly sideways
    points = []
    for i, j, k in itertools.product(range(n + 1), repeat=3):
        c = (2 * i / n - 1, 2 * j / n - 1, 2 * k / n - 1)
        if max(abs(v) for v in c) < 1.0:
            continue  # inside the cube: not a grid point of the surface
        x, y, z = flat_surface_point(c, radii, p)
        points.append((x, y, z))
        assert abs(x / radii[0]) ** p + abs(y / radii[1]) ** p + abs(z / radii[2]) ** p == pytest.approx(1.0)
    # no grid point lies exactly on an axis, so the widest one falls a little short; the old layout reached 7 % of it
    assert max(x for x, _, _ in points) >= 0.98 * 3.0
    assert max(y for _, y, _ in points) >= 0.98 * 1.8
    assert 0.98 * 0.03 <= max(z for _, _, z in points) <= 0.03
