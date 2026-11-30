"""Contact shadows indoors: a soft patch under each shoe while it is down, on the floor or the rug, gone when it lifts."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import contactshadow as cs
from forge_blender_runtime import kinematics as k
from forge_blender_runtime import motion

pytestmark = pytest.mark.unit


def standing(yaw=0.0, x=0.0, z=0.0, pitch=0.0):
    drop = -k.Posed({}).lowest_contact()
    return motion.Pose(location=(x, 0.0, z), yaw=yaw, joints={}, hips_offset=(0, 0, drop), pitch=pitch)


def test_a_planted_foot_has_a_full_patch_under_the_middle_of_its_sole_along_the_shoe() -> None:
    feet = cs.foot_patch(standing(yaw=90.0, x=1.0), 1.0)
    assert set(feet) == {"foot.L", "foot.R"}
    posed = k.Posed({}, (0, 0, -k.Posed({}).lowest_contact()))
    for foot, (x, y, sole, heading, length) in feet.items():
        heel, toe = (k.to_world(posed.contacts()[foot][n], (1.0, 0.0, 0.0), 90.0, 1.0) for n in ("heel", "toe"))
        assert (x, y) == pytest.approx(((heel[0] + toe[0]) / 2, (heel[1] + toe[1]) / 2))
        assert length == pytest.approx(math.dist(heel[:2], toe[:2])) and length > 0.2
        assert sole == pytest.approx(0.0, abs=0.003)
        assert cs.strength(sole, 0.0) == pytest.approx(cs.STRENGTH)
        assert math.cos(math.radians(heading - math.degrees(math.atan2(toe[1] - heel[1], toe[0] - heel[0])))) > 0.999


def test_the_patch_fades_as_the_foot_lifts_and_a_toppled_body_has_none() -> None:
    assert cs.strength(cs.FADE / 2, 0.0) == pytest.approx(cs.STRENGTH / 2)
    assert cs.strength(cs.FADE, 0.0) == 0.0
    hop = cs.track([standing(), standing(z=0.3)], 1.0)
    assert all(cs.strength(run[0][2], 0.0) == pytest.approx(cs.STRENGTH) for run in hop.values())
    assert all(cs.strength(run[1][2], 0.0) == 0.0 for run in hop.values())
    down = cs.track([standing(pitch=80.0)], 1.0)
    assert all(cs.strength(run[0][2], 0.0) == 0.0 for run in down.values())


def test_a_turn_past_the_back_keeps_the_heading_running_on_instead_of_spinning_back() -> None:
    run = cs.track([standing(yaw=y) for y in (170.0, 178.0, -176.0, -170.0)], 1.0)["foot.L"]
    steps = [b[3] - a[3] for a, b in zip(run, run[1:], strict=False)]
    assert all(0 < s < 10 for s in steps), steps


def test_the_patch_lies_on_the_rug_where_there_is_one_and_on_the_floor_elsewhere() -> None:
    rug = (-1.0, -0.5, 1.0, 1.0, 0.012)
    assert cs.ground_at([rug], 0.0, 0.0) == pytest.approx(0.012)
    assert cs.ground_at([rug], 1.5, 0.0) == 0.0
    assert cs.strength(0.0, 0.012) == pytest.approx(cs.STRENGTH)  # a sole a little into the rug pile is down


def test_only_the_floor_and_what_lies_in_it_count_as_ground_not_things_standing_on_it() -> None:
    assert cs.is_ground((-30, -30, -0.1), (30, 30, 0.0))                 # the floor slab
    assert cs.is_ground((-1.4, -0.6, -0.07), (1.4, 1.2, 0.012))          # a rug sunk into it
    assert not cs.is_ground((0.3, 0.2, 0.0), (0.42, 0.32, 0.12))         # a toy block on it
    assert not cs.is_ground((-1.0, 1.0, 0.0), (1.0, 2.0, 0.45))          # a coffee table
    assert not cs.is_ground((-0.2, -0.2, -0.01), (0.2, 0.2, 0.01))       # a coaster: too small to stand on
