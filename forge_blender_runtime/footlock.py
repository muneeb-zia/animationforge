"""Foot locking (pure Python): keep planted feet planted through blends, stops and turns.

Clips are ground-locked one by one at ingest, and the body moves at exactly the speed the blended legs step
(``clips.speed_at``) — yet a *blend* of two poses is not itself ground-locked: halfway between a stride and a
stance a sole can dip below the floor or drift along it. Every animation package and game engine solves this
the same way, and so do we, as a post-process over a shot's whole motion track:

1. **Floor clamp** — if a sole would be under the floor, raise the hips just enough (never lower them).
2. **Foot lock** — find each interval in which a foot is on the floor: its lowest sole point within
   ``CONTACT_HEIGHT`` *and* moving slower than ``CONTACT_SPEED``, for at least ``MIN_CONTACT_FRAMES`` frames. A
   swinging toe skims the floor for ~5 frames a step at swing speed (our rigid shoe cannot bend at the ball the
   way the source foot does, so at toe-off its tip brushes the floor); height alone took that for a step and
   pinned a moving foot (8-11 cm of false "drift" per step, stretched legs). Speed alone is not enough either:
   pinning every sole point *at* the floor whatever its speed caught those toe-off brushes too. A stepping foot *rolls* — heel strike, flat, toe-off — so the point that
   must not move changes with the phase: the heel while only the heel is down, the sole's midpoint while it is
   flat, the toe while only the toe is down (pinning the midpoint throughout would cancel the roll: measured
   15 cm of "correction" and stretched legs on a correct walk). The drift is the accumulated horizontal motion
   of that point; the ankle is moved back by exactly the drift with a two-bone IK solve of thigh and shin (the
   knee stays in the plane of the clip's own knee) and the foot keeps its own rotation, so the roll survives. A
   correct clip has no drift and is left untouched: the lock only ever removes error.
3. The correction is eased in over the first frames of the contact and eased out over the first frames of the
   swing, where the foot moves fast anyway, so it never pops.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace

from forge_blender_runtime import kinematics as k
from forge_blender_runtime import motion
from forge_blender_runtime.motion import Pose
from forge_blender_runtime.rig import SCALE

CONTACT_HEIGHT = 0.02    # m: lowest sole point this close to the floor = touching (same H as the QC)
MIN_CONTACT_FRAMES = 3   # a contact shorter than this is a skim, not a step
CONTACT_SPEED = 0.6      # m/s: a planted foot point moves slower (a swinging one at 1.5-4 m/s)
EASE_FRAMES = 3          # correction eased in at touch-down and out after lift-off

LEGS = {"foot.L": ("thigh.L", "shin.L"), "foot.R": ("thigh.R", "shin.R")}
_L1 = {s: k.norm(k.sub(k.REST_HEAD[f"shin.{s}"], k.REST_HEAD[f"thigh.{s}"])) for s in "LR"}
_L2 = {s: k.norm(k.sub(k.REST_HEAD[f"foot.{s}"], k.REST_HEAD[f"shin.{s}"])) for s in "LR"}


def _to_local(p: k.Vec, pose: Pose, scale: float = SCALE) -> k.Vec:
    """World point -> armature space of *pose* (inverse of ``kinematics.to_world``)."""
    c, s = math.cos(math.radians(pose.yaw)), math.sin(math.radians(pose.yaw))
    x, y, z = p[0] - pose.location[0], p[1] - pose.location[1], p[2] - pose.location[2]
    return ((c * x + s * y) / scale, (-s * x + c * y) / scale, z / scale)


def _contacts_world(pose: Pose, scale: float = SCALE) -> dict[str, dict[str, k.Vec]]:
    posed = k.Posed(pose.joints, pose.hips_offset)
    return {foot: {n: k.to_world(p, pose.location, pose.yaw, scale) for n, p in pts.items()}
            for foot, pts in posed.contacts().items()}


def clamp_to_floor(pose: Pose) -> Pose:
    """Raise the hips so no sole point is below the floor."""
    low = k.Posed(pose.joints, pose.hips_offset).lowest_contact()
    if low >= 0:
        return pose
    hx, hy, hz = pose.hips_offset
    return replace(pose, hips_offset=(hx, hy, hz - low))


def settle(pose: Pose, grounded: bool = False, max_drop: float | None = None) -> Pose:
    """Put the lowest sole on the floor while a walk or run drives the legs, or whenever the body stands on the ground
    (*grounded*: no hop, no rise, no lift): a body that only ever rises to clear the floor floats whenever its knees bend,
    and a toy that floats reads as walking in the air."""
    if (pose.gait <= 0 and not grounded) or pose.pitch:
        return pose
    low = k.Posed(pose.joints, pose.hips_offset).lowest_contact()
    if low <= 0 or (max_drop is not None and low > max_drop):  # a clip's real leap stays in the air
        return pose
    hx, hy, hz = pose.hips_offset
    weight = 1.0 if grounded else min(1.0, pose.gait * 1.5)
    return replace(pose, hips_offset=(hx, hy, hz - low * weight))


CLIP_SETTLE = 0.08  # armature units: a library clip's feet this close above the floor are retargeting error or a bent-knee
                    # pose on top of it (a "brace" floated a grown-up 5 cm), not a leap

POLE_MIN = 0.03       # armature units: a knee closer than this to the hip-ankle line counts as straight
REACH_TOLERANCE = 0.01  # a standing leg is already straight: a few mm beyond full length is not "unreachable"


def reachable(pose: Pose, foot: str, ankle_target: k.Vec) -> bool:
    side = foot[-1]
    hip = k.Posed(pose.joints, pose.hips_offset).head[LEGS[foot][0]]
    return k.norm(k.sub(ankle_target, hip)) * SCALE <= (_L1[side] + _L2[side]) * SCALE + REACH_TOLERANCE


def solve_leg(pose: Pose, foot: str, ankle_target: k.Vec) -> Pose:
    """Two-bone IK: bend thigh and shin so the ankle reaches *ankle_target* (armature space), keeping the
    foot's world rotation and the knee in the plane of the current knee. Out-of-reach targets are clamped."""
    side = foot[-1]
    thigh, shin = LEGS[foot]
    posed = k.Posed(pose.joints, pose.hips_offset)
    hip, knee_now = posed.head[thigh], posed.head[shin]
    l1, l2 = _L1[side], _L2[side]
    to = k.sub(ankle_target, hip)
    d = max(abs(l1 - l2) + 1e-4, min(l1 + l2 - 1e-4, k.norm(to)))
    axis = k.unit(to)
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    # The knee bends in the plane of its *current* bend, measured against the current hip-ankle line. A (nearly)
    # straight leg has no bend plane — and measured against the new line its knee would seem to sit behind it,
    # bending the knee backwards (a straight rest leg reaching forward did exactly that) — so knees then bend
    # the way the body faces.
    line = k.unit(k.sub(posed.head[foot], hip))
    bend = k.sub(k.sub(knee_now, hip), k.scale(line, k.dot(k.sub(knee_now, hip), line)))
    if k.norm(bend) < POLE_MIN:
        bend = k.apply(posed.w["hips"], (0.0, -1.0, 0.0))
    pole = k.unit(k.sub(bend, k.scale(axis, k.dot(bend, axis))))
    knee = k.add(k.add(hip, k.scale(axis, a)), k.scale(pole, h))
    ankle = k.add(hip, k.scale(axis, d))
    w_parent = posed.w[k.PARENT[thigh]]  # hips
    w_thigh = k.mul(k.rotation_between(k.apply(w_parent, k.sub(k.REST_TAIL[thigh], k.REST_HEAD[thigh])),
                                       k.sub(knee, hip)), w_parent)
    w_shin = k.mul(k.rotation_between(k.apply(w_thigh, k.sub(k.REST_TAIL[shin], k.REST_HEAD[shin])),
                                      k.sub(ankle, knee)), w_thigh)
    w_foot = posed.w[foot]
    joints = dict(pose.joints)
    joints[thigh] = k.matrix_to_euler(k.mul(k.transpose(w_parent), w_thigh), near=tuple(joints.get(thigh, (0, 0, 0))))
    joints[shin] = k.matrix_to_euler(k.mul(k.transpose(w_thigh), w_shin), near=tuple(joints.get(shin, (0, 0, 0))))
    joints[foot] = k.matrix_to_euler(k.mul(k.transpose(w_shin), w_foot), near=tuple(joints.get(foot, (0, 0, 0))))
    return replace(pose, joints=joints)


def _intervals(flags: Sequence[bool]) -> list[tuple[int, int]]:
    out, start = [], None
    for i, f in enumerate([*flags, False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start >= MIN_CONTACT_FRAMES:
                out.append((start, i - 1))
            start = None
    return out


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def _mid(pts: dict[str, k.Vec]) -> tuple[float, float]:
    return (pts["heel"][0] + pts["toe"][0]) / 2, (pts["heel"][1] + pts["toe"][1]) / 2


def _reference(prev: dict[str, k.Vec], cur: dict[str, k.Vec]) -> str:
    """Which point of a foot must not move between two frames: heel, toe, or the midpoint of a flat sole."""
    heel = prev["heel"][2] < CONTACT_HEIGHT and cur["heel"][2] < CONTACT_HEIGHT
    toe = prev["toe"][2] < CONTACT_HEIGHT and cur["toe"][2] < CONTACT_HEIGHT
    if heel and toe:
        return "mid"
    if heel:
        return "heel"
    if toe:
        return "toe"
    return "heel" if cur["heel"][2] <= cur["toe"][2] else "toe"  # touching down / peeling off: the lower one


def _speed(world: Sequence[dict[str, dict[str, k.Vec]]], foot: str, i: int, fps: float) -> float:
    """Horizontal speed of the foot's lower sole point around frame *i* (m/s)."""
    j, i = (i, i + 1) if i == 0 else (i - 1, i)
    if i >= len(world):
        return 0.0
    pt = "heel" if world[i][foot]["heel"][2] <= world[i][foot]["toe"][2] else "toe"
    a, b = world[j][foot][pt], world[i][foot][pt]
    return math.hypot(b[0] - a[0], b[1] - a[1]) * fps


def stabilize(poses: Sequence[Pose], report: dict | None = None, *, fps: float = 24.0,
              scale: float = SCALE) -> list[Pose]:
    """Floor clamp + foot lock over a whole shot's motion track (see module docstring).

    *report*, if given, receives what the lock had to do — ``corrections`` (metres per corrected frame) and
    ``unreached`` (frames whose leg could not reach the planted foot): a correct clip needs ~nothing, a body
    moving faster than its legs step needs a lot, and the QC judges that, not only the repaired result."""
    out = [clamp_to_floor(p) for p in poses]
    n = len(out)
    world = [_contacts_world(p, scale) for p in out]
    for foot in LEGS:
        low = [min(w[foot]["heel"][2], w[foot]["toe"][2]) for w in world]
        drift: dict[int, tuple[float, float, float]] = {}  # frame -> (dx, dy, weight)
        for a, b in _intervals([low[i] < CONTACT_HEIGHT and _speed(world, foot, i, fps) < CONTACT_SPEED
                                for i in range(n)]):
            dx = dy = 0.0
            drift[a] = (0.0, 0.0, _ease(1 / (EASE_FRAMES + 1)))
            for i in range(a + 1, b + 1):
                ref = _reference(world[i - 1][foot], world[i][foot])
                dx += world[i][foot][ref][0] - world[i - 1][foot][ref][0] if ref != "mid" else                     _mid(world[i][foot])[0] - _mid(world[i - 1][foot])[0]
                dy += world[i][foot][ref][1] - world[i - 1][foot][ref][1] if ref != "mid" else                     _mid(world[i][foot])[1] - _mid(world[i - 1][foot])[1]
                drift[i] = (dx, dy, _ease((i - a + 1) / (EASE_FRAMES + 1)))
            last = (dx, dy)
            for j in range(1, EASE_FRAMES + 1):  # carry the correction into the swing and let it go
                i = b + j
                if i < n and i not in drift:
                    drift[i] = (last[0], last[1], 1.0 - _ease(j / (EASE_FRAMES + 1)))
        for i, (dx, dy, w) in drift.items():
            if w <= 0 or (abs(dx) < 1e-5 and abs(dy) < 1e-5):
                continue
            pose = out[i]
            ankle_world = k.to_world(k.Posed(pose.joints, pose.hips_offset).head[foot], pose.location, pose.yaw, scale)
            target = _to_local((ankle_world[0] - dx * w, ankle_world[1] - dy * w, ankle_world[2]), pose, scale)
            if report is not None:
                report.setdefault("corrections", []).append(math.hypot(dx, dy) * w)
                report["unreached"] = report.get("unreached", 0) + (0 if reachable(pose, foot, target) else 1)
            out[i] = solve_leg(pose, foot, target)
    return out


def track(actor: motion.Actor, *, fps: float, frames: int, report: dict | None = None) -> list[Pose]:
    """The poses a shot renders, frame by frame. Library motion is stabilised; so is any walk or run of the acting layer
    (settled onto the floor, then foot-locked), which used to skate. Poses with no gait are left exactly as they were."""
    raw = [motion.pose_at(actor, i / fps) for i in range(frames)]
    floor = float(actor.mark[2]) if len(actor.mark) > 2 else 0.0
    if actor.motion:  # a clip made for longer legs floats a toy a little: close small gaps, keep real leaps
        return stabilize([settle(p, grounded=p.location[2] - floor < 0.003, max_drop=CLIP_SETTLE) for p in raw], report, fps=fps,
                         scale=actor.scale)
    return stabilize([settle(p, grounded=p.location[2] - floor < 0.003) for p in raw], report, fps=fps, scale=actor.scale)
