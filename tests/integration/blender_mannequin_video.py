"""Run inside Blender by test_video_to_motion.py: film the Quaternius mannequin performing one action, from the
front, as PNG frames — a video whose true motion we know, to measure video-to-motion against."""

import math
import os
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
glb, action, out_dir, frames = args[0], args[1], args[2], int(args[3])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = bpy.data.actions[action]
arm.animation_data.action = act
if act.slots and arm.animation_data.action_slot is None:
    arm.animation_data.action_slot = act.slots[0]
for o in bpy.data.objects:  # the pack ships a helper sphere next to the mannequin
    if o.type == "MESH" and "Mannequin" not in o.name:
        o.hide_render = True
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 640, 640
scene.render.fps = 24
scene.render.image_settings.file_format = "PNG"
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 35
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
cam.location = (0.0, -4.2, 1.0)
cam.rotation_euler = (math.radians(90), 0.0, 0.0)
scene.camera = cam
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3.0
sun.rotation_euler = (math.radians(40), 0.0, math.radians(20))
scene.collection.objects.link(sun)
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.6, 0.65, 1.0)
scene.world = world
start = int(act.frame_range[0])
for i in range(frames):
    scene.frame_set(start + i)
    scene.render.filepath = os.path.join(out_dir, f"f_{i:04d}.png")
    bpy.ops.render.render(write_still=True)
print("FILMED", frames)
