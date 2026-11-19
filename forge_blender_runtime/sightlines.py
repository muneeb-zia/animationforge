"""Clear sightlines (bpy): no set dressing between the camera and a face.

On a film set a lamp that cuts across an actor's face is moved out of shot for that set-up, and nobody watching notices,
because the next set-up puts it back. This does the same. Rays go from the camera to five points on every face in frame
(the middle and four around it), every few frames through the shot; any piece of the set they hit on the way is hidden
for the whole shot. Characters may cross each other (that is staging); the story's objects are never in the set.
"""

from __future__ import annotations

from typing import Any

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

STEP = 4            # frames between checks: a lamp crossing a face for a third of a second is caught
FACE_SPREAD = 0.55  # of the head's half-height: how far the four outer rays sit from the middle of the face
MARGIN = 0.05       # a ray stops this far short of the face, so the head's own hair or ears never count


def _faces(scene: bpy.types.Scene) -> list[tuple[bpy.types.Object, Any]]:
    return [(ob, ob.pose.bones["head"]) for ob in scene.objects if ob.type == "ARMATURE" and "head" in ob.pose.bones]


def clear_sightlines(scene: bpy.types.Scene, set_collection: bpy.types.Collection | None, frames: int) -> list[str]:
    """Hide every set object that stands between the camera and a face at any checked frame. Returns their names."""
    cam = scene.camera
    if cam is None or set_collection is None:
        return []
    dressing = {ob.name for ob in set_collection.all_objects}
    faces = _faces(scene)
    if not dressing or not faces:
        return []
    blocked: dict[str, int] = {}
    for f in list(range(1, frames + 1, STEP)) + [frames]:
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        eye = cam.matrix_world.translation.copy()
        right = cam.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))
        up = cam.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))
        for arm, bone in faces:
            top, base = arm.matrix_world @ bone.tail, arm.matrix_world @ bone.head
            middle = (top + base) / 2
            half = (top - base).length / 2
            view = world_to_camera_view(scene, cam, middle)
            if view.z <= 0 or not (-0.1 <= view.x <= 1.1 and -0.1 <= view.y <= 1.1):
                continue  # not in this frame
            for p in (middle, middle + right * half * FACE_SPREAD, middle - right * half * FACE_SPREAD,
                      middle + up * half * FACE_SPREAD, middle - up * half * FACE_SPREAD):
                start, d = eye.copy(), p - eye
                left = d.length - MARGIN - half * 0.6
                d.normalize()
                for _ in range(6):  # look past each thing hit, in case two set pieces overlap the line
                    if left <= 0:
                        break
                    hit, loc, _n, _i, ob, _m = scene.ray_cast(graph, start, d, distance=left)
                    if not hit:
                        break
                    name = ob.original.name if getattr(ob, "original", None) else ob.name
                    if name in dressing:
                        blocked[name] = blocked.get(name, 0) + 1
                    step = (loc - start).length + 1e-3
                    start, left = loc + d * 1e-3, left - step
    for name in blocked:
        ob = bpy.data.objects.get(name)
        if ob is not None:
            ob.hide_render = True
            ob.hide_viewport = True
            for child in ob.children_recursive:
                child.hide_render = True
    scene.frame_set(1)
    return sorted(blocked)


__all__ = ["clear_sightlines"]
