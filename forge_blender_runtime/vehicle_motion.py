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
from dataclasses import dataclass, field

GRAVITY = 9.81
WHEELBASE = 2.4
WHEEL_RADIUS = 0.31
ROAD_STEP = 0.5            # m between centre-line samples
ROAD_WIDTH = 7.4
EASE = 10.0                # m over which curvature ramps in and out of a corner
MAX_PUFFS = 320
DRIFT_REF = math.radians(34.0)   # a slip angle at or beyond this counts as a full drift (drives smoke, marks, spin)

SPEEDS = {"cruise": 14.0, "drift": 20.0, "race": 30.0}   # m/s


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
               descent: float = 0.05) -> Road:
    """A mountain road: *lead* m of straight before the car starts, then *distance* m holding *corners* corners
    (alternating directions, sized to fit), then *tail* m of road after the car has passed."""
    rng = random.Random(f"road:{seed}")
    corners = max(0, min(corners, 4))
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
    # integrate curvature -> heading -> position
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


def plan_car(spec: DriftSpec) -> tuple[Road, list[CarFrame]]:
    """Road and per-frame car poses for a shot of ``spec.duration`` seconds."""
    v0 = spec.speed or SPEEDS.get(spec.mode, SPEEDS["drift"])
    frames = max(2, round(spec.duration * spec.fps))
    dist = v0 * spec.duration
    drifting = spec.mode == "drift"
    road = build_road(lead=70.0, distance=dist, tail=110.0, corners=spec.corners if spec.mode != "cruise" else
                      min(spec.corners, 1), seed=spec.seed, hairpin=spec.hairpin and drifting)
    max_slip = math.radians(spec.drift_angle_deg) if drifting else math.radians(4.0 if spec.mode == "race" else 2.5)
    out: list[CarFrame] = []
    s = 70.0
    prev_v = v0
    roll_f = pitch_f = 0.0
    spin_f = spin_r = 0.0
    dt = 1.0 / spec.fps
    for i in range(frames):
        t = i * dt
        # speed: ease off into a corner, drive out of it
        x0, y0, z0, h0, k0 = road.at(s)
        v = v0 * (1.0 - 0.12 * min(1.0, abs(k0) * 28.0)) if drifting else v0
        if drifting and not any(c.s0 - 14 < s < c.s1 for c in road.corners):
            v = v0 * 1.04
        slip = slip_at(s, road, max_slip)
        drift = min(1.0, abs(slip) / DRIFT_REF)
        lat = _line_offset(s, road) if drifting else 0.0
        nx, ny = -math.sin(h0), math.cos(h0)
        pos = (x0 + nx * lat, y0 + ny * lat, z0)
        yaw = h0 + slip
        accel = (v - prev_v) / dt
        slope = math.atan2(road.at(s + 1.0)[2] - z0, 1.0)
        roll_t = max(-0.13, min(0.13, k0 * v * v / GRAVITY * 0.16)) + 0.06 * (slip / DRIFT_REF) * drift
        pitch_t = -slope - max(-0.05, min(0.05, accel * 0.004))
        k = 1 - math.exp(-dt / 0.16)  # body settles over ~0.16 s: weight, not a rigid jump
        roll_f += (roll_t - roll_f) * k
        pitch_f += (pitch_t - pitch_f) * k
        steer = max(-0.62, min(0.62, -slip * 0.95 + k0 * WHEELBASE))
        spin_f += v / WHEEL_RADIUS * dt
        spin_r += v / WHEEL_RADIUS * dt * (1.0 + 0.9 * drift)   # rear wheels spin up while sliding
        out.append(CarFrame(t, pos, yaw, roll_f, pitch_f, steer, spin_f, spin_r, v, slip, drift, h0, s))
        prev_v = v
        s += v * dt
    return road, out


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
    start: float                    # seconds
    life: float
    origin: tuple[float, float, float]
    velocity: tuple[float, float, float]
    size0: float
    size1: float
    alpha: float


def smoke(frames: list[CarFrame], fps: int, seed: int) -> list[Puff]:
    rng = random.Random(f"smoke:{seed}")
    puffs: list[Puff] = []
    carry = {"rl": 0.0, "rr": 0.0}
    for f in frames:
        if f.drift < 0.12:
            continue
        pts = wheel_points(f)
        vx, vy = math.cos(f.heading) * f.speed, math.sin(f.heading) * f.speed
        for wheel in ("rl", "rr"):
            carry[wheel] += 0.85 * f.drift
            while carry[wheel] >= 1.0 and len(puffs) < MAX_PUFFS:
                carry[wheel] -= 1.0
                jx, jy = rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3)
                puffs.append(Puff(
                    start=f.t + rng.uniform(0, 1 / fps), life=rng.uniform(1.0, 1.7),
                    origin=(pts[wheel][0] + jx, pts[wheel][1] + jy, pts[wheel][2] + 0.15),
                    velocity=(vx * 0.12 + rng.uniform(-0.6, 0.6), vy * 0.12 + rng.uniform(-0.6, 0.6),
                              rng.uniform(0.5, 1.3)),
                    size0=rng.uniform(0.18, 0.3), size1=rng.uniform(0.9, 1.5) * (0.7 + 0.5 * f.drift),
                    alpha=rng.uniform(0.16, 0.3) * (0.5 + 0.5 * f.drift)))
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

CAMERA_RIGS = ("roadside", "chase", "side_track", "rear_low", "front_low", "aerial")
CINEMATIC = (("roadside", 0.30), ("chase", 0.28), ("side_track", 0.24), ("front_low", 0.18))


@dataclass
class CamKey:
    pos: tuple[float, float, float]
    target: tuple[float, float, float]
    lens: float


def _fwd(heading: float) -> tuple[float, float]:
    return math.cos(heading), math.sin(heading)


def _rig_key(rig: str, f: CarFrame, frames: list[CarFrame], road: Road, i0: int, i1: int,
             sign: int) -> CamKey:
    """Ideal (unsmoothed) camera for *rig* at car frame *f*; *sign* = which side of the road the 'outside' is."""
    fx, fy = _fwd(f.heading)
    lx, ly = -fy, fx
    p = f.pos
    car_mid = (p[0], p[1], p[2] + 0.5)
    if rig == "chase":
        return CamKey((p[0] - fx * 9.0 + lx * 0.6, p[1] - fy * 9.0 + ly * 0.6, p[2] + 3.4),
                      (p[0] + fx * 3.0, p[1] + fy * 3.0, p[2] + 0.7), 32)
    if rig == "rear_low":
        return CamKey((p[0] - fx * 5.0 - lx * sign * 1.1, p[1] - fy * 5.0 - ly * sign * 1.1, p[2] + 0.62),
                      (p[0] + fx * 2.0, p[1] + fy * 2.0, p[2] + 0.55), 24)
    if rig == "front_low":
        return CamKey((p[0] + fx * 9.0 + lx * sign * 1.8, p[1] + fy * 9.0 + ly * sign * 1.8, p[2] + 0.7), car_mid, 30)
    if rig == "aerial":
        return CamKey((p[0] - fx * 12 + lx * sign * 5, p[1] - fy * 12 + ly * sign * 5, p[2] + 14.0), car_mid, 35)
    if rig == "side_track":
        return CamKey((p[0] + fx * 3.0 - lx * sign * 10.0, p[1] + fy * 3.0 - ly * sign * 10.0, p[2] + 2.3),
                      (p[0] - fx * 0.5, p[1] - fy * 0.5, p[2] + 0.55), 50)
    # roadside: fixed beside the road ahead of the car (set by the caller through i1), the car sweeps past it
    anchor = frames[min(i1, len(frames) - 1)]
    ax, ay = _fwd(anchor.heading)
    alx, aly = -ay, ax
    return CamKey((anchor.pos[0] - alx * sign * 8.5, anchor.pos[1] - aly * sign * 8.5, anchor.pos[2] + 1.75),
                  car_mid, 46)


def _mix(a: tuple[float, float, float], b: tuple[float, float, float], k: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def _rig_names(n: int, rig: str) -> list[str]:
    """The rig used by each of *n* frames: one named rig, or the cinematic cut sequence."""
    if rig != "cinematic":
        return [rig if rig in CAMERA_RIGS else "chase"] * n
    edges, acc = [], 0.0
    for name, share in CINEMATIC:
        acc += share
        edges.append((name, acc))
    return [next((nm for nm, e in edges if i / max(1, n - 1) <= e + 1e-9), edges[-1][0]) for i in range(n)]


def plan_cameras(frames: list[CarFrame], road: Road, fps: int, *, rig: str = "cinematic", seed: int = 0) -> tuple[
        list[CamKey], list[str]]:
    """One camera pose per frame (smoothed, with a little handheld shake) and the rig used for each frame."""
    n = len(frames)
    names = _rig_names(n, rig)
    # the 'outside' of the first corner decides which side the roadside / low cameras stand on
    sign = -(road.corners[0].direction if road.corners else 1)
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
        anchor = min(n - 1, (first + last) // 2 + int(0.5 * fps))   # roadside: stand where the car will be mid-run
        for i in range(first, last + 1):
            f = frames[i]
            ideal = _rig_key(name, f, frames, road, first, anchor, sign)
            if prev is None or name == "roadside":
                key = ideal
            else:
                k = 1 - math.exp(-1 / fps / (0.4 if name == "aerial" else 0.14))
                key = CamKey(_mix(prev.pos, ideal.pos, k), ideal.target, ideal.lens)  # aim is never lagged
            prev = key
            amp = 0.012 * (f.speed / 20.0) + 0.02 * f.drift * (0.3 if name == "roadside" else 1.0)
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


def plan_shot(spec: DriftSpec, *, camera: str = "cinematic") -> VehiclePlan:
    road, frames = plan_car(spec)
    cams, rigs = plan_cameras(frames, road, spec.fps, rig=camera, seed=spec.seed)
    return VehiclePlan(road, frames, cams, rigs, smoke(frames, spec.fps, spec.seed), skid_marks(frames, spec.fps))
