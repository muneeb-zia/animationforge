"""Photograph a model on a transparent background from several sides (run by scripts/bake_foliage.py inside Blender)."""

from __future__ import annotations

import math
import sys

import bpy
from mathutils import Vector

SIZE = 2048


def main() -> None:
    args = sys.argv[sys.argv.index("--") + 1:]
    model, out, name = args[0], args[1], args[2]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=model)
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    centre = (lo + hi) / 2
    tall, wide = hi.z - lo.z, max(hi.x - lo.x, hi.y - lo.y)
    print(f"[bake] {name}: {tall:.2f} m tall, {wide:.2f} m wide, {sum(len(o.data.polygons) for o in meshes)} faces", flush=True)
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.75, 0.82, 0.95, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    scene.world = world
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy = 2.2
    sun_o = bpy.data.objects.new("sun", sun)
    scene.collection.objects.link(sun_o)
    data = bpy.data.cameras.new("cam")
    data.type = "ORTHO"
    span = max(tall, wide) * 1.04
    data.ortho_scale = span
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    r = scene.render
    r.engine = "BLENDER_EEVEE"
    r.film_transparent = True
    r.resolution_x = r.resolution_y = SIZE
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.eevee.taa_render_samples = 32
    dist = span * 3
    for _ in (0,):  # these scans lay out their variations in a row across this view
        a = 0.0
        cam.location = centre + Vector((math.sin(a) * dist, -math.cos(a) * dist, 0.0))
        cam.rotation_euler = (math.pi / 2, 0.0, a)
        sun_o.rotation_euler = (math.radians(55), 0.0, a + math.radians(35))  # lit from the viewer's side, so the planes read the same
        r.filepath = f"{out}/{name}_sheet.png"
        bpy.ops.render.render(write_still=True)
        print(f"[bake] wrote {r.filepath}", flush=True)
    with open(f"{out}/{name}.json", "w", encoding="utf-8") as f:
        base = (lo.z - (centre.z - span / 2)) / span
        f.write(f'{{"tall": {tall:.3f}, "wide": {wide:.3f}, "span": {span:.3f}, "base": {base:.4f}}}')


if __name__ == "__main__":
    main()
