"""A shot's finished motion (pure Python): the same answer inside Blender and in the check that runs before any render.

Hands may aim at props, and props may hang from hands, so the two are solved in turn: gags from the raw motion give the
anchors, the contact layer solves against them, and the gags are planned once more from what the hands really do.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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

    def palm_of(who: str, side: str, t: float, half: float = 0.0, shape: str = "") -> gagplan.Vec:
        """The middle of a hand; with *half* (a held thing's half size) and its *shape*, where that thing's centre sits in
        the hand, against the palm, so the fingers close over it instead of vanishing inside it."""
        pose = pose_at(who, t)
        if pose is None or who not in bodies:
            return (0.0, 0.0, 1.0)
        if half > 0 and side in ("L", "R"):
            from forge_blender_runtime import business

            return remembered(f"grip{half:.3f}{shape}", who, side, t,
                              lambda: business.grip_world(pose, side, bodies[who].scale, half, shape))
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
    import dataclasses

    # replace only the scale: rebuilding the body field by field once dropped its hips and skirt (2026-11-24)
    bodies = {c: dataclasses.replace(b, scale=scales.get(c, b.scale)) for c, b in bodies.items()}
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
    from forge_blender_runtime.rig import PROFILE

    held = held_things(gags, bodies, frames=frames, fps=fps) if PROFILE == "toon" else {}
    for _ in range(2 if gags else 1):
        _pieces, anchors = gagplan.plan_all(gags, frames=frames, fps=fps, **planners(poses, bodies, fps))

        def anchor_of(name: str, f: int, table: Mapping[str, Any] = anchors) -> touch.Vec | None:
            track = table.get(name)
            return track[min(f, len(track) - 1)] if track else None

        poses, report = touch.solve_shot(actors, raw, bodies, fps=fps, anchor_of=anchor_of, camera_at=camera_at, held=held)
    if PROFILE == "toon":
        poses = close_fingers(gags, poses, bodies, fps=fps, frames=frames,
                              hand_times={c: hand_times(a.acting, frames, fps) for c, a in actors.items()})
    return poses, report


def hand_times(beats: Sequence[Mapping[str, Any]], frames: int, fps: float) -> dict[str, list[float]]:
    """How long each hand takes to change shape on each frame: a beat's ``"hand_time"`` (seconds, or ``{"L": s, "R": s}``)
    holds from its time on; otherwise ``hands.RAMP``. A slow hand is how a fist opens "finger by finger" (E5)."""
    from forge_blender_runtime import hands

    out = {"L": [hands.RAMP] * frames, "R": [hands.RAMP] * frames}
    for b in sorted((b for b in beats if b.get("hand_time") is not None), key=lambda b: float(b.get("t", 0.0))):
        value = b["hand_time"]
        per = value if isinstance(value, Mapping) else {"L": value, "R": value}
        start = max(0, int(round(float(b.get("t", 0.0)) * fps)))
        for side, seconds in per.items():
            if side in out:
                for f in range(start, frames):
                    out[side][f] = max(0.03, float(seconds))
    return out


ARRIVING = 0.25  # s: a prop this close to landing in a hand already has the fingers closing on it


def held_by(gag: Mapping[str, Any], frames: int, fps: float) -> list[tuple[str, str] | None]:
    """Who holds a gag prop, and in which hand, on each frame: from its keys' ``"on"`` and ``"hand"`` (L or R). A prop on its
    way into a hand counts from ``ARRIVING`` seconds before it lands."""
    keys = sorted((x for x in gag.get("keys") or [] if isinstance(x, Mapping)), key=lambda x: float(x.get("t", 0)))
    if not keys:
        return [None] * frames
    resolved = gagplan._key_frames(gag, keys)
    times = [float(x.get("t", 0)) for x in keys]

    def holder(i: int) -> tuple[str, str] | None:
        r = resolved[i]
        return (r["on"], r["hand"]) if r["on"] and r["hand"] in ("L", "R") else None

    out: list[tuple[str, str] | None] = []
    for f in range(frames):
        t = f / fps
        i = max([n for n, kt in enumerate(times) if kt <= t + 1e-9], default=0)
        now = holder(i)
        if now is None and i + 1 < len(keys) and times[i + 1] - t <= ARRIVING:
            now = holder(i + 1)
        out.append(now)
    return out


def held_things(gags: Sequence[Mapping[str, Any]], bodies: Mapping[str, touch.Body], *, frames: int, fps: float
                ) -> dict[tuple[str, str], list[touch.Held | None]]:
    """What each hand holds on each frame, as the arm solver needs it: the thing's centre in the hand's rest frame (where
    ``business.grip_world`` seats it) and its radius, both in armature units."""
    from forge_blender_runtime import hands

    out: dict[tuple[str, str], list[touch.Held | None]] = {}
    for g in gags:
        if g.get("kind") != "prop" or not g.get("keys") or g.get("shape") == "pip":
            continue
        shape = str(g.get("shape", "ball"))
        half = hands.prop_half(shape, g.get("size", 0.12))
        kind = shape if shape in ("box", "rounded") else "ball"
        size = half * 2 if kind in ("box", "rounded") else half
        for f, h in enumerate(held_by(g, frames, fps)):
            if h is None or h[0] not in bodies:
                continue
            who, side = h
            scale = bodies[who].scale
            seated = hands.seat(side, kind, round(size, 4), round(scale, 4))
            radius = half / scale * (1.2 if kind != "ball" else 1.0)
            out.setdefault((who, side), [None] * frames)[f] = (seated, radius)
    return out


def hand_frame(pose: Pose, side: str, scale: float) -> tuple[touch.Vec, Any, float]:
    """Where a hand is (``hands.HandFrame``): its wrist in the world and how it is turned, exactly as the render poses it."""
    from forge_blender_runtime import hands
    from forge_blender_runtime import kinematics as k

    posed = k.Posed(pose.joints, pose.hips_offset)
    head = hands.HAND_HEAD[side]

    def world(p: touch.Vec) -> touch.Vec:
        return touch.to_world(pose, posed.point(f"hand.{side}", p), scale)

    origin = world(head)
    cols = [k.scale(k.sub(world(k.add(head, e)), origin), 1.0 / scale) for e in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    return origin, k.from_columns(*cols), scale


def close_fingers(gags: Sequence[Mapping[str, Any]], poses: Mapping[str, list[Pose]], bodies: Mapping[str, touch.Body], *,
                  fps: float, frames: int, hand_times: Mapping[str, Mapping[str, Sequence[float]]] | None = None
                  ) -> dict[str, list[Pose]]:
    """Every toon hand's fingers over the shot (``Pose.fingers``): closed on what it holds, frame by frame, against the prop's
    true shape where the render puts it (``hands.grasp``); otherwise easing between the hand shapes the acting asks for."""
    import dataclasses

    from forge_blender_runtime import hands

    props = [g for g in gags if g.get("kind") == "prop" and g.get("keys") and g.get("shape") != "pip"]
    tracks: dict[str, list[Any]] = {}
    if props:
        pieces, _ = gagplan.plan_all(gags, frames=frames, fps=fps, **planners(poses, bodies, fps))
        tracks = {str(p.get("name")): p["track"] for p in pieces if "track" in p}
    holding = {str(g.get("name")): held_by(g, frames, fps) for g in props}
    out: dict[str, list[Pose]] = {}
    for who, seq in poses.items():
        scale = bodies[who].scale if who in bodies else 1.0
        per_side = []
        for n, side in enumerate(("L", "R")):
            intents = [p.hands[n] for p in seq]
            contacts: dict[int, tuple[float, ...]] = {}
            for g in props:
                name = str(g.get("name"))
                track = tracks.get(name)
                if not track:
                    continue
                for f, h in enumerate(holding[name]):
                    if h != (who, side) or f >= len(seq) or f >= len(track):
                        continue
                    pos, rot, sc = track[f]
                    if not any(sc):
                        continue
                    want = intents[f] if intents[f] in hands.GRASPING else "grip"
                    intents[f] = want
                    solid = hands.solid_of(str(g.get("shape", "ball")), g.get("size", 0.12), pos, rot, sc)
                    pose, _touching = hands.grasp(hand_frame(seq[f], side, scale), side, solid, want)
                    contacts[f] = pose.values()
            ramps = (hand_times or {}).get(who, {}).get(side)
            per_side.append(hands.track(intents, contacts, fps=fps, ramps=list(ramps) if ramps else None))
        out[who] = [dataclasses.replace(p, fingers=(per_side[0][f], per_side[1][f])) for f, p in enumerate(seq)]
    return out


__all__ = ["close_fingers", "hand_frame", "held_by", "held_things", "planners", "touch_plan"]
