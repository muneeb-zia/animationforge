"""Camera framing (pure Python): field of view, fitting the actors into frame, and keyed camera paths.

Shared by the Blender camera (``camera.py``) and the Godot previs (``services.previs``), so the animatic frames a
shot exactly as the final render will — a previs whose framing differed would approve the wrong thing.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime import kinematics as k
from forge_blender_runtime import rig
from forge_blender_runtime.motion import _noise, smoothstep

SENSOR_MM = 36.0
MARGIN_M = 0.36 if rig.PROFILE == "toon" else 0.55  # horizontal breathing room around the outermost actor
MIN_CAMERA_Z = 0.25  # a camera below this sees the underside of the floor (found as blank frames in the first Short)


def horizontal_fov(lens_mm: float, width: int, height: int) -> float:
    """Radians. Blender's AUTO sensor fit applies the sensor to the larger image dimension."""
    if width >= height:
        return 2 * math.atan(SENSOR_MM / 2 / lens_mm)
    return 2 * math.atan(SENSOR_MM * width / height / 2 / lens_mm)


def framed(marks: Mapping[str, k.Vec], frame: Sequence[str] | None) -> dict[str, k.Vec]:
    """The marks a camera must fit: those of the characters in *frame* (with their ``<id>~start`` cross marks), or
    all of them. A close-up names its subject only, so the person it cuts away from may leave the picture."""
    if not frame:
        return dict(marks)
    keep = set(frame)
    return {name: m for name, m in marks.items() if name.split("~")[0] in keep} or dict(marks)


def fit_marks(keys: Sequence[Mapping[str, Any]], marks: Mapping[str, k.Vec], lens_mm: float, width: int,
              height: int) -> list[dict[str, Any]]:
    """Pull each key's camera back along its view axis when the actors would not fit the frame, so the same
    storyboard works in 16:9, 1:1 and 9:16 (vertical shrinks the horizontal field of view by 3x)."""
    if not marks:
        return [dict(key) for key in keys]
    out = []
    for key in keys:
        if key.get("free"):  # a camera move was fitted when it was planned: it goes exactly where it says
            out.append(dict(key))
            continue
        # A Shorts cut names its own subject and frames where they ARE, letting them walk into the shot: fitting their
        # start mark too pulled a 2-second close-up back by metres (and, from a low angle, under the floor).
        fit = ({n: m for n, m in framed(marks, key["frame"]).items() if "~" not in n} or marks) if key.get("frame")             else marks
        xs = [m[0] for m in fit.values()]
        half = (max(xs) - min(xs)) / 2 + MARGIN_M
        cx = (max(xs) + min(xs)) / 2
        tan = math.tan(horizontal_fov(float(key.get("lens_mm") or lens_mm), width, height) / 2)
        pos = tuple(key["pos"])
        target = rig.target_point(key["look_at"], dict(marks))
        view = k.sub(pos, target)
        dist = k.norm(view) or 1.0
        need = (half + abs(target[0] - cx)) / tan
        if key["look_at"] == "set.high":  # aiming above the group: the group itself is nearer than the aim point
            ground = math.hypot(view[0], view[1]) or 1.0
            if need > ground:
                pos = (target[0] + view[0] * need / ground, target[1] + view[1] * need / ground, pos[2])
        elif need > dist:
            pos = k.add(target, k.scale(view, need / dist))
        if pos[2] < MIN_CAMERA_Z:  # pulled back along a downward axis: stay above the floor, keep the distance
            pos = (pos[0], pos[1], MIN_CAMERA_Z)
        out.append({**key, "pos": pos})
    return out


def camera_at(keys: Sequence[Mapping[str, Any]], marks: Mapping[str, k.Vec], t: float) -> tuple[k.Vec, k.Vec]:
    """(camera position, look-at point) at *t*: ease-in/ease-out between keys, like a real dolly."""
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
        u = smoothstep((t - a["t"]) / (b["t"] - a["t"]))
    pa, pb = tuple(a["pos"]), tuple(b["pos"])
    ta, tb = rig.target_point(a["look_at"], dict(marks)), rig.target_point(b["look_at"], dict(marks))
    mix = lambda x, y: k.add(k.scale(x, 1 - u), k.scale(y, u))  # noqa: E731
    return mix(pa, pb), mix(ta, tb)


def lens_at(keys: Sequence[Mapping[str, Any]], t: float, default: float) -> float:
    """The lens in use at *t*: the last key at or before *t* that names one (Shorts cuts change lens)."""
    lens = default
    for key in sorted(keys, key=lambda key: key["t"]):
        if key["t"] <= t + 1e-6 and key.get("lens_mm"):
            lens = float(key["lens_mm"])
    return lens


def life(rig_kind: str, t: float, seed: int) -> k.Vec:
    """The offset the camera's look-at point drifts by (static shots breathe, handheld ones shake), so framing
    moves without the camera sliding: a locked-off CG camera reads as a screenshot, not a film."""
    amp = {"handheld": 0.025, "static": 0.008}.get(rig_kind, 0.004)
    return (amp * _noise(t, seed + 1, 0.23), 0.0, amp * 0.7 * _noise(t, seed + 5, 0.19))
