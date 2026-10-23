"""Camera (bpy): IR camera keys -> a keyed camera that tracks a keyed look-at target, with DOF and life.

* The IR gives positions and look-at targets per key; Bezier keys give the ease-in/ease-out of a real dolly.
* ``fit_marks`` pulls the camera back along its view axis when the actors would not fit the frame — the
  same storyboard must work in 16:9, 1:1 and 9:16 (vertical shrinks the horizontal field of view by 3x).
* Static shots get a 1 cm "breathing" drift and handheld rigs a stronger seeded shake: a locked-off CG
  camera reads as a screenshot, not a film.
"""

from __future__ import annotations

import math

import bpy
from mathutils import Vector

from forge_blender_runtime import rig
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.motion import _noise

SENSOR_MM = 36.0
MARGIN_M = 0.55  # horizontal breathing room around the outermost actor


def horizontal_fov(lens_mm: float, width: int, height: int) -> float:
    """Blender's AUTO sensor fit applies the sensor to the larger image dimension."""
    if width >= height:
        return 2 * math.atan(SENSOR_MM / 2 / lens_mm)
    return 2 * math.atan(SENSOR_MM * width / height / 2 / lens_mm)


def fit_marks(keys: list[dict], marks: dict[str, tuple], lens_mm: float, width: int, height: int) -> list[dict]:
    if not marks:
        return keys
    xs = [m[0] for m in marks.values()]
    half = (max(xs) - min(xs)) / 2 + MARGIN_M
    cx = (max(xs) + min(xs)) / 2
    tan = math.tan(horizontal_fov(lens_mm, width, height) / 2)
    out = []
    for k in keys:
        pos = Vector(k["pos"])
        target = Vector(rig.target_point(k["look_at"], marks))
        view = pos - target
        dist = view.length or 1.0
        need = (half + abs(target.x - cx)) / tan
        if need > dist:
            pos = target + view * (need / dist)
        out.append({**k, "pos": tuple(pos)})
    return out


def build_camera(scene: bpy.types.Scene, cam_ir: dict, marks: dict[str, tuple], *, fps: float, frames: int,
                 width: int, height: int, collection: bpy.types.Collection, baker: Baker, style: str,
                 seed: int = 0) -> bpy.types.Object:
    lens = float(cam_ir.get("lens_mm", 35.0))
    keys = fit_marks(sorted(cam_ir["keys"], key=lambda k: k["t"]), marks, lens, width, height)
    data = bpy.data.cameras.new("shot_cam")
    data.lens = lens
    data.sensor_width = SENSOR_MM
    data.sensor_fit = "AUTO"
    data.clip_start, data.clip_end = 0.05, 400.0
    cam = bpy.data.objects.new("shot_cam", data)
    collection.objects.link(cam)
    target = bpy.data.objects.new("cam_target", None)
    collection.objects.link(target)
    track = cam.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    if style == "pixar_like":
        data.dof.use_dof = True
        data.dof.focus_object = target
        data.dof.aperture_fstop = 4.0  # soft background, faces stay sharp at these distances
    for k in keys:
        f = 1 + k["t"] * fps
        baker.vector(cam, "location", f, k["pos"])
        baker.vector(target, "location", f, rig.target_point(k["look_at"], marks))
    rig_kind = cam_ir.get("rig", "static")
    amp = {"handheld": 0.025, "static": 0.008}.get(rig_kind, 0.004)
    for i in range(frames):  # life layer on the target, so framing drifts without the camera sliding
        t = i / fps
        baker.vector(target, "delta_location", 1 + i,
                     (amp * _noise(t, seed + 1, 0.23), 0.0, amp * 0.7 * _noise(t, seed + 5, 0.19)))
    scene.camera = cam
    return cam
