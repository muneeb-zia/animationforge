"""Cartoon acting (pure Python): key poses at beat times, on top of whatever the body is already doing.

Motion capture is good at walking and bad at comedy: everything drifts. A cartoon goes pose to pose: it hits a clear
shape, holds it, and snaps to the next. A *performance* is a list of beats, and between two beats the body moves with
the three things animators are taught first:

* **anticipation**: a small move the opposite way, just before the move;
* **overshoot and settle**: it goes a little too far and comes back;
* **holds**: long enough to read. The clip or idle underneath keeps it breathing, so a hold is never dead.

Hops and impacts squash and stretch the whole body (a rigid-part toy can do that without any skinning).

Arms are absolute: a pose replaces the arm. Head, neck, spine and hips are additive: the gaze and the breathing stay.
Legs are left to the clip underneath unless the pose names them, so walks keep their planted feet.

A beat: ``{"t": 1.2, "pose": "shock", "face": "shocked", "speed": "snappy", "mirror": false, "hop": 0.4,
"squash": 0.8, "loop": "tremble", "turn": 20.0}``. Every key is optional except ``t``. ``pose: null`` goes back to the
body underneath.

Big physical comedy moves the whole body:
* ``"to": [x, y], "dur": 0.6``: a cartoon dash to that spot, legs and arms pumping;
* ``"spin": 2``: whole turns on the spot (``dur``);
* ``"flip": 1``: a somersault in the air, around the middle of the body (use with ``hop``); negative = backwards;
* ``"tip": 90``: topple over from the feet and stay down, forwards, or backwards when negative. ``"tip": 0`` gets up.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from forge_blender_runtime import gaits
from forge_blender_runtime.rig import LEG_LENGTH

Euler = tuple[float, float, float]
Beat = Mapping[str, Any]

ADDITIVE = ("head", "neck", "spine", "hips")
ARM_JOINTS = ("upper_arm", "forearm", "hand")
LEG_JOINTS = ("thigh", "shin", "foot")
SPEEDS = {"snappy": (0.08, 0.13, 0.12), "normal": (0.1, 0.2, 0.16), "slow": (0.16, 0.42, 0.2),  # anticipate, move, settle
          "take": (0.24, 0.06, 0.26)}
ANTICIPATE, OVERSHOOT = 0.10, 1.10
# How far each speed winds up the other way first and how far it flies past the pose. A "take" is the Tom and Jerry reaction:
# a slow squash down into the anticipation (about 6 frames), a pop into the accent on ones (1-2 frames), a big overshoot and a
# springy settle (research: Avery's 5-frame rule, the start / anticipation / accent / settle take; notes "motion_craft.md").
AMOUNTS = {"snappy": (0.12, 1.14), "normal": (ANTICIPATE, OVERSHOOT), "slow": (0.08, 1.05), "take": (0.3, 1.28)}
TAKE_POSES = ("shock", "gasp", "scared")  # a surprise is played as a take unless the beat sets a calmer speed


def _arm(side: str, up: float = 0.0, out: float = 0.0, bend: float = 0.0, inward: float = 0.0, twist: float = 0.0,
         hand: float = 0.0) -> dict[str, Euler]:
    """A right or left arm: *up* raises it forwards, *out* sideways (degrees from hanging), *bend* folds the elbow
    forwards, *inward* turns the forearm across the body, *twist* rolls the upper arm."""
    sign = 1.0 if side == "R" else -1.0
    return {f"upper_arm.{side}": (-up, sign * out, sign * twist),
            f"forearm.{side}": (-bend, -sign * inward, 0.0),
            f"hand.{side}": (-hand, 0.0, 0.0)}


def _both(**kw: float) -> dict[str, Euler]:
    return {**_arm("L", **kw), **_arm("R", **kw)}


_SQUAT = {"thigh.L": (-75, 0, 0), "thigh.R": (-75, 0, 0), "shin.L": (110, 0, 0), "shin.R": (110, 0, 0),
          "foot.L": (-35, 0, 0), "foot.R": (-35, 0, 0), "drop": 0.247}  # the drop keeps the flat feet on the floor

POSES: dict[str, dict[str, Any]] = {
    "cheer": {**_both(out=148, up=10, bend=8), "head": (-8, 0, 0), "spine": (-5, 0, 0)},
    "cheer_small": {**_both(out=92, up=46, bend=62), "head": (-5, 0, 0)},
    "jump_star": {**_both(out=128, up=4), "thigh.L": (0, -24, 0), "thigh.R": (0, 24, 0), "head": (-10, 0, 0)},
    "tuck": {**_both(up=70, out=14, bend=96, inward=30), "thigh.L": (-96, 0, 0), "thigh.R": (-96, 0, 0), "shin.L": (112, 0, 0),
             "shin.R": (112, 0, 0), "spine": (22, 0, 0), "head": (6, 0, 0)},
    "wave": {**_arm("R", out=132, up=8, bend=24), "head": (0, 5, 0)},
    "wave_low": {**_arm("R", out=58, up=30, bend=74), "head": (0, 5, 0)},
    "shock": {**_both(out=52, up=40, bend=96, inward=30), "spine": (-14, 0, 0), "head": (-8, 0, 0), "crouch": 0.015},
    "gasp": {**_both(up=64, out=16, bend=124, inward=26), "spine": (-5, 0, 0), "head": (-5, 0, 0)},
    "scared": {**_both(up=46, out=12, bend=114, inward=44), "spine": (11, 0, 0), "head": (2, 0, 0), "crouch": 0.07},
    "cover_eyes": {**_both(up=74, out=10, bend=140, inward=34), "head": (9, 0, 0), "spine": (9, 0, 0)},
    "cry": {**_both(up=66, out=8, bend=136, inward=36), "head": (4, 0, 0), "spine": (6, 0, 0)},
    "sad_droop": {**_both(out=2, up=3, bend=6), "head": (3, 0, 0), "spine": (11, 0, 0), "neck": (2, 0, 0)},
    "tired": {**_both(out=3, up=4, bend=6), "head": (16, 8, 0), "spine": (17, 0, 0), "crouch": 0.025},
    "angry_fists": {**_both(out=26, up=-8, bend=56), "spine": (9, 0, 0), "head": (2, 0, 0), "crouch": 0.03},
    "arms_crossed": {**_both(up=44, out=6, bend=104, inward=58), "spine": (-4, 0, 0), "head": (-5, 0, 0)},
    "hands_on_hips": {**_both(out=44, up=-5, bend=98, inward=66), "spine": (-5, 0, 0), "head": (-4, 0, 0)},
    "proud": {**_both(out=44, up=-5, bend=98, inward=66), "spine": (-9, 0, 0), "head": (-10, 0, 0)},
    "shrug": {**_both(out=40, up=20, bend=98, inward=-22), "head": (0, 8, 0)},
    "think": {**_arm("R", up=62, out=-14, bend=118, inward=10), **_arm("L", up=26, out=-6, bend=84, inward=32),
              "head": (-7, 9, 0), "spine": (2, 0, 0)},
    "scratch_head": {**_arm("R", out=102, up=40, bend=128), **_arm("L", out=4, up=3, bend=10), "head": (0, -9, 0)},
    "point": {**_arm("R", up=86, out=14, bend=4), **_arm("L", out=6, up=4, bend=14), "spine": (4, 0, 0), "head": (2, 0, 0)},
    "point_up": {**_arm("R", out=20, up=162, bend=2), **_arm("L", out=8, up=0, bend=18), "head": (-14, 0, 0)},
    "point_self": {**_arm("R", up=38, out=-12, bend=118, inward=56), **_arm("L", out=8, bend=14), "head": (3, 0, 0)},
    "reach_up": {**_both(up=162, out=14, bend=2), "spine": (-7, 0, 0), "head": (-14, 0, 0)},
    "reach_forward": {**_both(up=84, out=8, bend=8), "spine": (11, 0, 0), "head": (-3, 0, 0)},
    "offer": {**_both(up=58, out=10, bend=44), "spine": (6, 0, 0), "head": (3, 0, 0)},
    "open_arms": {**_both(up=24, out=62, bend=36), "spine": (-5, 0, 0), "head": (-5, 0, 0)},
    "hug": {**_both(up=78, out=20, bend=54, inward=36), "spine": (9, 0, 0), "head": (7, 0, 0)},
    "explain": {**_arm("R", up=48, out=24, bend=66), **_arm("L", out=8, up=4, bend=18), "head": (0, 4, 0), "spine": (2, 0, 0)},
    "explain_both": {**_both(up=44, out=30, bend=64), "head": (-2, 0, 0)},
    "present": {**_arm("R", out=88, up=20, bend=20), **_arm("L", out=34, up=12, bend=40), "spine": (-5, 0, 0), "head": (-4, -5, 0)},
    "ta_daa": {**_both(out=118, up=20, bend=12), "spine": (-9, 0, 0), "head": (-10, 0, 0)},
    "flex": {**_both(out=88, up=0, bend=132, inward=-6), "spine": (-5, 0, 0), "head": (-5, 0, 0)},
    "clap_open": {**_both(up=72, out=26, bend=52, inward=8), "head": (-3, 0, 0)},
    "clap_shut": {**_both(up=70, out=4, bend=62, inward=42), "head": (2, 0, 0)},
    "dance_a": {**_arm("R", out=118, up=14, bend=48), **_arm("L", out=30, up=22, bend=96), "spine": (0, 11, 0), "head": (0, -7, 0)},
    "dance_b": {**_arm("L", out=118, up=14, bend=48), **_arm("R", out=30, up=22, bend=96), "spine": (0, -11, 0), "head": (0, 7, 0)},
    "laugh_back": {**_both(up=30, out=12, bend=118, inward=52), "spine": (-13, 0, 0), "head": (-15, 0, 0)},
    "laugh_bend": {**_both(up=22, out=8, bend=102, inward=60), "spine": (24, 0, 0), "head": (-11, 0, 0)},
    "tummy": {**_both(up=30, out=6, bend=98, inward=60), "spine": (9, 0, 0), "head": (-5, 0, 0)},
    "eat": {**_arm("R", up=66, out=-10, bend=136, inward=18), **_arm("L", out=8, up=6, bend=20), "head": (3, 0, 0)},
    "sneak": {**_both(up=34, out=24, bend=78), "spine": (22, 0, 0), "head": (-16, 0, 0), "crouch": 0.11},
    "tiptoe": {**_both(out=32, up=20, bend=62), "foot.L": (28, 0, 0), "foot.R": (28, 0, 0), "lift": 0.05, "spine": (6, 0, 0)},
    "peek": {**_arm("R", out=20, up=30, bend=60), **_arm("L", out=6, up=8, bend=22), "spine": (0, 22, 0), "head": (0, 10, 0)},
    "listen": {**_arm("R", out=92, up=32, bend=134), **_arm("L", out=6, bend=14), "spine": (0, -8, 0), "head": (0, -13, 0)},
    "whisper": {**_arm("R", up=62, out=10, bend=136, inward=-10), **_arm("L", out=6, bend=14), "spine": (6, 0, 0), "head": (3, -9, 0)},
    "shush": {**_arm("R", up=66, out=-6, bend=134, inward=14), **_arm("L", out=6, bend=14), "spine": (5, 0, 0), "head": (3, 0, 0)},
    "bow": {**_both(out=6, up=5, bend=10), "spine": (34, 0, 0), "head": (14, 0, 0)},
    "brace": {"crouch": 0.09, "spine": (9, 0, 0), "head": (-6, 0, 0)},  # bent knees and a little forward, ready to take a weight: the arms are free
    "look_around": {**_both(out=18, up=6, bend=28), "head": (-3, 0, 32), "spine": (0, 0, 10)},
    "sleep": {**_both(up=52, out=-2, bend=138, inward=36), "head": (8, 26, 0), "spine": (4, 7, 0)},
    "stomp": {**_both(out=22, up=-14, bend=44), "spine": (11, 0, 0), "thigh.R": (-54, 0, 0), "shin.R": (68, 0, 0), "lift": 0.02},
    "fall_back": {**_both(out=76, up=30, bend=16), "hips": (-58, 0, 0), "spine": (-8, 0, 0), "head": (-5, 0, 0), "thigh.L": (-64, 0, 0), "thigh.R": (-48, 0, 0), "shin.L": (30, 0, 0), "shin.R": (22, 0, 0), "drop": 0.42},
    "squat": {**_both(up=36, out=12, bend=66), **_SQUAT, "spine": (16, 0, 0), "head": (-12, 0, 0)},
    "squat_point": {**_arm("R", up=104, out=12, bend=6), **_arm("L", up=36, out=14, bend=62), **_SQUAT, "spine": (12, 0, 0), "head": (-10, 0, 0)},
}

LOOPS = ("wave", "nod", "shake_no", "bounce", "laugh", "sob", "tremble", "clap", "dance", "sway", "tap")


def _mirror_pose(p: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, v in p.items():
        if not isinstance(v, tuple):
            out[name] = v
            continue
        side = name[-2:]
        twin = name[:-1] + ("R" if side == ".L" else "L") if side in (".L", ".R") else name
        out[twin] = (v[0], -v[1], -v[2])
    return out


def _inherit(beats: Sequence[Beat]) -> list[Beat]:
    """A beat that says nothing about the pose keeps the last one: a change of face, a reach or a look must not drop the arms.
    ``"pose": null`` still means "back to the body underneath"."""
    out: list[Beat] = []
    last: Any = None
    for b in beats:
        if "pose" in b:
            last = b["pose"]
            out.append(b)
        else:
            out.append({**b, "pose": last})
    return out


def _pose_of(b: Beat | None) -> Mapping[str, Any]:
    if b is None or not b.get("pose"):
        return {}
    p = POSES.get(str(b["pose"]), {})
    return _mirror_pose(p) if b.get("mirror") else p


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def blend_curve(t: float, t0: float, speed: str = "normal") -> float:
    """How far a move starting at *t0* has come: dips back first, passes the pose, settles on it."""
    ant, move, settle = SPEEDS.get(speed, SPEEDS["normal"])
    back, over = AMOUNTS.get(speed, AMOUNTS["normal"])
    if t < t0 - ant:
        return 0.0
    if t < t0:
        return -back * _ease((t - (t0 - ant)) / ant)
    if t < t0 + move:
        return -back + (over + back) * _ease((t - t0) / move)
    if t < t0 + move + settle:
        if speed == "take":  # a springy settle: under the pose once, then onto it
            x = (t - t0 - move) / settle
            return 1.0 + (over - 1.0) * math.cos(x * 1.5 * math.pi) * (1 - x) ** 2
        return over + (1.0 - over) * _ease((t - t0 - move) / settle)
    return 1.0


def takes(beats: Sequence[Beat]) -> list[Beat]:
    """A surprise pose (``TAKE_POSES``) with no speed of its own, or "snappy", is played as a take."""
    out = []
    for b in beats:
        if b.get("pose") in TAKE_POSES and b.get("speed") in (None, "snappy") and "pose" in b:
            b = {**b, "speed": "take"}
        out.append(b)
    return out


AIR_BASE, AIR_PER_METRE = 0.34, 0.5
FULL_SQUASH_HOP = 0.3   # a hop this high or higher lands with the whole squash


def hop_state(t: float, beats: Sequence[Beat]) -> tuple[float, float]:
    """(height m, vertical squash, 1 = none) at *t* from the beats' hops and impacts. Squash keeps its volume."""
    lift, squash = 0.0, 1.0
    for b in beats:
        t0 = float(b["t"])
        h = float(b.get("hop") or 0.0)
        if h > 0:
            air = AIR_BASE + AIR_PER_METRE * h
            give = min(1.0, h / FULL_SQUASH_HOP)  # a small hop is a small squash: at 5 cm the whole body dropped by a quarter
            u = t - t0
            if -0.12 <= u < 0:
                squash = min(squash, 1.0 - 0.2 * give * math.sin(math.pi * (u + 0.12) / 0.12))
            elif 0 <= u < air:  # stretched on the way up and on the way down, itself at the top: no step anywhere
                x = u / air
                lift = max(lift, 4 * h * x * (1 - x))
                squash = max(squash, 1.0 + 0.1 * give * math.sin(2 * math.pi * x) ** 2)
            elif air <= u < air + 0.28:
                x = (u - air) / 0.28
                squash = min(squash, 1.0 - 0.24 * give * min(1.0, x / 0.1) * (1 - x) ** 2 * math.cos(x * 5.0))
        hit = b.get("squash")
        if hit is not None:
            u = t - t0
            if 0 <= u < 0.3:
                x = u / 0.3
                squash = min(squash, 1.0 + (float(hit) - 1.0) * (1 - x) ** 2 * math.cos(x * 6.5))
        if b.get("speed") == "take":
            squash *= take_squash(t - t0)
    return lift, squash


TAKE_SQUASH, TAKE_STRETCH = 0.84, 1.22  # the body's height at the bottom of a take's wind-up and at its accent


def take_squash(u: float) -> float:
    """A take's whole-body squash and stretch at *u* seconds from its accent (1 = none; the width keeps the volume): down
    into the anticipation, popped up into a stretch on the accent, and a wobble back to rest."""
    ant, move, settle = SPEEDS["take"]
    if -ant <= u < 0:
        return 1.0 - (1.0 - TAKE_SQUASH) * _ease((u + ant) / ant)
    if 0 <= u < move:
        return TAKE_SQUASH + (TAKE_STRETCH - TAKE_SQUASH) * _ease(u / move)
    if move <= u < move + settle:
        x = (u - move) / settle
        return 1.0 + (TAKE_STRETCH - 1.0) * math.cos(x * 2.5 * math.pi) * (1 - x) ** 2
    return 1.0


def _loop(j: dict[str, Euler], name: str, u: float, w: float) -> tuple[float, float, float]:
    """A repeating move held inside a pose. Returns extra (lift m, sway m, squash delta)."""
    lift = sway = sq = 0.0

    def add(joint: str, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        a, b, c = j.get(joint, (0.0, 0.0, 0.0))
        j[joint] = (a + x * w, b + y * w, c + z * w)

    tau = 2 * math.pi
    if name == "wave":
        s = math.sin(u * 2.6 * tau)
        add("forearm.R", 0, -30 * s, 0)
        add("hand.R", 0, -12 * s, 0)
    elif name == "nod":
        add("head", 11 * max(0.0, math.sin(u * 1.7 * tau)))
    elif name == "shake_no":
        add("head", 0, 0, 20 * math.sin(u * 2.1 * tau))
    elif name == "bounce":
        s = abs(math.sin(u * 2.0 * math.pi))
        lift = 0.07 * s * w
        sq = (s - 0.5) * 0.07 * w
    elif name == "laugh":
        s = math.sin(u * 4.6 * tau)
        add("spine", 5 * s)
        add("head", -4 * s)
        lift = 0.012 * abs(s) * w
    elif name == "sob":
        s = max(0.0, math.sin(u * 2.5 * tau)) ** 2
        add("spine", 6 * s)
        add("head", 4 * s)
        add("upper_arm.L", 0, -5 * s)
        add("upper_arm.R", 0, 5 * s)
    elif name == "tremble":
        sway = 0.008 * math.sin(u * 19 * tau) * w
        add("spine", 0, 1.6 * math.sin(u * 17 * tau))
    elif name == "clap":
        s = 0.5 + 0.5 * math.sin(u * 3.2 * tau)
        for side, sign in (("L", -1.0), ("R", 1.0)):
            add(f"upper_arm.{side}", 0, sign * 18 * s)
            add(f"forearm.{side}", 0, sign * 14 * s)
    elif name == "dance":
        s = math.sin(u * 2.0 * tau)
        add("spine", 0, 9 * s)
        add("hips", 0, -5 * s)
        add("head", 0, -6 * s)
        for side, sign in (("L", 1.0), ("R", -1.0)):
            add(f"upper_arm.{side}", -26 * sign * s, 0)
        lift = 0.05 * abs(math.sin(u * 4.0 * math.pi)) * w
    elif name == "sway":
        add("spine", 0, 6 * math.sin(u * 0.9 * tau))
        add("head", 0, -4 * math.sin(u * 0.9 * tau))
    elif name == "tap":
        add("foot.R", -22 * max(0.0, math.sin(u * 3.0 * tau)))
    return lift, sway, sq


DASH_DUR, SPIN_DUR, TIP_DUR, GETUP_DUR = 0.6, 0.55, 0.32, 0.4


def rise_state(t: float, beats: Sequence[Beat]) -> float:
    """How far off the floor someone has been lifted: ``{"t": 2.0, "rise": 0.7, "dur": 0.5}`` stays there until the next rise."""
    now = 0.0
    for b in beats:
        if b.get("rise") is None:
            continue
        t0 = float(b["t"])
        if t < t0:
            break
        dur = float(b.get("dur") or 0.5)
        now = now + (float(b["rise"]) - now) * _ease((t - t0) / dur)
    return now


def yaw_state(t: float, beats: Sequence[Beat], base: float) -> float:
    """Which way the body faces: ``{"t": 1.0, "yaw": 65}`` turns it to exactly that heading (0 = towards -y, 90 = towards +x)."""
    now = base
    for b in beats:
        if b.get("yaw") is None:
            continue
        t0 = float(b["t"])
        if t < t0:
            break
        dur = float(b.get("yaw_dur") or 0.3)
        now = now + (float(b["yaw"]) - now) * _ease((t - t0) / dur)
    return now


def walking(t: float, beats: Sequence[Beat]) -> bool:
    """Is the move under way at *t* a walk (``"gait": "walk"``) rather than a dash?"""
    for b in beats:
        if b.get("to") and float(b["t"]) <= t < float(b["t"]) + float(b.get("dur") or DASH_DUR):
            return b.get("gait") == "walk"
    return False


STRIDE_PER_SCALE = 0.72  # metres of ground per full cycle of a stroll, for a body of scale 1


def walk_phase(t: float, beats: Sequence[Beat], mark: Sequence[float], scale: float) -> float:
    """Radians through the walk cycle: how far the body has really gone, in strides, so each foot stays where it was put."""
    before = (float(mark[0]), float(mark[1]))
    for b in beats:
        if not b.get("to") or t < float(b["t"]):
            continue
        if t >= float(b["t"]) + float(b.get("dur") or DASH_DUR):
            before = (float(b["to"][0]), float(b["to"][1]))
            continue
        break
    x, y, _run, _heading = dash_state(t, beats, mark)
    return math.hypot(x - before[0], y - before[1]) / (STRIDE_PER_SCALE * scale) * 2 * math.pi


def dash_state(t: float, beats: Sequence[Beat], mark: Sequence[float]) -> tuple[float, float, float, float | None]:
    """(x, y, how hard the legs are running 0..1, heading in degrees or None) from the dash beats so far."""
    x, y = float(mark[0]), float(mark[1])
    run, heading = 0.0, None
    for b in beats:
        to = b.get("to")
        if not to:
            continue
        t0, dur = float(b["t"]), float(b.get("dur") or DASH_DUR)
        if t < t0:
            break
        tx, ty = float(to[0]), float(to[1])
        if t >= t0 + dur:
            x, y = tx, ty
            continue
        u = (t - t0) / dur
        ease = u * u * (3 - 2 * u)
        if b.get("gait") == "walk":  # steady, with a short start and stop: nobody strolls on an S-curve
            ramp = min(0.5, 0.45 / dur)
            ease = (u * u / (2 * ramp) if u < ramp else (u - ramp / 2) if u <= 1 - ramp else 1 - ramp / 2 - (1 - u) ** 2 / (2 * ramp)) / (1 - ramp / 2)
        dx, dy = tx - x, ty - y
        heading = math.degrees(math.atan2(dx, -dy)) if abs(dx) + abs(dy) > 1e-4 else None
        run = min(1.0, min(u, 1 - u) * 8.0)
        x, y = x + dx * ease, y + dy * ease
        break
    return x, y, run, heading


def _walking_legs(j: dict[str, Euler], phase: float, w: float, arms: Mapping[str, float] | None = None) -> float:
    """A stroll: the keyed walk cycle (``gaits``), arms swinging only where they are free, so a held hand stays held.
    Returns the bounce (m)."""
    offsets, (_, _, bob) = gaits.cycle(phase / (2 * math.pi), arms=arms)
    gaits.blend_into(j, offsets, w)
    return bob * w


def _running_legs(j: dict[str, Euler], phase: float, w: float, arms: Mapping[str, float] | None = None) -> float:
    """A run: the keyed run cycle, its phase from the ground really covered, so the feet do not skate.
    Returns the bounce (m)."""
    offsets, (_, _, bob) = gaits.cycle(phase / (2 * math.pi), run=True, arms=arms)
    gaits.blend_into(j, offsets, w)
    return bob * w


def whole_body(t: float, beats: Sequence[Beat]) -> tuple[float, float, float]:
    """(extra yaw from spins, somersault pitch about the middle of the body, topple pitch about the feet), in degrees."""
    spin = flip = 0.0
    tip_now = 0.0
    for b in beats:
        t0 = float(b["t"])
        if t < t0:
            break
        if b.get("spin"):
            dur = float(b.get("dur") or SPIN_DUR)
            spin += 360.0 * float(b["spin"]) * _ease((t - t0) / dur)
        if b.get("flip"):
            dur = float(b.get("dur") or (AIR_BASE + AIR_PER_METRE * float(b.get("hop") or 0.6)))
            flip += 360.0 * float(b["flip"]) * _ease((t - t0) / dur)
        if b.get("tip") is not None:
            goal, was = float(b["tip"]), tip_now
            dur = TIP_DUR if goal else GETUP_DUR
            u = min(1.0, (t - t0) / dur)
            tip_now = was + (goal - was) * (u * u if goal else _ease(u))  # falls under gravity, gets up smoothly
            if goal and u >= 1.0:  # a small bounce where it lands
                tip_now = goal - goal * 0.07 * math.exp(-(t - t0 - dur) * 9.0) * abs(math.sin((t - t0 - dur) * 16.0))
    return spin, flip, tip_now


MIDDLE = 0.8  # the middle of the body above the feet, in armature units: a somersault turns around this


def _resolve(p: Mapping[str, Any], name: str, base: dict[str, Euler]) -> Euler:
    """What a pose says about one joint: additive joints carry an offset, the others their full rotation."""
    if name in ADDITIVE:
        return p.get(name, (0.0, 0.0, 0.0))  # type: ignore[return-value]
    return p.get(name, base.get(name, (0.0, 0.0, 0.0)))  # type: ignore[return-value]


def _scalar(p: Mapping[str, Any], key: str) -> float:
    return float(p.get(key, 0.0))


# Overlapping action, "the successive breaking of joints": in a pose change the hips lead, the spine follows, the shoulders
# and head come after and the hands arrive last, so the body flows instead of every joint starting and stopping on the same
# frame (one shared curve made the cast move like puppets: test reel, 2026-11-24). Seconds behind the hips at "normal" speed.
OVERLAP = {"hips": 0.0, "spine": 0.03, "upper_arm": 0.05, "neck": 0.06, "head": 0.08, "forearm": 0.09, "hand": 0.13}
OVERLAP_SPEED = {"snappy": 0.6, "normal": 1.0, "slow": 1.5}


def _same_pose(a: Beat, b: Beat) -> bool:
    return a.get("pose") == b.get("pose") and bool(a.get("mirror")) == bool(b.get("mirror"))


def _pose_beat(beats: Sequence[Beat], i: int) -> int:
    """The beat that last changed the pose, at or before beat *i*. A beat that only changes the face, a look or a reach
    inherits the pose (``_inherit``); timing the body from it restarted the move and snapped the body to its end pose."""
    while i > 0 and _same_pose(beats[i], beats[i - 1]):
        i -= 1
    return i


def joint_lag(name: str, speed: str) -> float:
    """Seconds this joint trails the hips in a pose change (``OVERLAP``)."""
    return OVERLAP.get(name.split(".")[0], 0.0) * OVERLAP_SPEED.get(speed, 1.0)


SCALARS = ("crouch", "drop", "lift")


def _move_end(beat: Beat) -> float:
    """When the slowest joint of a pose change has settled."""
    speed = str(beat.get("speed", "normal"))
    _ant, move, settle = SPEEDS.get(speed, SPEEDS["normal"])
    return float(beat["t"]) + move + settle + max(OVERLAP.values()) * OVERLAP_SPEED.get(speed, 1.0)


def _blend_at(beats: Sequence[Beat], i: int, t: float, joints: dict[str, Euler], depth: int = 0) -> dict[str, Any]:
    """Every joint (and crouch, drop, lift) of pose beat *i*'s move at time *t*, each joint on its own overlap lag.

    The move starts from where the body really is: the previous pose, or, while the previous move is still going, that move
    as it carries on (a cross-fade from the live motion, so neither the position nor the speed jumps). Starting from the
    previous pose's end instead made quick pose changes jump (a forearm leapt 70 degrees in one frame when two poses came
    0.2 s apart, as old as the acting layer: found 2026-11-24)."""
    shift = beats[i]
    speed = str(shift.get("speed", "normal"))
    t0 = float(shift["t"])
    pa: Mapping[str, Any] = _pose_of(beats[i - 1]) if i > 0 else {}
    if i > 0 and depth < 6:
        prev = _pose_beat(beats, i - 1)
        begins = t0 - SPEEDS.get(speed, SPEEDS["normal"])[0]
        if begins < _move_end(beats[prev]):
            pa = _blend_at(beats, prev, t, joints, depth + 1)
    pb = _pose_of(shift)
    u = blend_curve(t, t0, speed)
    out: dict[str, Any] = {}
    for key in SCALARS:
        out[key] = _scalar(pa, key) + (_scalar(pb, key) - _scalar(pa, key)) * u
    for name in set(pa) | set(pb):
        if name in SCALARS:
            continue
        a, b = _resolve(pa, name, joints), _resolve(pb, name, joints)
        lag = joint_lag(name, speed)
        un = blend_curve(t - lag, t0, speed) if lag > 0 else u  # this joint follows the hips a little later
        out[name] = tuple(x + (y - x) * un for x, y in zip(a, b, strict=True))
    return out


def apply(pose: Any, beats: Sequence[Beat], t: float, *, arm_free: Mapping[str, float] | None = None,
          scale: float = 1.12) -> Any:
    """*pose* with the performance applied at *t*. *arm_free*: per side, 0 while the arm is busy with a story object (a
    hold or a grab clip), so a gag never tears a cookie out of a hand. *scale*: the body's size, for a somersault."""
    beats = takes(_inherit(beats))
    current = None
    for i, b in enumerate(beats):
        ant = SPEEDS.get(str(b.get("speed", "normal")), SPEEDS["normal"])[0]
        if t >= float(b["t"]) - ant:
            current = i
    joints = dict(pose.joints)
    if current is None:
        return replace(pose, squash=(1.0, 1.0, 1.0))
    now = beats[current]
    posing = _pose_beat(beats, current)  # the body moves on the beat that changed the pose, not on a later face change
    blended = _blend_at(beats, posing, t, joints)
    crouch, drop, lift = (float(blended[key]) for key in SCALARS)
    for name, val in blended.items():
        if name in SCALARS:
            continue
        if name in ADDITIVE:
            bx, by, bz = joints.get(name, (0.0, 0.0, 0.0))
            joints[name] = (bx + val[0], by + val[1], bz + val[2])
            continue
        w = 1.0
        if arm_free and name.split(".")[0] in ARM_JOINTS:
            w = float(arm_free.get(name[-1], 1.0))
        bx, by, bz = joints.get(name, (0.0, 0.0, 0.0))
        joints[name] = (bx + (val[0] - bx) * w, by + (val[1] - by) * w, bz + (val[2] - bz) * w)
    # crouch: bend the knees so the feet stay where they are while the hips come down
    if crouch > 0:
        phi = math.degrees(math.acos(min(1.0, max(-1.0, 1 - crouch / LEG_LENGTH))))
        for side in ("L", "R"):
            for joint, k in (("thigh", -phi), ("shin", 2 * phi), ("foot", -phi)):
                x, y, z = joints.get(f"{joint}.{side}", (0.0, 0.0, 0.0))
                joints[f"{joint}.{side}"] = (x + k, y, z)
    # a held loop, faded in with the pose
    extra_lift = sway = sq = 0.0
    if now.get("loop"):
        since = t - float(now["t"])
        if since > 0:
            extra_lift, sway, sq = _loop(joints, str(now["loop"]), since, min(1.0, since / 0.15))
    hop, squash = hop_state(t, beats)
    squash += sq
    u = blend_curve(t, float(now["t"]), str(now.get("speed", "normal")))  # a turn belongs to its own beat, as before
    was = beats[current - 1] if current > 0 else None
    turn = float(now.get("turn") or 0.0) * max(0.0, min(1.0, u))
    was_turn = float((was or {}).get("turn") or 0.0) * (1.0 - max(0.0, min(1.0, u)))
    wide = 1.0 / math.sqrt(max(0.4, squash))
    hx, hy, hz = pose.hips_offset
    x, y, z = pose.location
    yaw = yaw_state(t, beats, pose.yaw) + turn + was_turn
    start_mark = (x, y)
    x, y, run, heading = dash_state(t, beats, start_mark)
    gait_w = pose.gait
    if run > 0:
        free = {s: (arm_free or {}).get(s, 1.0) for s in ("L", "R")}
        ground = walk_phase(t, beats, start_mark, scale)  # radians of walk cycle covered: the run's are longer strides
        if walking(t, beats):
            extra_lift += _walking_legs(joints, ground, run, free)
        else:
            extra_lift += _running_legs(joints, ground * gaits.WALK_STRIDE / gaits.RUN_STRIDE, run, free)
        gait_w = run
        if heading is not None:
            yaw += (max(-70.0, min(70.0, heading)) - yaw) * run
    spin, flip, tipped = whole_body(t, beats)
    yaw += spin
    pitch = flip + tipped
    if flip:  # around the middle of the body, not the feet
        c = MIDDLE * scale
        p = math.radians(flip)
        a = c * math.sin(p)
        x, y = x - a * math.sin(math.radians(yaw)), y + a * math.cos(math.radians(yaw))
        z += c * (1 - math.cos(p))
    if tipped:  # lying down, the body's thickness keeps it on the floor
        z += abs(math.sin(math.radians(tipped))) * 0.17 * scale
    return replace(pose, joints=joints, location=(x, y, z + hop + lift + extra_lift + rise_state(t, beats)), yaw=yaw, pitch=pitch,
                   hips_offset=(hx + sway, hy, hz - crouch - drop), squash=(wide, wide, squash), gait=gait_w if not (flip or tipped or hop > 0) else 0.0)


# ── a performance for storyboards that do not author one ──

EMOTION_POSE = {"sad": "sad_droop", "surprised": "shock", "afraid": "scared", "angry": "angry_fists",
                "excited": "cheer_small", "thinking": "think"}
SPEECH_POSES = {"happy": ("explain", "open_arms", "explain_both"), "excited": ("cheer_small", "ta_daa", "explain_both"),
                "sad": ("sad_droop", "tummy"), "angry": ("angry_fists", "point"), "afraid": ("scared", "gasp"),
                "surprised": ("shock", "gasp"), "thinking": ("think", "scratch_head"),
                "neutral": ("explain", "shrug", "explain_both")}
ACTION_BEATS: dict[str, list[dict[str, Any]]] = {
    "wave": [{"t": 0.25, "pose": "wave", "loop": "wave"}],
    "celebrate": [{"t": 0.2, "pose": "cheer", "hop": 0.32, "face": "excited", "speed": "snappy", "loop": "bounce"}],
    "jump": [{"t": 0.25, "pose": "jump_star", "hop": 0.5, "face": "excited", "speed": "snappy"}],
    "dance": [{"t": 0.15, "pose": "dance_a", "loop": "dance", "face": "laugh"}],
    "think": [{"t": 0.2, "pose": "think", "face": "thinking", "speed": "slow"}],
    "nod": [{"t": 0.2, "pose": None, "loop": "nod", "face": "happy"}],
    "laugh": [{"t": 0.15, "pose": "laugh_back", "loop": "laugh", "face": "laugh"}],
    "cry": [{"t": 0.2, "pose": "cry", "loop": "sob", "face": "crying"}],
    "clap": [{"t": 0.15, "pose": "clap_open", "loop": "clap", "face": "excited"}],
    "bow": [{"t": 0.3, "pose": "bow", "speed": "slow"}],
    "point": [{"t": 0.25, "pose": "point", "speed": "snappy"}],
    "shrug": [{"t": 0.25, "pose": "shrug", "speed": "snappy"}],
}
LOCOMOTION = ("walk_in", "run_in", "sit", "sit_idle", "sit_talk")


def auto_beats(action: str, emotion: str, duration: float, lines: Sequence[tuple[float, float]], seed: int,
               *, busy: bool = False) -> list[dict[str, Any]]:
    """A readable default performance from the storyboard's action word and emotion, so any story moves like a cartoon.
    A character who is walking or handling something (*busy*) only gets a face, never arm poses."""
    if action in ACTION_BEATS and not busy:
        return [dict(b) for b in ACTION_BEATS[action]]
    if busy or action in LOCOMOTION:
        return []
    beats: list[dict[str, Any]] = []
    if emotion in EMOTION_POSE:
        beats.append({"t": 0.12, "pose": EMOTION_POSE[emotion], "speed": "snappy"})
    poses = SPEECH_POSES.get(emotion, SPEECH_POSES["neutral"])
    for i, (a, b) in enumerate(lines):
        beats.append({"t": round(a + 0.02, 3), "pose": poses[(seed + i) % len(poses)], "speed": "snappy"})
        if b - a > 2.2:  # a long line changes shape halfway: a statue that talks is the first thing a child notices
            beats.append({"t": round((a + b) / 2, 3), "pose": poses[(seed + i + 1) % len(poses)], "speed": "normal"})
    if lines:
        last = lines[-1][1]
        if last + 0.5 < duration:
            beats.append({"t": round(last + 0.15, 3), "pose": EMOTION_POSE.get(emotion), "speed": "normal"})
    beats.sort(key=lambda b: b["t"])
    return beats


__all__ = ["LOOPS", "POSES", "apply", "auto_beats", "blend_curve", "hop_state"]
