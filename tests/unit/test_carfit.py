"""Finding the wheels of a downloaded car: no names to go on, only shapes."""

from __future__ import annotations

from forge_blender_runtime import carfit
from forge_blender_runtime.carfit import Island


def _box(key: int, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mesh: int = 0) -> Island:
    return Island((mesh, key), (cx - sx / 2, cy - sy / 2, cz - sz / 2), (cx + sx / 2, cy + sy / 2, cz + sz / 2))


def _car(along: int = 0) -> list[Island]:
    """A 4.2 m car along X: a body, four tyres each with a rim and a bolt inside, a badge and door mirrors."""
    parts = [_box(0, 0, 0, 0.75, 4.2, 1.62, 1.0), _box(1, 1.8, 0, 0.72, 0.1, 0.15, 0.1), _box(2, 0.4, 0.85, 1.0, 0.1, 0.16, 0.1),
             _box(3, 0.4, -0.85, 1.0, 0.1, 0.16, 0.1)]
    key = 10
    for x in (1.2, -1.2):
        for y in (0.68, -0.68):
            parts.append(_box(key, x, y, 0.31, 0.62, 0.2, 0.62))
            parts.append(_box(key + 1, x, y, 0.31, 0.38, 0.1, 0.38))
            parts.append(_box(key + 2, x, y, 0.31, 0.03, 0.03, 0.03))
            key += 3
    if along == 1:  # the same car lying along Y
        parts = [Island(p.key, (p.lo[1], p.lo[0], p.lo[2]), (p.hi[1], p.hi[0], p.hi[2])) for p in parts]
    return parts


def test_it_finds_four_tyres_at_the_corners_and_nothing_else():
    tyres = carfit.find_tyres(_car())
    assert set(tyres) == {(1, 1), (1, -1), (-1, 1), (-1, -1)}
    assert all(abs(t.size(2) - 0.62) < 1e-6 for t in tyres.values())


def test_everything_inside_a_tyre_turns_with_it_and_nothing_else_does():
    wheels = carfit.find_wheels(_car())
    assert [w.corner for w in wheels] == ["fl", "fr", "rl", "rr"]
    for w in wheels:
        assert len(w.members) == 3 and abs(w.radius - 0.31) < 1e-6
    used = {k for w in wheels for k in w.members}
    assert (0, 0) not in used and (0, 1) not in used and (0, 2) not in used


def test_the_near_side_is_the_cars_left_whichever_way_it_faces():
    forward = carfit.find_wheels(_car(), forward=1)
    fl = next(w for w in forward if w.corner == "fl")
    assert fl.centre[0] > 0 and fl.centre[1] > 0  # facing +X, its left is +Y
    backward = carfit.find_wheels(_car(), forward=-1)
    fl = next(w for w in backward if w.corner == "fl")
    assert fl.centre[0] < 0 and fl.centre[1] < 0  # facing -X, its left is -Y


def test_a_car_lying_along_y_is_understood_too():
    islands = _car(along=1)
    lo, hi = carfit.bounds(islands)
    assert carfit.long_axis(lo, hi) == 1
    facing_plus_y = carfit.find_wheels(islands, along=1, forward=1)
    fl = next(w for w in facing_plus_y if w.corner == "fl")
    assert fl.centre[1] > 0 and fl.centre[0] < 0  # facing +Y, its left is -X


def test_without_four_clean_wheels_it_says_so_rather_than_guessing():
    welded = [i for i in _car() if i.key[1] < 10]
    assert carfit.find_wheels(welded) is None
    three = [i for i in _car() if not (i.key[1] in (10, 11, 12))]
    assert carfit.find_wheels(three) is None


def test_the_front_is_the_end_with_the_lower_top():
    # a bonnet at the high-x end, a tall boot at the low-x end
    points = [(x / 10, 0.0, 0.8 if x > 0 else 1.2) for x in range(-21, 22)]
    lo, hi = (-2.1, -0.8, 0.0), (2.1, 0.8, 1.3)
    assert carfit.front_sign(points, 0, lo, hi) == 1
    assert carfit.front_sign([(-p[0], p[1], p[2]) for p in points], 0, lo, hi) == -1


def test_a_stated_direction_wins_and_nonsense_is_ignored():
    assert carfit.facing_from("-y") == (1, -1) and carfit.facing_from("x") == (0, 1)
    assert carfit.facing_from("sideways") is None and carfit.facing_from("") is None


def test_a_tyre_made_of_many_blocks_is_found_as_a_whole_object():
    """The AE86 model's tread is hundreds of islands: the tyre is one shape only as an object. Picking its rim instead sank the
    real tyres 8 cm into the road and left them bolted to the body, not turning."""
    parts = [_box(0, 0, 0, 0.75, 4.2, 1.62, 1.0)]
    key = 1
    for mesh, (x, y) in enumerate(((1.2, 0.7), (1.2, -0.7), (-1.2, 0.7), (-1.2, -0.7)), start=1):
        parts.append(Island((mesh, -1), (x - 0.29, y - 0.1, 0.0), (x + 0.29, y + 0.1, 0.58)))  # the whole tyre object
        parts.append(_box(key, x, y, 0.29, 0.44, 0.08, 0.44, mesh=mesh + 10))  # the rim, a clean island but smaller
        key += 1
        for k in range(6):  # tread blocks
            parts.append(_box(key, x + 0.2, y, 0.29 + k * 0.01, 0.05, 0.05, 0.05, mesh=mesh))
            key += 1
    wheels = carfit.find_wheels(parts)
    assert abs(wheels[0].radius - 0.29) < 1e-6
    assert all((w.centre[2] - w.radius) < 1e-6 for w in wheels)  # the real tyre decides where the road is
    assert all(len(w.members) >= 8 for w in wheels)  # and rim and tread all turn with it
