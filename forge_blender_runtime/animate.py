"""Bake the pure-Python animation model (``motion``, ``face``) into Blender F-curves, one key per frame.

Blender 5 removed ``Action.fcurves``; keys are written through ``Action.fcurve_ensure_for_datablock`` (which
creates the layered-action slot, layer and strip as needed) and ``keyframe_points.foreach_set`` — two
orders of magnitude faster than ``keyframe_insert`` per frame, which matters at 24 fps x 20 bones.
"""

from __future__ import annotations

import math

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

from forge_blender_runtime import face, footlock, motion
from forge_blender_runtime.characters import CharacterRig, rest_matrices


class Baker:
    """Collects per-frame samples per (datablock, path, index) and writes them in one go."""

    def __init__(self) -> None:
        self._tracks: dict[tuple[int, str, int], tuple[bpy.types.ID, list[float], list[float]]] = {}
        self._stepped: set[tuple[int, str, int]] = set()

    def step(self, id_data: bpy.types.ID, path: str, index: int, frame: float, value: float) -> None:
        """A key that holds until the next one, with no in-between: motion blur's sub-frames never see a blend."""
        self.add(id_data, path, index, frame, value)
        self._stepped.add((id_data.as_pointer(), path, index))

    def add(self, id_data: bpy.types.ID, path: str, index: int, frame: float, value: float) -> None:
        key = (id_data.as_pointer(), path, index)
        if key not in self._tracks:
            self._tracks[key] = (id_data, [], [])
        _, frames, values = self._tracks[key]
        frames.append(frame)
        values.append(value)

    def vector(self, id_data: bpy.types.ID, path: str, frame: float, values) -> None:
        for i, v in enumerate(values):
            self.add(id_data, path, i, frame, float(v))

    def write(self) -> None:
        for key, id_data, path, index, frames, values in ((k, v[0], k[1], k[2], v[1], v[2])
                                                          for k, v in self._tracks.items()):
            ad = id_data.animation_data or id_data.animation_data_create()
            if ad.action is None:
                ad.action = bpy.data.actions.new(f"{id_data.name}_action")
            fc = ad.action.fcurve_ensure_for_datablock(id_data, path, index=index)
            kp = fc.keyframe_points
            kp.add(len(frames))
            kp.foreach_set("co", [x for pair in zip(frames, values, strict=True) for x in pair])
            if key in self._stepped:
                kp.foreach_set("interpolation", [0] * len(frames))  # CONSTANT
            fc.update()
        self._tracks.clear()
        self._stepped.clear()


def acting_takes(beats) -> list[bool]:
    """Which beats are takes (``acting.takes``)."""
    from forge_blender_runtime import acting

    return [b.get("speed") == "take" for b in acting.takes([dict(b) for b in beats or []])]


def _local_rotation(rest: Matrix, euler_deg) -> Quaternion:
    """Armature-axis rotation about the joint -> the bone's local pose rotation (conjugation by its rest)."""
    q = Euler([math.radians(a) for a in euler_deg], "XYZ").to_matrix()
    return (rest.inverted() @ q @ rest).to_quaternion()


def _local_vector(rest: Matrix, v) -> Vector:
    return rest.inverted() @ Vector(v)


def _local_scale(rest: Matrix, world_scale) -> Vector:
    m = rest.inverted() @ Matrix.Diagonal(Vector(world_scale)) @ rest
    return Vector((abs(m[0][0]), abs(m[1][1]), abs(m[2][2])))


def bake_character(baker: Baker, rig: CharacterRig, actor: motion.Actor, *, frames: int, fps: float,
                   lines: list[dict], emotion: str, frame_start: int = 1, poses: list | None = None) -> None:
    rests = rest_matrices(rig)
    arm = rig.armature
    _, (brow_raise, brow_tilt) = face.emotion_targets(emotion)
    previous: dict[str, Quaternion] = {}
    toon = hasattr(rig, "face_tree")
    if rig.kind == "robot":
        brow_raise *= 0.6
    if poses is None:  # the same track the foot-slide QC measures (and the story objects follow)
        poses = footlock.track(actor, fps=fps, frames=frames)
    # blinks with a person's rhythm: faster while talking, and one with every big swing of the head and eyes
    blinks = motion.blink_times(actor.seed, actor.duration + 1, speaking=actor.speaking,
                                shifts=motion.gaze_shifts(poses, fps))
    for i in range(frames):
        t = i / fps
        f = frame_start + i
        pose = poses[i]
        baker.vector(arm, "location", f, pose.location)
        if toon:
            baker.vector(arm, "scale", f, (actor.scale * pose.squash[0], actor.scale * pose.squash[1],
                                           actor.scale * pose.squash[2]))
        baker.vector(arm, "rotation_euler", f, (math.radians(pose.pitch), 0.0, math.radians(pose.yaw)))
        baker.vector(arm, 'pose.bones["hips"].location', f, _local_vector(rests["hips"], pose.hips_offset))
        speaking = any(ln["start"] <= t <= ln["end"] for ln in lines)
        joints = dict(pose.joints)
        if toon:  # the fingers: closed on what the hand holds (``contactplan``), else the hand shape's own pose
            from forge_blender_runtime import hands

            for n, side in enumerate(("L", "R")):
                values = pose.fingers[n] if pose.fingers else hands.POSES.get(pose.hands[n], hands.POSES["relax"]).values()
                joints.update(hands.joint_eulers(side, values))
        lift = brow_raise + (0.004 * max(0.0, math.sin(t * 5.1 + actor.seed)) if speaking else 0.0)
        for side, sign in (("L", 1.0), ("R", -1.0)):
            x, y, z = joints.get(f"brow.{side}", (0.0, 0.0, 0.0))
            joints[f"brow.{side}"] = (x, y + sign * brow_tilt, z)
            baker.vector(arm, f'pose.bones["brow.{side}"].location', f,
                         _local_vector(rests[f"brow.{side}"], (0.0, 0.0, lift)))
            lid = motion.eyelid_open(t, blinks)
            baker.vector(arm, f'pose.bones["eye.{side}"].scale', f,
                         _local_scale(rests[f"eye.{side}"], (1.0, 1.0, lid)))
        for name, euler in joints.items():
            if name not in rests:
                continue
            q = _local_rotation(rests[name], euler)
            prev = previous.get(name)
            if prev is not None and prev.dot(q) < 0:  # keep the quaternion hemisphere: no 360° flips
                q.negate()
            previous[name] = q
            baker.vector(arm, f'pose.bones["{name}"].rotation_quaternion', f, q)
    if toon:  # the painted face is the only face: the hidden lip-sync mesh needs no keys
        from forge_blender_runtime import toonface
        from forge_blender_runtime.toon import bake_face

        angles = [(p.joints.get("eye.L", (0.0, 0.0, 0.0))[2], p.joints.get("eye.L", (0.0, 0.0, 0.0))[0]) for p in poses]
        glances = motion.glance_times(actor.seed, frames / fps, speaking=actor.speaking)
        bake_face(baker, rig, toonface.frames_track(frames, fps, emotion=emotion, beats=actor.acting, lines=lines,
                                                    blinks=blinks, eye_angles=angles, seed=actor.seed, glances=glances),
                  frame_start, fps)
        from forge_blender_runtime import facemass

        if any(acting_takes(actor.acting)):  # the head's own squash and stretch in a take: the eye-pop
            for i in range(frames):
                s = facemass.head_take(i / fps, actor.acting)
                w = 1.0 / math.sqrt(s)
                baker.vector(arm, 'pose.bones["head"].scale', frame_start + i, _local_scale(rests["head"], (w, w, s)))
        return
    keys = rig.mouth.data.shape_keys
    track = face.mouth_track(frames, fps, lines, emotion, actor.seed)
    for shape, values in track.items():
        for i, v in enumerate(values):
            baker.add(keys, f'key_blocks["{shape}"].value', 0, frame_start + i, v)


def pose_static(rig: CharacterRig, actor: motion.Actor, t: float, emotion: str) -> None:
    """Set a single pose directly (no keys) — concept sheets, turnarounds, expression sheets."""
    rests = rest_matrices(rig)
    pose = motion.pose_at(actor, t)
    rig.armature.location = pose.location
    rig.armature.rotation_euler = (0.0, 0.0, math.radians(pose.yaw))
    pbs = rig.armature.pose.bones
    for pb in pbs:  # a pose names only the joints it moves: nothing may linger from the previous still
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
    pbs["hips"].location = _local_vector(rests["hips"], pose.hips_offset)
    base, (brow_raise, brow_tilt) = face.emotion_targets(emotion)
    joints = dict(pose.joints)
    for side, sign in (("L", 1.0), ("R", -1.0)):
        x, y, z = joints.get(f"brow.{side}", (0.0, 0.0, 0.0))
        joints[f"brow.{side}"] = (x, y + sign * brow_tilt, z)
        pbs[f"brow.{side}"].location = _local_vector(rests[f"brow.{side}"], (0.0, 0.0, brow_raise))
    for name, euler in joints.items():
        if name in pbs:
            pbs[name].rotation_quaternion = _local_rotation(rests[name], euler)
    for shape in face.SHAPES:
        rig.mouth.data.shape_keys.key_blocks[shape].value = base.get(shape, 0.0)
    if hasattr(rig, "face_tree"):
        from forge_blender_runtime.toon import set_static_face

        set_static_face(rig, emotion)
