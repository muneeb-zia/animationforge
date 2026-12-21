"""Contact (pure Python): hands that really touch what they touch, arms that never go through a head, eyes that look at something.

The first four films had three faults a parent spots at once, all with one root: arms were posed with fixed angles that knew
nothing about the body they belong to. A child's head is 1.22 times bigger than the one the angles were written for, so a
"cry" drove the hands into the face; a prop was placed relative to the *body*, so a balloon floated near a hand instead of in
it; and nothing knew where anybody else's body was. This layer runs over a shot's whole motion, after the acting:

* **Reach.** A beat may say where a hand goes: ``{"t": 1.0, "reach": {"R": "mimi.hand.L", "L": "mouth"}}``. A two-bone IK solve
  puts the palm exactly there on every frame, whatever the body, its size or the other person is doing.
* **Clearance.** Every arm on every frame is tested against its own head, hair and torso, and pushed out if it is inside. Any
  pose in the library becomes safe on any body, with no pose rewritten.
* **Look.** ``{"t": 1.0, "look": "papa"}`` turns head and eyes towards a person, a prop or a point, following it as it moves.
* **Springs.** Hair and ears lag behind the head a little and settle: the follow-through that stops a toy looking stiff.
* **The check.** ``check_contact`` measures the finished motion frame by frame, and it is what stops a film being rendered with a
  hand inside a face or two heads in one place.

What a reach can aim at: a part of the body (``mouth``, ``cheek.L``, ``tummy``, ``chest``, ``waist.R``, ``shoulder.L``, ...);
someone else's part (``papa.hand.L``, ``mimi.back``); ``prop:name`` or ``prop:name.2`` (an anchor of a gag prop); a world point
``[x, y, z]``; a point relative to the body ``{"rel": [x, y, z]}``; and None, which hands the arm back to the pose. A dict form
adds options: ``{"to": "mouth", "off": [0, 0, 0.02], "shape": "open", "pole": [0.6, 0.3, -0.7]}``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from forge_blender_runtime import kinematics as k
from forge_blender_runtime import motion, rig, toonplan
from forge_blender_runtime.motion import Pose

Vec = tuple[float, float, float]
AnchorOf = Callable[[str, int], Vec | None]

HAND_R = 0.062          # armature units: a hand, as a ball
ARM_R = 0.058           # a forearm, as a ball
GRIP: dict[str, Vec] = {"L": (0.272, -0.006, 0.50), "R": (-0.272, -0.006, 0.50)}  # the middle of a hand in the rest pose
TIMES = {"snappy": 0.16, "normal": 0.3, "slow": 0.62}
HAND_SHAPES = ("relax", "open", "grip", "point", "pinch", "flat", "cup", "hook", "fist", "wide")  # ``hands.POSES``
POSE_HANDS: dict[str, tuple[str, str]] = {  # (L, R): what a pose's hands look like when nothing else says
    "cheer": ("open", "open"), "cheer_small": ("open", "open"), "jump_star": ("open", "open"), "wave": ("relax", "open"),
    "wave_low": ("relax", "open"), "shock": ("wide", "wide"), "gasp": ("open", "open"), "scared": ("grip", "grip"),
    "cover_eyes": ("open", "open"), "cry": ("grip", "grip"), "angry_fists": ("grip", "grip"), "shrug": ("open", "open"),
    "think": ("relax", "point"), "point": ("relax", "point"), "point_up": ("relax", "point"), "point_self": ("relax", "point"),
    "reach_up": ("open", "open"), "reach_forward": ("open", "open"), "offer": ("open", "open"), "open_arms": ("open", "open"),
    "hug": ("open", "open"), "explain": ("relax", "open"), "explain_both": ("open", "open"), "present": ("open", "open"),
    "ta_daa": ("open", "open"), "flex": ("grip", "grip"), "clap_open": ("open", "open"), "clap_shut": ("open", "open"),
    "shush": ("relax", "point"), "squat_point": ("relax", "point"), "laugh_bend": ("open", "open"), "tummy": ("open", "open"),
}
PRESETS: dict[str, dict[str, Any]] = {  # both hands together, in front of the body
    "cup": {"L": {"rel": (0.1, -0.36, 0.76), "shape": "open"}, "R": {"rel": (-0.1, -0.36, 0.76), "shape": "open"}},
    "cup_high": {"L": {"rel": (0.09, -0.42, 0.94), "shape": "open"}, "R": {"rel": (-0.09, -0.42, 0.94), "shape": "open"}},
    "clutch": {"L": {"rel": (0.08, -0.29, 0.76), "shape": "open"}, "R": {"rel": (-0.08, -0.29, 0.84), "shape": "open"}},
    "fists_chest": {"L": {"rel": (0.09, -0.26, 0.9), "shape": "grip"}, "R": {"rel": (-0.09, -0.26, 0.9), "shape": "grip"}},
}
FACE_PARTS: dict[str, Vec] = {  # directions from the middle of the head, in the head's own axes (-y = forward)
    "mouth": (0.0, -1.0, -0.42), "chin": (0.0, -0.75, -0.9), "nose": (0.0, -1.0, -0.12), "forehead": (0.0, -0.8, 0.62),
    "crown": (0.0, 0.0, 1.0), "cheek.L": (0.8, -0.7, -0.26), "cheek.R": (-0.8, -0.7, -0.26), "eye.L": (0.42, -1.0, 0.18),
    "eye.R": (-0.42, -1.0, 0.18), "ear.L": (1.0, -0.05, 0.0), "ear.R": (-1.0, -0.05, 0.0), "head_back": (0.0, 1.0, 0.1),
}
TORSO_PARTS: dict[str, Vec] = {  # the same on the torso
    "tummy": (0.0, -1.0, -0.42), "chest": (0.0, -1.0, 0.42), "back": (0.0, 1.0, 0.25), "back_low": (0.0, 1.0, -0.3),
    "waist.L": (1.0, 0.0, -0.5), "waist.R": (-1.0, 0.0, -0.5), "side.L": (1.0, 0.0, 0.25), "side.R": (-1.0, 0.0, 0.25),
    "shoulder.L": (0.85, 0.0, 0.92), "shoulder.R": (-0.85, 0.0, 0.92),
}
HIP_CENTER: Vec = (0.0, 0.0, 0.645)


# ── what a body is made of ──────────────────────────────


@dataclass(frozen=True)
class Body:
    """A character's solid parts, as simple shapes, in armature units."""

    scale: float
    head_center: Vec
    head_r: Vec
    hair: tuple[tuple[float, float, float, float], ...]  # spheres fixed to the head bone (x, y, z, r)
    torso_r: Vec
    torso_center: Vec = (0.0, 0.0, 0.845)
    hips_r: Vec = (0.0, 0.0, 0.0)  # the seat, or a skirt's flare (fixed to the hips bone); zero: not known
    hips_center: Vec = (0.0, 0.0, 0.645)


def _hair_spheres(plan: Mapping[str, Any], gain: float) -> tuple[tuple[float, float, float, float], ...]:
    h = plan["head"]
    rx, rz, z = h["rx"], h["rz"], h["z"]
    top = z + rz
    base = k.REST_HEAD["head"][2]
    raw: list[tuple[float, float, float, float]] = []
    style = plan["hair"]["style"]
    if style == "puffs":
        for s in (1, -1):
            raw += [(s * rx * 0.74, 0.02, top + 0.085, 0.145), (s * rx * 0.97, 0.02, top + 0.02, 0.09), (s * rx * 0.47, 0.03, top + 0.16, 0.08)]
    elif style == "pigtails":
        for s in (1, -1):
            raw += [(s * (rx + 0.1), 0.02, z + 0.02, 0.11), (s * (rx + 0.135), 0.03, z - 0.105, 0.075)]
    elif style == "bun":
        raw.append((0.0, 0.03, top + 0.075, 0.115))
    elif style == "curly":
        raw.append((0.0, 0.03, top + 0.03, 0.2))
    elif style == "flat_top":
        raw += [(0.13, 0.015, top - 0.012, 0.13), (-0.13, 0.015, top - 0.012, 0.13)]
    elif style == "spiky":
        raw += [(0.1, -0.03, top + 0.06, 0.1), (-0.1, -0.03, top + 0.06, 0.1)]
    elif style == "side_puffs":
        for s in (1, -1):
            raw.append((s * (rx + 0.015), 0.04, z + 0.05, 0.09))
    if plan.get("species") == "pup":
        for s in (1, -1):
            raw.append((s * (rx + 0.04), 0.0, z + 0.03, 0.1))
    elif plan.get("species") == "bunny":
        for s in (1, -1):
            raw.append((s * 0.13, 0.0, top + 0.15, 0.09))
    elif plan.get("species") == "fox":  # the tall pointed ears (toon._creature_parts)
        for s in (1, -1):
            raw.append((s * rx * 0.68, 0.0, top + 0.08, 0.08))
    if any("cap" in str(a) or "hat" in str(a) for a in plan.get("accessories", [])):
        raw.append((0.0, -0.02, top - 0.04, 0.22))
    return tuple((x * gain, y * gain, base + (zz - base) * gain, r * gain) for x, y, zz, r in raw)


def body_of(ident: Mapping[str, Any]) -> Body:
    """The solid shapes of a character (``toonplan`` says what it is, ``rig`` how big)."""
    plan = toonplan.plan_toon(dict(ident))
    h = plan["head"]
    kind = ident.get("kind", "human")
    gain = rig.HEAD_GAIN.get(str(ident.get("age", "adult")), 1.0) if kind == "human" else 1.0
    base = k.REST_HEAD["head"][2]
    grow = 1.04 if plan["hair"]["style"] not in ("none",) else 1.0  # the hair cap sits a little outside the skull
    tx, ty, tz, _ = plan["torso"]
    hips_r, hips_c = (tx * 0.93, ty * 0.96, 0.125), (0.0, 0.0, 0.645)  # the seat (``toon._body``)
    if plan["top"]["style"] == "dress" or plan["bottom"]["style"] == "skirt":  # the skirt's flare, as a ball round the hips
        hem = tx * (1.5 if plan["top"]["style"] == "dress" else 1.36)
        hips_r, hips_c = (hem * 0.97, hem * 0.97, 0.17), (0.0, 0.0, 0.6)
    return Body(scale=rig.body_scale(ident), head_center=(0.0, 0.0, base + (h["z"] - base) * gain),
                head_r=(h["rx"] * gain * grow, h["ry"] * gain * grow, h["rz"] * gain * grow),
                hair=_hair_spheres(plan, gain), torso_r=(tx, ty, tz), hips_r=hips_r, hips_center=hips_c)


# ── the body in the world (what Blender computes from the armature object) ─────


def to_world(pose: Pose, p: Vec, scale: float) -> Vec:
    """Armature space -> world, exactly as the armature object does it: scale with squash, then pitch, then yaw."""
    sx, sy, sz = pose.squash
    x, y, z = p[0] * scale * sx, p[1] * scale * sy, p[2] * scale * sz
    if pose.pitch:
        c, s = math.cos(math.radians(pose.pitch)), math.sin(math.radians(pose.pitch))
        y, z = c * y - s * z, s * y + c * z
    c, s = math.cos(math.radians(pose.yaw)), math.sin(math.radians(pose.yaw))
    lx, ly, lz = pose.location
    return (lx + c * x - s * y, ly + s * x + c * y, lz + z)


def to_local(pose: Pose, p: Vec, scale: float) -> Vec:
    x, y, z = p[0] - pose.location[0], p[1] - pose.location[1], p[2] - pose.location[2]
    c, s = math.cos(math.radians(pose.yaw)), math.sin(math.radians(pose.yaw))
    x, y = c * x + s * y, -s * x + c * y
    if pose.pitch:
        c, s = math.cos(math.radians(pose.pitch)), math.sin(math.radians(pose.pitch))
        y, z = c * y + s * z, -s * y + c * z
    sx, sy, sz = pose.squash
    return (x / (scale * sx), y / (scale * sy), z / (scale * sz))


def grip_point(posed: k.Posed, side: str) -> Vec:
    return posed.point(f"hand.{side}", GRIP[side])


def palm_world(pose: Pose, side: str, scale: float) -> Vec:
    """Where the middle of a hand is in the world. ``"B"``: midway between both."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    if side == "B":
        a, b = to_world(pose, grip_point(posed, "L"), scale), to_world(pose, grip_point(posed, "R"), scale)
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
    return to_world(pose, grip_point(posed, side), scale)


def head_world(pose: Pose, body: Body) -> Vec:
    return to_world(pose, k.Posed(pose.joints, pose.hips_offset).point("head", body.head_center), body.scale)


def part_point(posed: k.Posed, body: Body, part: str, margin: float = HAND_R) -> Vec | None:
    """A named part of the body's surface, in armature space, *margin* out from it."""
    if part in FACE_PARTS:
        center, radii, bone = body.head_center, body.head_r, "head"
        d = FACE_PARTS[part]
    elif part in TORSO_PARTS:
        center, radii, bone = body.torso_center, body.torso_r, "spine"
        d = TORSO_PARTS[part]
    else:
        return None
    s = 1.0 / math.sqrt(sum((d[i] / radii[i]) ** 2 for i in range(3)))
    p = (d[0] * s, d[1] * s, d[2] * s)
    n = k.unit((p[0] / radii[0] ** 2, p[1] / radii[1] ** 2, p[2] / radii[2] ** 2))
    return posed.point(bone, k.add(center, k.add(p, k.scale(n, margin))))


# ── two-bone IK ─────────────────────────────────────────

_L1 = {s: k.norm(k.sub(k.REST_HEAD[f"forearm.{s}"], k.REST_HEAD[f"upper_arm.{s}"])) for s in "LR"}
_L2 = {s: k.norm(k.sub(GRIP[s], k.REST_HEAD[f"forearm.{s}"])) for s in "LR"}
REACH = {s: _L1[s] + _L2[s] for s in "LR"}
POLE_MIN = 0.025


def solve_arm(pose: Pose, side: str, target: Vec, pole: Vec | None = None) -> tuple[Pose, float]:
    """Bend the arm so the middle of the hand reaches *target* (armature space). Returns the pose and how far it fell
    short (armature units). The elbow stays in the plane it already bends in; a straight arm's elbow goes out and down."""
    upper, fore, hand = f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}"
    joints = dict(pose.joints)
    joints[hand] = (0.0, 0.0, 0.0)  # a straight wrist: the hand continues the forearm
    posed = k.Posed(joints, pose.hips_offset)
    shoulder, elbow_now = posed.head[upper], posed.head[fore]
    l1, l2 = _L1[side], _L2[side]
    to = k.sub(target, shoulder)
    want = k.norm(to)
    d = max(abs(l1 - l2) + 1e-3, min(l1 + l2 - 1e-3, want))
    axis = k.unit(to) if want > 1e-6 else (0.0, -1.0, 0.0)
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    sign = 1.0 if side == "L" else -1.0
    if pole is not None:
        bend = (pole[0], pole[1], pole[2])
    else:
        line = k.unit(k.sub(grip_point(posed, side), shoulder))
        bend = k.sub(k.sub(elbow_now, shoulder), k.scale(line, k.dot(k.sub(elbow_now, shoulder), line)))
        if k.norm(bend) < POLE_MIN:
            bend = (sign * 0.75, 0.3, -0.6)
    off = k.sub(bend, k.scale(axis, k.dot(bend, axis)))
    if k.norm(off) < 1e-4:
        off = k.sub((sign * 0.75, 0.3, -0.6), k.scale(axis, k.dot((sign * 0.75, 0.3, -0.6), axis)))
    p_axis = k.unit(off)
    elbow = k.add(k.add(shoulder, k.scale(axis, a)), k.scale(p_axis, h))
    grip = k.add(shoulder, k.scale(axis, d))
    wp = posed.w["spine"]
    wu = k.mul(k.rotation_between(k.apply(wp, k.sub(k.REST_HEAD[fore], k.REST_HEAD[upper])), k.sub(elbow, shoulder)), wp)
    wf = k.mul(k.rotation_between(k.apply(wu, k.sub(GRIP[side], k.REST_HEAD[fore])), k.sub(grip, elbow)), wu)
    joints[upper] = k.matrix_to_euler(k.mul(k.transpose(wp), wu), near=tuple(joints.get(upper, (0.0, 0.0, 0.0))))
    joints[fore] = k.matrix_to_euler(k.mul(k.transpose(wu), wf), near=tuple(joints.get(fore, (0.0, 0.0, 0.0))))
    return replace(pose, joints=joints), max(0.0, want - (l1 + l2))


LEAN_MAX = 48.0  # degrees: how far forward the chest may bend to bring a hand to something the arm alone cannot reach
LEAN_GIVEUP = 0.08  # armature metres still short after the full bend: then the bend is not taken at all (it would only bow)


def lean_to_reach(pose: Pose, side: str, target: Vec, pole: Vec | None = None, *, leaned: float = 0.0) -> tuple[Pose, float]:
    """``solve_arm``, but when the arm alone falls short the chest bends forward just enough (found by halving, so it is
    smooth from frame to frame), as a child bends over to pick a toy off the floor. Returns the pose and what is still short.
    *leaned* is how far this pose already bends for the other hand: the two together never pass ``LEAN_MAX``."""
    new, miss = solve_arm(pose, side, target, pole)
    room = LEAN_MAX - max(0.0, leaned)
    if miss <= 0 or room <= 0.0:
        return new, miss

    def bent(a: float) -> tuple[Pose, float]:
        j = dict(pose.joints)
        sx, sy, sz = j.get("spine", (0.0, 0.0, 0.0))
        j["spine"] = (sx + a, sy, sz)
        hx, hy, hz = j.get("head", (0.0, 0.0, 0.0))
        j["head"] = (hx - a * 0.45, hy, hz)  # the eyes stay on the thing being picked up
        return solve_arm(replace(pose, joints=j), side, target, pole)

    full = bent(room)
    if full[1] > LEAN_GIVEUP:  # bending cannot get there (someone ran off, a point out of reach): stand up and stretch
        return new, miss
    if full[1] > 0:
        return full
    lo, hi = 0.0, room
    for _ in range(12):
        mid = (lo + hi) / 2
        if bent(mid)[1] > 0:
            lo = mid
        else:
            hi = mid
    return bent(hi)


# ── an arm against its own body ─────────────────────────


def _inside_ellipsoid(p: Vec, center: Vec, radii: Vec, w: k.Mat, margin: float) -> tuple[float, Vec]:
    """(how far *p* is inside the inflated ellipsoid, the way out) in armature space."""
    d = k.apply(k.transpose(w), k.sub(p, center))
    r = (radii[0] + margin, radii[1] + margin, radii[2] + margin)
    f = math.sqrt(sum((d[i] / r[i]) ** 2 for i in range(3)))
    if f >= 1.0:
        return 0.0, (0.0, 0.0, 0.0)
    if f < 1e-5:
        return min(r), k.apply(w, (0.0, -1.0, 0.0))
    n = k.unit((d[0] / r[0] ** 2, d[1] / r[1] ** 2, d[2] / r[2] ** 2))
    depth = (1.0 - f) * k.norm(d) / f
    return depth, k.apply(w, n)


Held = tuple[Vec, float]  # what a hand holds: its centre in the hand's rest frame (armature space) and its radius


def _deepest(posed: k.Posed, body: Body, side: str, held: Held | None = None) -> tuple[float, Vec, float]:
    """The arm's worst penetration of its own body: (depth, way out, leverage from the hand to that point). With *held*,
    the thing in the hand counts too, against the torso and the hips or skirt: a block carried at the hip used to sink
    into the skirt (test reel, 2026-11-24)."""
    shoulder = posed.head[f"upper_arm.{side}"]
    elbow, wrist, grip = posed.head[f"forearm.{side}"], posed.head[f"hand.{side}"], grip_point(posed, side)
    mid = ((elbow[0] + wrist[0]) / 2, (elbow[1] + wrist[1]) / 2, (elbow[2] + wrist[2]) / 2)
    upper_mid = ((elbow[0] + shoulder[0]) / 2, (elbow[1] + shoulder[1]) / 2, (elbow[2] + shoulder[2]) / 2)
    reach = max(0.1, k.norm(k.sub(grip, shoulder)))
    center = posed.point("head", body.head_center)
    best = (0.0, (0.0, 0.0, 0.0), 1.0)

    def lever(p: Vec) -> float:
        return min(2.6, max(1.0, reach / max(0.08, k.norm(k.sub(p, shoulder)))))

    for p, r in ((grip, HAND_R), (wrist, ARM_R), (mid, ARM_R), (elbow, ARM_R), (upper_mid, ARM_R)):
        depth, out = _inside_ellipsoid(p, center, body.head_r, posed.w["head"], r)
        if depth > best[0]:
            best = (depth, out, lever(p))
        for x, y, z, sr in body.hair:
            c = posed.point("head", (x, y, z))
            gap = k.norm(k.sub(p, c)) - (sr + r)
            if -gap > best[0]:
                best = (-gap, k.unit(k.sub(p, c)), lever(p))
    torso_c = posed.point("spine", body.torso_center)
    for p, r in ((grip, HAND_R * 0.85), (wrist, ARM_R * 0.8), (mid, ARM_R * 0.7)):
        depth, out = _inside_ellipsoid(p, torso_c, body.torso_r, posed.w["spine"], r)
        if depth > best[0]:
            best = (depth, out, lever(p))
    if held is not None:
        thing = posed.point(f"hand.{side}", held[0])
        solids = [(torso_c, body.torso_r, posed.w["spine"])]
        if any(body.hips_r):
            solids.append((posed.point("hips", body.hips_center), body.hips_r, posed.w["hips"]))
        for c, radii, w in solids:
            depth, out = _inside_ellipsoid(thing, c, radii, w, held[1])
            if depth > best[0]:
                best = (depth, out, lever(thing))
    return best


def clear_arm(pose: Pose, body: Body, side: str, held: Held | None = None) -> tuple[Pose, bool]:
    """Push an arm (and what its hand holds) out of its own head, hair and torso. A pose already clear comes back untouched."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    depth, out, leverage = _deepest(posed, body, side, held)
    if depth <= 0.002:
        return pose, False
    for _ in range(7):
        grip = grip_point(posed, side)
        pose, _miss = solve_arm(pose, side, k.add(grip, k.scale(out, depth * leverage + 0.006)))
        posed = k.Posed(pose.joints, pose.hips_offset)
        depth, out, leverage = _deepest(posed, body, side, held)
        if depth <= 0.002:
            break
    return pose, True


def clear_of_others(pose: Pose, body: Body, side: str, heads: Sequence[tuple[Vec, float]]) -> tuple[Pose, bool]:
    """Push an arm out of other people's heads (*heads*: their head and hair balls in the world, as ``check_contact`` sees
    them). The check caught Papa's arm 6 cm inside Biscuit's head when his gasp became a full take (E3, 2026-11-24); the
    solver kept an arm out of its own body only. It stops at half the check's skin tolerance, so a pat lands on a head."""
    if not heads:
        return pose, False
    moved = False
    s = body.scale
    for _ in range(6):
        posed = k.Posed(pose.joints, pose.hips_offset)
        points = ((grip_point(posed, side), HAND_R), (posed.head[f"hand.{side}"], ARM_R), (posed.head[f"forearm.{side}"], ARM_R))
        worst: tuple[float, Vec, Vec, Vec] | None = None
        for local, r in points:
            p = to_world(pose, local, s)
            for centre, rc in heads:
                depth = r * s + rc - math.dist(p, centre)
                if worst is None or depth > worst[0]:
                    worst = (depth, p, centre, local)
        if worst is None or worst[0] <= SKIN_TOLERANCE * 0.5:
            break
        depth, p, centre, local = worst
        a = to_local(pose, p, s)
        b = to_local(pose, k.add(p, k.unit(k.sub(p, centre))), s)
        away = k.unit(k.sub(b, a))
        shoulder = posed.head[f"upper_arm.{side}"]
        grip = grip_point(posed, side)
        lever = min(2.6, max(1.0, k.norm(k.sub(grip, shoulder)) / max(0.08, k.norm(k.sub(local, shoulder)))))
        pose, _miss = solve_arm(pose, side, k.add(grip, k.scale(away, depth / s * lever + 0.006)))
        moved = True
    return pose, moved


def _smooth_offsets(values: Sequence[Vec], reach: int = 3) -> list[Vec]:
    """Held out, then blurred, so an arm is clear on every frame and eases there instead of popping."""
    n = len(values)
    grown: list[Vec] = []
    for i in range(n):
        window = values[max(0, i - reach):i + reach + 1]
        grown.append(max(window, key=lambda v: v[0] * v[0] + v[1] * v[1] + v[2] * v[2]))
    out: list[Vec] = []
    for i in range(n):
        window = grown[max(0, i - reach):i + reach + 1]
        m = len(window)
        out.append((sum(v[0] for v in window) / m, sum(v[1] for v in window) / m, sum(v[2] for v in window) / m))
    return out


# ── a shot ──────────────────────────────────────────────


def _ease(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _lerp(a: Vec, b: Vec, u: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


@dataclass
class ReachKey:
    t: float
    dur: float
    spec: Any
    off: Vec = (0.0, 0.0, 0.0)
    pole: Vec | None = None
    shape: str = ""


def _parse_entry(entry: Any) -> tuple[Any, Vec, Vec | None, str]:
    if isinstance(entry, Mapping) and "rel" not in entry:
        return entry.get("to"), tuple(entry.get("off") or (0.0, 0.0, 0.0)), (tuple(entry["pole"]) if entry.get("pole") else None), str(entry.get("shape") or "")  # type: ignore[return-value]
    if isinstance(entry, Mapping):
        return {"rel": tuple(entry["rel"])}, tuple(entry.get("off") or (0.0, 0.0, 0.0)), (tuple(entry["pole"]) if entry.get("pole") else None), str(entry.get("shape") or "")  # type: ignore[return-value]
    return entry, (0.0, 0.0, 0.0), None, ""


def reach_schedule(beats: Sequence[Mapping[str, Any]]) -> dict[str, list[ReachKey]]:
    """Per hand, what it aims at from when."""
    out: dict[str, list[ReachKey]] = {"L": [], "R": []}
    for b in sorted(beats, key=lambda x: float(x["t"])):
        reach = b.get("reach")
        if reach is None:
            continue
        if isinstance(reach, str):
            reach = PRESETS.get(reach, {})
        dur = float(b.get("reach_dur") or TIMES.get(str(b.get("speed", "normal")), TIMES["normal"]))
        for side in ("L", "R"):
            if side not in reach:
                continue
            spec, off, pole, shape = _parse_entry(reach[side])
            out[side].append(ReachKey(float(b["t"]), dur, spec, off, pole, shape))
    return out


def _resolve(spec: Any, cid: str, side: str, f: int, poses: Mapping[str, Sequence[Pose]], bodies: Mapping[str, Body],
             anchor_of: AnchorOf | None) -> Vec | None:
    """The world point a reach aims at on frame *f*, or None for "back to the pose"."""
    if spec is None:
        return None
    pose = poses[cid][f]
    body = bodies[cid]
    if isinstance(spec, Mapping) and "rel" in spec:
        posed = k.Posed(pose.joints, pose.hips_offset)
        return to_world(pose, posed.point("spine", tuple(spec["rel"])), body.scale)  # type: ignore[arg-type]
    if isinstance(spec, (list, tuple)):
        return (float(spec[0]), float(spec[1]), float(spec[2]))
    text = str(spec)
    if text.startswith("prop:"):
        return anchor_of(text[5:], f) if anchor_of else None
    who, part = cid, text
    head, _, rest = text.partition(".")
    if head in poses and rest:
        who, part = head, rest
    other_pose = poses[who][f]
    other = bodies[who]
    posed = k.Posed(other_pose.joints, other_pose.hips_offset)
    if part in ("hand.L", "hand.R"):
        return to_world(other_pose, grip_point(posed, part[-1]), other.scale)
    point = part_point(posed, other, part, HAND_R * (body.scale / other.scale))
    return to_world(other_pose, point, other.scale) if point is not None else None


def _other_hand_spec(keys: Sequence[ReachKey], t: float) -> Any:
    now = None
    for key in keys:
        if key.t <= t:
            now = key
    return now


def _target_at(keys: Sequence[ReachKey], t: float, f: int, cid: str, side: str, fk: Vec, poses: Mapping[str, Sequence[Pose]],
               bodies: Mapping[str, Body], anchor_of: AnchorOf | None, schedules: Mapping[str, Mapping[str, Sequence[ReachKey]]]) -> tuple[Vec | None, Vec | None]:
    """(world target, elbow pole) of a hand at *t*: the blend from the last aim to the current one."""
    i = -1
    for j, key in enumerate(keys):
        if key.t <= t:
            i = j
    if i < 0:
        return None, None

    def point(key: ReachKey) -> Vec:
        spec = key.spec
        p = _resolve(spec, cid, side, f, poses, bodies, anchor_of)
        if p is None:
            return fk
        # two people holding hands meet in the middle, side by side, instead of one hand arriving inside the other
        if isinstance(spec, str):
            head, _, rest = spec.partition(".")
            if rest in ("hand.L", "hand.R") and head in schedules:
                theirs = _other_hand_spec(schedules[head].get(rest[-1], ()), t)
                if theirs is not None and str(theirs.spec) == f"{cid}.hand.{side}":
                    here = to_world(poses[cid][f], grip_point(k.Posed(poses[cid][f].joints, poses[cid][f].hips_offset), side), bodies[cid].scale)
                    mid = _lerp(here, p, 0.5)
                    gap = k.sub(here, p)
                    n = k.norm(gap)
                    side_step = k.scale(gap, 0.04 / n) if n > 1e-4 else (0.0, 0.0, 0.0)
                    p = k.add(mid, side_step)
        return k.add(p, key.off)

    key = keys[i]
    now = point(key)
    u = _ease((t - key.t) / max(1e-3, key.dur))
    if u >= 1.0:
        if key.spec is None:
            return None, None
        return now, key.pole
    was = point(keys[i - 1]) if i > 0 else fk
    return _lerp(was, now, u), key.pole or (keys[i - 1].pole if i > 0 else None)


def _hands_track(actor: motion.Actor, schedule: Mapping[str, Sequence[ReachKey]], frames: int, fps: float) -> list[tuple[str, str]]:
    """Which hand shape each hand shows on each frame."""
    out: list[tuple[str, str]] = []
    beats = sorted(actor.acting, key=lambda b: float(b["t"]))
    for f in range(frames):
        t = f / fps
        shape = {"L": "relax", "R": "relax"}
        pose_name = ""
        explicit: dict[str, str] = {}
        for b in beats:
            if float(b["t"]) > t:
                break
            if "pose" in b:
                pose_name = str(b.get("pose") or "")
            for side, s in (b.get("hand") or {}).items():
                explicit[side] = str(s)
        if pose_name in POSE_HANDS:
            shape["L"], shape["R"] = POSE_HANDS[pose_name]
        for side in "LR":
            key = None
            for candidate in schedule.get(side, ()):
                if candidate.t <= t:
                    key = candidate
            if key is not None and key.spec is not None:
                text = str(key.spec)
                held = text.startswith("prop:") or ".hand." in text
                shape[side] = key.shape or ("grip" if held else "open")
            if side in explicit:
                shape[side] = explicit[side] if explicit[side] in HAND_SHAPES else shape[side]
        out.append((shape["L"], shape["R"]))
    return out


# ── look ────────────────────────────────────────────────


def _look_schedule(beats: Sequence[Mapping[str, Any]]) -> list[tuple[float, Any]]:
    return [(float(b["t"]), b["look"]) for b in sorted(beats, key=lambda x: float(x["t"])) if "look" in b and b["look"] != "camera_static"]


def _look_point(spec: Any, f: int, cid: str, poses: Mapping[str, Sequence[Pose]], bodies: Mapping[str, Body],
                anchor_of: AnchorOf | None, camera_at: Callable[[int], Vec] | None) -> Vec | None:
    if spec is None:
        return None
    if isinstance(spec, (list, tuple)):
        return (float(spec[0]), float(spec[1]), float(spec[2]))
    text = str(spec)
    if text == "camera":
        return camera_at(f) if camera_at else None
    if text.startswith("prop:"):
        return anchor_of(text[5:], f) if anchor_of else None
    who, _, part = text.partition(".")
    if who not in poses:
        return None
    other = poses[who][f]
    if not part or part == "head":
        return head_world(other, bodies[who])
    if part in ("hand.L", "hand.R"):
        return palm_world(other, part[-1], bodies[who].scale)
    posed = k.Posed(other.joints, other.hips_offset)
    point = part_point(posed, bodies[who], part, 0.0)
    return to_world(other, point, bodies[who].scale) if point else None


HEAD_RATE = 0.22    # share of the remaining turn the head makes each frame: it follows, it does not snap
EYES_RATE = 0.55    # the eyes get there first


def _apply_look(track: list[Pose], beats: Sequence[Mapping[str, Any]], cid: str, poses: Mapping[str, Sequence[Pose]],
                bodies: Mapping[str, Body], anchor_of: AnchorOf | None, camera_at: Callable[[int], Vec] | None, fps: float) -> list[Pose]:
    schedule = _look_schedule(beats)
    if not schedule:
        return track
    out: list[Pose] = []
    h_yaw = h_pitch = e_yaw = e_pitch = 0.0
    started = False
    body = bodies[cid]
    for f, pose in enumerate(track):
        t = f / fps
        spec = None
        active = False
        for t0, s in schedule:
            if t0 - 1e-6 <= t:
                spec, active = s, True
        point = _look_point(spec, f, cid, poses, bodies, anchor_of, camera_at) if active else None
        want_hy = want_hp = want_ey = want_ep = 0.0
        if point is not None:
            eye = head_world(pose, body)
            yaw = motion.yaw_towards(eye, point) - pose.yaw
            yaw = (yaw + 180.0) % 360.0 - 180.0
            dist = math.hypot(point[0] - eye[0], point[1] - eye[1]) or 1e-3
            pitch = -math.degrees(math.atan2(point[2] - eye[2], dist))
            limit = max(8.0, min(48.0, motion.TOON_MAX_YAW + 8.0 - abs(pose.yaw) if yaw * pose.yaw > 0 else 48.0))
            want_hy = max(-limit, min(limit, yaw * 0.85))
            want_hp = max(-26.0, min(24.0, pitch * 0.8))
            want_ey = max(-22.0, min(22.0, yaw - want_hy))
            want_ep = max(-12.0, min(12.0, pitch - want_hp))
        if not started:
            h_yaw, h_pitch, e_yaw, e_pitch = want_hy, want_hp, want_ey, want_ep
            started = True
        h_yaw += (want_hy - h_yaw) * HEAD_RATE
        h_pitch += (want_hp - h_pitch) * HEAD_RATE
        e_yaw += (want_ey + (want_hy - h_yaw) - e_yaw) * EYES_RATE
        e_pitch += (want_ep + (want_hp - h_pitch) - e_pitch) * EYES_RATE
        joints = dict(pose.joints)
        motion._add(joints, "head", h_pitch, 0.0, h_yaw * 0.82)
        motion._add(joints, "spine", 0.0, 0.0, h_yaw * 0.16)
        motion._add(joints, "eye.L", e_pitch, 0.0, e_yaw)
        motion._add(joints, "eye.R", e_pitch, 0.0, e_yaw)
        out.append(replace(pose, joints=joints))
    return out


# ── springs ─────────────────────────────────────────────

SPRINGS = {"sec.L": ("head", 1.0), "sec.R": ("head", 1.0), "sec.S": ("hips", 0.55)}  # bone -> what it hangs from, how loose
OMEGA, DAMP, DRIVE, LIMIT = 15.0, 0.23, 60.0, 28.0


def _apply_springs(track: list[Pose], body: Body, seed: int, fps: float) -> list[Pose]:
    """Hair, ears and a skirt lag behind what carries them, overshoot and settle. A damped spring on the acceleration."""
    if len(track) < 3:
        return track
    dt = 1.0 / fps
    head = [head_world(p, body) for p in track]
    hips = [to_world(p, (0.0, 0.0, 0.6 + p.hips_offset[2]), body.scale) for p in track]
    state = {name: [0.0, 0.0, 0.0, 0.0] for name in SPRINGS}  # angle x, speed x, angle y, speed y
    out: list[Pose] = []
    for i, pose in enumerate(track):
        j = dict(pose.joints)
        a, b, c = (max(0, i - 2), max(0, i - 1), i)
        c_yaw, s_yaw = math.cos(math.radians(pose.yaw)), math.sin(math.radians(pose.yaw))
        for name, (source, loose) in SPRINGS.items():
            path = head if source == "head" else hips
            acc = tuple((path[c][n] - 2 * path[b][n] + path[a][n]) / (dt * dt) for n in range(3))
            ax = c_yaw * acc[0] + s_yaw * acc[1]   # the body's own sideways
            ay = -s_yaw * acc[0] + c_yaw * acc[1]  # the body's own forwards and backwards
            az = acc[2]
            st = state[name]
            drive_x = (ay * 1.0 + az * (0.55 if name.endswith("L") else 0.55)) * DRIVE * loose * 0.02
            drive_y = ax * DRIVE * loose * 0.02
            for k_i, drive in ((0, drive_x), (2, drive_y)):
                angle, speed = st[k_i], st[k_i + 1]
                speed += (-OMEGA * OMEGA * angle - 2 * DAMP * OMEGA * speed - drive * OMEGA) * dt
                angle += speed * dt
                st[k_i], st[k_i + 1] = max(-LIMIT, min(LIMIT, angle)), speed
            j[name] = (st[0], st[2], 0.0)
        out.append(replace(pose, joints=j))
    return out


# ── the whole shot ──────────────────────────────────────


@dataclass
class ContactReport:
    cleared_frames: dict[str, int] = field(default_factory=dict)
    unreached: list[str] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings


REACH_SLACK = 0.03  # world metres a hand may fall short of its target before the check calls it a miss


def solve_shot(actors: Mapping[str, motion.Actor], raw: Mapping[str, Sequence[Pose]], bodies: Mapping[str, Body], *, fps: float,
               anchor_of: AnchorOf | None = None, camera_at: Callable[[int], Vec] | None = None,
               held: Mapping[tuple[str, str], Sequence[Held | None]] | None = None,
               ) -> tuple[dict[str, list[Pose]], ContactReport]:
    """The finished motion of every actor of a shot, and what it took to get there. *held*: per (actor, hand), what the hand
    holds on each frame, so the arm keeps it clear of the body as well as itself."""
    held = held or {}
    report = ContactReport()
    poses: dict[str, list[Pose]] = {c: list(track) for c, track in raw.items()}
    frames = max((len(t) for t in poses.values()), default=0)
    for cid, actor in actors.items():
        poses[cid] = _apply_look(poses[cid], actor.acting, cid, poses, bodies, anchor_of, camera_at, fps)
    schedules = {cid: reach_schedule(actors[cid].acting) for cid in actors}
    fk_palm: dict[tuple[str, str], list[Vec]] = {}
    for cid in actors:
        for side in "LR":
            if schedules[cid][side]:
                fk_palm[(cid, side)] = [palm_world(p, side, bodies[cid].scale) for p in poses[cid]]
    busy = [(cid, side) for cid in actors for side in "LR" if schedules[cid][side]]
    misses: dict[tuple[str, str], float] = {}
    # every pass solves from the unreached pose: solving on top of the last pass bent an unreachable reach 48 degrees
    # more each time, and folded Mimi in half after Biscuit ran off with her hand still on him (E7, 2026-11-15)
    base = {cid: list(poses[cid]) for cid in {c for c, _ in busy}}
    passes = 3 if busy else 0
    for n in range(passes):  # people reaching for each other: each pass closes the gap
        last = n == passes - 1
        for f in range(frames):
            t = f / fps
            fresh: dict[str, Pose] = {}
            for cid, side in busy:
                target, pole = _target_at(schedules[cid][side], t, f, cid, side, fk_palm[(cid, side)][f], poses, bodies, anchor_of, schedules)
                if target is None:
                    continue
                pose = fresh.get(cid, base[cid][f])
                leaned = pose.joints.get("spine", (0.0, 0.0, 0.0))[0] - base[cid][f].joints.get("spine", (0.0, 0.0, 0.0))[0]
                new, miss = lean_to_reach(pose, side, to_local(pose, target, bodies[cid].scale), pole, leaned=leaned)
                fresh[cid] = new
                miss_m = miss * bodies[cid].scale
                if last and miss_m > REACH_SLACK:
                    key = (cid, side)
                    misses[key] = max(misses.get(key, 0.0), miss_m)
            for cid, new in fresh.items():
                poses[cid][f] = new
    for (cid, side), miss in misses.items():
        report.unreached.append(f"{cid}'s {side} hand falls {miss:.2f} m short of its target")
    for cid in actors:
        body = bodies[cid]
        for side in "LR":
            raw_grip: list[Vec] = []
            clear: list[Vec] = []
            changed = 0
            holding = held.get((cid, side)) or ()

            def thing(f: int, holding: Sequence[Held | None] = holding) -> Held | None:
                return holding[f] if f < len(holding) else None

            def heads_at(f: int, cid: str = cid) -> list[tuple[Vec, float]]:
                """The other people's heads and hair on frame *f* (none of them mid-somersault)."""
                out: list[tuple[Vec, float]] = []
                for o in actors:
                    if o == cid or not poses[o]:
                        continue
                    other = poses[o][min(f, len(poses[o]) - 1)]
                    if abs(other.pitch) <= 5.0:
                        out += _spheres(other, bodies[o])["head"]
                return out

            for f in range(frames):
                pose = poses[cid][f]
                posed = k.Posed(pose.joints, pose.hips_offset)
                before = grip_point(posed, side)
                new, moved = clear_arm(pose, body, side, thing(f))
                new, pushed = clear_of_others(new, body, side, heads_at(f))
                moved = moved or pushed
                raw_grip.append(before)
                if moved:
                    changed += 1
                    clear.append(k.sub(grip_point(k.Posed(new.joints, new.hips_offset), side), before))
                else:
                    clear.append((0.0, 0.0, 0.0))
            if changed:
                report.cleared_frames[f"{cid}.{side}"] = changed
                for f, off in enumerate(_smooth_offsets(clear)):
                    if off == (0.0, 0.0, 0.0):
                        continue
                    pose, _ = solve_arm(poses[cid][f], side, k.add(raw_grip[f], off))
                    pose, _ = clear_arm(pose, body, side, thing(f))
                    poses[cid][f], _ = clear_of_others(pose, body, side, heads_at(f))
    for cid, actor in actors.items():
        hands = _hands_track(actor, schedules[cid], frames, fps)
        track = _apply_springs(poses[cid], bodies[cid], actor.seed, fps)
        poses[cid] = [replace(p, hands=hands[i]) for i, p in enumerate(track)]
    return poses, report


# ── the check ───────────────────────────────────────────

SKIN_TOLERANCE = 0.015  # world metres: toys touch; the check is for going through


def _spheres(pose: Pose, body: Body) -> dict[str, list[tuple[Vec, float]]]:
    """A character's solids in the world, as balls."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    s = body.scale
    head_r = (body.head_r[0] + body.head_r[1] + body.head_r[2]) / 3 * s
    head = [(to_world(pose, posed.point("head", body.head_center), s), head_r)]
    hair = [(to_world(pose, posed.point("head", (x, y, z)), s), r * s) for x, y, z, r in body.hair]
    tx, ty, tz = body.torso_r
    torso = [(to_world(pose, posed.point("spine", (0.0, 0.0, 0.845 + dz)), s), r * s)
             for dz, r in ((0.11, ty * 0.98), (-0.11, ty * 0.98))]
    torso.append((to_world(pose, posed.point("hips", HIP_CENTER), s), ty * 0.9 * s))
    arms: dict[str, list[tuple[Vec, float]]] = {}
    for side in "LR":
        arms[side] = [(to_world(pose, grip_point(posed, side), s), HAND_R * s),
                      (to_world(pose, posed.head[f"hand.{side}"], s), ARM_R * s),
                      (to_world(pose, posed.head[f"forearm.{side}"], s), ARM_R * s)]
    return {"head": head + hair, "torso": torso, "arm.L": arms["L"], "arm.R": arms["R"]}


def _overlap(a: Sequence[tuple[Vec, float]], b: Sequence[tuple[Vec, float]]) -> float:
    worst = 0.0
    for pa, ra in a:
        for pb, rb in b:
            worst = max(worst, ra + rb - math.dist(pa, pb))
    return worst


def check_contact(poses: Mapping[str, Sequence[Pose]], bodies: Mapping[str, Body], *, fps: float, shot: str = "",
                  solids: Mapping[str, Sequence[tuple[Vec, float] | None]] | None = None, allowed: Sequence[tuple[str, str]] = (),
                  through: Mapping[str, Sequence[str]] | None = None) -> list[str]:
    """Everything that passes through something else on any frame of a shot: hands in heads, heads in heads, props in faces.
    *solids*: named props as (centre, radius) per frame. *allowed*: pairs of characters who are meant to be touching (a hug):
    their arms may meet each other's torso, never each other's head. *through*: a prop's name -> who it is meant to enter."""
    worst: dict[str, tuple[float, int]] = {}

    def note(what: str, depth: float, f: int) -> None:
        if depth > SKIN_TOLERANCE and depth > worst.get(what, (0.0, 0))[0]:
            worst[what] = (depth, f)

    ids = list(poses)
    frames = max((len(t) for t in poses.values()), default=0)
    meant = {frozenset(p) for p in allowed}
    for f in range(frames):
        balls = {}
        for c in ids:
            pose = poses[c][min(f, len(poses[c]) - 1)]
            if abs(pose.pitch) > 5.0:  # a somersault or a topple: the balls below assume an upright body
                balls[c] = None
                continue
            balls[c] = _spheres(pose, bodies[c])
        for c in ids:
            b = balls[c]
            if b is None:
                continue
            # their own head
            own = [b["head"][0]]
            squashed = abs(poses[c][min(f, len(poses[c]) - 1)].squash[2] - 1.0) > 0.03
            for side in ("arm.L", "arm.R"):
                if not squashed:
                    note(f"{c}'s {side[-1]} arm is inside their own head", _overlap(b[side], own) - 0.03, f)
            for o in ids:
                if o <= c or balls[o] is None:
                    continue
                other = balls[o]
                note(f"{c} and {o}: heads overlap", _overlap(b["head"], other["head"]), f)
                note(f"{c}'s head is inside {o}'s body", _overlap(b["head"], other["torso"]), f)
                note(f"{o}'s head is inside {c}'s body", _overlap(other["head"], b["torso"]), f)
                note(f"{c} and {o}: bodies overlap", _overlap(b["torso"], other["torso"]), f)
                for side in ("arm.L", "arm.R"):
                    note(f"{c}'s {side[-1]} arm is inside {o}'s head", _overlap(b[side], other["head"]), f)
                    note(f"{o}'s {side[-1]} arm is inside {c}'s head", _overlap(other[side], b["head"]), f)
                    if frozenset((c, o)) not in meant:
                        note(f"{c}'s {side[-1]} arm is inside {o}'s body", _overlap(b[side], other["torso"]), f)
                        note(f"{o}'s {side[-1]} arm is inside {c}'s body", _overlap(other[side], b["torso"]), f)
            for name, track in (solids or {}).items():
                ball = track[f] if f < len(track) else None
                if ball is not None and c not in (through or {}).get(name, ()):
                    note(f"{name} is inside {c}'s head", _overlap(b["head"], [ball]), f)
    label = f"{shot}: " if shot else ""
    return [f"{label}{what}, {depth * 100:.0f} cm deep at {f / fps:.2f} s" for what, (depth, f) in sorted(worst.items(), key=lambda kv: -kv[1][0])]


__all__ = ["Body", "ContactReport", "HAND_SHAPES", "body_of", "check_contact", "clear_arm", "grip_point", "head_world", "palm_world",
           "part_point", "reach_schedule", "solve_arm", "solve_shot", "to_local", "to_world"]
