"""Retarget motion from another humanoid onto the canonical skeleton (pure Python).

Input: per frame, for the source bones a mapping uses, the bone's head, tail and accumulated rotation in the
source's armature space (Z up, facing -Y — Blender's convention; the ingest job and the video tracker both
deliver that). Output: a *clip* in the format the renderer plays (``animationforge.clip/1``).

Two ways to drive a bone, chosen per bone by the mapping:

* ``rot`` — copy the source bone's rotation *relative to its rest* ("the chest leaned 10° and turned 20°").
  Right for the torso and head, whose rest orientation is the same in every upright humanoid.
* ``dir`` — point the bone the way the source segment points ("the forearm points forward-down"). Right for
  limbs, because rest poses differ (Quaternius rests in a T-pose, ours hangs its arms) and so do proportions.
  The swing is applied on top of the parent's rotation, so a limb never flips its roll between frames.
  Our foot is one rigid piece; the source's bends at the ball. Our foot therefore points from the ankle to the
  source's *toe tip*: aimed at the ball instead, it pokes through the floor whenever the source rolls onto its
  toes, and the tip drags along the ground at the start of every swing (measured: 1 m/s for 4 frames a step).
* ``frame`` — like ``rot`` but the rotation is built from three points (used for video tracking, which gives
  positions but no bone rotations).

Then the **ground lock**: limb lengths differ between rigs, so after retargeting the hips are raised or
lowered every frame so that the lowest point of our feet is exactly as high above the floor as the source's
(scaled). Without it, retargeted feet float or sink — the commonest retargeting artefact.

Finally, for locomotion loops, the **travel speed** is measured: the speed at which the planted foot moves
backwards relative to the body. Moving the character forward at exactly that speed is what makes a planted
foot stand still on the floor (no "moonwalking").
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime import kinematics as k
from forge_blender_runtime.rig import BONES

CLIP_FORMAT = "animationforge.clip/1"
# Bones a clip animates. Root (placement), eyes and brows (face, gaze) are always procedural.
CLIP_JOINTS = [b for b in BONES if b not in ("root", "eye.L", "eye.R", "brow.L", "brow.R")]

SourceBone = Mapping[str, Any]          # {"head": Vec, "tail": Vec, "R": Mat}
SourceFrame = Mapping[str, SourceBone]  # bone name -> bone


def _quaternius(names: Mapping[str, str], sides: tuple[str, str]) -> dict[str, Any]:
    """Mapping for a Quaternius rig whose bone names follow *names* (``{s}`` = that rig's side letter)."""
    bones: dict[str, tuple] = {
        "hips": ("rot", names["hips"]), "spine": ("rot", names["chest"]),
        "neck": ("rot", names["neck"]), "head": ("rot", names["head"]),
    }
    feet = {}
    for ours, theirs in zip(("L", "R"), sides, strict=True):
        n = {part: pattern.format(s=theirs) for part, pattern in names.items()}
        bones.update({
            f"upper_arm.{ours}": ("dir", n["upper_arm"], n["forearm"]),
            f"forearm.{ours}": ("dir", n["forearm"], n["hand"]),
            f"hand.{ours}": ("dir", n["hand"], n["hand"] + ":tail"),
            f"thigh.{ours}": ("dir", n["thigh"], n["shin"]),
            f"shin.{ours}": ("dir", n["shin"], n["foot"]),
            f"foot.{ours}": ("dir", n["foot"], n["toe_tip"]),
        })
        feet[ours] = (n["foot"], n["toe"], n["toe_tip"])
    return {"bones": bones, "pelvis": names["hips"], "feet": feet}


# Quaternius Universal Animation Library (Rigify DEF- names) and UAL 2 (Unreal-mannequin names). Same rest
# geometry; verified by importing both packs into Blender 5.2 (PROVIDER_VERIFICATION.md, Phase 4).
QUATERNIUS_UAL1 = _quaternius({
    "hips": "DEF-hips", "chest": "DEF-spine.003", "neck": "DEF-neck", "head": "DEF-head",
    "upper_arm": "DEF-upper_arm.{s}", "forearm": "DEF-forearm.{s}", "hand": "DEF-hand.{s}",
    "thigh": "DEF-thigh.{s}", "shin": "DEF-shin.{s}", "foot": "DEF-foot.{s}", "toe": "DEF-toe.{s}",
    "toe_tip": "DEF-toe.{s}:tail",
}, ("L", "R"))
QUATERNIUS_UAL2 = _quaternius({
    "hips": "pelvis", "chest": "spine_03", "neck": "neck_01", "head": "Head",
    "upper_arm": "upperarm_{s}", "forearm": "lowerarm_{s}", "hand": "hand_{s}",
    "thigh": "thigh_{s}", "shin": "calf_{s}", "foot": "foot_{s}", "toe": "ball_{s}",
    "toe_tip": "ball_leaf_{s}:tail",
}, ("l", "r"))
RIGS: dict[str, dict[str, Any]] = {"quaternius-ual1": QUATERNIUS_UAL1, "quaternius-ual2": QUATERNIUS_UAL2}


def source_bones(rig: Mapping[str, Any]) -> list[str]:
    """Every source bone the ingest job must sample for *rig*."""
    names = {rig["pelvis"]}
    for spec in rig["bones"].values():
        for ref in spec[1:]:
            names.add(ref.split(":")[0])
    for refs in rig["feet"].values():
        names.update(r.split(":")[0] for r in refs)
    return sorted(names)


def _point(frame: SourceFrame, ref: str) -> k.Vec:
    name, _, end = ref.partition(":")
    return tuple(frame[name]["tail" if end == "tail" else "head"])  # type: ignore[return-value]


def _rest_dir(bone: str) -> k.Vec:
    return k.sub(k.REST_TAIL[bone], k.REST_HEAD[bone])


def retarget_pose(rest: SourceFrame, pose: SourceFrame, rig: Mapping[str, Any],
                  previous: Mapping[str, k.Vec] | None = None) -> tuple[dict[str, k.Vec], dict[str, k.Mat]]:
    """One frame -> (joint Euler angles in degrees, accumulated rotations) for every bone in CLIP_JOINTS."""
    w: dict[str, k.Mat] = {"root": k.IDENTITY}
    joints: dict[str, k.Vec] = {}
    for bone in CLIP_JOINTS:
        parent = k.PARENT[bone] or "root"
        wp = w.get(parent, k.IDENTITY)
        spec = rig["bones"].get(bone)
        if spec is None:
            wb = wp
        elif spec[0] == "rot":
            src = spec[1]
            wb = k.mul(tuple(map(tuple, pose[src]["R"])), k.transpose(tuple(map(tuple, rest[src]["R"]))))  # type: ignore[arg-type]
        elif spec[0] == "frame":
            wb = k.mul(_frame_of(pose, spec[1]), k.transpose(_frame_of(rest, spec[1])))
        else:  # "dir"
            a, b = _point(pose, spec[1]), _point(pose, spec[2])
            target = k.sub(b, a)
            current = k.apply(wp, _rest_dir(bone))
            wb = k.mul(k.rotation_between(current, target), wp) if k.norm(target) > 1e-9 else wp
        w[bone] = wb
        q = k.mul(k.transpose(wp), wb)
        joints[bone] = k.matrix_to_euler(q, near=(previous or {}).get(bone, (0.0, 0.0, 0.0)))
    return joints, w


def _frame_of(frame: SourceFrame, spec: Mapping[str, Sequence[str]]) -> k.Mat:
    """Rotation from three landmarks: ``x`` = from -> to of the first pair, ``up`` = from -> to of the second."""
    x = k.sub(_point(frame, spec["x"][1]), _point(frame, spec["x"][0]))
    up = k.sub(_point(frame, spec["up"][1]), _point(frame, spec["up"][0]))
    return k.frame(x, up)


def _source_floor(frame: SourceFrame, rest: SourceFrame, rig: Mapping[str, Any]) -> float:
    """Height of the source's lowest foot point above where that point sits in the rest pose."""
    out = []
    for ankle, *toes in rig["feet"].values():
        out.append(frame[ankle]["head"][2] - rest[ankle]["head"][2])  # the heel is under the ankle
        for ref in toes:
            out.append(_point(frame, ref)[2] - _point(rest, ref)[2])
    return min(out)


def sample_frames(start: float, end: float, *, loop: bool) -> list[float]:
    """Sample positions covering an action evenly at about one per frame.

    A loop's last key equals its first, so a loop is sampled over ``[start, end)`` — and its length need not be
    a whole number of frames (Quaternius' jog loop is 22.4): sampling whole frames would give the loop the wrong
    period and a pop where it wraps. A one-shot is sampled over ``[start, end]`` inclusive."""
    span = end - start
    if span <= 0:
        return [start]
    n = max(2, round(span))
    if loop:
        return [start + span * i / n for i in range(n)]
    return [start + span * i / n for i in range(n + 1)]


def retarget_clip(rest: SourceFrame, frames: Sequence[SourceFrame], rig: Mapping[str, Any], *, fps: float,
                  loop: bool, travel: bool = False, ground: str = "source") -> dict[str, Any]:
    """Retarget a whole clip, sampled as ``sample_frames`` describes (a loop has no duplicated end frame)."""
    pelvis = rig["pelvis"]
    ratio = k.REST_HEAD["hips"][2] / rest[pelvis]["head"][2]  # our hip height / theirs
    rot: list[list[float]] = []
    hips: list[k.Vec] = []
    previous: dict[str, k.Vec] = {}
    for fr in frames:
        joints, _ = retarget_pose(rest, fr, rig, previous)
        previous = joints
        offset = k.scale(k.sub(tuple(fr[pelvis]["head"]), tuple(rest[pelvis]["head"])), ratio)  # type: ignore[arg-type]
        posed = k.Posed(joints, offset)
        # ground lock. The source floor is estimated from ankle/toe points relative to their rest heights, which
        # can read a few cm below zero while a foot rolls; a real foot is never under the floor, so clamp at 0
        # (unclamped, the retargeted walk sank 5.7 cm into the floor every step).
        source_floor = max(0.0, _source_floor(fr, rest, rig)) if ground == "source" else 0.0
        # ground="plant": the source has no floor (video tracking gives positions relative to the hips), so the
        # lowest foot is put on the floor every frame — in-place motion without jumps
        lift = ratio * source_floor - posed.lowest_contact()
        hips.append((offset[0], offset[1], offset[2] + lift))
        rot.append([round(v, 2) for b in CLIP_JOINTS for v in joints[b]])
    clip = {
        "format": CLIP_FORMAT, "fps": fps, "loop": loop, "frames": len(rot), "joints": CLIP_JOINTS,
        "rot": rot, "hips": [[round(v, 4) for v in h] for h in hips],
    }
    clip["travel_speed"] = round(measure_travel_speed(clip), 4) if travel else 0.0
    return clip


def clip_pose(clip: Mapping[str, Any], i: int) -> tuple[dict[str, k.Vec], k.Vec]:
    names = clip["joints"]
    row = clip["rot"][i]
    return ({n: (row[3 * j], row[3 * j + 1], row[3 * j + 2]) for j, n in enumerate(names)},
            tuple(clip["hips"][i]))  # type: ignore[return-value]


def contact_track(clip: Mapping[str, Any]) -> list[dict[str, dict[str, k.Vec]]]:
    """Per frame, the contact points of both feet (armature space, the character standing at the origin)."""
    return [k.Posed(*clip_pose(clip, i)).contacts() for i in range(clip["frames"])]


def measure_travel_speed(clip: Mapping[str, Any], contact_height: float = 0.025) -> float:
    """Forward speed (armature units/s) at which a planted foot of this in-place loop stays still on the floor.

    A foot point is *planted* while it is within *contact_height* of the floor; its backward velocity relative
    to the body is what the body must move forward to cancel. The median over all planted samples ignores the
    moments a foot is just touching down or peeling off."""
    return travel_speed_of(contact_track(clip), clip["fps"], loop=bool(clip.get("loop")),
                           contact_height=contact_height)


def travel_speed_of(track: Sequence[Mapping[str, Mapping[str, k.Vec]]], fps: float, *, loop: bool,
                    contact_height: float = 0.025) -> float:
    n = len(track)
    speeds = []
    for i in range(n):
        j = (i + 1) % n if loop else min(i + 1, n - 1)
        if j == i:
            continue
        for foot in ("foot.L", "foot.R"):
            for pt in ("heel", "toe"):
                a, b = track[i][foot][pt], track[j][foot][pt]
                if a[2] < contact_height and b[2] < contact_height:
                    speeds.append((b[1] - a[1]) * fps)  # +Y = backwards for a character facing -Y
    return max(0.0, statistics.median(speeds)) if speeds else 0.0
