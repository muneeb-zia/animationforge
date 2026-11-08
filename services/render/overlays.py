"""Storyboard ``fx`` -> overlays with a screen position for every moment: stickers that stay with a character's head.

It evaluates the same motion the render bakes (``cast.make_actor``, ``motion.pose_at``) and the same camera
(``framing.fit_marks``) and projects the head through it, in pure Python, so no Blender job and no extra render is
needed, and a sticker can change without touching the render cache.

A shot's ``fx`` entry: ``{"at": 1.2, "kind": "heart", "on": "mimi", "part": "head", "dur": 1.2, "dx": 0.1, "dy": -0.04,
"text": "+1", "icon": "ball", "scale": 1.0}``, or ``"x"``, ``"y"`` (shares of the frame) instead of ``on``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime import framing, motion, rig
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.cast import framing_marks, make_actor, scales_of
from services.render.stickers import KINDS

SAMPLE = 1.0 / 12.0
DEFAULT_DUR = 1.3
SAFE_TOP, SAFE_BOTTOM = 0.2, 0.94   # below the caption, above the bottom edge
SAFE_SIDE = 0.1
WHIP = 0.32  # seconds of smear around a change of place


def project(point: k.Vec, cam: k.Vec, target: k.Vec, lens_mm: float, width: int, height: int) -> tuple[float, float, bool]:
    """World point -> (x, y) as shares of the frame, y down, and whether it is in front of the camera. The camera looks
    at *target* with no roll (Blender's Track To, up = Y); the sensor lies along the longer side of the frame."""
    fwd = k.unit(k.sub(target, cam))
    right = k.unit((fwd[1], -fwd[0], 0.0))  # forward x world up
    up = (right[1] * fwd[2] - right[2] * fwd[1], right[2] * fwd[0] - right[0] * fwd[2], right[0] * fwd[1] - right[1] * fwd[0])
    v = k.sub(point, cam)
    depth = k.dot(v, fwd)
    if depth <= 1e-3:
        return 0.5, 0.5, False
    f = lens_mm / framing.SENSOR_MM * max(width, height)
    return 0.5 + f * k.dot(v, right) / depth / width, 0.5 - f * k.dot(v, up) / depth / height, True


def _camera(keys: Sequence[Mapping[str, Any]], marks: Mapping[str, k.Vec], scales: Mapping[str, float],
            t: float) -> tuple[k.Vec, k.Vec]:
    ordered = sorted(keys, key=lambda key: key["t"])
    if t <= ordered[0]["t"] or len(ordered) == 1:
        a = b = ordered[0]
        u = 0.0
    elif t >= ordered[-1]["t"]:
        a = b = ordered[-1]
        u = 0.0
    else:
        i = next(i for i in range(len(ordered) - 1) if ordered[i]["t"] <= t < ordered[i + 1]["t"])
        a, b = ordered[i], ordered[i + 1]
        u = motion.smoothstep((t - a["t"]) / (b["t"] - a["t"]))
    mix = lambda x, y: k.add(k.scale(tuple(x), 1 - u), k.scale(tuple(y), u))  # noqa: E731
    return mix(a["pos"], b["pos"]), mix(rig.target_point(a["look_at"], dict(marks), dict(scales)),
                                        rig.target_point(b["look_at"], dict(marks), dict(scales)))


def part_point(pose: motion.Pose, part: str, scale: float) -> k.Vec:
    """World position of the top of the head, the right hand's palm, or the chest of a posed character."""
    if part == "feet":
        return (pose.location[0], pose.location[1], 0.05)
    posed = k.Posed(pose.joints, pose.hips_offset)
    if part == "hand":
        name = "hand.R"
    elif part == "body":
        return k.to_world(posed.head["spine"], pose.location, pose.yaw, scale)
    else:
        name = "head"
    tail = k.add(posed.head[name], k.apply(posed.w[name], k.sub(k.REST_TAIL[name], k.REST_HEAD[name])))
    return k.to_world(tail, pose.location, pose.yaw, scale)


def _clean(fx: Mapping[str, Any]) -> dict[str, Any] | None:
    kind = str(fx.get("kind") or "")
    if kind not in KINDS:
        return None
    return {"kind": kind, "text": str(fx.get("text") or "")[:24], "icon": str(fx.get("icon") or ""),
            "scale": min(3.0, max(0.2, float(fx.get("scale") or 1.0)))}


def overlays_for(shots: Sequence[Mapping[str, Any]], *, width: int, height: int) -> list[dict[str, Any]]:
    """Every shot's ``fx`` as absolute-time overlays with tracks (timeline shots: ``start``, ``fx``, ``shot3d``)."""
    out: list[dict[str, Any]] = []
    previous_place = None
    for sh in shots:
        place = sh.get("scene_id")
        if previous_place is not None and place != previous_place:  # a change of place gets a whip pan by default
            t = float(sh["start"])
            out.append({"kind": "whip", "text": "", "icon": "", "scale": 1.0, "t0": round(t - WHIP / 2, 3),
                        "t1": round(t + WHIP / 2, 3), "track": [[t, 0.5, 0.5]]})
        previous_place = place
        fxs = sh.get("fx") or []
        if not fxs:
            continue
        start = float(sh["start"])
        duration = float(sh["duration"])
        spec = sh.get("shot3d") or {}
        cam_doc = spec.get("camera") or {}
        marks = framing_marks(spec) if spec else {}
        keys = framing.fit_marks(sorted(cam_doc.get("keys") or [], key=lambda x: x["t"]),
                                 framing.framed(marks, cam_doc.get("frame")), float(cam_doc.get("lens_mm", 35.0)), width,
                                 height) if cam_doc.get("keys") else []
        scales = scales_of(spec) if spec else {}
        actors = {a["character"]: a for a in spec.get("actors", [])}
        for fx in fxs:
            base = _clean(fx)
            if base is None:
                continue
            at = max(0.0, float(fx.get("at") or 0.0))
            dur = min(float(fx.get("dur") or DEFAULT_DUR), max(0.2, duration - at + 0.4))
            doc = {**base, "t0": round(start + at, 3), "t1": round(start + at + dur, 3)}
            if base["kind"] == "whip":  # centred on the cut it covers
                doc.update(t0=round(start + at - WHIP / 2, 3), t1=round(start + at + WHIP / 2, 3))
            who = str(fx.get("on") or "")
            track: list[list[float]] = []
            if who in actors and keys:
                actor = make_actor(spec, actors[who], duration=duration)
                part = str(fx.get("part") or "head")
                dx = float(fx.get("dx") if fx.get("dx") is not None else 0.1)
                dy = float(fx.get("dy") if fx.get("dy") is not None else -0.05)
                n = max(2, int(math.ceil(dur / SAMPLE)) + 1)
                for i in range(n):
                    t = at + dur * i / (n - 1)
                    pose = motion.pose_at(actor, t)
                    cam, target = _camera(keys, marks, scales, t)
                    lens = framing.lens_at(keys, t, float(cam_doc.get("lens_mm", 35.0)))
                    x, y, front = project(part_point(pose, part, actor.scale), cam, target, lens, width, height)
                    if not front:
                        x, y = 0.5, 0.35
                    track.append([round(start + t, 3), round(min(max(x + dx, SAFE_SIDE), 1 - SAFE_SIDE), 4),
                                  round(min(max(y + dy, SAFE_TOP), SAFE_BOTTOM), 4)])
            else:
                x, y = float(fx.get("x", 0.5)), float(fx.get("y", 0.4))
                track = [[doc["t0"], x, y]]
            doc["track"] = track
            out.append(doc)
    return out


__all__ = ["overlays_for", "part_point", "project"]
