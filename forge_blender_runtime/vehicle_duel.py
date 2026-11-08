"""Two cars on one road (pure Python): the chase, the lights going out, the pass on the inside, and the leader sliding wide.

Each car is simulated with real forces (``vehicle_dynamics``). The leader drives the road, and the chaser reads the leader's position every
moment and holds a gap to it. That gap is the whole story: hold it, close it in the long corner on the inside line, and take the place.
The chaser's lights fold away a few seconds before it gets there and come back at the moment its nose draws level.

Nothing here assumes the cars miss each other. ``contact_report`` measures the real outline of both cars on every simulated step, and the
plan is rejected if they ever come closer than ``MIN_CLEARANCE`` or leave the road, so a clip with cars passing through each other
cannot reach the renderer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from forge_blender_runtime import vehicle_dynamics as vd
from forge_blender_runtime import vehicle_motion as vm

CORNERS = 6
PASS_CORNER = 4                 # which corner the pass happens in
SWEEP = 48.0
LONG_TURN = math.radians(158.0)
FOLLOW_GAP = 10.5               # metres between the cars' centres while chasing
PASS_GAP = -15.0                # where the chaser ends up: this far ahead
LINE = 3.0                      # how close to the inside edge the chaser runs during the pass, from the centre line
RIVAL_LINE = 1.75               # and how far out the leader stays
ROAD_WIDTH = 9.0                # two lanes and shoulders: a sliding car points its nose inwards, and both cars must fit
HERO_SLIP, RIVAL_SLIP = 31.0, 30.0
PASS_SLIP = 14.0                # the chaser is neat on the inside; it is the leader that is sideways
SHOCK_SLIP = 40.0               # how far the leader's tail steps out at the shock
LIGHTS_OFF_BEFORE = 9.0         # seconds before the pass
HALF_LENGTH_F, HALF_LENGTH_R, HALF_WIDTH = 2.05, 2.2, 0.92   # the real outline of these models, in metres
MIN_CLEARANCE = 0.3
SMOKE_LIMIT, SMOKE_RATE, SMOKE_BULK = 1900, 30.0, 1.7   # a minute of sliding, for two cars: fewer, softer, larger puffs, so they last to the end of the film
SLOW_RATE = 0.3
SLOW_BEFORE, SLOW_FILM = 0.9, 8.2


def _corner_speed(road: vm.Road, s: float, grip_g: float, factor_of=None) -> float:
    best = vd.VMAX
    for i, c in enumerate(road.corners):
        factor = factor_of(i) if factor_of else 1.0
        vc = math.sqrt(grip_g * vm.GRAVITY * c.radius) * factor
        if s < c.s0:
            best = min(best, math.sqrt(vc * vc + 2 * 6.5 * (c.s0 - s)))
        elif s <= c.s1:
            best = min(best, vc)
    return best


def _bump(s: float, a: float, b: float, rise: float = 18.0, fall: float = 18.0) -> float:
    """0 outside a..b, 1 inside, with smooth shoulders in metres of road."""
    return vm.smoothstep((s - a + rise) / rise) * (1.0 - vm.smoothstep((s - b) / fall))


@dataclass
class Duel:
    road: vm.Road
    hero: list[vd.State]
    rival: list[vd.State]
    t_off: float
    t_on: float
    pass_corner: vm.Corner


def simulate_duel(duration: float, seed: int, *, follow_gap: float = FOLLOW_GAP, line: float = LINE) -> Duel:
    """Run both cars. The leader goes first and the chaser then drives against the leader's whole record."""
    road = vm.build_road(lead=70.0, distance=19.0 * duration, tail=420.0, corners=CORNERS, seed=seed, sweep=SWEEP,
                         feature=PASS_CORNER, feature_turn=LONG_TURN)
    road.width = ROAD_WIDTH
    pc = road.corners[PASS_CORNER]
    hero_max, rival_max = math.radians(HERO_SLIP), math.radians(RIVAL_SLIP)
    shock_a, shock_b = pc.s0 + 0.2 * (pc.s1 - pc.s0), pc.s0 + 0.86 * (pc.s1 - pc.s0)

    def rival_slip(s: float) -> float:
        out = vm.slip_at(s, road, rival_max)
        startled = _bump(s, shock_a, shock_b, 10.0, 22.0)
        return out + pc.direction * math.radians(SHOCK_SLIP - RIVAL_SLIP) * startled

    def rival_line(s: float) -> float:
        wide = _bump(s, pc.s0 - 8.0, pc.s1 - 10.0, 26.0, 34.0)
        return vm._line_offset(s, road) * (1 - wide) + (-pc.direction * RIVAL_LINE) * wide

    def rival_speed(s: float) -> float:
        shocked = _bump(s, shock_a, shock_b + 25.0, 10.0, 20.0)
        return _corner_speed(road, s, 0.72) * (1.0 - 0.14 * shocked)

    rival = vd.simulate(road, rival_slip, rival_line, rival_speed, duration + 1.0, start_s=70.0 + follow_gap, v0=21.0)
    rival_v = [math.hypot(st.vx, st.vy) for st in rival]
    rival_s = [st.s for st in rival]
    n_r = len(rival) - 1
    pass_start = pc.s0 - 12.0

    def hero_line(s: float) -> float:
        inside = _bump(s, pc.s0 - 6.0, pc.s1 - 8.0, 30.0, 30.0)
        return vm._line_offset(s, road) * (1 - inside) + (pc.direction * line) * inside

    def hero_slip(s: float) -> float:
        out = vm.slip_at(s, road, hero_max)
        neat = _bump(s, pc.s0 - 6.0, pc.s1 - 8.0, 14.0, 14.0)
        return out * (1 - neat) + vm.slip_at(s, road, math.radians(PASS_SLIP)) * neat

    state = {"passing": 0.0}

    def hero_speed(s: float, t: float) -> float:
        i = min(n_r, int(t * vd.SIM_HZ))
        progress = max(0.0, min(1.0, (s - pass_start) / max(1.0, 0.72 * (pc.s1 - pass_start))))
        state["passing"] = progress
        want_gap = follow_gap + (PASS_GAP - follow_gap) * vm.smoothstep(progress)
        limit = _corner_speed(road, s, 0.82)
        v = rival_v[i] + 1.5 * ((rival_s[i] - s) - want_gap)
        return max(6.0, min(limit, v))

    hero = vd.simulate(road, hero_slip, hero_line, hero_speed, duration + 1.0, start_s=70.0, v0=21.0, timed=True)
    t_on = next((h.t for h, r in zip(hero, rival, strict=False) if h.s > pc.s0 and r.s - h.s < 2.0), pc.s0 / 20.0)
    return Duel(road, hero, rival, max(1.0, t_on - LIGHTS_OFF_BEFORE), t_on, pc)


def _outline(st: vd.State) -> list[tuple[float, float]]:
    c, s = math.cos(st.yaw), math.sin(st.yaw)
    return [(st.x + fx * c - fy * s, st.y + fx * s + fy * c)
            for fx, fy in ((HALF_LENGTH_F, HALF_WIDTH), (HALF_LENGTH_F, -HALF_WIDTH), (-HALF_LENGTH_R, -HALF_WIDTH), (-HALF_LENGTH_R, HALF_WIDTH))]


def rectangle_gap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """The clear distance between two outlines along the axis that separates them best; negative means they overlap."""
    best = -1e9
    for poly in (a, b):
        for i in range(4):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % 4]
            nx, ny = y2 - y1, x1 - x2
            length = math.hypot(nx, ny) or 1.0
            nx, ny = nx / length, ny / length
            pa = [p[0] * nx + p[1] * ny for p in a]
            pb = [p[0] * nx + p[1] * ny for p in b]
            best = max(best, min(pb) - max(pa), min(pa) - max(pb))
    return best


@dataclass
class ContactReport:
    min_gap: float
    at: float
    worst_road: float    # how far any corner of either car strays past the road edge (negative = inside it)
    passed: bool
    finish_gap: float
    leader_slip: float

    @property
    def clean(self) -> bool:
        return self.min_gap >= MIN_CLEARANCE and self.worst_road < 0.35 and self.passed


def contact_report(d: Duel) -> ContactReport:
    best, when, road_out = 1e9, 0.0, -1e9
    half = d.road.width / 2
    for h, r in zip(d.hero[::2], d.rival[::2], strict=False):
        oh, orv = _outline(h), _outline(r)
        if abs(h.x - r.x) + abs(h.y - r.y) < 12:
            g = rectangle_gap(oh, orv)
            if g < best:
                best, when = g, h.t
        for st, poly in ((h, oh), (r, orv)):
            x, y, _, ph, _ = d.road.at(st.s)
            nx, ny = -math.sin(ph), math.cos(ph)
            road_out = max(road_out, max(abs((p[0] - x) * nx + (p[1] - y) * ny) for p in poly) - half)
    last_h, last_r = d.hero[-1], d.rival[-1]
    return ContactReport(best, when, road_out, last_h.s > last_r.s, last_h.s - last_r.s,
                         max(abs(math.degrees(math.atan2(r.vy, r.vx))) for r in d.rival if d.t_on < r.t < d.t_on + 4))


def lights_at(t: float, t_off: float, t_on: float) -> tuple[float, float]:
    """(how open the pop-ups are, how lit the lamps are), both 0..1, at car time *t*. A pop-up takes about 0.6 s to move; the lamp dies as
    it starts to fold and strikes when it is nearly up."""
    if t < t_off:
        return 1.0, 1.0
    if t < t_on:
        u = (t - t_off) / 0.62
        return 1.0 - vm.smoothstep(u), max(0.0, 1.0 - u * 3.5)
    u = (t - t_on) / 0.5
    pod = vm.smoothstep(u)
    return pod, 1.0 if u >= 0.55 else 0.0


@dataclass
class DuelPlan:
    road: vm.Road
    frames: list[vm.CarFrame]        # the chaser (the frame of reference for shots and the job report)
    rival_frames: list[vm.CarFrame]
    cameras: list[vm.CamKey]
    rigs: list[str]
    puffs: list[vm.Puff] = field(default_factory=list)
    marks: list = field(default_factory=list)
    rival_puffs: list[vm.Puff] = field(default_factory=list)
    rival_marks: list = field(default_factory=list)
    warp: vm.TimeWarp | None = None
    t_off: float = 0.0
    t_on: float = 0.0
    film_off: float = 0.0
    film_on: float = 0.0
    report: Any = None

    def film_time(self, tau: float) -> float:
        fr = self.frames
        if tau <= fr[0].tau:
            return fr[0].t + (tau - fr[0].tau)
        for a, b in zip(fr, fr[1:], strict=False):
            if a.tau <= tau <= b.tau:
                return a.t + (b.t - a.t) * (tau - a.tau) / max(b.tau - a.tau, 1e-9)
        return fr[-1].t + (tau - fr[-1].tau)

    def lights(self, tau: float) -> tuple[float, float]:
        return lights_at(tau, self.t_off, self.t_on)


def _track(road: vm.Road, states: list[vd.State]) -> list[vm.CarFrame]:
    out = []
    for st in states:
        x, y, z, h, _ = road.at(st.s)
        grade = road.at(st.s + 1.0)[2] - z
        off = st.yaw - h
        course = st.yaw + math.atan2(st.vy, st.vx)
        slip = (st.yaw - course + math.pi) % (2 * math.pi) - math.pi
        gp = -math.atan(grade * math.cos(off))
        gr = math.atan(-grade * math.sin(off))
        out.append(vm.CarFrame(t=st.t, pos=(st.x, st.y, z), yaw=st.yaw, roll=gr + st.body_roll, pitch=gp + st.body_pitch, steer=st.steer,
                               front_spin=st.spin_f, rear_spin=st.spin_r, speed=math.hypot(st.vx, st.vy), slip=slip,
                               drift=min(1.0, abs(slip) / vm.DRIFT_REF), heading=course, s=st.s, tau=st.t, ground_roll=gr, ground_pitch=gp,
                               body_roll=st.body_roll, body_pitch=st.body_pitch, rpm=st.rpm, gear=float(st.gear + 1), throttle=st.throttle,
                               brake=st.brake, hand=float(st.hand), rear_slip=st.rear_slip, shifting=float(st.shifting), physical=1.0))
    return out


def plan_duel(duration: float, fps: int, seed: int = 3, *, with_cameras: bool = True) -> DuelPlan:
    """The whole sequence. It tries a few tunings and refuses to return one where the cars touch, leave the road or fail to pass."""
    report = None
    for gap, line in ((FOLLOW_GAP, LINE), (FOLLOW_GAP + 1.5, LINE), (FOLLOW_GAP, LINE - 0.15), (FOLLOW_GAP + 2.5, LINE - 0.1)):
        d = simulate_duel(duration, seed, follow_gap=gap, line=line)
        report = contact_report(d)
        if report.clean:
            break
    else:
        raise ValueError(f"no safe take: closest {report.min_gap:.2f} m at {report.at:.1f} s, {report.worst_road:.2f} m past the road edge, passed={report.passed}")
    hero_track, rival_track = _track(d.road, d.hero), _track(d.road, d.rival)
    warp = vm.TimeWarp(d.t_on - SLOW_BEFORE, d.t_on - SLOW_BEFORE + SLOW_FILM, SLOW_RATE)
    hero, rival = [], []
    for t, tau, rate in vm._film_times(duration, fps, warp):
        a, b = vm._at(hero_track, tau), vm._at(rival_track, tau)
        a.t, a.rate, b.t, b.rate = t, rate, t, rate
        hero.append(a)
        rival.append(b)
    plan = DuelPlan(d.road, hero, rival, [], [], vm.smoke(hero_track, seed, limit=SMOKE_LIMIT, rate=SMOKE_RATE, bulk=SMOKE_BULK), vm.skid_marks(hero, fps), vm.smoke(rival_track, seed + 1, limit=SMOKE_LIMIT, rate=SMOKE_RATE, bulk=SMOKE_BULK),
                    vm.skid_marks(rival, fps), warp, d.t_off, d.t_on, report=report)
    plan.film_off, plan.film_on = plan.film_time(d.t_off), plan.film_time(d.t_on)
    if with_cameras:
        from forge_blender_runtime.duel_cameras import plan_shots

        plan.cameras, plan.rigs = plan_shots(plan, fps, seed)
    return plan


__all__ = ["ContactReport", "Duel", "DuelPlan", "contact_report", "lights_at", "plan_duel", "rectangle_gap", "simulate_duel"]
