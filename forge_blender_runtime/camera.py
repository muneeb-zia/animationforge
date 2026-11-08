"""Camera (bpy): IR camera keys -> a keyed camera that tracks a keyed look-at target, with DOF and life.

* The IR gives positions and look-at targets per key; Bezier keys give the ease-in/ease-out of a real dolly.
* ``fit_marks`` pulls the camera back along its view axis when the actors would not fit the frame — the
  same storyboard must work in 16:9, 1:1 and 9:16 (vertical shrinks the horizontal field of view by 3x).
* Static shots get a 1 cm "breathing" drift and handheld rigs a stronger seeded shake: a locked-off CG
  camera reads as a screenshot, not a film.
"""

from __future__ import annotations

import bpy

from forge_blender_runtime import rig
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.framing import SENSOR_MM, fit_marks, framed, horizontal_fov, life  # noqa: F401

REVERSE_RIM = 0.3  # how much of the rim lights is left when the camera looks back from their side


def _reverse_angle_lights(keys: list[dict], marks: dict[str, tuple], scales: dict[str, float] | None, fps: float, baker: Baker) -> None:
    """The lighting goes round with the camera: on a reverse angle the rims (behind the set) would light the faces
    head-on, cold and pale, and a child's skin would change colour at the cut. The key and fill become the rims then."""
    lights = [o for o in (bpy.data.objects.get("rim"), bpy.data.objects.get("rim2")) if o is not None and o.type == "LIGHT"]
    for k in keys if lights else ():
        pos, aim = k["pos"], rig.target_point(k["look_at"], marks, scales)
        dx, dy = aim[0] - pos[0], aim[1] - pos[1]
        reverse = min(1.0, max(0.0, -dy / max(1e-6, (dx * dx + dy * dy) ** 0.5) / 0.5))
        for o in lights:
            baker.add(o.data, "energy", 0, 1 + k["t"] * fps, float(o.data.energy) * (1.0 - reverse * (1.0 - REVERSE_RIM)))


def build_camera(scene: bpy.types.Scene, cam_ir: dict, marks: dict[str, tuple], *, fps: float, frames: int,
                 width: int, height: int, collection: bpy.types.Collection, baker: Baker, style: str,
                 seed: int = 0, scales: dict[str, float] | None = None) -> bpy.types.Object:
    lens = float(cam_ir.get("lens_mm", 35.0))
    keys = fit_marks(sorted(cam_ir["keys"], key=lambda k: k["t"]), framed(marks, cam_ir.get("frame")), lens,
                     width, height)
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
    if style in ("pixar_like", "vinyl_toy"):
        data.dof.use_dof = True
        data.dof.focus_object = target
        data.dof.aperture_fstop = 4.0  # soft background, faces stay sharp at these distances
    for k in keys:
        f = 1 + k["t"] * fps
        if any(key.get("lens_mm") for key in keys):  # Shorts: every cut sets its lens (and a shallower focus up close)
            ln = float(k.get("lens_mm") or lens)
            baker.add(data, "lens", 0, f, ln)
            if style == "vinyl_toy":
                baker.add(data, "dof.aperture_fstop", 0, f, 1.8 if ln >= 50 else 2.8 if ln >= 40 else 5.6)
        baker.vector(cam, "location", f, k["pos"])
        baker.vector(target, "location", f, rig.target_point(k["look_at"], marks, scales))
    if style == "vinyl_toy":
        _reverse_angle_lights(keys, marks, scales, fps, baker)
    rig_kind = cam_ir.get("rig", "static")
    for i in range(frames):  # life layer on the target, so framing drifts without the camera sliding
        baker.vector(target, "delta_location", 1 + i, life(rig_kind, i / fps, seed))
    scene.camera = cam
    return cam
