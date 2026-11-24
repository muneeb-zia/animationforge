"""Objects in the characters' hands (pure Python): which hand does the work, when it touches the object, and where
every story object is on every frame.

Animators call this *business*: the boy takes the coins from his mother, carries them across the street and puts them
in the old man's hat; the chef carries the soup and drops it, and it spills. Three facts make it read on screen:

1. **The working hand.** Library clips act with whichever hand the performer used (the pick-up and use clips reach
   with the LEFT hand). ``reach_of`` measures it from the clip itself — the palm that travels furthest — and when it
   is closest to its target (the contact). An object handled by a clip lives in that hand.
2. **Contact.** An object changes state exactly at the contact time of the clip that handles it, at the palm's world
   position then, so hand and object meet. Where a character picks something up from, the object waits at that
   palm position (on the floor, or on a small table the renderer puts under it).
3. **Physics you can believe.** A dropped object falls (g = 9.81), tumbles, bounces once and lies still; a liquid
   container spills a puddle and droplets. A thrown one flies on a parabola.

``object_frames`` is evaluated from the very poses the renderer bakes, so the object cannot drift from the hand.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime import kinematics as k
from forge_blender_runtime.motion import HOLD_RAMP, Pose, smoothstep, window

Vec = tuple[float, float, float]
G = 9.81

# What a clip does with an object. Grabbing/placing low uses the gather clip (palm reaches the floor); at waist
# height the pick-up clip (palm forward at ~0.5 m). Giving reaches forward at chest height.
CLIP_FOR = {"grab_floor": "harvest", "grab_waist": "pick_up", "place_floor": "harvest", "place_waist": "pick_up",
            "give": "interact", "throw": "throw", "drop": "flinch", "use": "eat"}
DOES = ("grab", "give", "drop", "place", "throw", "use", "hold")

LIQUIDS = {"soup": "#D9822B", "stew": "#9A4E1C", "coffee": "#5A341A", "tea": "#B5652B", "milk": "#F4F1EA",
           "water": "#8FC7E8", "juice": "#F4A62A", "lemonade": "#F3E27A", "wine": "#7A1F2B", "paint": "#4C7DFF",
           "cocoa": "#5E3A22", "chocolate": "#5E3A22", "smoothie": "#E86A8A", "porridge": "#E8D7B0"}
OPEN_CONTAINERS = {"bowl": "#D9822B", "cup": "#5A341A", "mug": "#5A341A", "glass": "#8FC7E8", "bucket": "#8FC7E8",
                   "pot": "#D9822B", "pan": "#D9822B", "jug": "#8FC7E8", "pitcher": "#8FC7E8", "kettle": "#8FC7E8",
                   "teacup": "#B5652B", "saucepan": "#D9822B", "cauldron": "#6FAE3A"}
TWO_HANDED = ("bowl", "pot", "box", "basket", "crate", "tray", "cake", "pan", "bucket", "chest", "package", "parcel",
              "pumpkin", "watermelon", "saucepan", "cauldron", "laundry", "suitcase", "present", "gift", "ball")


def _words(name: str) -> list[str]:
    return [w.rstrip("s") if len(w) > 3 else w for w in "".join(c if c.isalpha() else " " for c in name.lower()).split()]


def liquid_of(name: str) -> str | None:
    """The colour of what spills when *name* falls, or None (a closed bottle, a book, a ball)."""
    ws = _words(name)
    for w in ws:
        if w in LIQUIDS:
            return LIQUIDS[w]
    for w in ws:
        if w in OPEN_CONTAINERS:
            return OPEN_CONTAINERS[w]
    return None


def two_handed(name: str, size: float | None = None) -> bool:
    if size is not None and size > 0.42:
        return True
    return any(w in TWO_HANDED for w in _words(name))


# ── clips: which hand, when ────────────────────────────

def _palm(joints: Mapping[str, Any], hips: Vec, hand: str) -> Vec:
    return k.Posed(joints, hips).point(f"hand.{hand}", k.REST_TAIL[f"hand.{hand}"])


def reach_of(clip: Mapping[str, Any]) -> tuple[str, float]:
    """(hand, contact seconds) of a one-shot clip: the hand whose palm travels furthest from where it starts, and
    the time it is furthest out (a throw: furthest forward = the release; a drop: the startle itself)."""
    from forge_blender_runtime import retarget

    key = (str(clip.get("id", "")), int(clip["frames"]), float(clip["fps"]), tuple(clip["rot"][0][:6]),
           tuple(clip["rot"][-1][:6]))
    if key in _REACH_CACHE:
        return _REACH_CACHE[key]
    n = int(clip["frames"])
    first = {h: _palm(*retarget.clip_pose(clip, 0), h) for h in "LR"}
    best = {h: (0.0, 0) for h in "LR"}
    fwd = {h: (0.0, 0) for h in "LR"}
    for i in range(n):
        j, hips = retarget.clip_pose(clip, i)
        for h in "LR":
            p = _palm(j, hips, h)
            d = k.norm(k.sub(p, first[h]))
            if d > best[h][0]:
                best[h] = (d, i)
            if -p[1] > fwd[h][0]:
                fwd[h] = (-p[1], i)
    hand = "L" if best["L"][0] > best["R"][0] else "R"
    i = best[hand][1]
    if clip.get("id") == "throw" or fwd[hand][0] > 0.8:  # a throw releases at full extension forward
        i = fwd[hand][1]
    out = (hand, round(i / float(clip["fps"]), 4))
    _REACH_CACHE[key] = out
    return out


_REACH_CACHE: dict[tuple, tuple[str, float]] = {}


def palm_world(pose: Pose, hand: str, scale: float) -> Vec:
    """World position of a palm (the hand bone's tail) in *pose*. Two hands ("B"): midway between the palms."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    if hand == "B":
        a = k.to_world(posed.point("hand.L", k.REST_TAIL["hand.L"]), pose.location, pose.yaw, scale)
        b = k.to_world(posed.point("hand.R", k.REST_TAIL["hand.R"]), pose.location, pose.yaw, scale)
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
    return k.to_world(posed.point(f"hand.{hand}", k.REST_TAIL[f"hand.{hand}"]), pose.location, pose.yaw, scale)


# ── an object's whole shot ─────────────────────────────

def _lerp(a: Vec, b: Vec, u: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


STAND_MIN = 0.15  # m: an object waiting higher than this above the floor gets a small table under it


def rest_point(obj: Mapping[str, Any], half: float) -> Vec:
    """Where an object waits before someone takes it (its centre): where the taking palm will be, on the floor if
    that is low, else on a small table (``stand_height``) — never in mid-air, never under the floor."""
    x, y, z = (list(obj.get("rest") or (0.0, 0.0, half)) + [half])[:3]
    return (float(x), float(y), half if z - half < STAND_MIN else float(z))


def stand_height(obj: Mapping[str, Any], half: float) -> float:
    """Height of the table top under a waiting object (0 = it stands on the floor)."""
    if not obj.get("rest"):
        return 0.0
    z = rest_point(obj, half)[2] - half
    return z if z >= STAND_MIN else 0.0


HAND_OVER = 0.22  # s: an object eases from where it was into the hand that takes it (hides small contact offsets)
SETTLE = 0.3      # s: a placed object eases from the hand onto its spot


def _held_at(obj: Mapping[str, Any], holder: str, hand: str, f: int, fps: float,
             poses: Mapping[str, Sequence[Pose]], scales: Mapping[str, float],
             holds: Mapping[str, Sequence[Sequence[Any]]]) -> tuple[Vec, float]:
    track = poses[holder]
    pose = track[min(f, len(track) - 1)]
    single = hand if hand in ("L", "R") else "R"
    p = grip_world(pose, single, scales[holder], float(obj.get("half_w", obj.get("half_h", 0.08))))
    if obj.get("two_hands"):  # between both palms while the arms carry it; in the clip's hand while a clip acts
        t = f / fps
        both = max((window(t, float(h[0]), float(h[1]), HOLD_RAMP) for h in holds.get(holder, ()) if h[3]),
                   default=0.0)
        if both > 0:
            p = _lerp(p, palm_world(pose, "B", scales[holder]), both)
    return p, pose.yaw


GRIP_REST: dict[str, Vec] = {"L": (0.272, -0.006, 0.50), "R": (-0.272, -0.006, 0.50)}  # the middle of the fist (``touch.GRIP``)
PALM_DEPTH = 0.035  # armature units from the middle of the fist to the inside of the palm


def grip_world(pose: Pose, hand: str, scale: float, half_w: float, shape: str = "") -> Vec:
    """Where a held object's centre is: in the fist, against the palm (towards the body's midline), so the fingers
    close over it. It moves with the wrist, the squash and any tumble, as the contact layer's hands do.

    The toon hand has real fingers (``hands``): the object is seated against the inside of the palm, low, just clear of the
    open hand, by its true shape (*shape* and *half_w*: a box's half edge, a ball's radius), and the fingers close on it."""
    from forge_blender_runtime import touch
    from forge_blender_runtime.rig import PROFILE

    if PROFILE == "toon" and hand in ("L", "R"):
        from forge_blender_runtime import hands

        kind = shape if shape in ("box", "rounded") else "ball"
        size = half_w * 2 if kind in ("box", "rounded") else half_w
        rest = hands.seat(hand, kind, round(size, 4), round(scale, 4))
        return touch.to_world(pose, k.Posed(pose.joints, pose.hips_offset).point(f"hand.{hand}", rest), scale)
    s = 1.0 if hand == "L" else -1.0
    gx, gy, gz = GRIP_REST[hand]
    inward = PALM_DEPTH + min(half_w, 0.09) / max(scale, 1e-6) * 0.75  # big things sit a little out of the fist
    posed = k.Posed(pose.joints, pose.hips_offset)
    return touch.to_world(pose, posed.point(f"hand.{hand}", (gx - s * inward, gy, gz)), scale)


def object_frames(obj: Mapping[str, Any], poses: Mapping[str, Sequence[Pose]], scales: Mapping[str, float], *,
                  fps: float, frames: int, holds: Mapping[str, Sequence[Sequence[Any]]] | None = None
                  ) -> list[tuple[Vec, Vec]]:
    """(location, rotation XYZ in radians) of the object's centre on each frame.

    *obj*: ``{"name", "holder", "hand", "rest", "half_h", "two_hands", "events": [{"t", "do", "by", "to", "hand",
    "to_hand", "at"}]}`` as the motion planner writes it (``half_h``: half the object's height, measured by the
    renderer). *holds*: each actor's hold intervals (``motion.Actor.holds``)."""
    holds = holds or {}
    half = float(obj.get("half_h", 0.08))
    events = sorted(obj.get("events", []), key=lambda e: e["t"])
    holder = obj.get("holder") if obj.get("holder") in poses else None
    hand = obj.get("hand", "R")
    rest = rest_point(obj, half)
    out: list[tuple[Vec, Vec]] = []
    state = {"holder": holder, "hand": hand, "free": None if holder else rest, "yaw": 0.0,
             "since": -1e9, "from": None, "flight": None}
    ei = 0
    for f in range(frames):
        t = f / fps
        while ei < len(events) and events[ei]["t"] <= t + 1e-9:
            e = events[ei]
            ei += 1
            here = out[-1][0] if out else (state["free"] or rest)
            if e["do"] in ("grab", "give"):
                who = e["by"] if e["do"] == "grab" else e.get("to")
                if who in poses:
                    state.update(holder=who, hand=e.get("to_hand" if e["do"] == "give" else "hand") or "R",
                                 free=None, since=e["t"], **{"from": here}, flight=None)
            elif e["do"] in ("drop", "throw"):
                yaw = out[-1][1][2] if out else 0.0
                state.update(holder=None, free=None, since=e["t"], **{"from": here},
                             flight=_flight(e, here, yaw, half))
            elif e["do"] == "place":
                at = tuple(e.get("at") or (here[0], here[1], half))
                state.update(holder=None, free=(at[0], at[1], max(at[2], half)), since=e["t"], **{"from": here},
                             flight=None)
        if state["holder"] is not None:
            p, yaw = _held_at(obj, state["holder"], state["hand"], f, fps, poses, scales, holds)
            u = smoothstep((t - state["since"]) / HAND_OVER)
            if state["from"] is not None and u < 1:
                p = _lerp(state["from"], p, u)
            out.append((p, (0.0, 0.0, math.radians(yaw))))
            continue
        if state["flight"] is not None:
            out.append(state["flight"](t - state["since"]))
            continue
        p = state["free"] or rest
        if state["from"] is not None and t - state["since"] < SETTLE:
            p = _lerp(state["from"], p, smoothstep((t - state["since"]) / SETTLE))
        yaw = out[-1][1][2] if out else 0.0
        out.append((p, (0.0, 0.0, yaw)))
    return out


def _flight(e: Mapping[str, Any], start: Vec, yaw: float, half: float):
    """A falling (drop) or flying (throw) object: ballistic, tumbling, one small bounce, then still."""
    fx, fy = math.sin(yaw), -math.cos(yaw)  # rotation z -> facing (yaw 0 faces -Y)
    if e["do"] == "throw":
        at = e.get("at") or (start[0] + fx * 3.0, start[1] + fy * 3.0, half)
        dur = 0.75
        vz = (at[2] - start[2] + 0.5 * G * dur * dur) / dur
        vx, vy = (at[0] - start[0]) / dur, (at[1] - start[1]) / dur
        spin, final_tilt = 9.0, 0.0
    else:  # a startled drop: a little forward and up out of the hands (it lands by the feet, in frame)
        vx, vy, vz = fx * 0.3, fy * 0.3, 0.8
        spin, final_tilt = 7.0, (math.pi if e.get("spill") else math.pi / 2)
    # time to reach the floor (centre at half height): z(t) = z0 + vz t - g t^2 / 2 = half
    a, b, c = -0.5 * G, vz, start[2] - half
    t_land = (-b - math.sqrt(max(0.0, b * b - 4 * a * c))) / (2 * a)
    land = (start[0] + vx * t_land, start[1] + vy * t_land, half)
    bounce = 0.18
    if e["do"] == "throw":  # it lands the way it was spinning
        final_tilt = spin * t_land

    def at_time(u: float) -> tuple[Vec, Vec]:
        if u < t_land:
            tilt = min(spin * u, final_tilt)
            return ((start[0] + vx * u, start[1] + vy * u, start[2] + vz * u - 0.5 * G * u * u),
                    (tilt, 0.0, yaw + 0.6 * u))
        v = u - t_land
        hop = 0.06 * math.sin(math.pi * v / bounce) if v < bounce else 0.0
        slide = min(v, bounce) * 0.6
        return ((land[0] + vx * 0.15 * slide, land[1] + vy * 0.15 * slide, land[2] + hop),
                (final_tilt, 0.0, yaw + 0.6 * t_land))
    at_time.land = land  # type: ignore[attr-defined]
    at_time.t_land = t_land  # type: ignore[attr-defined]
    return at_time


def landing(obj: Mapping[str, Any], frames_track: Sequence[tuple[Vec, Vec]], fps: float) -> tuple[float, Vec] | None:
    """(time, floor point) where a dropped object first lands, read from its own track (for the spill)."""
    drop = next((e for e in obj.get("events", []) if e["do"] == "drop"), None)
    if drop is None:
        return None
    half = float(obj.get("half_h", 0.08))
    f0 = int(math.ceil(drop["t"] * fps))
    for f in range(f0 + 1, len(frames_track)):
        z = frames_track[f][0][2]
        if z <= half + 1e-3:
            p = frames_track[f][0]
            return f / fps, (p[0], p[1], 0.0)
    return None


def droplets(origin: Vec, n: int = 9, seed: int = 0) -> list[tuple[float, float, float]]:
    """Initial velocities (vx, vy, vz) of spill droplets: a crown thrown outward and up."""
    out = []
    for i in range(n):
        a = (i / n) * math.tau + 0.37 * seed
        sp = 1.1 + 0.5 * ((i * 7 + seed) % 5) / 4
        out.append((math.cos(a) * sp, math.sin(a) * sp, 1.4 + 0.4 * ((i * 3 + seed) % 4) / 3))
    return out
