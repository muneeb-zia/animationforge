"""Vehicle shot planning (pure Python): the road, the drift, the smoke and the cameras."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import vehicle_motion as vm

pytestmark = pytest.mark.unit


def plan(**kw):
    camera = kw.pop("camera", "cinematic")
    return vm.plan_shot(vm.DriftSpec(**{"duration": 6.0, "seed": 3, **kw}), camera=camera)


def dist(a, b):
    return math.dist(a, b)


def test_the_road_is_continuous_and_its_heading_is_the_integral_of_its_curvature():
    road = plan().road
    steps = [dist((road.x[i], road.y[i]), (road.x[i + 1], road.y[i + 1])) for i in range(len(road.x) - 1)]
    assert all(abs(d - vm.ROAD_STEP) < 1e-6 for d in steps)
    turned = sum(c.turn * c.direction for c in road.corners)
    assert road.heading[-1] == pytest.approx(turned, abs=0.05)  # the ease ramps lose a sliver of each arc
    assert all(a > b for a, b in zip(road.z, road.z[1:], strict=False))  # it runs downhill


def test_corners_alternate_direction_and_fit_inside_the_cars_run():
    p = plan(corners=3)
    dirs = [c.direction for c in p.road.corners]
    assert len(dirs) == 3 and dirs[0] == -dirs[1] == dirs[2]
    start, end = p.frames[0].s, p.frames[-1].s
    assert all(start < c.s0 and c.s1 < end for c in p.road.corners)
    assert all(c.radius >= 13.0 for c in p.road.corners)


def test_the_car_nose_points_into_the_corner_the_wheels_counter_steer_and_the_body_leans_out():
    p = plan()
    hold = [f for f in p.frames if abs(f.slip) > 0.95 * math.radians(34)]
    assert hold, "no frame at full drift"
    for f in hold:
        _, _, _, _, kappa = p.road.at(f.s)
        turn = next(c.direction for c in p.road.corners if c.s0 - 12 < f.s < c.s1 + 12)
        assert math.copysign(1, f.slip) == turn                  # yaw runs ahead of the direction of travel
        assert math.copysign(1, f.steer) == -turn                # front wheels point the other way: counter-steer
        assert math.copysign(1, f.roll) == turn                  # leans outwards (+roll leans right: outwards in a left turn)
    assert max(abs(f.slip) for f in p.frames) == pytest.approx(math.radians(34), rel=0.02)


def test_drift_starts_with_a_flick_the_other_way():
    p = plan()
    first = p.road.corners[0]
    flick = [f.slip for f in p.frames if first.s0 - 11 < f.s < first.s0 - 2]
    assert flick and all(math.copysign(1, v) == -first.direction for v in flick if abs(v) > 1e-4)


def test_the_car_stays_on_the_tarmac():
    p = plan(corners=3, hairpin=True)
    for f in p.frames:
        x, y, *_ = p.road.at(f.s)
        assert dist((x, y), f.pos[:2]) < vm.ROAD_WIDTH / 2 - 1.2


def test_planning_is_deterministic_and_the_seed_changes_the_road():
    a, b, c = plan(), plan(), plan(seed=4)
    assert [f.pos for f in a.frames] == [f.pos for f in b.frames]
    assert [(p.start, p.origin) for p in a.puffs] == [(p.start, p.origin) for p in b.puffs]
    assert a.road.x != c.road.x


@pytest.mark.parametrize("mode", ["cruise", "race"])
def test_other_modes_do_not_drift_or_smoke(mode):
    p = plan(mode=mode)
    assert max(f.drift for f in p.frames) < 0.5 and not p.puffs and not p.marks


def test_smoke_comes_from_the_rear_tyres_only_while_drifting_and_is_bounded():
    p = plan(corners=4, duration=10.0)
    assert 20 < len(p.puffs) <= vm.MAX_PUFFS
    _road, _frames, track, _warp = vm.plan_motion(vm.DriftSpec(duration=10.0, seed=3, corners=4))
    for puff in p.puffs[:60]:
        f = max((fr for fr in track if fr.tau <= puff.start), key=lambda fr: fr.tau)   # smoke is timed in car time
        assert f.drift >= 0.12
        pts = vm.wheel_points(f)
        near = min(dist(puff.origin[:2], pts[w][:2]) for w in ("rl", "rr"))
        assert near < 0.5
        assert puff.size1 > puff.size0 and 0 < puff.alpha < 1 and puff.life > 1.0


def test_skid_marks_are_revealed_in_time_order_on_the_road():
    p = plan()
    idx = [m[0] for m in p.marks]
    assert idx == sorted(idx) and p.marks
    assert all(abs(a[2] - b[2]) < 0.2 for _, a, b, *_ in p.marks)


def test_wheels_spin_and_the_rear_spins_faster_while_sliding():
    p = plan()
    steps_f = [b.front_spin - a.front_spin for a, b in zip(p.frames, p.frames[1:], strict=False)]
    steps_r = [b.rear_spin - a.rear_spin for a, b in zip(p.frames, p.frames[1:], strict=False)]
    assert all(s > 0 for s in steps_f)
    assert max(r / f for r, f in zip(steps_r, steps_f, strict=True)) > 1.5
    assert steps_r[0] / steps_f[0] == pytest.approx(1.0, abs=0.01)


def cuts(p):
    return [r for i, r in enumerate(p.rigs) if i == 0 or r != p.rigs[i - 1]]


def test_a_drift_with_slow_motion_is_cut_as_flyby_orbit_then_close_angles_that_follow_the_ramp():
    p = plan()
    assert p.warp is not None and cuts(p)[:2] == ["roadside", "orbit"] and cuts(p)[-1] == "front_low"
    orbit = [f for f, r in zip(p.frames, p.rigs, strict=True) if r == "orbit"]
    assert orbit and min(f.rate for f in orbit) == pytest.approx(vm.SLOWMO_RATE, abs=0.01)   # the hero shot is slow
    assert all(f.rate == 1.0 for f, r in zip(p.frames, p.rigs, strict=True) if r == "roadside")
    assert len(p.cameras) == len(p.frames)


def test_without_a_speed_ramp_the_cut_sequence_is_the_fixed_one():
    p = plan(mode="race")
    assert p.warp is None and cuts(p) == [name for name, _ in vm.CINEMATIC]
    assert all(f.rate == 1.0 for f in p.frames)


def test_the_speed_ramp_slows_film_time_not_the_car_and_car_time_is_its_integral():
    p = plan()
    taus = [f.tau for f in p.frames]
    assert taus == sorted(taus) and all(b > a for a, b in zip(taus, taus[1:], strict=False))
    steps = [(b.tau - a.tau) * 24 for a, b in zip(p.frames, p.frames[1:], strict=False)]       # car seconds per film second
    for step, f in zip(steps, p.frames, strict=False):
        assert step == pytest.approx(f.rate, abs=0.06)
    assert p.frames[-1].tau < p.frames[-1].t - 0.3          # the film covers less car time than its length
    assert p.film_time(p.frames[40].tau) == pytest.approx(p.frames[40].t, abs=0.02)


def test_the_ramp_is_centred_on_the_first_corner_and_leaves_a_fast_lead_in_and_exit():
    p = plan(duration=7.0)
    w = p.warp
    assert w.t0 >= 1.2 and p.frames[-1].t - w.t1 >= 1.4
    apex = next(f for f in p.frames if f.s >= (p.road.corners[0].s0 + p.road.corners[0].s1) / 2)
    assert w.t0 < apex.t < w.t1 and apex.drift > 0.9


@pytest.mark.parametrize("kw", [{"duration": 4.0}, {"mode": "cruise"}, {"mode": "race"}, {"slowmo": False}])
def test_no_speed_ramp_for_short_shots_cruise_race_or_when_switched_off(kw):
    assert plan(**kw).warp is None


def test_smoke_and_skid_marks_are_still_laid_by_a_sliding_car_in_slow_motion():
    p = plan()
    assert len(p.puffs) > 60 and p.marks
    slow = [f for f in p.frames if f.rate < 0.5]
    assert slow and all(f.drift > 0.9 for f in slow)


def test_a_single_rig_can_be_requested_and_unknown_ones_fall_back_to_chase():
    assert set(plan(camera="side_track").rigs) == {"side_track"}
    assert set(plan(camera="nonsense").rigs) == {"chase"}


def test_no_camera_sits_inside_the_car_and_all_values_are_finite():
    p = plan(corners=3)
    for f, cam in zip(p.frames, p.cameras, strict=True):
        assert all(math.isfinite(v) for v in (*cam.pos, *cam.target, cam.lens))
        assert dist(cam.pos, f.pos) > 2.3
        assert 20 <= cam.lens <= 60


def test_the_roadside_camera_is_fixed_in_the_world_while_the_car_sweeps_past():
    p = plan()
    run = [c for c, r in zip(p.cameras, p.rigs, strict=True) if r == "roadside"]
    spread = max(dist(run[0].pos, c.pos) for c in run)
    assert spread < 0.15  # only handheld shake
    targets = max(dist(run[0].target, c.target) for c in run)
    assert targets > 8    # ... while the look-at follows the car


def test_cameras_move_smoothly_except_at_the_three_cuts():
    p = plan()
    jumps = [i for i in range(1, len(p.cameras)) if dist(p.cameras[i].pos, p.cameras[i - 1].pos) > 3.0]
    cuts = [i for i in range(1, len(p.rigs)) if p.rigs[i] != p.rigs[i - 1]]
    assert set(jumps) <= set(cuts)
