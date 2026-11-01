"""Drive a kit character (65-bone UE rig, ``kit.py``) from our skeleton's poses, frame by frame.

Everything the motion stack computes — clips, blocking, foot lock, business, gaze — is a pose of OUR 21-bone skeleton
(``rig.KIT_SKELETON`` proportions in the kit profile). The kit body follows it here:

* a mapped kit bone takes our bone's accumulated rotation *from rest* (``kinematics.Posed.w``), applied to the kit
  bone's rest after a one-off swing that aligns the two rests (the kit stands in a T-pose, ours hangs its arms);
* our one spine bone is spread over spine_01..03 (a third of its bend each), so the back curves instead of hinging;
* clavicles, balls and leaf bones keep their rest relative to the parent; fingers hold a pose sampled from a native
  clip (the kit's own animation of those very bones), so hands are relaxed, not splayed in the T-pose;
* the pelvis is placed where our hips are, and the kit armature is scaled so its hips stand at our hip height — both
  legs then end where the foot lock planted ours (same proportions, same pose).

The output is ordinary keys (quaternions on the kit bones, one location on the pelvis) through the shared ``Baker``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import bpy
from mathutils import Matrix, Quaternion, Vector

from forge_blender_runtime import kinematics as k

MAP = {"hips": "pelvis", "neck": "neck_01", "head": "Head",
       "upper_arm.L": "upperarm_l", "forearm.L": "lowerarm_l", "hand.L": "hand_l",
       "upper_arm.R": "upperarm_r", "forearm.R": "lowerarm_r", "hand.R": "hand_r",
       "thigh.L": "thigh_l", "shin.L": "calf_l", "foot.L": "foot_l",
       "thigh.R": "thigh_r", "shin.R": "calf_r", "foot.R": "foot_r"}
SPINE = ("spine_01", "spine_02", "spine_03")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def _m3(rows: Sequence[Sequence[float]]) -> Matrix:
    return Matrix([list(r) for r in rows])


@dataclass
class KitDriver:
    armature: bpy.types.Object
    rest: dict[str, Matrix]                 # armature-space rest rotation of every kit bone
    parent: dict[str, str | None]
    order: list[str]
    swing: dict[str, Matrix]                # kit rest direction -> our rest direction, per driven bone
    ours: dict[str, str]                    # kit bone -> our bone (spine bones -> "spine")
    pelvis_head: Vector
    basis: dict[str, Quaternion] = field(default_factory=dict)  # fixed local poses (fingers)
    ratio: float = 1.0                      # kit armature scale that puts its hips at our hip height


def _our_dir(bone: str) -> Vector:
    return Vector(k.unit(k.sub(k.REST_TAIL[bone], k.REST_HEAD[bone])))


def prepare(kit_armature: bpy.types.Object, finger_pose: Mapping[str, Quaternion] | None = None) -> KitDriver:
    bones = kit_armature.data.bones
    rest = {b.name: b.matrix_local.to_3x3() for b in bones}
    parent = {b.name: (b.parent.name if b.parent else None) for b in bones}
    order: list[str] = []
    stack = [b for b in bones if b.parent is None]
    while stack:  # parents before children
        b = stack.pop(0)
        order.append(b.name)
        stack.extend(b.children)
    ours = {kb: ob for ob, kb in MAP.items() if kb in rest}
    ours.update({s: "spine" for s in SPINE if s in rest})
    swing = {}
    for kb, ob in ours.items():
        kit_dir = (rest[kb] @ Vector((0.0, 1.0, 0.0))).normalized()
        swing[kb] = kit_dir.rotation_difference(_our_dir(ob)).to_matrix()
    pelvis = bones["pelvis"]
    ratio = k.REST_HEAD["hips"][2] / max(1e-6, pelvis.head_local.z)
    basis = {n: q for n, q in (finger_pose or {}).items() if n in rest}
    return KitDriver(kit_armature, rest, parent, order, swing, ours, pelvis.head_local.copy(), basis, ratio)


def finger_pose_from(action: bpy.types.Action, frame: float, armature: bpy.types.Object) -> dict[str, Quaternion]:
    """Local finger rotations of a native clip at *frame* (the kit's own animation of its own finger bones)."""
    ad = armature.animation_data or armature.animation_data_create()
    old = ad.action
    ad.action = action
    if action.slots and hasattr(ad, "action_slot"):
        ad.action_slot = action.slots[0]
    bpy.context.scene.frame_set(int(frame))
    out = {pb.name: pb.rotation_quaternion.copy() for pb in armature.pose.bones
           if any(pb.name.startswith(f) for f in FINGERS)}
    ad.action = old
    for pb in armature.pose.bones:
        pb.rotation_quaternion = Quaternion()
        pb.location = Vector()
    return out


def bake(baker: Any, drv: KitDriver, poses: Sequence[Any], *, frame_start: int = 1) -> None:
    """Key the kit armature from our per-frame poses (``motion.Pose``: joints in armature axes + hips offset)."""
    arm = drv.armature
    pbs = arm.pose.bones
    for name, q in drv.basis.items():  # fingers: a constant hand pose
        pbs[name].rotation_mode = "QUATERNION"
        pbs[name].rotation_quaternion = q
    for pb in pbs:
        pb.rotation_mode = "QUATERNION"
    previous: dict[str, Quaternion] = {}
    inv_rest = {n: r.inverted() for n, r in drv.rest.items()}
    for i, pose in enumerate(poses):
        f = frame_start + i
        posed = k.Posed(pose.joints, tuple(pose.hips_offset))
        delta = {b: _m3(w) for b, w in posed.w.items()}
        hips = delta["hips"]
        spine_q = (hips.inverted() @ delta["spine"]).to_quaternion()
        A: dict[str, Matrix] = {}
        for name in drv.order:
            par = drv.parent[name]
            ob = drv.ours.get(name)
            if ob is None:
                local = drv.basis[name].to_matrix() if name in drv.basis else Matrix.Identity(3)
                A[name] = drv.rest[name] @ local if par is None else A[par] @ inv_rest[par] @ drv.rest[name] @ local
                continue
            if name in SPINE:  # a third, two thirds, all of our spine's bend
                frac = (SPINE.index(name) + 1) / len(SPINE)
                d = hips @ Quaternion().slerp(spine_q, frac).to_matrix()
            else:
                d = delta[ob]
            A[name] = d @ drv.swing[name] @ drv.rest[name]
            base = drv.rest[name] if par is None else inv_rest[name] @ drv.rest[par] @ A[par].inverted() @ A[name]
            q = (base if par is not None else Matrix.Identity(3)).to_quaternion()
            if par is None:
                q = (inv_rest[name] @ A[name]).to_quaternion()
            prev = previous.get(name)
            if prev is not None and prev.dot(q) < 0:
                q.negate()
            previous[name] = q
            baker.vector(arm, f'pose.bones["{name}"].rotation_quaternion', f, q)
        # move the pelvis by OUR hips' displacement from rest: the kit keeps its own pelvis-to-thigh geometry, whose
        # thigh heads are where ours are (rig.KIT_SKELETON copies them)
        moved = Vector(k.sub(posed.head["hips"], k.REST_HEAD["hips"])) / drv.ratio
        loc = inv_rest["pelvis"] @ moved
        baker.vector(arm, 'pose.bones["pelvis"].location', f, loc)


def bake_face(baker: Any, kit_rig: Any, *, frames: int, fps: float, lines: list[dict], emotion: str, seed: int,
              duration: float, frame_start: int = 1) -> None:
    """The same lip-sync, emotion and blink tracks the toy face plays, on the kit face's shape keys."""
    from forge_blender_runtime import face, motion

    parts = getattr(kit_rig, "face", None)
    if not parts:
        return
    body = parts["body"].data.shape_keys
    inside = parts["mouth"].data.shape_keys if parts.get("mouth") is not None else None
    for shape, values in face.mouth_track(frames, fps, lines, emotion, seed).items():
        for keys in (body, inside):
            if keys is not None and shape in keys.key_blocks:
                for i, v in enumerate(values):
                    baker.add(keys, f'key_blocks["{shape}"].value', 0, frame_start + i, v)
    _, (raise_m, tilt_deg) = face.emotion_targets(emotion)
    blinks = motion.blink_times(seed, duration + 1)
    for i in range(frames):
        t = i / fps
        f = frame_start + i
        speaking = any(ln["start"] <= t <= ln["end"] for ln in lines)
        lift = raise_m / 0.02 + (0.25 * max(0.0, math.sin(t * 5.1 + seed)) if speaking else 0.0)
        for b in parts["brows"]:
            keys = b.data.shape_keys
            baker.add(keys, 'key_blocks["brow_up"].value', 0, f, max(-1.0, min(1.5, lift)))
            baker.add(keys, 'key_blocks["brow_in_up"].value', 0, f, max(-1.5, min(1.5, tilt_deg / 13.0)))
        if parts["eyes"] is not None:
            baker.add(parts["eyes"].data.shape_keys, 'key_blocks["blink"].value', 0, f,
                      1.0 - motion.eyelid_open(t, blinks))


__all__ = ["KitDriver", "bake", "bake_face", "finger_pose_from", "prepare"]
