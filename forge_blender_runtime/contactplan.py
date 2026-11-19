"""A shot's finished motion (pure Python): the same answer inside Blender and in the check that runs before any render.

Hands may aim at props, and props may hang from hands, so the two are solved in turn: gags from the raw motion give the
anchors, the contact layer solves against them, and the gags are planned once more from what the hands really do.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from forge_blender_runtime import footlock, gagplan, touch
from forge_blender_runtime.cast import make_actor, scales_of
from forge_blender_runtime.motion import Pose


def planners(poses: Mapping[str, Any], bodies: Mapping[str, touch.Body], fps: float) -> dict[str, Any]:
    """The questions a gag asks about the people on stage, answered from *poses*."""

    def pose_at(who: str, t: float) -> Pose | None:
        seq = poses.get(who)
        return seq[min(len(seq) - 1, max(0, int(round(t * fps))))] if seq else None

    known: dict[tuple, gagplan.Vec] = {}  # a string asks where the hand is hundreds of times a frame: the answer is one per frame

    def remembered(kind: str, who: str, side: str, t: float, make) -> gagplan.Vec:
        key = (kind, who, side, int(round(t * fps)))
        if key not in known:
            known[key] = make()
        return known[key]

    def head_of(who: str, t: float) -> gagplan.Vec:
        pose = pose_at(who, t)
        if pose is None:
            return (0.0, 0.0, 1.0)
        from forge_blender_runtime import kinematics as k

        posed = k.Posed(pose.joints, pose.hips_offset)
        tail = k.add(posed.head["head"], k.apply(posed.w["head"], k.sub(k.REST_TAIL["head"], k.REST_HEAD["head"])))
        return touch.to_world(pose, tail, bodies[who].scale if who in bodies else 1.0)

    def yaw_of(who: str, t: float) -> float:
        pose = pose_at(who, t)
        return float(pose.yaw) if pose else 0.0

    def palm_of(who: str, side: str, t: float, half: float = 0.0) -> gagplan.Vec:
        """The middle of a hand; with *half* (a held thing's half size), where that thing's centre sits in the fist, against
        the palm, so the fingers close over it instead of vanishing inside it."""
        pose = pose_at(who, t)
        if pose is None or who not in bodies:
            return (0.0, 0.0, 1.0)
        if half > 0 and side in ("L", "R"):
            from forge_blender_runtime import business

            return remembered(f"grip{half:.3f}", who, side, t, lambda: business.grip_world(pose, side, bodies[who].scale, half))
        return remembered("palm", who, side, t, lambda: touch.palm_world(pose, side, bodies[who].scale))

    def face_of(who: str, t: float) -> gagplan.Vec:
        pose = pose_at(who, t)
        if pose is None or who not in bodies:
            return (0.0, 0.0, 1.0)
        return remembered("face", who, "", t, lambda: touch.head_world(pose, bodies[who]))

    def bone_point(who: str, bone: str, rest: gagplan.Vec, t: float) -> gagplan.Vec:
        pose = pose_at(who, t)
        if pose is None or who not in bodies:
            return (0.0, 0.0, 1.0)

        def make() -> gagplan.Vec:
            from forge_blender_runtime import kinematics as k

            return touch.to_world(pose, k.Posed(pose.joints, pose.hips_offset).point(bone, rest), bodies[who].scale)

        return remembered(f"bone:{rest}", who, bone, t, make)

    return {"head_of": head_of, "yaw_of": yaw_of, "palm_of": palm_of, "face_of": face_of, "bone_point": bone_point}


def touch_plan(spec: Mapping[str, Any], fps: float, frames: int) -> tuple[dict[str, list[Pose]], touch.ContactReport]:
    """Every actor's finished poses for one shot, and what the contact layer had to do."""
    actors = {}
    raw: dict[str, list[Pose]] = {}
    for a in spec.get("actors", []):
        actor = make_actor(dict(spec), a, duration=frames / fps)
        actors[a["character"]] = actor
        raw[a["character"]] = footlock.track(actor, fps=fps, frames=frames)
    bodies = {c: touch.body_of(spec["characters"][c]) for c in actors}
    scales = scales_of(dict(spec))
    bodies = {c: touch.Body(scale=scales.get(c, b.scale), head_center=b.head_center, head_r=b.head_r, hair=b.hair, torso_r=b.torso_r)
              for c, b in bodies.items()}
    keys = (spec.get("camera") or {}).get("keys") or []

    def camera_at(f: int) -> touch.Vec:
        t = f / fps
        best = keys[0] if keys else {"pos": (0.0, -4.0, 1.2)}
        for key in keys:
            if float(key.get("t", 0.0)) <= t:
                best = key
        return tuple(best["pos"])  # type: ignore[return-value]

    gags = list(spec.get("gags") or [])
    poses: dict[str, list[Pose]] = raw
    report = touch.ContactReport()
    for _ in range(2 if gags else 1):
        _pieces, anchors = gagplan.plan_all(gags, frames=frames, fps=fps, **planners(poses, bodies, fps))

        def anchor_of(name: str, f: int, table: Mapping[str, Any] = anchors) -> touch.Vec | None:
            track = table.get(name)
            return track[min(f, len(track) - 1)] if track else None

        poses, report = touch.solve_shot(actors, raw, bodies, fps=fps, anchor_of=anchor_of, camera_at=camera_at)
    return poses, report


__all__ = ["planners", "touch_plan"]
