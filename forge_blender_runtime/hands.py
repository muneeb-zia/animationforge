"""Hands with real fingers for the toon cast (pure Python): the rest layout of a toy hand (a thumb and three fingers, three
joints each), a library of hand poses, forward kinematics of the fingers, and a grasp solver that curls each finger until it
touches what the hand holds.

Before this the toon hand was four rigid shapes swapped by scale ("relax", "open", "grip", "point"): nothing ever wrapped round a
prop, and the hands read as non-human (frame audit of 2026-11-24). Games and tools hold things without data the same way
(grab points with a pose, fingers curled until they meet the object's collider: research notes, "characters_hands.md"), so this
does too, against the prop's true shape. Everything here is plain Python, so the check before a render and the render agree.

Conventions are ``rig``'s: armature space, Z up, the character faces -Y, its left is +X, an arm hangs with the palm towards the
body and the thumb forward. Finger rotations are relative to the parent bone in armature axes, as ``motion`` joints are.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache

from forge_blender_runtime import kinematics as k

Vec = tuple[float, float, float]
Mat = tuple[Vec, Vec, Vec]

FINGERS = ("thumb", "index", "middle", "ring")  # a toy's hand: a thumb and three fingers, like most cartoon hands
SIDES = ("L", "R")
HAND_SIZE = 1.15  # bigger than life, so a grip reads in a wide (research: 1.15-1.3 x)
HAND_HEAD: dict[str, Vec] = {"L": (0.27, 0.0, 0.54), "R": (-0.27, 0.0, 0.54)}  # ``rig`` hand.L / hand.R heads

# The left hand, as offsets from its wrist before HAND_SIZE: where each finger starts, which way it points at rest, the length of
# its three bones and its thickness. The right hand mirrors x. The fingers hang a little apart; the thumb points down and forward
# from the front of the palm, a little in towards the body.
_LAYOUT: dict[str, tuple[Vec, Vec, Vec, float]] = {
    "thumb": ((-0.016, -0.054, -0.032), (-0.25, -0.55, -0.80), (0.026, 0.022, 0.019), 0.0185),
    "index": ((0.0, -0.040, -0.088), (0.0, -0.10, -1.0), (0.030, 0.024, 0.020), 0.0170),
    "middle": ((0.0, 0.0, -0.092), (0.0, 0.0, -1.0), (0.032, 0.026, 0.021), 0.0175),
    "ring": ((0.0, 0.040, -0.086), (0.0, 0.10, -1.0), (0.028, 0.022, 0.019), 0.0165),
}
PALM_CENTER: Vec = (0.0, -0.002, -0.058)  # from the wrist, after HAND_SIZE
PALM_HALF: Vec = (0.026 * HAND_SIZE, 0.062 * HAND_SIZE, 0.046 * HAND_SIZE)  # half its thickness, width and height
TAPER = 0.88  # the tip of a finger is this much thinner than its root

# How a curl of 1 shares out over the joints (degrees): knuckle, middle joint, tip joint. A thumb bends less and swings across.
CURL_DEG: dict[str, Vec] = {"thumb": (40.0, 40.0, 45.0), "index": (80.0, 100.0, 70.0), "middle": (80.0, 100.0, 70.0),
                            "ring": (80.0, 100.0, 70.0)}
SPREAD_DEG = {"thumb": 0.0, "index": 10.0, "middle": 0.0, "ring": -10.0}  # a spread of 1 fans the fingers this far
SKIN = 0.003  # armature units a finger stops short of a surface, so it touches without sinking in
# Where a grasp starts closing from: fingers a little bent back, the thumb swung right out of the way, so a big thing (a block
# as wide as the hand) is never already inside the thumb before it closes.
OPEN_FROM = {"thumb": -0.6, "index": -0.2, "middle": -0.2, "ring": -0.2}

# A hand pose: how far each finger curls (0 straight, 1 a fist, below 0 bent back a little) and how far they fan out.
@dataclass(frozen=True)
class HandPose:
    thumb: float
    index: float
    middle: float
    ring: float
    spread: float = 0.0

    def values(self) -> tuple[float, float, float, float, float]:
        return (self.thumb, self.index, self.middle, self.ring, self.spread)


POSES: dict[str, HandPose] = {
    "relax": HandPose(0.25, 0.32, 0.40, 0.48, 0.12),   # a hand at rest is never flat: the curl grows towards the little finger
    "open": HandPose(0.0, 0.0, 0.02, 0.04, 0.6),
    "wide": HandPose(-0.1, -0.15, -0.12, -0.1, 0.9),   # the anticipation before a grab, a cartoon "jazz hand"
    "grip": HandPose(0.8, 0.95, 0.97, 1.0, 0.0),       # a fist when there is nothing in it
    "point": HandPose(0.7, 0.0, 0.95, 1.0, 0.0),
    "pinch": HandPose(0.55, 0.55, 0.75, 0.85, 0.0),
    "flat": HandPose(0.05, -0.05, -0.05, -0.05, 0.1),
    "cup": HandPose(0.35, 0.45, 0.45, 0.45, 0.45),
    "hook": HandPose(0.1, 0.75, 0.8, 0.85, 0.0),
    "fist": HandPose(0.85, 1.0, 1.0, 1.0, 0.0),
}
GRASPING = ("grip", "pinch", "hook", "cup", "fist")  # shapes that close on a held thing until they touch it


def _mirror(v: Vec, side: str) -> Vec:
    return v if side == "L" else (-v[0], v[1], v[2])


def _head(side: str) -> Vec:
    return HAND_HEAD[side]


def finger_root(side: str, finger: str) -> Vec:
    off = _mirror(_LAYOUT[finger][0], side)
    h = _head(side)
    return (h[0] + off[0] * HAND_SIZE, h[1] + off[1] * HAND_SIZE, h[2] + off[2] * HAND_SIZE)


def finger_dir(side: str, finger: str) -> Vec:
    return k.unit(_mirror(_LAYOUT[finger][1], side))


def lengths(finger: str) -> Vec:
    a, b, c = _LAYOUT[finger][2]
    return (a * HAND_SIZE, b * HAND_SIZE, c * HAND_SIZE)


def radius(finger: str) -> float:
    return _LAYOUT[finger][3] * HAND_SIZE


def palm_center(side: str) -> Vec:
    h = _head(side)
    off = _mirror(PALM_CENTER, side)
    return (h[0] + off[0] * HAND_SIZE, h[1] + off[1] * HAND_SIZE, h[2] + off[2] * HAND_SIZE)


def inward(side: str) -> Vec:
    """Towards the palm side of the hand (towards the body's midline at rest)."""
    return (-1.0, 0.0, 0.0) if side == "L" else (1.0, 0.0, 0.0)


def _curl_axis(side: str, finger: str) -> Vec:
    """The axis a joint bends about so the finger closes over the palm. A thumb swings across, towards the middle finger."""
    d = finger_dir(side, finger)
    if finger == "thumb":
        target = k.add(finger_root(side, "middle"), k.scale(inward(side), 0.05 * HAND_SIZE))
        target = k.add(target, (0.0, 0.0, -0.03 * HAND_SIZE))
        return k.unit(k.cross(d, k.unit(k.sub(target, finger_root(side, "thumb")))))
    return k.unit(k.cross(d, inward(side)))


def _spread_axis(side: str, finger: str) -> Vec:
    return k.unit(k.cross(finger_dir(side, finger), (0.0, -1.0, 0.0)))  # + fans towards the thumb side (forward)


def bone_name(finger: str, i: int, side: str) -> str:
    return f"f_{finger}_{i + 1}.{side}"


def bones() -> list[tuple[str, str | None, Vec, Vec]]:
    """The finger bones of both hands for the rig (name, parent, head, tail), in rest: straight fingers, no spread."""
    out: list[tuple[str, str | None, Vec, Vec]] = []
    for side in SIDES:
        for finger in FINGERS:
            p = finger_root(side, finger)
            d = finger_dir(side, finger)
            parent = f"hand.{side}"
            for i, length in enumerate(lengths(finger)):
                q = k.add(p, k.scale(d, length))
                out.append((bone_name(finger, i, side), parent, p, q))
                parent = bone_name(finger, i, side)
                p = q
    return out


def joint_rotations(side: str, finger: str, curl: float, spread: float = 0.0) -> list[Mat]:
    """Each bone's rotation relative to its parent (armature axes) for this curl and spread."""
    axis = _curl_axis(side, finger)
    degs = CURL_DEG[finger]
    out: list[Mat] = []
    for i in range(3):
        r = k.axis_angle(axis, math.radians(degs[i] * curl))
        if i == 0 and SPREAD_DEG[finger]:
            r = k.mul(k.axis_angle(_spread_axis(side, finger), math.radians(SPREAD_DEG[finger] * spread)), r)
        out.append(r)
    return out


def finger_points(side: str, finger: str, curl: float, spread: float = 0.0) -> list[Vec]:
    """The finger's joints and tip (4 points) in the hand's rest frame (armature space, the hand not moved)."""
    p = finger_root(side, finger)
    d = finger_dir(side, finger)
    w: Mat = k.IDENTITY
    pts = [p]
    for r, length in zip(joint_rotations(side, finger, curl, spread), lengths(finger), strict=True):
        w = k.mul(w, r)
        p = k.add(p, k.apply(w, k.scale(d, length)))
        pts.append(p)
    return pts


def joint_eulers(side: str, values: Sequence[float]) -> dict[str, Vec]:
    """Every finger bone of one hand as an armature-axis Euler (degrees) for ``animate``, from (thumb, index, middle, ring,
    spread)."""
    spread = float(values[4]) if len(values) > 4 else 0.0
    out: dict[str, Vec] = {}
    for n, finger in enumerate(FINGERS):
        for i, r in enumerate(joint_rotations(side, finger, float(values[n]), spread)):
            out[bone_name(finger, i, side)] = k.matrix_to_euler(r)
    return out


# ── what a hand holds ───────────────────────────────────


def prop_half(shape: str, size: object) -> float:
    """How far a held thing reaches from its centre towards the palm: a ball's size is its radius, a box's is its edge."""
    if isinstance(size, (list, tuple)):
        dims = [float(v) for v in size]
        if shape in ("cylinder", "cone"):
            return dims[0]
        return min(dims) / 2.0
    s = float(size)  # type: ignore[arg-type]
    if shape in ("box", "rounded"):
        return s / 2.0
    return s


@dataclass(frozen=True)
class Solid:
    """A held thing as a signed distance in world space: ``shape`` box, ball, cylinder (anything else is a ball)."""
    shape: str
    center: Vec
    rot: Mat  # world from local
    half: Vec  # box: half extents; ball: (r, r, r); cylinder: (r, r, half height)

    def distance(self, p: Vec) -> float:
        local = k.apply(k.transpose(self.rot), k.sub(p, self.center))
        if self.shape == "box":
            q = [abs(local[i]) - self.half[i] for i in range(3)]
            outside = math.sqrt(sum(max(v, 0.0) ** 2 for v in q))
            return outside + min(max(q[0], max(q[1], q[2])), 0.0)
        if self.shape == "cylinder":
            radial = math.hypot(local[0], local[1]) - self.half[0]
            axial = abs(local[2]) - self.half[2]
            return min(max(radial, axial), 0.0) + math.hypot(max(radial, 0.0), max(axial, 0.0))
        return k.norm(local) - self.half[0]


def solid_of(shape: str, size: object, center: Vec, rot_deg: Vec = (0.0, 0.0, 0.0), scale: Vec = (1.0, 1.0, 1.0)) -> Solid:
    """A gag piece (``gagplan`` shape and size, its sample's location, rotation in degrees and scale) as a ``Solid``."""
    rot = k.euler_to_matrix(rot_deg)
    if shape == "box" or shape == "rounded":
        dims = size if isinstance(size, (list, tuple)) else (size, size, size)
        half = tuple(float(dims[i]) / 2.0 * float(scale[i]) for i in range(3))
        return Solid("box", center, rot, half)  # type: ignore[arg-type]
    if shape in ("cylinder", "cone"):
        r, h = (size[0], size[-1]) if isinstance(size, (list, tuple)) else (float(size), float(size) * 2.0)  # type: ignore[arg-type]
        return Solid("cylinder", center, rot, (float(r) * scale[0], float(r) * scale[1], float(h) / 2.0 * scale[2]))
    r = prop_half(shape, size) * max(scale)
    return Solid("ball", center, rot, (r, r, r))


# ── grasping ────────────────────────────────────────────


HandFrame = tuple[Vec, Mat, float]  # where the wrist is (world), how the hand is turned (world from armature rest), body scale


def world_points(frame: HandFrame, side: str, pts: Sequence[Vec]) -> list[Vec]:
    """Points of the hand's rest frame (armature space) to world, for a hand placed by *frame*."""
    wrist, rot, scale = frame
    h = _head(side)
    return [k.add(wrist, k.scale(k.apply(rot, k.sub(p, h)), scale)) for p in pts]


def _samples(points: Sequence[Vec], per: int = 4) -> list[tuple[Vec, float]]:
    """Points along the finger's bones with how far along the finger each is (0 root, 1 tip), for the taper."""
    out = []
    n = len(points) - 1
    for i in range(n):
        for j in range(per if i < n - 1 else per + 1):
            u = j / per
            p = k.add(points[i], k.scale(k.sub(points[i + 1], points[i]), u))
            out.append((p, (i + u) / n))
    return out


def finger_gap(frame: HandFrame, side: str, finger: str, curl: float, spread: float, solid: Solid) -> float:
    """The smallest gap (world metres) between the finger's skin and the solid: below 0 the finger is inside it."""
    pts = world_points(frame, side, finger_points(side, finger, curl, spread))
    r = radius(finger) * frame[2]
    return min(solid.distance(p) - r * (1.0 - (1.0 - TAPER) * u) for p, u in _samples(pts))


def curl_to_contact(frame: HandFrame, side: str, finger: str, solid: Solid, *, start: float, stop: float = 1.0,
                    spread: float = 0.0) -> tuple[float, bool]:
    """The finger closes from *start* towards *stop* and halts where it first touches the solid (SKIN short of it).
    Returns the curl and whether it touched. A finger already inside at *start* stays at *start*: the check reports it."""
    skin = SKIN * frame[2]
    if finger_gap(frame, side, finger, start, spread, solid) <= skin:
        return start, True
    steps = 24
    prev = start
    for i in range(1, steps + 1):
        c = start + (stop - start) * i / steps
        if finger_gap(frame, side, finger, c, spread, solid) <= skin:
            lo, hi = prev, c
            for _ in range(8):
                mid = (lo + hi) / 2
                if finger_gap(frame, side, finger, mid, spread, solid) <= skin:
                    hi = mid
                else:
                    lo = mid
            return lo, True
        prev = c
    return stop, False


def grasp(frame: HandFrame, side: str, solid: Solid, shape: str = "grip") -> tuple[HandPose, int]:
    """The hand closed on a held solid: each finger from open towards the *shape*'s curl until it touches. The thumb closes
    last, so it presses against what the fingers hold. Returns the pose and how many fingers touch."""
    goal = POSES.get(shape if shape in POSES else "grip", POSES["grip"])
    spread = goal.spread if shape != "cup" else max(goal.spread, 0.35)
    curls: dict[str, float] = {}
    touching = 0
    for finger in ("index", "middle", "ring", "thumb"):
        stop = max(getattr(goal, finger), 0.0)
        c, touched = curl_to_contact(frame, side, finger, solid, start=OPEN_FROM[finger], stop=stop if stop > 0 else 1.0,
                                     spread=spread)
        curls[finger] = c
        touching += int(touched)
    return HandPose(curls["thumb"], curls["index"], curls["middle"], curls["ring"], spread), touching


def _palm_points(side: str) -> list[Vec]:
    """The inside face of the palm and its lower edge, where a held thing rests against the hand."""
    c = palm_center(side)
    n = inward(side)
    face = k.add(c, k.scale(n, PALM_HALF[0]))
    out = []
    for v in (-0.8, -0.4, 0.0, 0.4, 0.8):
        for w in (-0.8, -0.3, 0.2, 0.7):
            out.append(k.add(face, (0.0, v * PALM_HALF[1], w * PALM_HALF[2])))
    return out


@lru_cache(maxsize=512)
def seat(side: str, shape: str, size: float | tuple[float, ...], scale: float = 1.0) -> Vec:
    """Where a held thing's centre sits in the hand's rest frame (armature space): against the inside of the palm, low, where
    the fingers can close round it, and just far enough out that the open hand (``OPEN_FROM``) clears it everywhere."""
    half = prop_half(shape, size) / max(scale, 1e-6)
    n = inward(side)
    base = palm_center(side)
    base = (base[0], base[1], finger_root(side, "middle")[2] + 0.25 * min(half, 0.06))
    frame: HandFrame = ((0.0, 0.0, 0.0), k.IDENTITY, 1.0)
    h = _head(side)

    def clear(d: float) -> bool:
        centre = k.sub(k.add(base, k.scale(n, PALM_HALF[0] + d)), h)
        solid = solid_of(shape, size, centre, scale=(1 / scale, 1 / scale, 1 / scale))
        if any(solid.distance(k.sub(p, h)) < SKIN for p in _palm_points(side)):
            return False
        return all(finger_gap(frame, side, f, OPEN_FROM[f], 0.0, solid) >= SKIN for f in FINGERS)

    d = half
    for _ in range(40):
        if clear(d):
            break
        d += 0.002
    return k.add(base, k.scale(n, PALM_HALF[0] + d))


def penetration(frame: HandFrame, side: str, pose: HandPose, solid: Solid) -> float:
    """How deep (world metres) the deepest finger is inside the solid: 0 when none is."""
    worst = 0.0
    for n, finger in enumerate(FINGERS):
        gap = finger_gap(frame, side, finger, pose.values()[n], pose.spread, solid)
        worst = max(worst, -gap)
    return worst


# ── a hand over a shot ──────────────────────────────────


def blend(a: Sequence[float], b: Sequence[float], u: float) -> tuple[float, ...]:
    return tuple(float(x) + (float(y) - float(x)) * u for x, y in zip(a, b, strict=True))


RAMP = 0.12  # s: how long a hand takes to change shape unless the acting says (a beat's ``hand_time``)
# Overlapping action: the fingers do not move as one. The index leads, the others follow a fraction of the change later and the
# thumb comes last, so a closing hand wraps and an opening hand unfurls "finger by finger" (channel order: thumb, index, middle,
# ring, spread).
STAGGER = (0.75, 0.0, 0.25, 0.5, 0.0)


def track(intents: Sequence[str], contacts: Mapping[int, Sequence[float]], *, fps: float, ramp: float = RAMP,
          anticipation: float = 0.18, ramps: Sequence[float] | None = None) -> list[tuple[float, ...]]:
    """One hand over a shot: (thumb, index, middle, ring, spread) per frame.

    *intents*: the shape the hand means on each frame (``touch`` hand shapes); *contacts*: frames where the hand holds
    something, with the curls the grasp solver found. Changes ease over *ramp* seconds (or *ramps*, one per frame: the
    acting's ``hand_time``) instead of popping, the fingers one after another (``STAGGER``); a hand about to grab opens wide
    over *anticipation* seconds first (the cartoon wind-up); held frames never close past the contact."""
    frames = len(intents)
    ramps = list(ramps) if ramps is not None and len(ramps) == frames else [ramp] * frames
    target: list[tuple[float, ...]] = [POSES.get(s, POSES["relax"]).values() for s in intents]
    for f, values in contacts.items():
        if 0 <= f < frames:
            target[f] = tuple(values)
    # a hand closing on something that has not arrived yet closes to the shape it is about to hold, not to an empty fist
    look = max(1, int(round(0.6 * fps)))
    for f in range(frames):
        if f in contacts or intents[f] not in GRASPING:
            continue
        ahead = next((g for g in range(f + 1, min(frames, f + look + 1)) if g in contacts), None)
        if ahead is not None:
            target[f] = tuple(contacts[ahead])
    # anticipation: before a closing shape begins, open wide
    lead = max(1, int(round(anticipation * fps)))
    for f in range(1, frames):
        if intents[f] in GRASPING and intents[f - 1] not in GRASPING:
            for g in range(max(0, f - lead), f):
                if g not in contacts and intents[g] not in GRASPING:
                    u = (g - (f - lead)) / lead
                    target[g] = blend(target[g], POSES["wide"].values(), math.sin(u * math.pi / 2))
    # ease: a critically damped follow, so a hand closes in a few frames with no pop and no ringing; each finger follows the
    # target as it was a little earlier (``STAGGER`` of the ramp), so the change ripples across the hand
    out: list[tuple[float, ...]] = []
    now = tuple(target[0])
    vel = [0.0] * len(now)
    dt = 1.0 / fps
    for f in range(frames):
        omega = 2.0 / max(ramps[f], 1e-3)
        goal = [target[max(0, f - int(round(STAGGER[i] * ramps[f] * fps)))][i] for i in range(len(now))]
        if f in contacts:  # a held thing is where it is now: no finger aims at where it used to be
            goal = [min(g, contacts[f][i]) if i < 4 else g for i, g in enumerate(goal)]
        nxt = []
        decay = math.exp(-omega * dt)
        for i, (x, aim) in enumerate(zip(now, goal, strict=True)):  # the exact critically damped step (Holden): no pop at any speed
            j0 = x - aim
            j1 = vel[i] + j0 * omega
            nxt.append(decay * (j0 + j1 * dt) + aim)
            vel[i] = decay * (vel[i] - j1 * omega * dt)
        now = tuple(nxt)
        if f in contacts:  # holding: never curl further than the solver allowed (the spread still eases)
            now = tuple(min(v, c) if i < 4 else v for i, (v, c) in enumerate(zip(now, contacts[f], strict=True)))
            vel = [min(v, 0.0) if i < 4 else v for i, v in enumerate(vel)]
        out.append(now)
    return out


__all__ = ["FINGERS", "GRASPING", "HAND_SIZE", "POSES", "HandPose", "Solid", "blend", "bone_name", "bones", "curl_to_contact",
           "finger_gap", "finger_points", "grasp", "joint_eulers", "joint_rotations", "palm_center", "penetration", "prop_half",
           "solid_of", "track", "world_points"]
