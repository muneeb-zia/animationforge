"""Props that change during a gag (pure Python): where every piece of a gag is on every frame. Blender only draws them.

A shot's ``gags`` list, each ``{"kind": ..., "at": seconds, ...}``:

* ``tower``: a stack of toy blocks wobbles, then falls and scatters (``x, y``, ``n``, ``dir``).
* ``balloon``: grows puff by puff, then pops into shreds (``x, y, z`` or ``on``, ``t0``, ``size``, ``color``).
* ``pie``: flies from ``from`` in an arc and splats on ``on``'s face; the cream stays and slides (``flight``, ``until``).
* ``jelly``: a wobbling dessert, hit at ``at`` (``x, y, z``, ``size``, ``color``).
* ``rain_cloud``: a small grey cloud over ``on``, raining on them alone, from ``at`` to ``until``.
* ``drop_on``: something falls out of the sky, bonks ``on``'s head and bounces away (``shape``, ``color``, ``size``).
* ``poof``: a cloud of smoke at ``x, y, z``, the cover for swapping one prop for another.
* ``burst``: anything flying apart: crumbs, water, sparkles (``x, y, z``, ``n``, ``color``, ``speed``).
* ``bubbles``: soap bubbles rising from ``x, y, z`` and popping.
* ``prop``: the free form: a built shape following ``keys`` ([{"t", "pos", "rot", "scale", "ease"}]). ``"hand": "R"`` makes the
  positions relative to that hand (``"B"``: between both), ``"follow": "name"`` to another gag's anchor, so a prop stays put in a hand.
* ``tether``: balloons on real strings, pinned to a palm, that can be let go (``release``).
* ``blanket``: four people toss something on a quilt; its corners are anchors the hands aim at.
* ``constellation``: a heart of stars with one star missing, ``comet``: something bright with a tail.

A shot's ``weather``: ``rain``, ``snow``, ``leaves``, ``petals``, ``fireflies``, ``bubbles``.

A piece is ``{"name", "shape", "size", "color", "finish", "track"}``; ``track`` holds one
``(location, rotation_degrees, scale)`` per frame. A hidden piece has scale 0.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from typing import Any

G = 9.8
Vec = tuple[float, float, float]
Sample = tuple[Vec, Vec, Vec]
ZERO: Vec = (0.0, 0.0, 0.0)
HIDDEN: Sample = ((0.0, 0.0, -5.0), ZERO, (0.0, 0.0, 0.0))
BLOCKS = ("#EF4444", "#3B82F6", "#FACC15", "#22C55E", "#F97316", "#A855F7")
CONFETTI = ("#EF4444", "#3B82F6", "#FACC15", "#22C55E", "#EC4899", "#FFFFFF")
GROUND = 0.0
KINDS = ("tower", "balloon", "pie", "jelly", "rain_cloud", "drop_on", "poof", "burst", "bubbles", "prop", "tether", "blanket",
         "constellation", "comet")
WEATHER = ("rain", "snow", "leaves", "petals", "fireflies", "bubbles", "gold_snow")

# (who, t) -> the top of a character's head in the world
HeadOf = Callable[[str, float], Vec]
# (who, t) -> which way they face, degrees around z (0 = towards the camera)
YawOf = Callable[[str, float], float]
# (who, hand "L" / "R" / "B", t) -> the middle of that hand in the world
PalmOf = Callable[..., Vec]  # (who, hand, t[, half[, shape]]): the middle of a hand, or where a held thing sits in it


def _no_yaw(who: str, t: float) -> float:
    return 0.0


def _in_face_frame(yaw: float, side: float, forward: float) -> tuple[float, float]:
    """A character's own right-and-forward as world x and y: what is on a face stays on the face when they turn."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return (side * c + forward * s, side * s - forward * c)


def _seeded(gag: Mapping[str, Any], index: int) -> random.Random:
    return random.Random(f"{gag.get('kind')}:{index}:{gag.get('at', 0)}")


def _s(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _back(u: float, over: float = 1.7) -> float:
    """Eases in with an overshoot: props arrive like cartoons, not like lifts."""
    u = min(1.0, max(0.0, u)) - 1.0
    return u * u * ((over + 1) * u + over) + 1.0


def _bounce(u: float) -> float:
    """1 at the end, with two rebounds on the way there."""
    u = min(1.0, max(0.0, u))
    if u < 0.55:
        return (u / 0.55) ** 2
    if u < 0.85:
        v = (u - 0.7) / 0.15
        return 1 - 0.18 * (1 - v * v)
    v = (u - 0.925) / 0.075
    return 1 - 0.05 * (1 - v * v)


EASE: dict[str, Callable[[float], float]] = {"linear": lambda u: u, "smooth": _s, "snap": _back, "bounce": _bounce,
                                             "fast": lambda u: 1 - (1 - min(1.0, u)) ** 3}


def fly(pos: Vec, vel: Vec, spin: Vec, frames: int, fps: float, start: int, half: float = 0.04,
        rebound: float = 0.38, grip: float = 0.72, floor: float = GROUND) -> list[Sample]:
    """A thrown toy piece from frame *start*: gravity, a bouncy floor, friction, and it settles flat. Stable at any fps."""
    out: list[Sample] = []
    x, y, z = pos
    vx, vy, vz = vel
    rx, ry, rz = 0.0, 0.0, 0.0
    sx, sy, sz = spin
    dt = 1.0 / fps
    for _ in range(max(0, frames - start)):
        vz -= G * dt
        x, y, z = x + vx * dt, y + vy * dt, z + vz * dt
        rx, ry, rz = rx + sx * dt, ry + sy * dt, rz + sz * dt
        if z <= floor + half:
            z = floor + half
            if abs(vz) > 0.6:
                vz = -vz * rebound
                vx, vy = vx * grip, vy * grip
                sx, sy, sz = sx * 0.6, sy * 0.6, sz * 0.6
            else:  # at rest: it tips onto the nearest face instead of hanging on one corner
                vx, vy, vz = vx * 0.8, vy * 0.8, 0.0
                sx, sy, sz = sx * 0.6, sy * 0.6, sz * 0.6
                rx += (round(rx / 90.0) * 90.0 - rx) * 0.3
                ry += (round(ry / 90.0) * 90.0 - ry) * 0.3
        out.append(((x, y, z), (rx, ry, rz), (1.0, 1.0, 1.0)))
    return out


def _piece(name: str, shape: str, size: Any, color: str, track: list[Sample], *, finish: str = "plastic") -> dict[str, Any]:
    return {"name": name, "shape": shape, "size": size, "color": color, "finish": finish, "track": track}


def _hold(sample: Sample, n: int) -> list[Sample]:
    return [sample] * max(0, n)


def _xyz(gag: Mapping[str, Any], z: float = 0.0) -> Vec:
    if gag.get("pos"):
        p = gag["pos"]
        return (float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else z)
    return (float(gag.get("x", 0.0)), float(gag.get("y", 0.0)), float(gag.get("z", z)))


# ── the gags ───────────────────────────────────────────


def burst(point: Vec, f_start: int, frames: int, fps: float, rng: random.Random, n: int = 16, speed: float = 2.4,
          size: float = 0.035, colors: Sequence[str] = CONFETTI, name: str = "bit", shape: str = "ball",
          floor: float = GROUND, finish: str = "plastic", life: float = 0.0) -> list[dict[str, Any]]:
    out = []
    for i in range(n):
        ang = rng.uniform(0, 2 * math.pi)
        up = rng.uniform(0.35, 1.0)
        v = speed * rng.uniform(0.55, 1.1)
        vel = (math.cos(ang) * v * (1 - up * 0.6), math.sin(ang) * v * (1 - up * 0.6) * 0.6, up * v)
        spin = (rng.uniform(-700, 700), rng.uniform(-700, 700), rng.uniform(-700, 700))
        track = _hold(HIDDEN, f_start) + fly(point, vel, spin, frames, fps, f_start, half=size, floor=floor)
        if life > 0:  # it shrinks away in the air
            for f in range(f_start, len(track)):
                age = (f - f_start) / fps / (life * rng.uniform(0.7, 1.15))
                if age >= 1.0:
                    track[f] = HIDDEN
                else:
                    s = 1.0 - age * age
                    track[f] = (track[f][0], track[f][1], (s, s, s))
        out.append(_piece(f"{name}_{i}", shape, size, colors[i % len(colors)], track, finish=finish))
    return out


def tower(gag: Mapping[str, Any], frames: int, fps: float) -> list[dict[str, Any]]:
    n = int(gag.get("n", 7))
    at = float(gag.get("at", 1.0))
    size = float(gag.get("size", 0.27))
    x, y, _ = _xyz(gag)
    d = gag.get("dir") or [1.0, -0.2]
    rng = _seeded(gag, 0)
    f_at = int(at * fps)
    wobble = float(gag.get("wobble", 0.9))
    out = []
    for i in range(n):
        z = size / 2 + i * size * 0.99
        lean = (i + 1) / n
        phase = rng.uniform(-0.08, 0.08)
        track: list[Sample] = []
        for f in range(min(f_at, frames)):
            t = f / fps
            # it starts to sway a moment before it goes: the audience must see it coming
            amp = 0.11 * lean * _s((t - (at - wobble)) / wobble)
            sway = amp * math.sin(t * 13.0 + phase)
            track.append(((x + sway, y, z), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
        start = track[-1][0] if track else (x, y, z)
        v = 1.0 + 1.5 * lean
        vel = (float(d[0]) * v + rng.uniform(-0.25, 0.25), float(d[1]) * v + rng.uniform(-0.3, 0.3),
               0.5 + 1.1 * lean * rng.uniform(0.5, 1.0))
        spin = (rng.uniform(-260, 260), rng.uniform(-420, 420), rng.uniform(-200, 200))
        if gag.get("fallen"):  # the heap this fall leaves, already at rest, for the shots after it. Keep "at" the same and it is the same heap
            track = fly((x, y, z), vel, spin, int(fps * 5), fps, 0, half=size / 2, rebound=0.42)[-1:] * frames
        else:
            track += fly(start, vel, spin, frames, fps, f_at, half=size / 2, rebound=0.42)
        out.append(_piece(f"block_{i}", "box", size, str(gag.get("color") or BLOCKS[i % len(BLOCKS)]), track))
    return out


def balloon(gag: Mapping[str, Any], frames: int, fps: float, head_of: HeadOf) -> list[dict[str, Any]]:
    at = float(gag.get("at", 2.0))
    t0 = float(gag.get("t0", max(0.0, at - 1.6)))
    big = float(gag.get("size", 0.5))
    color = str(gag.get("color", "#EF4444"))
    who = str(gag.get("on", ""))
    base = _xyz(gag, 1.1)
    puffs = max(2, int(gag.get("puffs", 4)))
    track: list[Sample] = []
    f_at = int(at * fps)
    where = base
    for f in range(min(f_at, frames)):
        t = f / fps
        u = (t - t0) / max(1e-3, at - t0)
        stair = (math.floor(u * puffs) + _back(u * puffs % 1.0)) / puffs if 0 <= u < 1 else max(0.0, min(1.0, u))
        r = 0.09 + (big - 0.09) * stair
        wig = 1.0 + 0.04 * math.sin(t * 24.0) * max(0.0, u)
        if who:
            h = head_of(who, t)
            where = (h[0] + base[0], h[1] + base[1], h[2] + base[2])
        track.append((where, (0.0, 0.0, 6.0 * math.sin(t * 5.0)), (r / big * wig, r / big * wig, r / big * 1.12 / wig)))
    track += _hold(HIDDEN, frames - len(track))
    out = [_piece("balloon", "ball", big, color, track, finish="glossy")]
    knot = [(((s[0][0], s[0][1], s[0][2] - big * s[2][2] * 1.02), s[1], s[2]) if s is not HIDDEN else s) for s in track]
    out.append(_piece("balloon_knot", "cone", (big * 0.14, big * 0.18), color, knot, finish="glossy"))
    rng = _seeded(gag, 1)
    out += burst(where, f_at, frames, fps, rng, n=int(gag.get("shreds", 22)), speed=3.1, size=0.045,
                 colors=(color, color, "#FFFFFF", "#FACC15"), name="shred", shape="flake")
    return out


def pie(gag: Mapping[str, Any], frames: int, fps: float, head_of: HeadOf, yaw_of: YawOf = _no_yaw) -> list[dict[str, Any]]:
    at = float(gag.get("at", 2.0))
    flight = float(gag.get("flight", 0.55))
    until = float(gag.get("until", 99.0))
    who = str(gag.get("on", ""))
    color = str(gag.get("color", "#FFF6EA"))
    src = gag.get("from") or [gag.get("x", -1.5), gag.get("y", 0.0), gag.get("z", 0.9)]
    a: Vec = (float(src[0]), float(src[1]), float(src[2]) if len(src) > 2 else 0.9)
    f_at, f_go = int(at * fps), int((at - flight) * fps)
    head = head_of(who, at)
    hx, hy = _in_face_frame(yaw_of(who, at), 0.0, 0.24)
    hit: Vec = (head[0] + hx, head[1] + hy, head[2] - 0.28)
    track: list[Sample] = []
    for f in range(min(f_at, frames)):
        t = f / fps
        if f < f_go:
            if gag.get("waits"):
                track.append((a, (90.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
            else:
                track.append(HIDDEN)
            continue
        u = (t - (at - flight)) / flight
        p = (a[0] + (hit[0] - a[0]) * u, a[1] + (hit[1] - a[1]) * u,
             a[2] + (hit[2] - a[2]) * u + 4 * 0.42 * u * (1 - u))
        track.append((p, (90.0, 0.0, 240.0 * u), (1.0, 1.0, 1.0)))
    track += _hold(HIDDEN, frames - len(track))
    out = [_piece("pie_tin", "cylinder", (0.17, 0.05), "#D9A441", track),
           _piece("pie_cream", "ball", 0.17, color, [((s[0][0], s[0][1], s[0][2]), s[1], (s[2][0], s[2][1], 0.42 * s[2][2]))
                                                     if s is not HIDDEN else s for s in track])]
    # the cream stays on the face and slides down it; the eyes stay clear, so the reaction still reads
    f_until = int(until * fps)
    blobs = ((0.0, -0.02, 0.115, 1.0), (-0.135, -0.05, 0.085, 1.4), (0.14, -0.03, 0.09, 1.2), (0.03, -0.14, 0.08, 2.2),
             (-0.07, 0.07, 0.06, 0.8), (0.1, -0.15, 0.05, 2.6), (-0.11, -0.14, 0.045, 3.0))
    for i, (side, dz, r, slide) in enumerate(blobs):
        cream: list[Sample] = []
        for f in range(frames):
            t = f / fps
            if f < f_at or f >= f_until:
                cream.append(HIDDEN)
                continue
            h, yaw = head_of(who, t), yaw_of(who, t)
            dx, dy = _in_face_frame(yaw, side, 0.255)
            age = t - at
            size = _back(age / 0.09, 2.6) * (1.0 + 0.3 * math.exp(-age / 0.08))
            fall = 0.02 * slide * age
            cream.append(((h[0] + dx, h[1] + dy, h[2] - 0.28 + dz - fall), (0.0, 0.0, yaw), (size * 1.1, size * 0.5, size)))
        out.append(_piece(f"cream_{i}", "ball", r, color if i % 2 else "#FFFBF0", cream, finish="glossy"))
    rng = _seeded(gag, 2)
    out += burst(hit, f_at, frames, fps, rng, n=14, speed=2.2, size=0.03, colors=(color, color, "#FFD9E6"), name="cream_fleck")
    return out


def jelly(gag: Mapping[str, Any], frames: int, fps: float) -> list[dict[str, Any]]:
    at = float(gag.get("at", 1.0))
    size = float(gag.get("size", 0.3))
    pos = _xyz(gag, 0.0)
    track: list[Sample] = []
    for f in range(frames):
        t = f / fps
        age = t - at
        w = 0.34 * math.exp(-age / 0.7) * math.sin(age * 21.0) if age >= 0 else 0.012 * math.sin(t * 3.2)
        sz = 1.0 + w
        sx = 1.0 - w * 0.55
        lean = 9.0 * math.exp(-age / 0.6) * math.sin(age * 15.0) if age >= 0 else 0.0
        track.append(((pos[0], pos[1], pos[2] + size * 0.5 * sz), (0.0, lean, 0.0), (sx, sx, sz)))
    return [_piece("jelly", "dome", size, str(gag.get("color", "#F43F5E")), track, finish="glossy")]


def rain_cloud(gag: Mapping[str, Any], frames: int, fps: float, head_of: HeadOf) -> list[dict[str, Any]]:
    at = float(gag.get("at", 0.5))
    until = float(gag.get("until", 99.0))
    who = str(gag.get("on", ""))
    color = str(gag.get("color", "#A3ACBA"))  # lighter than any hair, or it reads as more hair
    rng = _seeded(gag, 3)
    puffs = ((0.0, 0.0, 0.27), (-0.26, -0.02, 0.19), (0.27, 0.0, 0.2), (-0.12, 0.06, 0.22), (0.14, 0.08, 0.21))
    lift = float(gag.get("lift", 0.58))

    def centre(t: float) -> Vec:
        h = head_of(who, max(0.0, t - 0.12))  # it trails a little behind them, like something that is following
        return (h[0], h[1], h[2] + lift + 0.025 * math.sin(t * 2.1))

    def grow(t: float) -> float:
        return _back((t - at) / 0.32) * (1.0 - _s((t - until) / 0.25))

    out = []
    for i, (dx, dy, r) in enumerate(puffs):
        track: list[Sample] = []
        for f in range(frames):
            t = f / fps
            s = grow(t) if t >= at else 0.0
            if s <= 0.001:
                track.append(HIDDEN)
                continue
            c = centre(t)
            track.append(((c[0] + dx * s, c[1] + dy * s, c[2] + 0.018 * math.sin(t * 3.0 + i)), ZERO, (s, s, s * 0.82)))
        out.append(_piece(f"cloud_{i}", "ball", r, color, track, finish="cloth"))
    for i in range(int(gag.get("drops", 14))):
        period = rng.uniform(0.42, 0.6)
        phase = rng.uniform(0, period)
        dx = rng.uniform(-0.26, 0.26)
        dy = rng.uniform(-0.14, 0.14)
        track = []
        for f in range(frames):
            t = f / fps
            if t < at + 0.25 or t > until:
                track.append(HIDDEN)
                continue
            c = centre(t)
            u = ((t + phase) % period) / period
            track.append(((c[0] + dx, c[1] + dy, c[2] - 0.1 - (c[2] - 0.1) * u * u), ZERO, (0.7, 0.7, 1.7)))
        out.append(_piece(f"cloud_drop_{i}", "ball", 0.026, "#7DD3FC", track, finish="glossy"))
    return out


def drop_on(gag: Mapping[str, Any], frames: int, fps: float, head_of: HeadOf) -> list[dict[str, Any]]:
    at = float(gag.get("at", 1.0))
    who = str(gag.get("on", ""))
    size = float(gag.get("size", 0.2))
    fall = float(gag.get("fall", 0.7))
    head = head_of(who, at)
    hit: Vec = (head[0], head[1], head[2] + size)
    f_at = int(at * fps)
    track: list[Sample] = []
    for f in range(min(f_at, frames)):
        t = f / fps
        u = (t - (at - fall)) / fall
        if u < 0:
            track.append(HIDDEN)
            continue
        track.append(((hit[0], hit[1], hit[2] + 0.5 * G * ((at - t) ** 2)), (0.0, 400.0 * u, 0.0), (0.92, 0.92, 1.12)))
    d = gag.get("dir") or [1.0, -0.3]
    track += fly(hit, (float(d[0]) * 1.1, float(d[1]) * 1.1, 2.6), (300.0, 500.0, 120.0), frames, fps, f_at, half=size)
    return [_piece("dropped", str(gag.get("shape", "ball")), size, str(gag.get("color", "#F59E0B")), track)]


def poof(gag: Mapping[str, Any], frames: int, fps: float) -> list[dict[str, Any]]:
    at = float(gag.get("at", 1.0))
    p = _xyz(gag, 0.6)
    rng = _seeded(gag, 4)
    f_at = int(at * fps)
    size = float(gag.get("size", 0.32))
    out = []
    for i in range(int(gag.get("n", 11))):
        ang = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.12, 0.42) * size / 0.32
        v = (math.cos(ang) * r, rng.uniform(-0.1, 0.05), math.sin(ang) * r * 0.8 + 0.05)
        life = rng.uniform(0.38, 0.62)
        track: list[Sample] = []
        for f in range(frames):
            age = f / fps - at
            if f < f_at or age > life:
                track.append(HIDDEN)
                continue
            u = age / life
            s = _back(u * 2.6, 1.2) * (1.0 - _s((u - 0.5) * 2.0))
            spread = 1 - (1 - u) ** 3
            track.append(((p[0] + v[0] * spread, p[1] + v[1] * spread, p[2] + v[2] * spread + 0.12 * u), ZERO, (s, s, s)))
        out.append(_piece(f"smoke_{i}", "ball", rng.uniform(0.12, 0.2) * size / 0.32, str(gag.get("color", "#FFFFFF")),
                          track, finish="cloth"))
    return out


def bubbles(gag: Mapping[str, Any], frames: int, fps: float) -> list[dict[str, Any]]:
    at = float(gag.get("at", 0.0))
    p = _xyz(gag, 0.8)
    rng = _seeded(gag, 5)
    out = []
    for i in range(int(gag.get("n", 14))):
        born = at + rng.uniform(0.0, max(0.5, frames / fps - at - 0.6))
        life = rng.uniform(1.2, 2.6)
        r = rng.uniform(0.04, 0.1)
        wander = rng.uniform(0.2, 0.55) * rng.choice((-1, 1))
        phase = rng.uniform(0, 6.28)
        track: list[Sample] = []
        for f in range(frames):
            age = f / fps - born
            if age < 0 or age > life:
                track.append(HIDDEN)
                continue
            s = _back(age / 0.14)
            track.append(((p[0] + wander * age + 0.06 * math.sin(age * 5 + phase), p[1] + 0.05 * math.sin(age * 3.2 + phase),
                           p[2] + 0.46 * age + 0.03 * math.sin(age * 7 + phase)), ZERO, (s, s, s)))
        out.append(_piece(f"bubble_{i}", "ball", r, "#BFE9FF", track, finish="bubble"))
    return out


def _key_frames(gag: Mapping[str, Any], keys: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """What each key's position is relative to. A key that says nothing keeps the frame of the one before."""
    now = {"on": str(gag.get("on", "")), "hand": str(gag.get("hand", "") or ""), "follow": str(gag.get("follow", "") or "")}
    out = []
    for key in keys:
        if key.get("free"):
            now = {"on": "", "hand": "", "follow": ""}
        for name in ("on", "hand", "follow"):
            if name in key and key[name] is not None:
                now = {**now, name: str(key[name])}
        out.append(dict(now))
    return out


def prop(gag: Mapping[str, Any], frames: int, fps: float, head_of: HeadOf, yaw_of: YawOf = _no_yaw, palm_of: PalmOf | None = None,
         anchors: dict[str, list[Vec]] | None = None, bone_point: Callable[[str, str, Vec, float], Vec] | None = None) -> list[dict[str, Any]]:
    """The free form: whatever the gag needs, moved by its keys. ``on`` makes positions relative to that head, and
    ``"on_face": true`` turns them with it: x is their side, y is in front of them. Something stuck on a face stays there.

    Each key may name its own frame: ``"on": "mimi", "hand": "R"`` (that hand; ``"B"`` between both), ``"follow": "quilt.cargo"``
    (another gag's anchor), ``"free": true`` (the world). Between two keys the prop blends from where the first frame says to where
    the second frame says *on that very frame*, so it can hop from the grass into a moving hand and land exactly in it. ``"arc"``
    on a key lifts the way there. ``"glow"`` and ``"light"`` set how bright it is; shape ``pip``: ``faces`` sets its face."""
    keys = sorted((k for k in gag.get("keys") or [] if isinstance(k, Mapping)), key=lambda k: float(k.get("t", 0)))
    if not keys:
        keys = [{"t": 0.0, "pos": list(_xyz(gag))}]
    resolved = _key_frames(gag, keys)
    on_face = bool(gag.get("on_face"))
    first, last = float(keys[0].get("t", 0)), float(keys[-1].get("t", 0))
    shown_from = float(gag.get("from_t", first))
    shown_to = float(gag.get("until", 1e9))

    def world(i: int, t: float, f: int) -> tuple[Vec, float]:
        """Where key *i* says the prop is at time *t*, and the extra turn its frame adds."""
        k = keys[i]
        frame = resolved[i]
        raw = list(k.get("pos", ZERO)) + [0.0, 0.0, 0.0]
        pos: Vec = (float(raw[0]), float(raw[1]), float(raw[2]))
        if gag.get("bone") and frame["on"] and bone_point is not None:  # pos is a point of the body in its rest pose
            return bone_point(frame["on"], str(gag["bone"]), pos, t), 0.0
        if frame["follow"] and anchors and frame["follow"] in anchors:
            base = anchors[frame["follow"]][min(f, len(anchors[frame["follow"]]) - 1)]
            return (base[0] + pos[0], base[1] + pos[1], base[2] + pos[2]), 0.0
        holder = frame["on"]
        if holder and frame["hand"] and palm_of is not None:
            base = palm_of(holder, frame["hand"], t)
            if frame["hand"] in ("L", "R") and pos == ZERO and gag.get("shape") != "pip":  # "in the hand": in the fist, not through it
                from forge_blender_runtime.hands import prop_half

                shape = str(gag.get("shape", "ball"))
                half = prop_half(shape, gag.get("size", 0.12))  # a ball's size is its radius: it used to sink into the palm
                try:
                    base = palm_of(holder, frame["hand"], t, half, shape)
                except TypeError:  # a caller that only knows the middle of the hand, or not the shape
                    try:
                        base = palm_of(holder, frame["hand"], t, half)
                    except TypeError:
                        pass
            if on_face:
                dx, dy = _in_face_frame(yaw_of(holder, t), pos[0], pos[1])
                pos = (dx, dy, pos[2])
            return (base[0] + pos[0], base[1] + pos[1], base[2] + pos[2]), 0.0
        if holder:
            h = head_of(holder, t)
            turn = 0.0
            if on_face:
                turn = yaw_of(holder, t)
                dx, dy = _in_face_frame(turn, pos[0], pos[1])
                pos = (dx, dy, pos[2])
            return (h[0] + pos[0], h[1] + pos[1], h[2] + pos[2]), turn
        return pos, 0.0

    def mix(a: Mapping[str, Any], b: Mapping[str, Any], name: str, default: Sequence[float], u: float) -> Vec:
        va, vb = a.get(name, default), b.get(name, a.get(name, default))
        va = list(va) + [0.0] * (3 - len(va))
        vb = list(vb) + [0.0] * (3 - len(vb))
        return (float(va[0]) + (float(vb[0]) - float(va[0])) * u, float(va[1]) + (float(vb[1]) - float(va[1])) * u,
                float(va[2]) + (float(vb[2]) - float(va[2])) * u)

    track: list[Sample] = []
    glow: list[float] = []
    light: list[float] = []
    for f in range(frames):
        t = f / fps
        if t < shown_from or t >= shown_to:
            track.append(HIDDEN)
            glow.append(0.0)
            light.append(0.0)
            continue
        if t <= first:
            ia = ib = 0
            u = 0.0
        elif t >= last:
            ia = ib = len(keys) - 1
            u = 0.0
        else:
            ia = next(i for i in range(len(keys) - 1) if float(keys[i].get("t", 0)) <= t < float(keys[i + 1].get("t", 0)))
            ib = ia + 1
            ease = EASE.get(str(keys[ib].get("ease", "smooth")), _s)
            u = ease((t - float(keys[ia].get("t", 0))) / max(1e-4, float(keys[ib].get("t", 0)) - float(keys[ia].get("t", 0))))
        a, b = keys[ia], keys[ib]
        pa, turn_a = world(ia, t, f)
        pb, turn_b = world(ib, t, f)
        lift = float(b.get("arc", 0.0)) * 4 * u * (1 - u) if ia != ib else 0.0
        pos = (pa[0] + (pb[0] - pa[0]) * u, pa[1] + (pb[1] - pa[1]) * u, pa[2] + (pb[2] - pa[2]) * u + lift)
        rot = mix(a, b, "rot", ZERO, u)
        rot = (rot[0], rot[1], rot[2] + turn_a + (turn_b - turn_a) * u)
        sa, sb = a.get("scale", 1.0), b.get("scale", a.get("scale", 1.0))
        if isinstance(sa, Sequence) and not isinstance(sa, str):
            sc = mix(a, b, "scale", (1.0, 1.0, 1.0), u)
        else:
            v = float(sa) + (float(sb) - float(sa)) * u  # type: ignore[arg-type]
            sc = (v, v, v)
        track.append((pos, rot, sc))
        ga, gb = float(a.get("glow", 1.0)), float(b.get("glow", a.get("glow", 1.0)))
        la, lb = float(a.get("light", 1.0)), float(b.get("light", a.get("light", 1.0)))
        glow.append(ga + (gb - ga) * u)
        light.append(la + (lb - la) * u)
    name = str(gag.get("name", "gag_prop"))
    piece = _piece(name, str(gag.get("shape", "ball")), gag.get("size", 0.2), str(gag.get("color", "#FACC15")), track,
                   finish=str(gag.get("finish", "plastic")))
    if any(k.get("glow") is not None for k in keys) or gag.get("faces") or gag.get("shape") == "pip":
        piece["glow"] = glow
    if gag.get("light"):
        piece["light"] = {**dict(gag["light"]), "track": light}
    if gag.get("faces"):
        piece["faces"] = list(gag["faces"])
    if gag.get("through"):
        piece["through"] = list(gag["through"])
    if anchors is not None:
        anchors[name] = [s[0] for s in track]
    return [piece]


def plan_gag(gag: Mapping[str, Any], *, frames: int, fps: float, head_of: HeadOf, yaw_of: YawOf = _no_yaw, palm_of: PalmOf | None = None,
             face_of: HeadOf | None = None, anchors: dict[str, list[Vec]] | None = None, bone_point: Callable[[str, str, Vec, float], Vec] | None = None) -> list[dict[str, Any]]:
    """Every piece of one gag. An unknown kind is nothing, never an error: a typo must not lose a shot."""
    kind = str(gag.get("kind", ""))
    anchors = {} if anchors is None else anchors
    if kind == "tether":
        return tether(gag, frames, fps, palm_of=palm_of, face_of=face_of, anchors=anchors)
    if kind == "blanket":
        return blanket(gag, frames, fps, anchors)
    if kind == "constellation":
        return constellation(gag, frames, fps, anchors)
    if kind == "comet":
        return comet(gag, frames, fps, anchors)
    if kind == "tower":
        return tower(gag, frames, fps)
    if kind == "balloon":
        return balloon(gag, frames, fps, head_of)
    if kind == "pie":
        return pie(gag, frames, fps, head_of, yaw_of)
    if kind == "jelly":
        return jelly(gag, frames, fps)
    if kind == "rain_cloud":
        return rain_cloud(gag, frames, fps, head_of)
    if kind == "drop_on":
        return drop_on(gag, frames, fps, head_of)
    if kind == "poof":
        return poof(gag, frames, fps)
    if kind == "bubbles":
        return bubbles(gag, frames, fps)
    if kind == "prop":
        return prop(gag, frames, fps, head_of, yaw_of, palm_of, anchors, bone_point)
    if kind == "burst":
        rng = _seeded(gag, 6)
        colors = gag.get("colors") or ([gag["color"]] if gag.get("color") else CONFETTI)
        f_at = int(float(gag.get("at", 1.0)) * fps)
        return burst(_xyz(gag, 0.6), f_at, frames, fps, rng, n=int(gag.get("n", 18)), speed=float(gag.get("speed", 2.4)),
                     size=float(gag.get("size", 0.035)), colors=colors, shape=str(gag.get("shape", "ball")),
                     finish=str(gag.get("finish", "plastic")), life=float(gag.get("life", 0.0)))
    return []


# ── things on strings ──────────────────────────────────
#
# A balloon that "floats near a hand" is the first thing anyone notices. Here the string is a chain of points under real
# forces (verlet integration: gravity on the string, lift on the balloon, a little wind), pinned to the palm on every frame.
# Move the hand and the string pulls the balloon; let go and the end of the string comes free and trails below it.

SUBSTEPS = 4
ROPE_SEGMENT = 0.075
LIFT, ROPE_G, AIR, WIND = 16.0, 0.35, 0.97, 0.9


def _direction_euler(d: Vec) -> Vec:
    """The XYZ Euler (degrees) that turns a rod lying along +z onto direction *d*."""
    from forge_blender_runtime import kinematics as k

    n = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])
    if n < 1e-7:
        return ZERO
    return k.matrix_to_euler(k.rotation_between((0.0, 0.0, 1.0), (d[0] / n, d[1] / n, d[2] / n)))


def _rod_sample(a: Vec, b: Vec, thick: float) -> Sample:
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
    d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    return (mid, _direction_euler(d), (thick, thick, math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) * 1.04))


def tether(gag: Mapping[str, Any], frames: int, fps: float, *, palm_of: PalmOf | None, face_of: HeadOf | None,
           anchors: dict[str, list[Vec]]) -> list[dict[str, Any]]:
    """``{"kind": "tether", "name": "bunch", "on": "mimi", "hand": "R", "release": 4.2, "cord": 0.55,
    "cargo": {"shape": "basket", "size": 0.12, "color": "#C08A52"},
    "balloons": [{"color": "#EF4444", "size": 0.2, "len": 0.5, "dir": [-0.2, 0.0]}, ...]}``.

    One cord from the hand, up to a knot (or a little basket), and from there a string to each balloon. ``anchors`` gets
    ``name`` (the knot) and ``name.i`` (each balloon). ``avoid`` lists heads a balloon must bounce off."""
    name = str(gag.get("name", "tether"))
    who, hand = str(gag.get("on", "")), str(gag.get("hand", "R"))
    release = float(gag.get("release", 1e9))
    shown_from = float(gag.get("from_t", -1.0))
    until = float(gag.get("until", 1e9))
    rng = _seeded(gag, 7)
    balloons = list(gag.get("balloons") or [{"color": str(gag.get("color", "#EF4444")), "size": float(gag.get("size", 0.22)), "len": 0.0}])
    cord = float(gag.get("cord", 0.8))
    dt = 1.0 / fps / SUBSTEPS
    lift = float(gag.get("lift", LIFT))
    avoid = [str(c) for c in gag.get("avoid") or []]

    def anchor(t: float) -> Vec:
        if gag.get("at_point"):
            p = gag["at_point"]
            return (float(p[0]), float(p[1]), float(p[2]))
        if who and palm_of is not None:
            return palm_of(who, hand, t)
        return _xyz(gag, 1.0)

    # the particles: the cord, the knot, then a string and a balloon per balloon
    start = anchor(0.0)
    pts: list[list[float]] = []
    edges: list[tuple[int, int, float, float]] = []  # a, b, rest length, thickness
    mass_lift: list[float] = []
    n_cord = max(2, int(round(cord / ROPE_SEGMENT)))
    for i in range(n_cord + 1):
        pts.append([start[0], start[1], start[2] + cord * i / n_cord])
        mass_lift.append(-ROPE_G)
        if i:
            edges.append((i - 1, i, cord / n_cord, float(gag.get("thick", 0.0065))))
    knot = n_cord
    bobs: list[int] = []
    sizes: list[float] = []
    for _bi, b in enumerate(balloons):
        length = float(b.get("len", 0.0))
        dx, dy = (b.get("dir") or [0.0, 0.0])[:2]
        size = float(b.get("size", 0.22))
        last = knot
        segs = int(round(length / ROPE_SEGMENT)) if length > 0 else 0
        for s in range(1, segs + 1):
            pts.append([pts[knot][0] + float(dx) * length * s / segs, pts[knot][1] + float(dy) * length * s / segs, pts[knot][2] + length * s / segs])
            mass_lift.append(-ROPE_G * 0.4)
            edges.append((last, len(pts) - 1, length / segs, 0.005))
            last = len(pts) - 1
        if segs == 0:  # a single balloon on the cord: the knot itself is the balloon's neck
            bobs.append(knot)
            sizes.append(size)
            mass_lift[knot] = lift
            continue
        mass_lift[last] = lift
        bobs.append(last)
        sizes.append(size)
    if gag.get("cargo"):
        mass_lift[knot] -= float(gag["cargo"].get("weight", 1.2))
    prev = [list(p) for p in pts]
    phase = [rng.uniform(0, 6.28) for _ in pts]

    def step(t: float, pinned: bool) -> None:
        wind_x = WIND * (math.sin(t * 0.9 + 1.0) + 0.5 * math.sin(t * 2.3))
        wind_y = WIND * 0.6 * math.sin(t * 1.3 + 2.0)
        for i, p in enumerate(pts):
            if i == 0 and pinned:
                continue
            vx, vy, vz = (p[0] - prev[i][0]) * AIR, (p[1] - prev[i][1]) * AIR, (p[2] - prev[i][2]) * AIR
            prev[i][0], prev[i][1], prev[i][2] = p[0], p[1], p[2]
            sway = 1.0 + 0.3 * math.sin(t * 1.7 + phase[i])
            p[0] += vx + wind_x * sway * dt * dt
            p[1] += vy + wind_y * sway * dt * dt
            p[2] += vz + mass_lift[i] * dt * dt
        if pinned:
            a = anchor(t)
            pts[0][0], pts[0][1], pts[0][2] = a
            prev[0][0], prev[0][1], prev[0][2] = a
        for _ in range(6):
            for ia, ib, rest, _th in edges:
                pa, pb = pts[ia], pts[ib]
                dx, dy, dz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
                d = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-6
                if d <= rest:  # a string only pulls: slack stays slack
                    continue
                k = (d - rest) / d
                wa = 0.0 if ia == 0 and pinned else 0.5
                wb = 1.0 - wa if ia == 0 and pinned else 0.5
                pa[0] += dx * k * wa
                pa[1] += dy * k * wa
                pa[2] += dz * k * wa
                pb[0] -= dx * k * wb
                pb[1] -= dy * k * wb
                pb[2] -= dz * k * wb
            for i, a_i in enumerate(bobs):  # two balloons never share the same air
                for j in range(i + 1, len(bobs)):
                    pa, pb = pts[a_i], pts[bobs[j]]
                    dx, dy, dz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
                    d = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-6
                    gap = sizes[i] + sizes[j] + 0.01 - d
                    if gap > 0:
                        k = gap / d * 0.5
                        pa[0] -= dx * k
                        pa[1] -= dy * k
                        pa[2] -= dz * k
                        pb[0] += dx * k
                        pb[1] += dy * k
                        pb[2] += dz * k
            if face_of is not None:  # nor a balloon and a face
                for a_i, size_i in [*zip(bobs, sizes, strict=True), (knot, 0.0)]:
                    for c in avoid:
                        h = face_of(c, t)
                        pa = pts[a_i]
                        dx, dy, dz = pa[0] - h[0], pa[1] - h[1], pa[2] - h[2]
                        d = math.sqrt(dx * dx + dy * dy + dz * dz) or 1e-6
                        gap = size_i + float(gag.get("head_clear", 0.33)) - d
                        if gap > 0:
                            flat = math.sqrt(dx * dx + dy * dy) or 1e-6
                            pa[0] += dx / flat * gap
                            pa[1] += dy / flat * gap

    for _ in range(int(float(gag.get("settle", 1.6)) / dt)):  # it was already hanging there when the shot began
        step(0.0, True)
    history: list[list[Vec]] = []
    for f in range(frames):
        t = f / fps
        for s in range(SUBSTEPS):
            step(t + s * dt, t + s * dt < release)
        history.append([(p[0], p[1], p[2]) for p in pts])

    def shown(f: int) -> bool:
        t = f / fps
        return shown_from <= t < until

    out: list[dict[str, Any]] = []
    for ei, (ia, ib, _rest, th) in enumerate(edges):
        track = [(_rod_sample(history[f][ia], history[f][ib], th) if shown(f) else HIDDEN) for f in range(frames)]
        out.append(_piece(f"{name}_string_{ei}", "rod", 1.0, str(gag.get("string", "#F4F1EA")), track, finish="cloth"))
    for bi, b in enumerate(balloons):
        i_bob = bobs[bi]
        size = float(b.get("size", 0.22))
        neck = next((e[0] for e in edges if e[1] == i_bob), i_bob)
        track = []
        for f in range(frames):
            if not shown(f):
                track.append(HIDDEN)
                continue
            p, q = history[f][i_bob], history[f][neck]
            d = (p[0] - q[0], p[1] - q[1], p[2] - q[2])
            # the balloon's own neck sits on the end of its string, and it leans along the string
            n = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
            centre = (p[0] + d[0] / n * size * 1.26, p[1] + d[1] / n * size * 1.26, p[2] + d[2] / n * size * 1.26)
            pop = float(b.get("pop", 1e9))
            scale = 1.0 if f / fps < pop else 0.0
            if scale == 0.0:
                track.append(HIDDEN)
                continue
            track.append((centre, _direction_euler(d), (1.0, 1.0, 1.0)))
        out.append(_piece(f"{name}_balloon_{bi}", "balloon_bare", size, str(b.get("color", "#EF4444")), track, finish="glossy"))
        anchors[f"{name}.{bi}"] = [history[f][i_bob] for f in range(frames)]
    anchors[name] = [history[f][knot] for f in range(frames)]
    anchors[f"{name}.end"] = [history[f][0] for f in range(frames)]
    cargo = gag.get("cargo")
    if cargo:
        size = float(cargo.get("size", 0.12))
        track = [(((history[f][knot][0], history[f][knot][1], history[f][knot][2] - size * 0.9), ZERO, (1.0, 1.0, 1.0))
                  if shown(f) else HIDDEN) for f in range(frames)]
        out.append(_piece(f"{name}_cargo", str(cargo.get("shape", "basket")), size, str(cargo.get("color", "#C08A52")), track, finish="cloth"))
        anchors[f"{name}.cargo"] = [t[0] for t in track]
    return out


# ── a blanket toss ─────────────────────────────────────

TOSS_G = 7.0  # a little under real gravity: a cartoon toss hangs in the air


def blanket(gag: Mapping[str, Any], frames: int, fps: float, anchors: dict[str, list[Vec]]) -> list[dict[str, Any]]:
    """``{"kind": "blanket", "name": "quilt", "x": 0, "y": 0.2, "z": 0.62, "w": 1.5, "d": 1.0,
    "tosses": [{"at": 1.0, "h": 1.0}, {"at": 2.2, "h": 1.8}, {"at": 3.8, "h": 1.2, "to": [1.2, -0.2, 0.5], "flight": 1.0}]}``.

    Four people hold its corners. The hands aim at ``prop:quilt.0`` .. ``.3`` (x-, x+ near; x-, x+ far) and whatever is tossed
    follows ``quilt.cargo``. Before each toss the cloth dips under the arms, then snaps up; it sags where the thing lands."""
    name = str(gag.get("name", "quilt"))
    x, y, _ = _xyz(gag)
    z0 = float(gag.get("z", 0.62))
    w, d = float(gag.get("w", 1.5)), float(gag.get("d", 1.0))
    tosses = sorted((dict(t) for t in gag.get("tosses") or []), key=lambda t: float(t["at"]))
    cargo_r = float(gag.get("cargo_r", 0.13))
    corners: list[list[Vec]] = [[], [], [], []]
    sag, dome, ripple, cargo, centre = [], [], [], [], []
    for f in range(frames):
        t = f / fps
        heave = 0.0
        pull = 0.0
        for toss in tosses:
            u = t - float(toss["at"])
            amount = min(1.0, 0.45 + float(toss.get("h", 1.0)) * 0.3)
            if -0.32 <= u < 0:
                heave += -0.08 * amount * _s((u + 0.32) / 0.32)
            elif 0 <= u < 0.1:
                heave += amount * (-0.08 + 0.2 * _s(u / 0.1))
            elif 0.1 <= u < 0.55:
                heave += amount * 0.12 * (1.0 - _s((u - 0.1) / 0.45))
            if 0 <= u < 0.3:
                pull = max(pull, 0.05 * amount * (1.0 - u / 0.3))
        i_toss = -1
        for i, toss in enumerate(tosses):
            if float(toss["at"]) <= t:
                i_toss = i
        s_val = 0.28  # the weight of what lies on it
        d_val = 0.0
        r_val = 0.0
        pos: Vec
        surface = z0 + heave
        if i_toss < 0:
            pos = (x, y, surface - 0.13 + cargo_r)
        else:
            toss = tosses[i_toss]
            t0 = float(toss["at"])
            h = float(toss.get("h", 1.0))
            flight = float(toss.get("flight") or 2 * math.sqrt(2 * h / TOSS_G))
            u = t - t0
            r_val = 0.5 * math.exp(-u * 3.2) * math.sin(u * 19.0)
            d_val = max(0.0, 1.0 - u / 0.2) if u < 0.2 else 0.0
            s_val = 0.0
            if u < flight:
                v = u / flight
                to = toss.get("to")
                ex, ey, ez = (float(to[0]), float(to[1]), float(to[2])) if to else (x, y, z0 + cargo_r - 0.1)
                sx, sy, sz = x, y, z0 + cargo_r
                pos = (sx + (ex - sx) * v, sy + (ey - sy) * v, sz + (ez - sz) * v + 4 * h * v * (1 - v))
            else:
                to = toss.get("to")
                if to:
                    pos = (float(to[0]), float(to[1]), float(to[2]))
                    s_val = 0.0
                else:  # back on the cloth: it gives under the weight, then the next toss
                    land = u - flight
                    s_val = 0.28 + 0.72 * math.exp(-land * 7.0) * max(0.0, math.cos(land * 15.0))
                    pos = (x, y, surface - 0.13 - 0.2 * max(0.0, s_val - 0.28) + cargo_r)
        sag.append(s_val)
        dome.append(d_val)
        ripple.append(r_val)
        cargo.append(pos)
        centre.append((x, y, surface))
        for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            corners[i].append((x + sx * (w / 2 - pull), y + sy * (d / 2 - pull), surface + 0.02))
    track = [(c, ZERO, (1.0, 1.0, 1.0)) for c in centre]
    piece = _piece(name, "blanket", (w, d), str(gag.get("color", "#EC4899")), track, finish="quilt")
    piece["shape_keys"] = {"sag": sag, "dome": dome, "ripple": ripple}
    piece["color2"] = str(gag.get("color2", "#FDE68A"))
    for i in range(4):
        anchors[f"{name}.{i}"] = corners[i]
    anchors[f"{name}.cargo"] = cargo
    return [piece]


# ── the sky ────────────────────────────────────────────


def heart_points(n: int, center: Vec, size: float) -> list[Vec]:
    """*n* points round a heart, facing the audience: it starts at the dip and goes clockwise."""
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        hx = 16 * math.sin(a) ** 3
        hz = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        out.append((center[0] + hx * size / 16, center[1], center[2] + hz * size / 16))
    return out


def constellation(gag: Mapping[str, Any], frames: int, fps: float, anchors: dict[str, list[Vec]]) -> list[dict[str, Any]]:
    """A heart of stars with one star missing. ``{"kind": "constellation", "x": 0, "y": 24, "z": 9, "size": 4, "n": 13, "missing": 3,
    "complete_at": 4.0}``: the gap fills at ``complete_at`` and the lines between the stars light up, one after the other."""
    n = int(gag.get("n", 13))
    missing = int(gag.get("missing", 3))
    c = _xyz(gag, 9.0)
    size = float(gag.get("size", 4.0))
    complete = float(gag.get("complete_at", 1e9))
    pts = heart_points(n, c, size)
    star_r = float(gag.get("star", 0.2))
    color = str(gag.get("color", "#FFF4C2"))
    out: list[dict[str, Any]] = []
    for i, p in enumerate(pts):
        phase = i * 1.7
        track: list[Sample] = []
        for f in range(frames):
            t = f / fps
            twinkle = 1.0 + 0.16 * math.sin(t * 2.6 + phase)
            if t >= complete:
                age = t - complete
                wave = _back(age / 0.45) if i == missing else 1.0
                twinkle *= wave * (1.0 + 0.6 * math.exp(-max(0.0, age - abs(i - missing) * 0.07) * 1.6))
            elif i == missing:
                track.append(HIDDEN)
                continue
            track.append((p, (0.0, t * 6.0 * (1 if i % 2 else -1), 0.0), (twinkle, twinkle, twinkle)))
        out.append(_piece(f"sky_star_{i}", "sky_star", star_r, color, track, finish="glow"))
    anchors["sky.gap"] = [pts[missing]] * frames
    anchors["sky.center"] = [c] * frames
    lines = bool(gag.get("lines", True))
    if lines:
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            touches_gap = missing in (i, (i + 1) % n)
            order = min((i - missing) % n, (missing - i - 1) % n)
            track = []
            for f in range(frames):
                t = f / fps
                age = t - complete - order * 0.09
                if age < 0 and touches_gap:
                    track.append(HIDDEN)
                    continue
                thick = 0.03 + (0.07 * _s(age / 0.5) if age >= 0 else 0.0)
                track.append(_rod_sample(a, b, thick))
            out.append(_piece(f"sky_line_{i}", "rod", 1.0, "#FFE9A8", track, finish="glow_soft"))
    return out


def comet(gag: Mapping[str, Any], frames: int, fps: float, anchors: dict[str, list[Vec]]) -> list[dict[str, Any]]:
    """Something bright falling (or rising) with a tail. ``{"kind": "comet", "name": "fall", "at": 1.0, "dur": 1.1,
    "from": [x, y, z], "to": [x, y, z], "size": 0.1, "arc": 0.4}``."""
    name = str(gag.get("name", "comet"))
    at, dur = float(gag.get("at", 0.0)), float(gag.get("dur", 1.0))
    a = tuple(float(v) for v in gag.get("from", (0, 6, 8)))
    b = tuple(float(v) for v in gag.get("to", (0, 0, 0)))
    arc = float(gag.get("arc", 0.0))
    ease = EASE.get(str(gag.get("ease", "linear")), lambda u: u)
    size = float(gag.get("size", 0.1))
    color = str(gag.get("color", "#FFF4C2"))
    tail = int(gag.get("tail", 12))

    def where(t: float) -> Vec:
        u = ease(min(1.0, max(0.0, (t - at) / dur)))
        return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u + arc * 4 * u * (1 - u))

    out: list[dict[str, Any]] = []
    lag = float(gag.get("lag", 0.022))
    for i in range(tail):
        track: list[Sample] = []
        for f in range(frames):
            t = f / fps - i * lag
            if t < at or t > at + dur:
                track.append(HIDDEN)
                continue
            s = (1.0 - i / tail) ** 1.5
            track.append((where(t), ZERO, (s, s, s)))
        out.append(_piece(f"{name}_{i}", "ball", size, color, track, finish="glow"))
    anchors[name] = [where(f / fps) for f in range(frames)]
    return out


def plan_all(gags: Sequence[Mapping[str, Any]], *, frames: int, fps: float, head_of: HeadOf, yaw_of: YawOf = _no_yaw, palm_of: PalmOf | None = None,
             face_of: HeadOf | None = None, bone_point: Callable[[str, str, Vec, float], Vec] | None = None) -> tuple[list[dict[str, Any]], dict[str, list[Vec]]]:
    """Every piece of a shot's gags, and the anchors hands, eyes and other props can aim at. In the order written: a prop can
    follow only what comes before it. One broken gag must not lose a shot."""
    pieces: list[dict[str, Any]] = []
    anchors: dict[str, list[Vec]] = {}
    for gag in gags:
        try:
            pieces += plan_gag(gag, frames=frames, fps=fps, head_of=head_of, yaw_of=yaw_of, palm_of=palm_of, face_of=face_of, anchors=anchors, bone_point=bone_point)
        except Exception as exc:
            print(f"[forge] gag failed: {type(exc).__name__}: {exc}: {str(gag)[:90]}")
    return pieces, anchors


# ── weather ────────────────────────────────────────────

# kind -> (count, size, color, finish, shape, fall m/s, sway m)
WEATHER_LOOK: dict[str, tuple[int, float, Sequence[str], str, str, float, float]] = {
    "rain": (90, 0.012, ("#9BD5F5",), "glossy", "drop", 6.5, 0.0),
    "snow": (80, 0.028, ("#FFFFFF",), "cloth", "ball", 0.75, 0.22),
    "leaves": (34, 0.1, ("#F59E0B", "#EF4444", "#EAB308", "#D97706"), "cloth", "flake", 0.8, 0.5),
    "petals": (40, 0.05, ("#FBCFE8", "#F9A8D4", "#FFFFFF"), "cloth", "flake", 0.55, 0.42),
    "fireflies": (26, 0.011, ("#FDE68A",), "glow_soft", "ball", 0.0, 0.5),
    "gold_snow": (90, 0.0105, ("#FFE9A8", "#FFD966", "#FFEFC2"), "glow_soft", "ball", 0.34, 0.2),
    "bubbles": (22, 0.07, ("#BFE9FF",), "bubble", "ball", -0.42, 0.25),
}


def plan_weather(kind: str, *, frames: int, fps: float, center: Sequence[float] = (0.0, 1.0), seed: int = 0,
                 wide: float = 4.2) -> list[dict[str, Any]]:
    """The air of a place: each piece cycles through a box around the action, so a shot starts mid-snowfall."""
    look = WEATHER_LOOK.get(kind)
    if look is None:
        return []
    count, size, colors, finish, shape, fall, sway = look
    count = int(count * max(1.0, wide / 4.2))  # the same thickness of snow over a longer run
    rng = random.Random(f"{kind}:{seed}")
    top = 4.2
    out = []
    for i in range(count):
        x0 = center[0] + rng.uniform(-wide, wide)
        y0 = center[1] + rng.uniform(-2.0, 3.6)
        z0 = rng.uniform(0.1, top)
        phase = rng.uniform(0, 6.28)
        rate = rng.uniform(0.6, 1.4)
        spin = (rng.uniform(-220, 220), rng.uniform(-220, 220), rng.uniform(-160, 160))
        near_cast = abs(x0 - center[0]) < 2.6 and y0 - center[1] < 1.6
        if kind == "gold_snow" and abs(x0 - center[0]) < 0.95 and -0.6 < y0 - center[1] < 1.6:  # never drifting down over a face in a close-up
            x0 = center[0] + math.copysign(0.95, x0 - center[0])
        track: list[Sample] = []
        for f in range(frames):
            t = f / fps
            if fall:
                z = (z0 - fall * rate * t) % top
            elif near_cast:  # over the action they stay down in the grass: a light on a nose is a mistake, not magic
                z = 0.1 + z0 * 0.05 + 0.06 * math.sin(t * 0.9 * rate + phase)
            else:  # fireflies wander and blink
                z = z0 * 0.55 + 0.25 * math.sin(t * 0.9 * rate + phase)
            x = x0 + sway * math.sin(t * rate * 1.1 + phase)
            y = y0 + sway * 0.5 * math.cos(t * rate * 0.8 + phase)
            s = 1.0
            if kind == "fireflies":
                s = 0.35 + 0.65 * max(0.0, math.sin(t * 2.4 * rate + phase)) ** 2
            rot = (spin[0] * t, spin[1] * t, spin[2] * t) if shape == "flake" else ZERO
            track.append(((x, y, z), rot, (s, s, s)))
        out.append(_piece(f"{kind}_{i}", shape, size, colors[i % len(colors)], track, finish=finish))
    return out


__all__ = ["EASE", "HIDDEN", "KINDS", "WEATHER", "fly", "plan_all", "plan_gag", "plan_weather"]
