"""The chase: two cars that never touch, a pass from the inside, the lights going out before it and coming on during it."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from forge_blender_runtime import duel_cameras
from forge_blender_runtime import vehicle_duel as vd
from services.audio.engine_sound import SR, drive, engine, rotary
from services.audio.eurobeat import track


@pytest.fixture(scope="module")
def plan():
    return vd.plan_duel(50.0, 24, 3)


def _lateral(plan, f) -> float:
    x, y, _, heading, _ = plan.road.at(f.s)
    return (f.pos[0] - x) * -math.sin(heading) + (f.pos[1] - y) * math.cos(heading)


def test_the_cars_never_touch(plan) -> None:
    assert plan.report.clean
    assert plan.report.min_gap >= vd.MIN_CLEARANCE


def test_no_contact_on_any_film_frame(plan) -> None:
    def outline(f):
        c, s = math.cos(f.yaw), math.sin(f.yaw)
        return [(f.pos[0] + x * c - y * s, f.pos[1] + x * s + y * c) for x, y in
                ((vd.HALF_LENGTH_F, vd.HALF_WIDTH), (vd.HALF_LENGTH_F, -vd.HALF_WIDTH), (-vd.HALF_LENGTH_R, -vd.HALF_WIDTH), (-vd.HALF_LENGTH_R, vd.HALF_WIDTH))]

    def separated(a, b) -> bool:  # two convex outlines are apart if some edge of one has the other wholly beyond it
        for shape in (a, b):
            for i in range(4):
                x0, y0 = shape[i]
                x1, y1 = shape[(i + 1) % 4]
                nx, ny = y1 - y0, x0 - x1
                project = lambda pts, x0=x0, y0=y0, nx=nx, ny=ny: [(px - x0) * nx + (py - y0) * ny for px, py in pts]  # noqa: E731
                pa, pb = project(a), project(b)
                if max(pa) < min(pb) or max(pb) < min(pa):
                    return True
        return False

    for h, r in zip(plan.frames, plan.rival_frames, strict=True):
        assert separated(outline(h), outline(r)), f"contact at film time {h.t:.2f}"


def test_the_ae86_starts_behind_and_finishes_ahead(plan) -> None:
    assert plan.frames[0].s < plan.rival_frames[0].s
    assert plan.frames[-1].s > plan.rival_frames[-1].s
    assert plan.report.passed


def test_the_pass_is_on_the_inside_of_the_corner(plan) -> None:
    corner = plan.road.corners[vd.PASS_CORNER]
    level = next(i for i, (a, b) in enumerate(zip(plan.frames, plan.rival_frames, strict=True)) if a.s >= b.s)
    h, r = plan.frames[level], plan.rival_frames[level]
    assert corner.s0 - 5 <= h.s <= corner.s1 + 5
    assert _lateral(plan, h) * corner.direction > 0.5  # towards the inside
    assert _lateral(plan, r) * corner.direction < _lateral(plan, h) * corner.direction - 1.5


def test_the_rival_slides_wide_when_it_is_passed(plan) -> None:
    corner = plan.road.corners[vd.PASS_CORNER]
    during = [-_lateral(plan, r) * corner.direction for r in plan.rival_frames if corner.s0 + 20 < r.s < corner.s1 - 10]
    assert max(during) > 0.8
    assert max(during) < plan.road.width / 2 + 0.1  # a little, not off the road
    assert plan.report.leader_slip > 25


def test_lights_go_off_before_the_pass_and_on_during_it(plan) -> None:
    assert plan.film_off < plan.film_on
    assert plan.film_on - plan.film_off > 5.0  # long enough to feel it
    assert plan.lights(plan.frames[10].tau) == (1.0, 1.0)
    middle = next(f for f in plan.frames if f.t > (plan.film_off + plan.film_on) / 2)
    assert plan.lights(middle.tau) == (0.0, 0.0)
    assert plan.lights(plan.frames[-1].tau) == (1.0, 1.0)
    late = [i for i, f in enumerate(plan.frames) if f.t > plan.film_off + 2 and plan.lights(f.tau)[1] > 0.5]
    assert abs(plan.frames[late[0]].s - plan.rival_frames[late[0]].s) < 8.0  # they come on alongside it


def test_the_film_is_deterministic() -> None:
    a, b = vd.plan_duel(30.0, 24, 5), vd.plan_duel(30.0, 24, 5)
    assert a.frames[200].pos == b.frames[200].pos and a.cameras[200].pos == b.cameras[200].pos


def test_no_camera_is_inside_anything(plan) -> None:
    assert duel_cameras.shot_problems(plan) == []


def test_every_frame_has_a_camera_and_the_key_shots_exist(plan) -> None:
    assert len(plan.cameras) == len(plan.frames) == len(plan.rigs)
    assert {"popup", "gap", "money", "trunk", "rival_hood", "orbit"} <= {r.split("#")[0] for r in plan.rigs}


def test_the_two_engines_are_different() -> None:
    n = SR * 2
    rpm, load = np.full(n, 6000.0), np.full(n, 0.9)
    a = engine(rpm, load, np.random.default_rng(1))
    b = rotary(rpm, load, np.random.default_rng(1))
    assert not np.isnan(b).any()
    assert float(np.abs(b).max()) <= 1.01
    ca, cb = np.abs(np.fft.rfft(a[:4096])), np.abs(np.fft.rfft(b[:4096]))
    assert float((ca * cb).sum() / (np.linalg.norm(ca) * np.linalg.norm(cb))) < 0.9
    high = np.fft.rfftfreq(4096, 1 / SR) > 2000
    assert cb[high].sum() / cb.sum() > ca[high].sum() / ca.sum()  # the rotary's buzz is brighter


def test_the_score_goes_quiet_and_lands_on_the_hit() -> None:
    music = track(40.0, 6.0, None, 1, hit_at=30.0, hush=(20.0, 30.0))

    def level(a: float, b: float) -> float:
        part = music[int(a * SR):int(b * SR)]
        return float(np.sqrt((part ** 2).mean()))

    assert level(24, 26) < 0.6 * level(12, 14)
    assert level(30.2, 32.2) > 1.5 * level(24, 26)


def test_two_cars_heard_from_the_same_cameras(plan) -> None:
    a = drive(plan.frames[:96], plan.cameras[:96], 24, 1, sound="i4")
    b = drive(plan.rival_frames[:96], plan.cameras[:96], 24, 2, sound="rotary", tyre_pitch=0.9)
    assert a.shape == b.shape and a.shape[1] == 2
    assert np.isfinite(a).all() and np.isfinite(b).all()


def test_the_raised_lamps_stand_where_the_closed_ones_lie() -> None:
    """A hinge at the back edge stands the lamps up on the hood and leaves a hole where they belong. The lens must rise over its own opening, in the front half of it."""
    car = Path(__file__).resolve().parents[2] / "assets_library/cars/ae86_hd/car.json"
    if not car.is_file():
        pytest.skip("car model not installed")
    cfg = json.loads(car.read_text(encoding="utf-8"))
    pop = cfg["popups"]
    hx, hz = pop["hinge"]
    angle = math.radians(pop["open"])
    closed_x = (1.62, 1.97)          # the pod in the model, lying flat
    lens = ((1.7, 0.62), (1.91, 0.62))

    def raised(x: float, z: float) -> tuple[float, float]:
        dx, dz = x - hx, z - hz
        return hx + dx * math.cos(angle) + dz * math.sin(angle), hz - dx * math.sin(angle) + dz * math.cos(angle)

    points = [raised(*p) for p in lens]
    lens_x = sum(p[0] for p in points) / 2
    assert (closed_x[0] + closed_x[1]) / 2 < lens_x < closed_x[1]
    assert all(abs(p[0] - lens_x) < 0.03 for p in points)  # upright, facing the road
    assert 0.65 < min(p[1] for p in points) and max(p[1] for p in points) < 1.0
    assert cfg["head"][0] > lens_x   # the beam starts in front of the lens, so the pod does not shade it
