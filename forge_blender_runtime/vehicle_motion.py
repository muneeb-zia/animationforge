"""Vehicle shots, pure Python (no bpy): the road, the car's drift, smoke, skid marks and the cameras.

Everything a Blender vehicle shot needs to *place* is computed here from a small spec and a seed, so it can be unit
tested without Blender and is identical on every run (the render cache depends on that).

Conventions (metres, radians, Z up, right-handed):
* The car faces +X when its yaw is 0; ``yaw`` rotates counter-clockwise seen from above (a left turn increases it).
* The road is a centre line in the XY plane with a height ``z``; ``kappa`` (1/m) is positive for a left turn.
* Car pose ``roll`` is about the forward axis (positive leans to the car's RIGHT, i.e. outwards in a left turn),
  ``pitch`` about the left axis (positive = nose down).

Drift model (cinematic, not a physics simulation): the car's centre of mass follows the road with a small lateral
line change, while the body yaws *beyond* the direction of travel (the slip angle) with the nose pointing into the
corner and the front wheels counter-steered. Each corner gets a "flick" (a short swing the other way, the way real
drifters load the car), a held slip angle through the middle and a recovery.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, fields

GRAVITY = 9.81
WHEELBASE = 2.4
WHEEL_RADIUS = 0.31
ROAD_STEP = 0.5            # m between centre-line samples
ROAD_WIDTH = 7.4
EASE = 10.0                # m over which curvature ramps in and out of a corner
MAX_PUFFS = 760
DRIFT_REF = math.radians(34.0)   # a slip angle at or beyond this counts as a full drift (drives smoke, marks, spin)

SPEEDS = {"cruise": 14.0, "drift": 22.0, "race": 32.0}   # m/s
SLOWMO_RATE = 0.3          # playback speed at the bottom of the speed ramp
SIM_HZ = 240               # the car is simulated at this rate in car time, then sampled for the film


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def bump(u: float, rise: float = 0.2, fall: float = 0.2) -> float:
    """0 -> 1 -> 0 over u in [0, 1] with smooth shoulders."""
    return smoothstep(u / rise) * (1.0 - smoothstep((u - (1.0 - fall)) / fall))


# ── the road ────────────────────────────────────────────


@dataclass
class Corner:
    s0: float            # arc length where the full-curvature part begins
    s1: float            # ... and ends
    direction: int       # +1 left, -1 right
    radius: float

    @property
    def turn(self) -> float:
        return (self.s1 - self.s0) / self.radius


@dataclass
class Road:
    s: list[float]
    x: list[float]
    y: list[float]
    z: list[float]
    heading: list[float]
    kappa: list[float]
    corners: list[Corner]
    width: float = ROAD_WIDTH

    @property
    def length(self) -> float:
        return self.s[-1]

    def _index(self, s: float) -> tuple[int, float]:
        s = min(max(s, 0.0), self.s[-1] - 1e-6)
        i = int(s / ROAD_STEP)
        return i, (s - self.s[i]) / ROAD_STEP

    def at(self, s: float) -> tuple[float, float, float, float, float]:
        """(x, y, z, heading, kappa) at arc length *s* (linear between samples)."""
        i, f = self._index(s)
        lerp = lambda a: a[i] + (a[i + 1] - a[i]) * f  # noqa: E731
        return lerp(self.x), lerp(self.y), lerp(self.z), lerp(self.heading), lerp(self.kappa)


def build_road(*, lead: float, distance: float, tail: float, corners: int, seed: int, hairpin: bool = False,
               descent: float = 0.05, sweep: float | None = None, feature: int | None = None, feature_turn: float = 0.0) -> Road:
    """A mountain road: *lead* m of straight before the car starts, then *distance* m holding *corners* corners
    (alternating directions, sized to fit), then *tail* m of road after the car has passed. *sweep* is a corner radius in metres:
    corners that real physics can hold a long drift through, with the straights filling whatever is left of *distance*."""
    rng = random.Random(f"road:{seed}")
    corners = max(0, min(corners, 6 if sweep else 4))
    if sweep and corners:
        plan = [("straight", lead + 0.07 * distance, 0.0)]
        direction = rng.choice((-1, 1))
        arcs = [(sweep * rng.uniform(0.9, 1.15), math.radians(rng.uniform(80, 115))) for _ in range(corners)]
        if feature is not None and feature < corners:  # one big corner the story needs room in
            arcs[feature] = (sweep * 1.2, feature_turn)
        gap = max(30.0, (distance * 0.93 - sum(r * a for r, a in arcs)) / max(1, corners))
        for i, (radius, turn) in enumerate(arcs):
            plan.append(("corner", radius, direction * turn))
            direction = -direction
            if i < corners - 1:
                plan.append(("straight", gap, 0.0))
        plan.append(("straight", gap + tail, 0.0))
        return _lay_road(plan, descent, rng)
    lead_in, between, exit_run = 0.14 * distance, 0.12 * distance, 0.10 * distance
    if corners == 0:
        plan: list[tuple[str, float, float]] = [("straight", lead + distance + tail, 0.0)]
    else:
        arc = (distance - lead_in - between * (corners - 1) - exit_run) / corners
        plan = [("straight", lead + lead_in, 0.0)]
        direction = rng.choice((-1, 1))
        for i in range(corners):
            turn = math.radians(rng.uniform(85, 125) + (45 if hairpin and i == 0 else 0))
            radius = max(13.0, arc / turn)
            turn = arc / radius
            plan.append(("corner", radius, direction * turn))
            direction = -direction
            if i < corners - 1:
                plan.append(("straight", between, 0.0))
        plan.append(("straight", exit_run + tail, 0.0))
    return _lay_road(plan, descent, rng)


def _lay_road(plan: list[tuple[str, float, float]], descent: float, rng: random.Random) -> Road:
    """Integrate curvature -> heading -> position."""
    s_list, xs, ys, zs, hs, ks = [0.0], [0.0], [0.0], [0.0], [0.0], [0.0]
    found: list[Corner] = []
    s = h = x = y = z = 0.0
    wobble = rng.uniform(0, 6.28)
    for kind, a, b in plan:
        if kind == "straight":
            n = max(1, round(a / ROAD_STEP))
            for _ in range(n):
                s, x, y = s + ROAD_STEP, x + ROAD_STEP * math.cos(h), y + ROAD_STEP * math.sin(h)
                z -= descent * ROAD_STEP * (1 + 0.35 * math.sin(s / 38 + wobble))
                s_list.append(s); xs.append(x); ys.append(y); zs.append(z); hs.append(h); ks.append(0.0)  # noqa: E702
        else:
            radius, signed_turn = a, b
            direction = 1 if signed_turn > 0 else -1
            arc_len = abs(signed_turn) * radius
            n = max(1, round(arc_len / ROAD_STEP))
            start = s
            for i in range(n):
                local = (i + 0.5) * ROAD_STEP
                ramp = smoothstep(local / EASE) * (1 - smoothstep((local - (arc_len - EASE)) / EASE))
                kap = direction * ramp / radius
                h += kap * ROAD_STEP
                s, x, y = s + ROAD_STEP, x + ROAD_STEP * math.cos(h), y + ROAD_STEP * math.sin(h)
                z -= descent * ROAD_STEP * (1 + 0.35 * math.sin(s / 38 + wobble))
                s_list.append(s); xs.append(x); ys.append(y); zs.append(z); hs.append(h); ks.append(kap)  # noqa: E702
            found.append(Corner(start + EASE * 0.5, s - EASE * 0.5, direction, radius))
    return Road(s_list, xs, ys, zs, hs, ks, found)


# ── the car ─────────────────────────────────────────────


@dataclass
class CarFrame:
    t: float
    pos: tuple[float, float, float]        # centre of the car's footprint, on the road surface
    yaw: float
    roll: float
    pitch: float
    steer: float                           # front wheel angle relative to the body
    front_spin: float                      # accumulated wheel rotation, radians
    rear_spin: float
    speed: float
    slip: float                            # signed slip angle (body yaw - direction of travel)
    drift: float                           # 0..1 how hard it is drifting right now
    heading: float                         # direction of travel
    s: float
    tau: float = 0.0                       # car time (differs from film time t inside a slow-motion ramp)
    rate: float = 1.0                      # playback speed at this frame (1 = real time, 0.3 = slow motion)
    # from the physics (vehicle_dynamics); zero for a scripted car
    ground_roll: float = 0.0               # the road plane under the wheels, in the car's own axes
    ground_pitch: float = 0.0
    body_roll: float = 0.0                 # the body on its springs, over those wheels
    body_pitch: float = 0.0
    rpm: float = 0.0
    gear: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    hand: float = 0.0
    rear_slip: float = 0.0
    shifting: float = 0.0
    physical: float = 0.0


@dataclass
class DriftSpec:
    duration: float = 6.0
    fps: int = 24
    mode: str = "drift"                    # cruise | drift | race
    speed: float | None = None             # m/s override
    drift_angle_deg: float = 34.0
    corners: int = 2
    hairpin: bool = False
    seed: int = 0
    slowmo: bool = True                    # a speed ramp to slow motion through the first corner's apex (drift only)
    physics: bool = False                  # simulate tyres, gears and a driver (vehicle_dynamics) instead of scripting the slide


def _flick(s: float, corner: Corner) -> float:
    """Pre-corner swing the other way (the 'Scandinavian flick'), -1..0 as a signed fraction of the slip angle."""
    a, b = corner.s0 - 11.0, corner.s0 + 1.0
    return -0.42 * bump((s - a) / (b - a), 0.45, 0.55)


def slip_at(s: float, road: Road, max_slip: float) -> float:
    """Signed slip angle (rad) at arc length *s* for a road's corners; 0 on straights."""
    total = 0.0
    for c in road.corners:
        u = (s - c.s0) / max(c.s1 - c.s0, 1e-6)
        hold = bump(u, 0.16, 0.22) if 0.0 <= u <= 1.0 else 0.0
        total += c.direction * max_slip * (hold + _flick(s, c))
    return total


def _line_offset(s: float, road: Road) -> float:
    """Lateral line change (m, left positive): out wide on entry, tight to the inside at the apex."""
    off = 0.0
    for c in road.corners:
        span = c.s1 - c.s0
        entry = bump((s - (c.s0 - 8.0)) / (0.45 * span + 8.0), 0.5, 0.5)
        apex = bump((s - (c.s0 + 0.2 * span)) / (0.8 * span + 4.0), 0.4, 0.5)
        off += c.direction * (-1.1 * entry + 1.5 * apex)
    return off


def _simulate(spec: DriftSpec, road: Road, v0: float, max_slip: float, tau_end: float) -> list[CarFrame]:
    """The car in car time at ``SIM_HZ`` (``t`` = ``tau`` here): position, body angles, wheels, speed."""
    drifting = spec.mode == "drift"
    dt = 1.0 / SIM_HZ
    out: list[CarFrame] = []
    s, prev_v = 70.0, v0
    roll_f = pitch_f = spin_f = spin_r = 0.0
    for i in range(int(tau_end * SIM_HZ) + 2):
        t = i * dt
        x0, y0, z0, h0, k0 = road.at(s)
        v = v0 * (1.0 - 0.12 * min(1.0, abs(k0) * 28.0)) if drifting else v0
        if drifting and not any(c.s0 - 14 < s < c.s1 for c in road.corners):
            v = v0 * 1.04
        slip = slip_at(s, road, max_slip)
        drift = min(1.0, abs(slip) / DRIFT_REF)
        lat = _line_offset(s, road) if drifting else 0.0
        nx, ny = -math.sin(h0), math.cos(h0)
        bounce = 0.012 * math.sin(2 * math.pi * 2.3 * t) * (0.4 + drift)    # suspension working over the surface
        pos = (x0 + nx * lat, y0 + ny * lat, z0 + bounce)
        accel = (v - prev_v) / dt if i else 0.0
        slope = math.atan2(road.at(s + 1.0)[2] - z0, 1.0)
        roll_t = max(-0.08, min(0.08, k0 * v * v / GRAVITY * 0.1)) + 0.03 * (slip / DRIFT_REF) * drift
        pitch_t = -slope - max(-0.05, min(0.05, accel * 0.004))
        k = 1 - math.exp(-dt / 0.16)  # body settles over ~0.16 s: weight, not a rigid jump
        roll_f += (roll_t - roll_f) * k
        pitch_f += (pitch_t - pitch_f) * k
        steer = max(-0.62, min(0.62, -slip * 0.95 + k0 * WHEELBASE))
        spin_f += v / WHEEL_RADIUS * dt
        spin_r += v / WHEEL_RADIUS * dt * (1.0 + 0.9 * drift)   # rear wheels spin up while sliding
        out.append(CarFrame(t, pos, h0 + slip, roll_f, pitch_f, steer, spin_f, spin_r, v, slip, drift, h0, s, tau=t))
        prev_v = v
        s += v * dt
    return out


def _at(track: list[CarFrame], tau: float) -> CarFrame:
    """The simulated car at car time *tau* (linear between simulation steps)."""
    x = min(max(tau * SIM_HZ, 0.0), len(track) - 1.000001)
    i = int(x)
    u = x - i
    a, b = track[i], track[i + 1]

    def m(p: float, q: float) -> float:
        return p + (q - p) * u

    values = {}
    for field_ in fields(CarFrame):
        pa, pb = getattr(a, field_.name), getattr(b, field_.name)
        values[field_.name] = (tuple(m(x, y) for x, y in zip(pa, pb, strict=True)) if isinstance(pa, tuple)
                               else pb if field_.name in ("gear", "shifting", "hand") else m(pa, pb))
    values["tau"] = tau
    return CarFrame(**values)


@dataclass
class TimeWarp:
    """A speed ramp: playback slows to ``rate`` between film times ``t0`` and ``t1`` (smooth in and out)."""
    t0: float
    t1: float
    rate: float = SLOWMO_RATE

    def rate_at(self, t: float) -> float:
        if not self.t0 < t < self.t1:
            return 1.0
        return 1.0 - (1.0 - self.rate) * bump((t - self.t0) / (self.t1 - self.t0), 0.22, 0.22)


def _warp_for(spec: DriftSpec, road: Road, track: list[CarFrame]) -> TimeWarp | None:
    """Centre the slow motion on the first corner's apex, leaving room for a fly-by before and an exit after."""
    if spec.mode != "drift" or not spec.slowmo or not road.corners or spec.duration < 5.0:
        return None
    c = road.corners[0]
    mid = (c.s0 + c.s1) / 2
    tau_apex = next((f.tau for f in track if f.s >= mid), None)
    if tau_apex is None:
        return None
    length = min(2.0, 0.32 * spec.duration)
    area = length * sum(bump((k + 0.5) / 200, 0.22, 0.22) for k in range(200)) / 200
    t_c = tau_apex + (1.0 - SLOWMO_RATE) * area / 2   # film time at which the apex is reached
    t0 = min(max(t_c - length / 2, 1.2), spec.duration - 1.4 - length)
    return TimeWarp(t0, t0 + length) if t0 >= 1.0 else None


def _film_times(duration: float, fps: int, warp: TimeWarp | None) -> list[tuple[float, float, float]]:
    """(film time, car time, rate) for every film frame: car time is the integral of the playback rate."""
    n = max(2, round(duration * fps))
    out, tau, sub = [], 0.0, 8
    for i in range(n):
        t = i / fps
        out.append((t, tau, warp.rate_at(t) if warp else 1.0))
        for k in range(sub):
            tk = t + (k + 0.5) / (fps * sub)
            tau += (warp.rate_at(tk) if warp else 1.0) / (fps * sub)
    return out


PHYSICS_RADIUS = 45.0      # metres: long corners a real car can hold a slide through at 60-70 km/h
CORNER_G = 0.74            # how hard the driver is willing to corner, in g


def _plan_physical(spec: DriftSpec) -> tuple[Road, list[CarFrame], list[CarFrame], TimeWarp | None]:
    """The car driven by real forces (vehicle_dynamics), turned into the frames everything else reads."""
    from forge_blender_runtime import vehicle_dynamics as vd

    road = build_road(lead=70.0, distance=20.0 * spec.duration, tail=110.0, corners=spec.corners, seed=spec.seed,
                      sweep=PHYSICS_RADIUS)
    max_slip = math.radians(spec.drift_angle_deg)

    def want_speed(s: float) -> float:
        best = vd.VMAX
        for c in road.corners:
            vc = math.sqrt(CORNER_G * GRAVITY * c.radius)
            if s < c.s0:
                best = min(best, math.sqrt(vc * vc + 2 * 6.5 * (c.s0 - s)))
            elif s <= c.s1:
                best = min(best, vc)
        return best

    states = vd.simulate(road, lambda s: slip_at(s, road, max_slip), lambda s: _line_offset(s, road), want_speed,
                         spec.duration + 0.5, v0=22.0)
    track: list[CarFrame] = []
    for st in states:
        x, y, z, h, _ = road.at(st.s)
        grade = road.at(st.s + 1.0)[2] - z
        off = st.yaw - h
        course = st.yaw + math.atan2(st.vy, st.vx)
        slip = (st.yaw - course + math.pi) % (2 * math.pi) - math.pi
        ground_pitch = -math.atan(grade * math.cos(off))   # the road plane, whichever way the car points on it
        ground_roll = math.atan(-grade * math.sin(off))
        track.append(CarFrame(
            t=st.t, pos=(st.x, st.y, z), yaw=st.yaw, roll=ground_roll + st.body_roll, pitch=ground_pitch + st.body_pitch,
            steer=st.steer, front_spin=st.spin_f, rear_spin=st.spin_r, speed=math.hypot(st.vx, st.vy), slip=slip,
            drift=min(1.0, abs(slip) / DRIFT_REF), heading=course, s=st.s, tau=st.t, ground_roll=ground_roll,
            ground_pitch=ground_pitch, body_roll=st.body_roll, body_pitch=st.body_pitch, rpm=st.rpm, gear=float(st.gear + 1),
            throttle=st.throttle, brake=st.brake, hand=float(st.hand), rear_slip=st.rear_slip, shifting=float(st.shifting), physical=1.0))
    frames = []
    for t, tau, rate in _film_times(spec.duration, spec.fps, None):
        f = _at(track, tau)
        f.t, f.rate = t, rate
        frames.append(f)
    return road, frames, track, None


def plan_motion(spec: DriftSpec) -> tuple[Road, list[CarFrame], list[CarFrame], TimeWarp | None]:
    """(road, film frames, the car-time simulation, the speed ramp or None)."""
    if spec.physics:
        return _plan_physical(spec)
    v0 = spec.speed or SPEEDS.get(spec.mode, SPEEDS["drift"])
    drifting = spec.mode == "drift"
    # the speed ramp makes the film cover less road than real time would: plan the corners for the shorter run
    ramp = min(2.0, 0.32 * spec.duration) * 0.5 if (drifting and spec.slowmo and spec.duration >= 5.0) else 0.0
    road = build_road(lead=70.0, distance=v0 * (spec.duration - ramp), tail=110.0,
                      corners=spec.corners if spec.mode != "cruise" else min(spec.corners, 1), seed=spec.seed,
                      hairpin=spec.hairpin and drifting)
    max_slip = math.radians(spec.drift_angle_deg) if drifting else math.radians(4.0 if spec.mode == "race" else 2.5)
    track = _simulate(spec, road, v0, max_slip, spec.duration + 0.5)
    warp = _warp_for(spec, road, track)
    frames = []
    for t, tau, rate in _film_times(spec.duration, spec.fps, warp):
        f = _at(track, tau)
        f.t, f.rate = t, rate
        frames.append(f)
    return road, frames, track, warp


def plan_car(spec: DriftSpec) -> tuple[Road, list[CarFrame]]:
    """Road and per-frame car poses for a shot of ``spec.duration`` seconds (film time, speed ramp applied)."""
    road, frames, _track, _warp = plan_motion(spec)
    return road, frames


def wheel_points(frame: CarFrame) -> dict[str, tuple[float, float, float]]:
    """World positions where the four tyres touch the road (front left/right, rear left/right)."""
    c, s = math.cos(frame.yaw), math.sin(frame.yaw)
    out = {}
    for name, (fx, fy) in {"fl": (WHEELBASE / 2, 0.82), "fr": (WHEELBASE / 2, -0.82),
                           "rl": (-WHEELBASE / 2, 0.82), "rr": (-WHEELBASE / 2, -0.82)}.items():
        out[name] = (frame.pos[0] + fx * c - fy * s, frame.pos[1] + fx * s + fy * c, frame.pos[2])
    return out


# ── smoke and skid marks ───────────────────────────────


@dataclass
class Puff:
    start: float                    # car time, seconds (the renderer maps car time to film frames)
    life: float                     # car seconds
    origin: tuple[float, float, float]
    velocity: tuple[float, float, float]
    size0: float
    size1: float
    alpha: float


PUFFS_PER_SECOND = 22.0             # per sliding rear tyre at full drift


def smoke(track: list[CarFrame], seed: int, *, limit: int = MAX_PUFFS, rate: float = PUFFS_PER_SECOND, bulk: float = 1.0) -> list[Puff]:
    """Tyre smoke from the car-time simulation, so it billows in slow motion exactly as it would in real time. A long film spends its *limit* on fewer, larger puffs (*rate*, *bulk*)."""
    rng = random.Random(f"smoke:{seed}")
    puffs: list[Puff] = []
    carry = {"rl": 0.0, "rr": 0.0}
    dt = 1.0 / SIM_HZ
    for f in track:
        if f.drift < 0.12:
            continue
        pts = wheel_points(f)
        vx, vy = math.cos(f.heading) * f.speed, math.sin(f.heading) * f.speed
        for wheel in ("rl", "rr"):
            carry[wheel] += rate * f.drift * dt
            while carry[wheel] >= 1.0 and len(puffs) < limit:
                carry[wheel] -= 1.0
                jx, jy = rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25)
                puffs.append(Puff(
                    start=f.tau, life=rng.uniform(1.6, 2.8),
                    origin=(pts[wheel][0] + jx, pts[wheel][1] + jy, pts[wheel][2] + 0.2),
                    velocity=(vx * 0.14 + rng.uniform(-0.8, 0.8) * bulk, vy * 0.14 + rng.uniform(-0.8, 0.8) * bulk,
                              rng.uniform(0.35, 0.9) * bulk),
                    size0=rng.uniform(0.3, 0.5) * bulk, size1=rng.uniform(1.5, 2.6) * (0.7 + 0.4 * f.drift) * bulk,
                    alpha=rng.uniform(0.3, 0.52) * (0.5 + 0.5 * f.drift) / bulk))
    return puffs


def skid_marks(frames: list[CarFrame], fps: int) -> list[tuple[int, tuple[float, float, float], tuple[float, float, float],
                                                                 tuple[float, float, float], tuple[float, float, float]]]:
    """Dark road marks as (frame index it appears at, a_left, b_left, a_right, b_right): one short segment per frame
    for both rear tyres while sliding, revealed as the car passes."""
    marks = []
    for i in range(1, len(frames)):
        if frames[i].drift < 0.3 or frames[i - 1].drift < 0.3:
            continue
        a, b = wheel_points(frames[i - 1]), wheel_points(frames[i])
        lift = lambda p: (p[0], p[1], p[2] + 0.012)  # noqa: E731
        marks.append((i, lift(a["rl"]), lift(b["rl"]), lift(a["rr"]), lift(b["rr"])))
    return marks


# ── cameras ─────────────────────────────────────────────

CAMERA_RIGS = ("roadside", "chase", "chase_low", "side_track", "rear_low", "front_low", "aerial", "orbit", "wheel", "road_level")
TOUGE_CUT = (("front_low", 0.14), ("road_level", 0.13), ("wheel", 0.1), ("chase_low", 0.12), ("rear_low", 0.12),
             ("road_level", 0.1), ("front_low", 0.1), ("wheel", 0.09), ("rear_low", 0.1))
# Without a speed ramp (cruise, race, short shots) the cinematic cut is a fixed sequence of shares of the shot:
CINEMATIC = (("roadside", 0.30), ("chase_low", 0.25), ("wheel", 0.20), ("front_low", 0.25))
CAR_CLEARANCE = {"wheel": 1.2}      # rigs allowed closer than the default 2.3 m to the car's centre


@dataclass
class CamKey:
    pos: tuple[float, float, float]
    target: tuple[float, float, float]
    lens: float


def _fwd(heading: float) -> tuple[float, float]:
    return math.cos(heading), math.sin(heading)


def _side_of(f: CarFrame, road: Road) -> int:
    """+1 / -1: the left/right side of the road on the outside of the corner the car is in (or the next one)."""
    c = next((c for c in road.corners if f.s < c.s1 + 15.0), road.corners[-1] if road.corners else None)
    return -(c.direction if c else 1)


def _rig_key(rig: str, f: CarFrame, frames: list[CarFrame], road: Road, first: int, last: int, anchor: int,
             sign: int) -> CamKey:
    """Ideal (unsmoothed) camera for *rig* at car frame *f*. *sign* is +1 when the outside of the corner is the car's
    left. *first*/*last* bound the cut (the orbit sweeps across it); *anchor* is where a static camera stands."""
    fx, fy = _fwd(f.heading)
    lx, ly = -fy, fx
    p = f.pos
    car_mid = (p[0], p[1], p[2] + 0.5)
    if rig == "chase":
        return CamKey((p[0] - fx * 9.0 + lx * 0.6, p[1] - fy * 9.0 + ly * 0.6, p[2] + 3.4),
                      (p[0] + fx * 3.0, p[1] + fy * 3.0, p[2] + 0.7), 32)
    if rig == "chase_low":
        # beside the smoke trail, not in it, and high enough to see the car over its own smoke
        return CamKey((p[0] - fx * 6.5 + lx * sign * 3.0, p[1] - fy * 6.5 + ly * sign * 3.0, p[2] + 1.7),
                      (p[0] + fx * 3.0, p[1] + fy * 3.0, p[2] + 0.6), 30)
    if rig == "rear_low":
        return CamKey((p[0] - fx * 5.0 - lx * sign * 1.1, p[1] - fy * 5.0 - ly * sign * 1.1, p[2] + 0.62),
                      (p[0] + fx * 2.0, p[1] + fy * 2.0, p[2] + 0.55), 24)
    if rig == "front_low":
        return CamKey((p[0] + fx * 8.0 + lx * sign * 1.7, p[1] + fy * 8.0 + ly * sign * 1.7, p[2] + 0.6), car_mid, 28)
    if rig == "road_level":
        # a hand's width above the asphalt, close, ahead of the rear wheel: the road streaks past and the car looms
        return CamKey((p[0] - fx * 3.8 - lx * sign * 1.5, p[1] - fy * 3.8 - ly * sign * 1.5, p[2] + 0.2),
                      (p[0] + fx * 0.6, p[1] + fy * 0.6, p[2] + 0.62), 22)
    if rig == "aerial":
        return CamKey((p[0] - fx * 12 + lx * sign * 5, p[1] - fy * 12 + ly * sign * 5, p[2] + 14.0), car_mid, 35)
    if rig == "side_track":
        return CamKey((p[0] + fx * 3.0 - lx * sign * 10.0, p[1] + fy * 3.0 - ly * sign * 10.0, p[2] + 2.3),
                      (p[0] - fx * 0.5, p[1] - fy * 0.5, p[2] + 0.55), 50)
    if rig == "orbit":
        # sweep around the outside of the car, from its front quarter to its rear quarter, at hero distance
        u = (frames.index(f) - first) / max(1, last - first) if f in frames else 0.5
        phi = math.radians(28 + 95 * smoothstep(u))
        ox, oy = lx * sign, ly * sign
        r = 6.2
        return CamKey((p[0] + r * (fx * math.cos(phi) + ox * math.sin(phi)),
                       p[1] + r * (fy * math.cos(phi) + oy * math.sin(phi)), p[2] + 1.0 + 0.5 * u), car_mid, 32)
    if rig == "wheel":
        # bolted to the body (follows the yaw, not the road): low beside the rear wheel, looking along the flank
        cy, sy = math.cos(f.yaw), math.sin(f.yaw)
        side = -sign  # the inside flank faces the camera's sweep through the corner

        def body(x: float, y: float, z: float) -> tuple[float, float, float]:
            return (p[0] + x * cy - y * sy, p[1] + x * sy + y * cy, p[2] + z)

        return CamKey(body(-3.4, side * 2.3, 0.5), body(1.8, side * 0.7, 0.55), 22)
    # roadside: low on the gravel shoulder, ahead of the car, which sweeps close past the lens
    a = frames[min(anchor, len(frames) - 1)]
    x, y, z, h, _ = road.at(a.s)
    ax, ay = -math.sin(h), math.cos(h)
    return CamKey((x + ax * sign * 4.6, y + ay * sign * 4.6, z + 0.8), car_mid, 26)


def _mix(a: tuple[float, float, float], b: tuple[float, float, float], k: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def _rig_names(frames: list[CarFrame], rig: str, warp: TimeWarp | None) -> list[str]:
    """The rig used by each film frame: one named rig, or the cinematic cut sequence. With a speed ramp the orbit
    holds the whole slow motion, a fly-by leads into it and the wheel cam, the low chase and the low front follow."""
    n = len(frames)
    if rig == "touge":  # every set-up stays on the carriageway: a pass has a wall on one side and a drop on the other
        edges, acc = [], 0.0
        for name, share in TOUGE_CUT:
            acc += share
            edges.append((name, acc))
        return [next((nm for nm, e in edges if i / max(1, n - 1) <= e + 1e-9), edges[-1][0]) for i in range(n)]
    if rig != "cinematic":
        return [rig if rig in CAMERA_RIGS else "chase"] * n
    if warp is None:
        edges, acc = [], 0.0
        for name, share in CINEMATIC:
            acc += share
            edges.append((name, acc))
        return [next((nm for nm, e in edges if i / max(1, n - 1) <= e + 1e-9), edges[-1][0]) for i in range(n)]
    duration = frames[-1].t
    t0, t1 = warp.t0 - 0.05, warp.t1 + 0.05
    rest = duration - t1
    after = [("wheel", 0.36), ("chase_low", 0.30), ("front_low", 0.34)] if rest >= 2.6 else \
        [("wheel", 0.45), ("front_low", 0.55)]
    names = []
    for f in frames:
        if f.t < t0:
            names.append("roadside")
        elif f.t < t1:
            names.append("orbit")
        else:
            u, acc = (f.t - t1) / max(rest, 1e-6), 0.0
            for name, share in after:
                acc += share
                if u <= acc + 1e-9:
                    names.append(name)
                    break
            else:
                names.append(after[-1][0])
    return names


def _above_road(pos: tuple[float, float, float], road: Road, s: float, clear: float = 0.14) -> tuple[float, float, float]:
    """A camera over the carriageway stays above it. Heights relative to the car go wrong on a grade: on a downhill pass, 4 m
    behind the car is higher than the car, and a lens "20 cm off the road" was under it, filming the inside of the hill."""
    best, height = 1e9, None
    for k in range(-12, 13):
        x, y, z, _, _ = road.at(max(0.0, min(road.length - 1, s + k)))
        d = (x - pos[0]) ** 2 + (y - pos[1]) ** 2
        if d < best:
            best, height = d, z
    if height is None or best > (road.width / 2 + 2.0) ** 2:
        return pos
    return (pos[0], pos[1], max(pos[2], height + clear))


def plan_cameras(frames: list[CarFrame], road: Road, fps: int, *, rig: str = "cinematic", seed: int = 0,
                 warp: TimeWarp | None = None) -> tuple[list[CamKey], list[str]]:
    """One camera pose per frame (smoothed, with handheld shake that grows with speed) and each frame's rig."""
    n = len(frames)
    names = _rig_names(frames, rig, warp)
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, n + 1):
        if i == n or names[i] != names[start]:
            runs.append((start, i - 1))
            start = i
    keys: list[CamKey] = []
    rng = random.Random(f"cam:{seed}")
    phases = [rng.uniform(0, 6.28) for _ in range(6)]
    for first, last in runs:
        prev: CamKey | None = None
        name = names[first]
        # roadside: stand where the car will be three quarters of the way through the cut, so it sweeps past the lens
        anchor = min(n - 1, first + int(0.78 * (last - first)) + 3)
        sign = _side_of(frames[min(anchor, n - 1)], road)
        for i in range(first, last + 1):
            f = frames[i]
            ideal = _rig_key(name, f, frames, road, first, last, anchor, sign)
            if prev is None or name in ("roadside", "orbit", "wheel"):
                key = ideal
            else:
                k = 1 - math.exp(-1 / fps / (0.4 if name == "aerial" else 0.12))
                key = CamKey(_mix(prev.pos, ideal.pos, k), ideal.target, ideal.lens)  # aim is never lagged
            key = CamKey(_above_road(key.pos, road, f.s), key.target, key.lens)
            prev = key
            near = {"wheel": 1.6, "chase_low": 1.3, "front_low": 1.2}.get(name, 1.0)
            amp = (0.012 * (f.speed / 20.0) + 0.02 * f.drift * (0.3 if name == "roadside" else 1.0)) * near * f.rate
            shake = tuple(amp * (math.sin(f.t * w + ph) + 0.5 * math.sin(f.t * w * 2.3 + ph * 1.7))
                          for w, ph in ((9.0, phases[0]), (7.3, phases[1]), (11.1, phases[2])))
            wob = tuple(amp * 1.5 * math.sin(f.t * w + ph) for w, ph in ((8.1, phases[3]), (6.7, phases[4]),
                                                                           (10.3, phases[5])))
            keys.append(CamKey(tuple(c + d for c, d in zip(key.pos, shake, strict=True)),  # type: ignore[arg-type]
                               tuple(c + d for c, d in zip(key.target, wob, strict=True)), key.lens))  # type: ignore[arg-type]
    return keys, names


@dataclass
class VehiclePlan:
    road: Road
    frames: list[CarFrame]
    cameras: list[CamKey]
    rigs: list[str]
    puffs: list[Puff] = field(default_factory=list)
    marks: list = field(default_factory=list)
    warp: TimeWarp | None = None

    def film_time(self, tau: float) -> float:
        """Film time at which car time *tau* is shown (inverse of the speed ramp; real time outside the shot)."""
        fr = self.frames
        if tau <= fr[0].tau:
            return fr[0].t + (tau - fr[0].tau)
        for a, b in zip(fr, fr[1:], strict=False):
            if a.tau <= tau <= b.tau:
                return a.t + (b.t - a.t) * (tau - a.tau) / max(b.tau - a.tau, 1e-9)
        return fr[-1].t + (tau - fr[-1].tau)


def plan_shot(spec: DriftSpec, *, camera: str = "cinematic") -> VehiclePlan:
    road, frames, track, warp = plan_motion(spec)
    cams, rigs = plan_cameras(frames, road, spec.fps, rig=camera, seed=spec.seed, warp=warp if camera == "cinematic" else None)
    return VehiclePlan(road, frames, cams, rigs, smoke(track, spec.seed), skid_marks(frames, spec.fps), warp)
