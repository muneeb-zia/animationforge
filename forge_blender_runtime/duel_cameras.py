"""The shot list for the chase (pure Python): where the camera is on every frame, and why.

The first half shows two cars tied together through the corners, from the road, the air and the hood. The lights going out gets a close-up, then a look
back from the leader's trunk so the chaser vanishes the way it does for the driver ahead. The pass is shot in slow motion from in front, so the lamps fire
straight into the lens, and the shots after it belong to the car being left behind.

Cameras on a car move with its body, so a slide reads as a slide. Cameras off a car keep clear of both cars and stay above the road.
"""

from __future__ import annotations

import math
import random
from typing import Any

from forge_blender_runtime.vehicle_motion import CamKey, _above_road

Vec = tuple[float, float, float]


def _body(f: Any, x: float, y: float, z: float) -> Vec:
    c, s = math.cos(f.yaw), math.sin(f.yaw)
    return (f.pos[0] + x * c - y * s, f.pos[1] + x * s + y * c, f.pos[2] + z)


def _lift(p: Vec, z: float) -> Vec:
    return (p[0], p[1], p[2] + z)


def _mid(a: Any, b: Any, k: float = 0.5) -> Vec:
    return tuple(a.pos[i] + (b.pos[i] - a.pos[i]) * k for i in range(3))  # type: ignore[return-value]


def _road_frame(road: Any, s: float) -> tuple[Vec, Vec, Vec]:
    """(the road's centre, its forward, its left) at *s*."""
    x, y, z, h, _ = road.at(s)
    return (x, y, z), (math.cos(h), math.sin(h), 0.0), (-math.sin(h), math.cos(h), 0.0)


def _at_road(road: Any, s: float, lateral: float, height: float) -> Vec:
    c, _, n = _road_frame(road, s)
    return (c[0] + n[0] * lateral, c[1] + n[1] * lateral, c[2] + height)


def _shot_list(plan: Any, duration: float) -> list[tuple[float, str]]:
    """(start time, kind) for every cut, hung on the two moments the story turns on."""
    off, on = plan.film_off, plan.film_on
    opening = ["flyby", "low_chase", "tandem_air", "hood", "side_drop", "trunk", "tandem_air", "wheel", "hood", "side_drop"]
    end_of_opening = off - 2.2
    want = 3.0
    count = min(len(opening), max(3, round(end_of_opening / want)))
    shots = [(i * end_of_opening / count, opening[i]) for i in range(count)]
    shots += [(off - 2.2, "popup"), (off + 1.7, "trunk"), (off + 4.3, "low_chase")]
    if on - 3.1 > off + 7.0:
        shots.append((off + 7.0, "hood"))
    shots += [(on - 3.1, "gap"), (on - 1.1, "money"), (on + 3.9, "rival_hood"), (on + 6.2, "orbit"), (on + 9.2, "inside_low"),
              (on + 11.2, "rival_hood"), (on + 13.6, "front_of_hero"), (on + 16.4, "tandem_air"), (on + 19.4, "side_drop"), (on + 22.0, "low_chase"), (on + 25.0, "crane_away")]
    return [(t, k) for t, k in shots if t < duration - 0.6]


def _follow_past(h: Any, r: Any, anchor: float) -> Vec:
    """For a camera standing still: watch the first car until it is past, then swing to the second."""
    first, second = (r, h) if r.s > h.s else (h, r)
    u = max(0.0, min(1.0, (first.s - anchor + 3.0) / 8.0))
    u = u * u * (3 - 2 * u)
    return _lift(tuple(first.pos[i] + (second.pos[i] - first.pos[i]) * u for i in range(3)), 0.55)  # type: ignore[arg-type]


def _key(kind: str, h: Any, r: Any, road: Any, u: float, anchor: float, sign: int) -> CamKey:
    """The ideal camera for frame *h*, *r*. *u*: how far through the shot (0-1); *anchor*: the road position a roadside camera stands at; *sign*: which side the
    corner's inside is on, +1 left."""
    half = road.width / 2
    both = _lift(_mid(h, r), 0.55)
    hero = _lift(h.pos, 0.6)
    rival = _lift(r.pos, 0.6)
    fx, fy = math.cos(h.heading), math.sin(h.heading)
    if kind == "flyby":  # at the side of the road, low, as they tear past
        return CamKey(_at_road(road, anchor, -(half + 0.9), 0.75), _follow_past(h, r, anchor), 26)
    if kind == "low_chase":  # low on the bumper of whichever car is behind, with both in frame
        last = h if h.s < r.s else r
        lx, ly = math.cos(last.heading), math.sin(last.heading)
        return CamKey((last.pos[0] - lx * 6.2, last.pos[1] - ly * 6.2, last.pos[2] + 0.5), _lift(_mid(last, r if last is h else h, 0.3), 0.55), 28)
    if kind == "tandem_air":  # a drone behind and to the valley side: it shows the two cars' lines through the corner
        c, t, n = _road_frame(road, (h.s + r.s) / 2)
        m = _mid(h, r)
        apart = abs(h.s - r.s)
        back, up = 11 + 0.75 * apart, 5.5 + 0.28 * apart
        return CamKey((m[0] - t[0] * back - n[0] * 5.5, m[1] - t[1] * back - n[1] * 5.5, m[2] + up), (m[0] + t[0] * 2, m[1] + t[1] * 2, m[2] + 0.5), 40)
    if kind == "hood":  # sitting on the chaser's hood, with the leader's tail lights ahead
        ahead = _body(h, 20.0, 0.0, 0.85)
        look = tuple(ahead[i] * 0.55 + rival[i] * 0.45 for i in range(3))
        return CamKey(_body(h, 0.62, 0.0, 1.13), look, 30)  # type: ignore[arg-type]
    if kind == "side_drop":  # tracking alongside from beyond the guard rail: the road's edge streaks through the foreground
        return CamKey(_at_road(road, h.s + 4.0, -(half + 2.5), 1.3), _lift(_mid(h, r, 0.12), 0.55), 30)
    if kind == "trunk":  # bolted to the leader's trunk, looking back at what is chasing it
        return CamKey(_body(r, -2.55, 0.0, 0.92), hero, 34)
    if kind == "wheel":
        return CamKey(_body(h, -3.3, -2.25, 0.46), _body(h, 1.8, -0.5, 0.5), 21)
    if kind == "popup":  # close on the lamps as they fold down
        return CamKey(_body(h, 3.75, 0.95 - 0.5 * u, 1.18), _body(h, 1.8, 0.0, 0.8), 40)
    if kind == "gap":  # hanging off the leader's inside flank: the dark shape comes up alongside
        return CamKey(_body(r, -0.9, sign * 1.32, 0.62), hero, 26)
    if kind == "money":  # ahead of the chaser on the inside: the lamps fire straight into the lens, with the leader sliding wide behind
        return CamKey(_at_road(road, h.s + 7.5, sign * 1.5, 0.48), (h.pos[0], h.pos[1], h.pos[2] + 0.72), 28)
    if kind == "rival_hood":  # the leader's view: it was ahead, and now it is watching tail lights
        return CamKey(_body(r, 0.72, 0.0, 1.03), hero, 26)
    if kind == "orbit":  # up and around the car sliding wide, always on the valley side, with the winner getting away beyond it
        m = _mid(h, r, 0.72)
        _, t, n = _road_frame(road, r.s)
        a = math.radians(25 + 125 * u)
        off = (math.cos(a) * t[0] - math.sin(a) * n[0], math.cos(a) * t[1] - math.sin(a) * n[1])
        reach = 7.5 + 0.55 * abs(h.s - r.s)
        return CamKey((m[0] + off[0] * reach, m[1] + off[1] * reach, m[2] + 3.4 + 0.2 * reach), _lift(m, 0.5), 28)
    if kind == "inside_low":  # on the very inside of the corner, at ankle height
        return CamKey(_at_road(road, anchor, sign * (half + 1.0), 0.38), _follow_past(h, r, anchor), 21)
    if kind == "front_of_hero":
        return CamKey((h.pos[0] + fx * 8.0 - fy * 1.6, h.pos[1] + fy * 8.0 + fx * 1.6, h.pos[2] + 0.55), _lift(_mid(h, r, 0.22), 0.6), 30)
    # crane_away: rising up and falling behind, the two sets of lights going off down the mountain
    m = _mid(h, r)
    return CamKey((m[0] - fx * (12 + 26 * u), m[1] - fy * (12 + 26 * u), m[2] + 3.0 + 22 * u), _lift(m, 0.5), 32)


BOLTED = ("hood", "trunk", "wheel", "popup", "gap", "rival_hood")   # moves with the car: any lag would make the slide invisible
STANDING = ("flyby", "inside_low")


def plan_shots(plan: Any, fps: int, seed: int = 0) -> tuple[list[CamKey], list[str]]:
    """One camera pose per frame, and which shot it belongs to (the renderer gives each shot its own camera, so blur never crosses a cut)."""
    frames, rivals, road = plan.frames, plan.rival_frames, plan.road
    n = len(frames)
    duration = n / fps
    shots = _shot_list(plan, duration)
    rng = random.Random(f"duel-cam:{seed}")
    phases = [rng.uniform(0, 6.28) for _ in range(6)]
    cams: list[CamKey] = []
    rigs: list[str] = []
    pass_corner = road.corners[min(4, len(road.corners) - 1)]
    for k, (t0, kind) in enumerate(shots):
        t1 = shots[k + 1][0] if k + 1 < len(shots) else duration
        i0, i1 = int(round(t0 * fps)), min(n, int(round(t1 * fps)))
        if i1 <= i0:
            continue
        # a roadside camera stands where the pair will be about three quarters of the way through the shot
        anchor_f = frames[min(n - 1, i0 + int(0.72 * (i1 - i0)))]
        anchor = anchor_f.s + 1.0
        here = frames[i0]
        near_pass = pass_corner.s0 - 40 < here.s < pass_corner.s1 + 60
        sign = pass_corner.direction if near_pass else 1
        prev: CamKey | None = None
        for i in range(i0, i1):
            h, r = frames[i], rivals[i]
            u = (i - i0) / max(1, i1 - i0 - 1)
            ideal = _key(kind, h, r, road, u, anchor, sign)
            if prev is None or kind in BOLTED or kind in STANDING:
                key = ideal
            else:
                a = 1 - math.exp(-1 / fps / (0.5 if kind in ("tandem_air", "crane_away") else 0.14))
                key = CamKey(tuple(prev.pos[j] + (ideal.pos[j] - prev.pos[j]) * a for j in range(3)), ideal.target, ideal.lens)  # type: ignore[arg-type]
            prev = key
            pos = _above_road(key.pos, road, h.s, clear=0.16)
            t = h.t
            mounted = 0.009 if kind in BOLTED else 0.016 * (0.3 if kind in STANDING else 1.0)
            amp = (mounted + 0.012 * h.drift) * h.rate
            shake = tuple(amp * (math.sin(t * w + phases[j]) + 0.5 * math.sin(t * w * 2.3 + phases[j] * 1.7))
                          for j, w in enumerate((9.3, 7.1, 11.7)))
            cams.append(CamKey(tuple(pos[j] + shake[j] for j in range(3)), key.target, key.lens))  # type: ignore[arg-type]
            rigs.append(f"{kind}#{k}")
    while len(cams) < n:  # never leave a frame without a camera
        cams.append(cams[-1])
        rigs.append(rigs[-1])
    return cams, rigs


def _on_car(p: Vec, f: Any, half_length: float = 2.3, half_width: float = 1.0, roof: float = 1.45) -> bool:
    c, s = math.cos(f.yaw), math.sin(f.yaw)
    dx, dy = p[0] - f.pos[0], p[1] - f.pos[1]
    return abs(dx * c + dy * s) < half_length and abs(-dx * s + dy * c) < half_width and p[2] - f.pos[2] < roof


def shot_problems(plan: Any, *, wall_base: float = 1.9, wall_height: float = 3.2) -> list[tuple[int, str, str]]:
    """Every frame where a camera would be inside a car, under the road or in the wall, or where the wall stands between it and the car it is watching. A camera on a hood
    is meant to sit over that hood; anywhere else a lens over bodywork is a mistake."""
    road = plan.road
    half = road.width / 2
    cell = 16.0
    samples: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
    for i in range(0, int(road.length), 2):
        x, y, z, h, _ = road.at(float(i))
        samples.setdefault((int(x // cell), int(y // cell)), []).append((x, y, z, -math.sin(h), math.cos(h)))

    def lateral(px: float, py: float) -> tuple[float, float, float] | None:
        cx, cy, best, out = int(px // cell), int(py // cell), 1e12, None
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for x, y, z, nx, ny in samples.get((cx + dx, cy + dy), ()):
                    d = (x - px) ** 2 + (y - py) ** 2
                    if d < best:
                        best, out = d, ((px - x) * nx + (py - y) * ny, z, math.sqrt(d))
        return out

    def in_wall(px: float, py: float, pz: float) -> bool:
        found = lateral(px, py)
        if found is None:
            return False
        off, z, near = found
        return off > half + wall_base + 0.1 and near < 30.0 and pz < z + wall_height + (off - half - wall_base) * 0.5

    problems: list[tuple[int, str, str]] = []
    for i, cam in enumerate(plan.cameras):
        h, r = plan.frames[i], plan.rival_frames[i]
        rig = plan.rigs[i]
        kind = rig.split("#")[0]
        if (_on_car(cam.pos, h) or _on_car(cam.pos, r)) and kind not in ("hood", "rival_hood"):
            problems.append((i, rig, "inside a car"))
        found = lateral(cam.pos[0], cam.pos[1])
        if found is not None and found[2] < half and cam.pos[2] < found[1] + 0.1:
            problems.append((i, rig, "under the road"))
        if in_wall(*cam.pos):
            problems.append((i, rig, "in the wall"))
        if i % 3 == 0:
            car = h if kind in ("trunk", "rival_hood", "gap", "money", "popup", "wheel", "hood", "front_of_hero") else (r if h.s > r.s else h)
            steps = 8
            if any(in_wall(cam.pos[0] + (car.pos[0] - cam.pos[0]) * k / steps, cam.pos[1] + (car.pos[1] - cam.pos[1]) * k / steps,
                           cam.pos[2] + (car.pos[2] + 0.6 - cam.pos[2]) * k / steps) for k in range(1, steps)):
                problems.append((i, rig, "wall in the way"))
    return problems


__all__ = ["plan_shots", "shot_problems"]
