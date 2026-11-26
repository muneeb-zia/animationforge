"""Procedural body animation (pure Python): ``pose_at(actor, t)`` -> joint rotations + root transform.

A pose is the sum of layers, each a smooth function of time, so the result has no pops and is identical
on every run (seeded per character):

1. **Action** (one per actor per shot, from the storyboard): idle, walk_in, wave, jump, talk, celebrate,
   think. Each runs in a time window with eased in/out envelopes.
2. **Idle life** (always): breathing, weight shift, small head drift. Animators call this "never let a
   character freeze" — a perfectly still 3D character reads as dead.
3. **Speech gestures**: beat gestures and nods while *this* actor speaks; small listening nods while
   someone else speaks.
4. **Gaze**: the head (60 %) and eyes (the rest) turn towards the gaze target.

Physical plausibility the eye notices: walking speed and leg phase are derived from distance travelled
(no foot skating); when a leg swings, the hips drop by exactly ``L(1 - cos θ)`` so the planted foot stays on
the floor; jumps have anticipation, a ballistic arc and a landing squash.

Angles are degrees in armature axes (see ``rig``); the root carries location and body yaw.

**Library clips (Phase 4).** When the shot spec gives an actor a *motion block* (``clips``), layer 1 comes from
retargeted motion-capture clips instead of the procedural actions; layers 2-4 still apply on top (a lighter
idle, speech gestures when the clip leaves the arms free, gaze, blinks). A walk-in then moves the body along its
own forward axis at the clip's measured stride speed, so the planted foot stays planted.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from forge_blender_runtime import acting, clips
from forge_blender_runtime.rig import EYE_HEIGHT, LEG_LENGTH, PROFILE, SCALE

Euler = tuple[float, float, float]

ACTIONS = ("idle", "walk_in", "wave", "jump", "talk", "celebrate", "think")
STRIDE = 0.9          # metres per full gait cycle (two steps)
WALK_SPEED = 1.15     # m/s, a relaxed cartoon walk
ENTRY_DISTANCE = 3.4  # how far off-mark a walk-in starts
CHEAT_YAW = 32.0      # two characters "facing" each other still open up towards the camera
TRAVEL_YAW = 68.0     # a walk-in is mostly in profile but opened up so we still see the face
TOON_MAX_YAW = 50.0   # a painted face stops reading past this: toy characters stay open to the camera
PATH_DT = 1 / 120     # integration step of a library walk-in's path (s)


@dataclass
class Actor:
    id: str
    action: str = "idle"
    mark: tuple[float, float, float] = (0.0, 0.0, 0.0)
    facing_yaw: float = 0.0             # final body yaw in degrees (0 = towards camera)
    duration: float = 3.0               # shot length
    speaking: list[tuple[float, float]] = field(default_factory=list)  # (start, end) of own lines
    listening: list[tuple[float, float]] = field(default_factory=list)  # others' lines
    gaze: tuple[float, float, float] | None = None  # world point to look at
    kind: str = "human"                 # robot moves stiffer, creature bouncier
    seed: int = 0
    motion: dict[str, Any] | None = None  # library motion block (``clips``); None = procedural action
    scale: float = SCALE                # armature object scale (``rig.body_scale``: a child is smaller)
    posture: dict[str, Euler] = field(default_factory=dict)  # constant joint offsets (an elder's stoop)
    # (start, end, hand "L"/"R", two-handed): the arm(s) hold an object in front of the body over [start, end]
    holds: list[tuple[float, float, str, bool]] = field(default_factory=list)
    start: tuple[float, float, float] | None = None  # procedural walk from here onto the mark (library: ``travel``)
    acting: list[dict[str, Any]] = field(default_factory=list)  # cartoon key poses on top of the body (``acting``)


@dataclass
class Pose:
    location: tuple[float, float, float]
    yaw: float
    joints: dict[str, Euler]
    hips_offset: tuple[float, float, float]
    squash: tuple[float, float, float] = (1.0, 1.0, 1.0)  # whole-body squash and stretch (``acting``)
    pitch: float = 0.0  # whole-body somersault / topple in degrees, + = forwards (``acting``)
    hands: tuple[str, str] = ("relax", "relax")  # which hand shape (L, R) the toy means (``touch``)
    # each finger's curl (thumb, index, middle, ring, spread) for L and R (``hands.track``, closed on what the hand holds);
    # None: the shape's own pose from ``hands.POSES``
    fingers: tuple[tuple[float, ...], tuple[float, ...]] | None = None
    gait: float = 0.0  # how much a walk or run cycle drives the legs (0..1): those frames are settled onto the floor


# ── easing helpers ──────────────────────────────────────


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x


def smoothstep(x: float) -> float:
    x = clamp(x)
    return x * x * (3 - 2 * x)


def window(t: float, start: float, end: float, ramp: float) -> float:
    """1 inside [start, end] with smooth ramps of *ramp* seconds at both ends, 0 outside."""
    if end <= start:
        return 0.0
    ramp = max(1e-3, min(ramp, (end - start) / 2))
    return smoothstep((t - start) / ramp) * smoothstep((end - t) / ramp)


def _noise(t: float, seed: float, freq: float) -> float:
    """Cheap smooth pseudo-noise in [-1, 1] (sum of incommensurate sines, phase-shifted by seed)."""
    return (math.sin(t * freq * 6.283 + seed) * 0.6 + math.sin(t * freq * 2.71 * 6.283 + seed * 1.7) * 0.3
            + math.sin(t * freq * 5.13 * 6.283 + seed * 2.3) * 0.1)


def _add(j: dict[str, Euler], name: str, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, w: float = 1.0) -> None:
    x, y, z = j.get(name, (0.0, 0.0, 0.0))
    j[name] = (x + dx * w, y + dy * w, z + dz * w)


def yaw_towards(src: tuple[float, float, float], dst: tuple[float, float, float]) -> float:
    """Body yaw (degrees, 0 = facing -Y) that points from *src* towards *dst* on the floor plane."""
    dx, dy = dst[0] - src[0], dst[1] - src[1]
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return 0.0
    return math.degrees(math.atan2(dx, -dy))


def facing_yaw(mark: tuple[float, float, float], other: tuple[float, float, float] | None) -> float:
    """'Face the other character' as a film cheat: turned towards them but still open to the camera."""
    if other is None:
        return 0.0
    full = yaw_towards(mark, other)
    return math.copysign(min(abs(full), CHEAT_YAW), full)


# ── actions ─────────────────────────────────────────────


def walk_window(actor: Actor) -> tuple[float, float]:
    walk = min(ENTRY_DISTANCE / WALK_SPEED, max(1.0, actor.duration * 0.65))
    return 0.0, walk


def entry_side(actor: Actor) -> float:
    """Walk in from the nearer frame edge: a character marked left enters from the left."""
    return -1.0 if actor.mark[0] < -0.01 else 1.0


def _gait(j: dict[str, Euler], phase: float, amount: float, kind: str) -> tuple[float, float]:
    """The keyed walk cycle (``gaits``) at gait *phase* (radians). Returns (hips drop, sway) in metres; the floor settle in
    ``footlock`` then puts the planted foot on the floor, so the body rises and falls with the legs as a real one does."""
    from forge_blender_runtime import gaits

    offsets, (sway, _, bob) = gaits.cycle(phase / (2 * math.pi))
    gaits.blend_into(j, offsets, amount)
    return -bob * amount, sway * amount


def _arm_raise(j: dict[str, Euler], side: str, abduct: float, forward: float, w: float) -> None:
    """Raise one arm sideways (*abduct* degrees from hanging) and forward (*forward* degrees)."""
    sign = -1.0 if side == "L" else 1.0          # +Y swings a hanging limb towards -X
    _add(j, f"upper_arm.{side}", -forward, sign * abduct, 0, w=w)


def _wave(j: dict[str, Euler], t: float, actor: Actor) -> None:
    start = min(max(0.3, actor.duration * 0.15), max(0.0, actor.duration - 1.2))
    end = min(actor.duration - 0.2, start + max(1.4, min(2.4, actor.duration * 0.6)))
    w = window(t, start, end, 0.55)  # an arm travelling 150° needs ~half a second to read as natural
    if w <= 0:
        return
    side = "R" if actor.mark[0] <= 0.01 else "L"  # the arm on the frame-edge side never crosses a co-star
    sign = -1.0 if side == "L" else 1.0
    _arm_raise(j, side, 150, 12, w)
    wag = math.sin((t - start) * 2.6 * 6.283)
    _add(j, f"forearm.{side}", 0, sign * (-28 + 24 * wag), 0, w=w)
    _add(j, f"hand.{side}", 0, sign * 10 * wag, 0, w=w)
    _add(j, "head", 0, sign * -4, 0, w=w)        # a friendly head tilt away from the waving arm


def _jump(t: float, actor: Actor, j: dict[str, Euler]) -> tuple[float, float]:
    """Returns (crouch drop, airborne height)."""
    t0 = min(max(0.3, actor.duration * 0.3), max(0.0, actor.duration - 1.3))
    ant, air, land = 0.28, 0.58, 0.45
    h = {"creature": 0.45, "robot": 0.25}.get(actor.kind, 0.36)
    crouch = 0.0
    height = 0.0
    u = t - t0
    if 0 <= u < ant:
        crouch = 0.13 * smoothstep(u / ant)
    elif ant <= u < ant + air:
        v = (u - ant) / air
        height = 4 * h * v * (1 - v)
        crouch = 0.13 * (1 - smoothstep(v / 0.35))  # legs extend through take-off, no snap
        lift = math.sin(math.pi * v)
        for side in ("L", "R"):
            _arm_raise(j, side, 70 * lift, 35 * lift, 1.0)
            _add(j, f"shin.{side}", 30 * lift)
            _add(j, f"thigh.{side}", -18 * lift)
    elif ant + air <= u < ant + air + land:
        v = (u - ant - air) / land
        crouch = 0.08 * math.sin(math.pi * v) ** 2
    # Crouch curves start quadratically: knee angle ~ sqrt(crouch) (acos near 1), so a linear onset would snap.
    if crouch:  # fold the legs so the feet stay planted while the hips drop
        phi = math.degrees(math.acos(clamp(1 - crouch / LEG_LENGTH, -1, 1)))
        for side in ("L", "R"):
            _add(j, f"thigh.{side}", -phi)
            _add(j, f"shin.{side}", 2 * phi)
            _add(j, f"foot.{side}", -phi)
        _add(j, "spine", phi * 0.5)
        for side in ("L", "R"):
            _arm_raise(j, side, 10, -25 * crouch / 0.13, 1.0)  # arms swing back to load the jump
    return crouch, height


def _celebrate(j: dict[str, Euler], t: float, actor: Actor) -> float:
    start = min(actor.duration * 0.25, max(0.0, actor.duration - 1.0))
    w = window(t, start, actor.duration + 1.0, 0.4)
    if w <= 0:
        return 0.0
    pump = math.sin((t - start) * 2.0 * 6.283)
    for side in ("L", "R"):
        _arm_raise(j, side, 150 + 12 * pump, 15, w)
        sign = -1.0 if side == "L" else 1.0
        _add(j, f"forearm.{side}", 0, sign * -15, 0, w=w)
    _add(j, "head", -6, 0, 0, w=w)
    return w * 0.07 * max(0.0, math.sin((t - start) * 2.0 * 6.283))  # little hops


def _think(j: dict[str, Euler], t: float, actor: Actor) -> None:
    start = min(max(0.25, actor.duration * 0.2), max(0.0, actor.duration - 0.8))
    w = window(t, start, actor.duration + 1.0, 0.5)
    if w <= 0:
        return
    _add(j, "upper_arm.R", -62, -18, 0, w=w)   # hand to chin
    _add(j, "forearm.R", -112, -10, 0, w=w)
    _add(j, "upper_arm.L", -28, 8, 0, w=w)     # other arm across the belly
    _add(j, "forearm.L", -82, -30, 0, w=w)
    _add(j, "head", -5, 9, 6 * math.sin(t * 0.9), w=w)


def _talk_gestures(j: dict[str, Euler], t: float, actor: Actor, intensity: float, busy_arms: float) -> None:
    speak = max((window(t, a, b, 0.25) for a, b in actor.speaking), default=0.0)
    listen = max((window(t, a, b, 0.4) for a, b in actor.listening), default=0.0)
    if speak > 0:
        beat = 0.5 + 0.5 * _noise(t, actor.seed + 3.1, 0.55)       # slow gesture rhythm
        free = speak * intensity * (1 - busy_arms)
        for side, ph in (("L", 0.0), ("R", 1.9)):
            lift = 0.5 + 0.5 * _noise(t, actor.seed + ph, 0.7)
            sign = -1.0 if side == "L" else 1.0
            _add(j, f"upper_arm.{side}", -18 * lift * beat, sign * 14 * lift, 0, w=free)
            _add(j, f"forearm.{side}", -48 * lift * beat, sign * -12 * lift, 0, w=free)
        _add(j, "head", 3.5 * math.sin(t * 2.2 * 6.283 * 0.5), 0, 3 * _noise(t, actor.seed, 0.4), w=speak)
        _add(j, "spine", 2.5 * beat, 0, 0, w=speak)
    if listen > 0:
        nod = max(0.0, math.sin(t * 0.9 * 6.283 + actor.seed)) ** 6
        _add(j, "head", 6 * nod, 0, 0, w=listen)


def _idle(j: dict[str, Euler], t: float, actor: Actor, amount: float) -> float:
    breath = math.sin(t * 6.283 / 3.6 + actor.seed)
    stiff = 0.4 if actor.kind == "robot" else 1.0
    _add(j, "spine", 1.4 * breath * stiff, 0, 0, w=amount)
    _add(j, "neck", -0.8 * breath * stiff, 0, 0, w=amount)
    _add(j, "head", 2.2 * _noise(t, actor.seed + 1, 0.11), 2.0 * _noise(t, actor.seed + 2, 0.09),
         3.0 * _noise(t, actor.seed + 4, 0.07), w=amount * stiff)
    # Arms at rest are never a pair of straight, mirrored poles ("dead arms", frame audit of 2026-11-24): one elbow bends
    # more than the other, each arm drifts on its own slow noise, and they breathe with the body.
    for side, (bend, out, phase) in (("L", (-14.0, 8.0, 0.0)), ("R", (-21.0, 10.0, 2.7))):
        sign = -1.0 if side == "L" else 1.0
        drift = _noise(t, actor.seed + 11 + phase, 0.13)
        _add(j, f"upper_arm.{side}", -4 + 1.5 * breath + 3.0 * drift * stiff, sign * (out + 1.2 * breath + 2.0 * drift), 0)
        _add(j, f"forearm.{side}", bend + 5.0 * drift * stiff, sign * 3.0, 0)
    sway = _noise(t, actor.seed + 7, 0.09)
    # contrapposto: as the weight shifts the hips tilt and the spine leans back against them, so a standing body has a line
    _add(j, "hips", 0, 3.0 * sway * stiff, 0, w=amount)
    _add(j, "spine", 0, -2.2 * sway * stiff, 0, w=amount)
    return 0.012 * sway * amount * stiff  # weight-shift sway (m)


# ── holding objects, posture ───────────────────────────

# Right-arm angles (armature axes) that hold an object in front of the chest; the left arm mirrors them. One hand:
# palm 0.4 m in front at chest height; two hands: the forearms of the library's carry-walk clip, palms either side
# of a box/bowl. Measured with ``kinematics`` (palm of hand.R at (-0.29, -0.40, 0.83) for the one-handed hold).
HOLD_ONE = {"upper_arm": (-30.0, 14.0, 0.0), "forearm": (-70.0, -10.0, 0.0), "hand": (-5.0, 0.0, 0.0)}
HOLD_TWO = {"upper_arm": (-41.0, 26.0, -8.0), "forearm": (-55.0, -27.0, 15.0), "hand": (-7.0, -9.0, 1.0)}
if PROFILE == "toon":  # palms 0.18 either side of the middle, in front of the belly: they touch what they hold
    HOLD_TWO = {"upper_arm": (-30.0, 14.0, -8.0), "forearm": (-82.0, -50.0, 15.0), "hand": (-7.0, -9.0, 1.0)}
    HOLD_ONE = {"upper_arm": (-46.0, 8.0, 0.0), "forearm": (-72.0, -30.0, 0.0), "hand": (-5.0, 0.0, 0.0)}  # under the chin, in shot
HOLD_RAMP = 0.35  # s: the arm comes up to the hold (and lets go) over this long


def _mirror(e: Euler) -> Euler:
    return (e[0], -e[1], -e[2])


def hold_weight(actor: Actor, t: float, hand: str) -> float:
    """How fully *hand* is in its hold pose at *t* (0..1)."""
    w = 0.0
    for a, b, h, two in actor.holds:
        if h == hand or two:
            w = max(w, window(t, a, b, HOLD_RAMP))
    return w


def _apply_holds(j: dict[str, Euler], t: float, actor: Actor) -> float:
    """Blend the holding arm(s) towards the hold pose; returns how busy the arms are (speech gestures back off)."""
    busy = 0.0
    for a, b, hand, two in actor.holds:
        w = window(t, a, b, HOLD_RAMP)
        if w <= 0:
            continue
        busy = max(busy, w)
        pose = HOLD_TWO if two else HOLD_ONE
        for side in (("L", "R") if two else (hand,)):
            for part, e in pose.items():
                tgt = e if side == "R" else _mirror(e)
                x, y, z = j.get(f"{part}.{side}", (0.0, 0.0, 0.0))
                j[f"{part}.{side}"] = (x + (tgt[0] - x) * w, y + (tgt[1] - y) * w, z + (tgt[2] - z) * w)
    return busy


def _apply_posture(j: dict[str, Euler], actor: Actor) -> None:
    for name, (dx, dy, dz) in actor.posture.items():
        _add(j, name, dx, dy, dz)


def posture_for(ident: dict[str, Any] | None) -> dict[str, Euler]:
    """Constant joint offsets that read as a body type: an elder stoops (spine and neck forward, chin up to look
    ahead), a heavy body leans back a touch, a child stands tall with its head up."""
    ident = ident or {}
    if ident.get("kind", "human") != "human":
        return {}
    age, build = ident.get("age", "adult"), ident.get("build", "average")
    out: dict[str, Euler] = {}
    if age == "elder":
        out = {"spine": (11.0, 0.0, 0.0), "neck": (9.0, 0.0, 0.0), "head": (-12.0, 0.0, 0.0)}
    elif build == "heavy":
        out = {"spine": (-4.0, 0.0, 0.0), "head": (3.0, 0.0, 0.0)}
    elif age == "child":
        out = {"head": (-4.0, 0.0, 0.0)}
    return out


# ── gaze ────────────────────────────────────────────────


def gaze_angles(actor: Actor, body_loc: tuple[float, float, float], body_yaw: float) -> tuple[Euler, Euler]:
    """(head rotation, eye rotation) towards ``actor.gaze`` relative to the body."""
    if actor.gaze is None:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    eye = (body_loc[0], body_loc[1], body_loc[2] + EYE_HEIGHT * actor.scale)
    yaw = yaw_towards(eye, actor.gaze) - body_yaw
    yaw = (yaw + 180) % 360 - 180
    dist = math.hypot(actor.gaze[0] - eye[0], actor.gaze[1] - eye[1]) or 1.0
    pitch = -math.degrees(math.atan2(actor.gaze[2] - eye[2], dist))  # +X tips the face down
    head_yaw = max(-45.0, min(45.0, yaw * 0.6))
    if PROFILE == "toon":  # the eyes do the rest of the looking
        head_yaw = max(-TOON_MAX_YAW - body_yaw, min(TOON_MAX_YAW - body_yaw, head_yaw))
    head_pitch = max(-20.0, min(20.0, pitch * 0.6))
    eye_yaw = max(-22.0, min(22.0, yaw - head_yaw))
    eye_pitch = max(-12.0, min(12.0, pitch - head_pitch))
    return (head_pitch, 0.0, head_yaw), (eye_pitch, 0.0, eye_yaw)


# ── main entry ──────────────────────────────────────────


def forward(yaw: float) -> tuple[float, float]:
    """The floor direction a body turned *yaw* degrees faces (0 = towards -Y, the camera)."""
    return math.sin(math.radians(yaw)), -math.cos(math.radians(yaw))


def _heading(t: float, travel: dict[str, Any], yaw0: float, yaw1: float) -> float:
    """Body yaw on a walk-in: the travel direction, turning to the final facing during the last steps."""
    turn = float(travel.get("turn", 0.0))
    end = float(travel["end"])
    if turn <= 0:
        return yaw0 if t < end else yaw1
    return yaw0 + (yaw1 - yaw0) * smoothstep((t - (end - turn)) / turn)


@lru_cache(maxsize=128)
def _path(segments: tuple, fade: float, end: float, turn: float, yaw0: float,
          yaw1: float) -> tuple[tuple[float, float], ...]:
    """Displacement every PATH_DT from the start: along the body's own forward axis at the speed the blended
    clips step (``clips.speed_at``), turning during the last steps, so a planted foot stays planted through the
    run, the run-to-walk, the walk-to-stand and the turn."""
    block = {"fade": fade, "segments": [dict(s) for s in segments]}
    travel = {"end": end, "turn": turn}
    pts = [(0.0, 0.0)]
    x = y = 0.0
    for i in range(int(math.ceil(end / PATH_DT))):
        tm = (i + 0.5) * PATH_DT  # midpoint rule
        v = clips.speed_at(block, tm)
        fx, fy = forward(_heading(tm, travel, yaw0, yaw1))
        x, y = x + fx * v * PATH_DT, y + fy * v * PATH_DT
        pts.append((x, y))
    return tuple(pts)


def _key(segments: list[dict[str, Any]]) -> tuple:
    """Hashable timing of the segments (all the path depends on)."""
    return tuple(tuple(sorted((k, v) for k, v in s.items() if k != "clip")) for s in segments)


def travel_path(actor: Actor, t: float) -> tuple[tuple[float, float, float], float]:
    """(location, yaw) of a library walk-in: a path that ends exactly on the mark, facing the final direction."""
    travel = actor.motion["travel"] if actor.motion else None
    x, y, z = actor.mark
    if not travel:
        return (x, y, z), actor.facing_yaw
    if travel.get("yaw0") is not None:  # a cross from a start point: heading along the line to the mark
        yaw0, yaw1 = float(travel["yaw0"]), actor.facing_yaw
    else:
        side = float(travel.get("side") or entry_side(actor))  # the planner picks a side with nobody in the way
        yaw0, yaw1 = -side * TRAVEL_YAW, actor.facing_yaw
    block = actor.motion or {}
    pts = _path(_key(block["segments"]), float(block.get("fade", 0.3)), float(travel["end"]),
                float(travel.get("turn", 0.0)), yaw0, yaw1)
    f = min(max(t, 0.0) / PATH_DT, len(pts) - 1)
    i = min(int(f), len(pts) - 2) if len(pts) > 1 else 0
    u = f - i
    px = pts[i][0] + (pts[min(i + 1, len(pts) - 1)][0] - pts[i][0]) * u
    py = pts[i][1] + (pts[min(i + 1, len(pts) - 1)][1] - pts[i][1]) * u
    total = pts[-1]
    return (x - total[0] + px, y - total[1] + py, z), _heading(t, travel, yaw0, yaw1)


def _library_pose(actor: Actor, t: float) -> Pose:
    block = actor.motion or {}
    joints, hips = clips.evaluate(block, t)
    j: dict[str, Euler] = dict(joints)
    loc, yaw = travel_path(actor, t)
    stiff = 0.4 if actor.kind == "robot" else 1.0
    # the clip breathes and shifts its weight itself; add only a little head drift so two characters playing the
    # same loop never look like copies
    _add(j, "head", 1.2 * _noise(t, actor.seed + 1, 0.11), 1.0 * _noise(t, actor.seed + 2, 0.09),
         1.5 * _noise(t, actor.seed + 4, 0.07), w=stiff)
    held = _apply_holds(j, t, actor)
    _talk_gestures(j, t, actor, 1.0, max(float(block.get("arms_busy", 1.0)), held))
    _apply_posture(j, actor)
    head, eyes = gaze_angles(actor, loc, yaw)
    _add(j, "head", *head)
    _add(j, "eye.L", *eyes)
    _add(j, "eye.R", *eyes)
    return Pose(location=loc, yaw=yaw, joints=j, hips_offset=hips)


def _arms_free(actor: Actor, t: float) -> dict[str, float]:
    """Per side, 0 while the arm is busy with a story object (a hold, or a grab / give clip playing)."""
    free = {s: 1.0 - hold_weight(actor, t, s) for s in ("L", "R")}
    biz = (actor.motion or {}).get("business")
    if biz:
        w = window(t, float(biz["start"]), float(biz["start"]) + float(biz.get("length", 1.0)), 0.2)
        free = {s: v * (1.0 - w) for s, v in free.items()}
    return free


def pose_at(actor: Actor, t: float) -> Pose:
    base = _library_pose(actor, t) if actor.motion else _procedural_pose(actor, t)
    return acting.apply(base, actor.acting, t, arm_free=_arms_free(actor, t), scale=actor.scale) if actor.acting else base


def _procedural_pose(actor: Actor, t: float) -> Pose:
    j: dict[str, Euler] = {}
    x, y, z = actor.mark
    yaw = actor.facing_yaw
    drop = 0.0
    lift = 0.0
    idle_amount = 1.0
    busy_arms = 0.0
    gait_w = gait_sway = 0.0

    if actor.action == "walk_in" or actor.start is not None:
        w0, w1 = walk_window(actor)
        side = entry_side(actor)
        start_x, start_y = (actor.start[0], actor.start[1]) if actor.start else (x + side * ENTRY_DISTANCE, y)
        if t < w1:
            u = clamp(t / w1)
            # a steady cruise, slowing only over the last quarter: a walker enters already walking and never at a run
            cruise = 0.75
            norm = 1.0 - (1.0 - cruise) / 2.0
            eased = (u if u <= cruise else cruise + (u - cruise) - (u - cruise) ** 2 / (2 * (1.0 - cruise))) / norm
            cur_x = start_x + (x - start_x) * eased
            cur_y = start_y + (y - start_y) * eased
            travelled = math.hypot(cur_x - start_x, cur_y - start_y)
            phase = travelled / STRIDE * 6.283
            amount = 1.0 - smoothstep((u - 0.86) / 0.14)  # legs settle as the walker arrives
            gd, gait_sway = _gait(j, phase, amount, actor.kind)
            drop += gd
            gait_w = amount
            # mostly profile, opened up so we still see the face; a cross heads along its own line
            travel_yaw = yaw_towards((start_x, start_y, 0.0), (x, y, 0.0)) if actor.start else -side * 68.0
            turn = smoothstep((u - 0.8) / 0.2)
            yaw = travel_yaw + (actor.facing_yaw - travel_yaw) * turn
            x, y = cur_x, cur_y
            idle_amount = 0.3
            busy_arms = amount
        else:
            settle = smoothstep((t - w1) / 0.35)
            yaw = actor.facing_yaw
            idle_amount = settle
    elif actor.action == "wave":
        _wave(j, t, actor)
        busy_arms = 0.8
    elif actor.action == "jump":
        crouch, height = _jump(t, actor, j)
        drop += crouch
        lift += height
        busy_arms = 0.7
    elif actor.action == "celebrate":
        lift += _celebrate(j, t, actor)
        busy_arms = 1.0
    elif actor.action == "think":
        _think(j, t, actor)
        busy_arms = 1.0

    sway = _idle(j, t, actor, idle_amount)
    held = _apply_holds(j, t, actor)
    _talk_gestures(j, t, actor, 1.0 if actor.action != "talk" else 1.35, max(busy_arms, held))
    _apply_posture(j, actor)

    loc = (x, y, z + lift)
    head, eyes = gaze_angles(actor, loc, yaw)
    _add(j, "head", *head)
    _add(j, "eye.L", *eyes)
    _add(j, "eye.R", *eyes)
    return Pose(location=loc, yaw=yaw, joints=j, hips_offset=(sway + gait_sway, 0.0, -drop), gait=gait_w)


# ── blinks ──────────────────────────────────────────────


BLINK_GAP_REST = (2.6, 2.0)   # s: from 2.6 to 4.6 s apart, about 17 a minute at rest (Bentivoglio 1997)
BLINK_GAP_TALK = (1.6, 1.4)   # s: about 26 a minute in conversation
GAZE_BLINK = 0.35             # s: a blink this close to a big gaze shift already counts as its blink


def blink_times(seed: int, duration: float, speaking: Sequence[tuple[float, float]] = (),
                shifts: Sequence[float] = ()) -> list[float]:
    """Seeded blink onsets with the rhythm of a real person: about 17 a minute at rest and 26 while talking, plus a blink
    starting with every big gaze shift (*shifts*: when the head and eyes swing more than 33 degrees), where people blink
    97% of the time (Evinger 1994). Research notes, "faces.md"."""
    rng = random.Random(seed * 7919 + 17)
    t = 0.5 + rng.random() * 1.4
    out: list[float] = []
    while t < duration:
        out.append(round(t, 3))
        base, spread = BLINK_GAP_TALK if any(a <= t <= b for a, b in speaking) else BLINK_GAP_REST
        t += base + rng.random() * spread
    for s in shifts:
        if 0.0 <= s < duration and not any(abs(s - b) <= GAZE_BLINK for b in out):
            out.append(round(s, 3))
    out.sort()
    kept: list[float] = []
    for b in out:  # two blinks never run into each other
        if not kept or b - kept[-1] >= 0.4:
            kept.append(b)
    return kept


# Eye darts, after the two modes of Lee, Badler and Badler's "Eyes Alive" (2002), which viewers rated more alive than
# fixed or random eyes: while talking, a thinking glance away mid-line and a glance away and back near its end; at rest,
# a look round every few seconds. The paper's distributions were not obtained (research notes, faces.md 4), so these
# numbers are craft defaults. Each glance is a cell swap, so it lands in one frame: the 1-2 frame snap of a saccade.
GLANCE_LINE = 1.5            # s: a line at least this long may have a thinking glance in its middle
GLANCE_TALK = (0.3, 0.2)     # s: a glance while talking lasts 0.3-0.5 s
GLANCE_TALK_CHANCE = 0.6     # of lines long enough
GLANCE_REST_GAP = (3.5, 2.5)  # s: at rest, a look round every 3.5-6 s
GLANCE_REST = (0.45, 0.4)    # s: and it lasts 0.45-0.85 s
GLANCE_APART = 1.0           # s: never two glances closer than this
TALK_LOOKS = ("look_up", "look_up", "look_left", "look_right")  # thinking looks up and to the side
REST_LOOKS = ("look_left", "look_right", "look_left", "look_right", "look_down")


def glance_times(seed: int, duration: float, speaking: Sequence[tuple[float, float]] = ()) -> list[tuple[float, float, str]]:
    """Seeded (start, end, eye cell) of the eyes' glances away, in the two modes of talking and resting."""
    rng = random.Random(seed * 104729 + 31)
    out: list[tuple[float, float, str]] = []
    for a, b in speaking:
        if b - a >= GLANCE_LINE and rng.random() < GLANCE_TALK_CHANCE:
            t0 = a + (b - a) * (0.35 + 0.2 * rng.random())
            out.append((t0, t0 + GLANCE_TALK[0] + GLANCE_TALK[1] * rng.random(), rng.choice(TALK_LOOKS)))
    t = 1.2 + 2.0 * rng.random()
    while t < duration:
        if not any(a - 0.2 <= t <= b + 0.3 for a, b in speaking):
            out.append((t, t + GLANCE_REST[0] + GLANCE_REST[1] * rng.random(), rng.choice(REST_LOOKS)))
        t += GLANCE_REST_GAP[0] + GLANCE_REST_GAP[1] * rng.random()
    kept: list[tuple[float, float, str]] = []
    for g in sorted(out):
        if g[1] <= duration and (not kept or g[0] - kept[-1][1] >= GLANCE_APART):
            kept.append((round(g[0], 3), round(g[1], 3), g[2]))
    return kept


def gaze_shifts(poses: Sequence[Pose], fps: float, *, degrees: float = 33.0, window: float = 0.25) -> list[float]:
    """When the head and eyes together swing more than *degrees* within *window* seconds (the moments that bring a blink)."""
    if not poses:
        return []
    yaw = [p.yaw + p.joints.get("head", (0.0, 0.0, 0.0))[2] + p.joints.get("neck", (0.0, 0.0, 0.0))[2]
           + p.joints.get("eye.L", (0.0, 0.0, 0.0))[2] for p in poses]
    span = max(1, int(round(window * fps)))
    out: list[float] = []
    f = 0
    while f + span < len(yaw):
        if abs(yaw[f + span] - yaw[f]) > degrees:
            out.append(round(f / fps, 3))
            f += max(span, int(0.5 * fps))
        else:
            f += 1
    return out


def eyelid_open(t: float, blinks: list[float]) -> float:
    """1 = eye open, ~0.08 = closed. Fast close (60 ms), short hold, slower open (90 ms)."""
    v = 1.0
    for b in blinks:
        u = t - b
        if 0 <= u < 0.06:
            v = min(v, 1 - 0.92 * (u / 0.06))
        elif 0.06 <= u < 0.1:
            v = min(v, 0.08)
        elif 0.1 <= u < 0.19:
            v = min(v, 0.08 + 0.92 * ((u - 0.1) / 0.09))
    return v
