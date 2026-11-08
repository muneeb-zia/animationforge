"""Drifting from forces: the behaviour a viewer reads as real has to come out of the simulation."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import vehicle_dynamics as vd
from forge_blender_runtime import vehicle_motion as vm


@pytest.fixture(scope="module")
def film():
    return vm.plan_motion(vm.DriftSpec(duration=24.0, fps=24, mode="drift", corners=4, seed=3, slowmo=False, physics=True))


def test_tyres_have_a_peak_then_lose_grip_as_they_slide():
    grip = lambda slip: abs(vd.tyre(0.0, slip, 5000.0)[1])  # noqa: E731
    assert grip(0.02) < grip(0.1)
    assert grip(0.1) > grip(1.0) > 0.7 * 5000  # past the peak it slides, and still holds


def test_a_spinning_rear_tyre_gives_up_sideways_grip():
    gripping = vd.tyre(0.02, 0.4, 5000.0)
    spinning = vd.tyre(0.9, 0.4, 5000.0)
    assert abs(spinning[1]) < 0.65 * abs(gripping[1]) and spinning[0] > gripping[0]


def test_the_engine_makes_torque_up_to_the_limiter_and_none_past_it():
    assert vd.engine_torque(5500, 1.0) > vd.engine_torque(1500, 1.0) > 0
    assert vd.engine_torque(7900, 1.0) < 0
    assert vd.engine_torque(5000, 0.0) < 0  # engine braking


def test_it_really_drifts_every_corner(film):
    road, frames, _, _ = film
    assert len(road.corners) == 4
    reached = [c for c in road.corners if frames[-1].s > c.s1]
    assert len(reached) >= 3
    for c in reached:
        inside = [f for f in frames if c.s0 + 8 < f.s < c.s1 - 8]
        assert max(abs(math.degrees(f.slip)) for f in inside) > 25
        assert 12 < sum(f.speed for f in inside) / len(inside) < 28  # 45-100 km/h: a drift, not a crawl


def test_the_driver_steers_against_the_slide(film):
    _, frames, _, _ = film
    sliding = [f for f in frames if abs(f.slip) > math.radians(15)]
    assert len(sliding) > 60
    against = sum(1 for f in sliding if f.slip * f.steer < 0)
    assert against / len(sliding) > 0.9
    assert max(abs(math.degrees(f.steer)) for f in sliding) > 20  # a turn of the wheels anyone can see


def test_it_stays_on_the_road_and_never_spins_out(film):
    road, frames, _, _ = film
    half = road.width / 2
    for f in frames:
        x, y, _, h, _ = road.at(f.s)
        lateral = -(f.pos[0] - x) * math.sin(h) + (f.pos[1] - y) * math.cos(h)
        assert abs(lateral) < half - 1.0
    assert max(abs(math.degrees(f.slip)) for f in frames) < 60


def test_the_slide_is_alive_not_a_held_pose(film):
    road, frames, _, _ = film
    c = road.corners[1]
    angles = [abs(math.degrees(f.slip)) for f in frames if c.s0 + 8 < f.s < c.s1 - 8]
    assert max(angles) - min(angles) > 3  # the scripted drift sat at exactly 34 degrees


def test_the_engine_works_in_second_gear_near_the_top_of_its_range(film):
    _, frames, _, _ = film
    sliding = [f for f in frames if abs(f.slip) > math.radians(20)]
    assert all(f.gear >= 2 for f in sliding)
    assert sum(f.rpm for f in sliding) / len(sliding) > 5000
    assert max(f.rpm for f in frames) <= vd.REDLINE + 150
    assert any(f.shifting for f in frames)


def test_the_body_moves_on_its_springs_over_the_wheels(film):
    _, frames, _, _ = film
    lean = [f for f in frames if abs(f.slip) > math.radians(20)]
    assert max(abs(math.degrees(f.body_roll)) for f in lean) > 2.5
    assert max(math.degrees(f.body_pitch) for f in frames) > 1.0   # dives under braking
    assert min(math.degrees(f.body_pitch) for f in frames) < -0.8  # squats under power
    assert max(abs(math.degrees(f.body_roll)) for f in frames) < 7


def test_the_wheels_sit_on_the_road_plane_on_a_sloped_road(film):
    road, frames, _, _ = film
    moving = [f for f in frames if abs(f.slip) > math.radians(25)]
    f = moving[len(moving) // 2]
    # the road's slope in the car's axes: pointing across the hill, the car must roll, not pitch
    grade = road.at(f.s + 1.0)[2] - road.at(f.s)[2]
    assert math.hypot(f.ground_pitch, f.ground_roll) == pytest.approx(abs(grade), abs=0.01)
    assert abs(f.ground_roll) > 0.005


def test_the_same_seed_is_the_same_film():
    spec = vm.DriftSpec(duration=6.0, fps=24, corners=1, seed=5, slowmo=False, physics=True)
    a, b = vm.plan_motion(spec)[1], vm.plan_motion(spec)[1]
    assert [f.yaw for f in a] == [f.yaw for f in b]


def test_a_scripted_car_still_works_for_old_shots():
    road, frames, _, _ = vm.plan_motion(vm.DriftSpec(duration=6.0, fps=24, corners=1, seed=5, slowmo=False))
    assert frames and not frames[0].physical and frames[0].rpm == 0.0
