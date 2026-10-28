"""Run inside Blender by test_motion_library.py: pose our real character rig the way the renderer bakes it and
print where Blender puts every bone head and every sole contact point (world space), as JSON."""

import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import bpy  # noqa: E402

from forge_blender_runtime import kinematics as k  # noqa: E402
from forge_blender_runtime import motion  # noqa: E402
from forge_blender_runtime.animate import _local_rotation, _local_vector  # noqa: E402
from forge_blender_runtime.build import new_collection, reset_scene  # noqa: E402
from forge_blender_runtime.characters import build_character, rest_matrices  # noqa: E402
from forge_blender_runtime.retarget import CLIP_JOINTS  # noqa: E402

reset_scene()
rig = build_character({"id": "probe", "kind": "human", "primary": "#FF7A00", "secondary": "#2B2D42",
                       "accent": "#FFD166", "seed": 1}, "pixar_like", new_collection("cast"))
rests = rest_matrices(rig)
rnd = random.Random(int(sys.argv[sys.argv.index("--") + 1]))
joints = {b: (rnd.uniform(-35, 35), rnd.uniform(-25, 25), rnd.uniform(-30, 30)) for b in CLIP_JOINTS}
pose = motion.Pose(location=(0.7, -0.4, 0.0), yaw=37.0, joints=joints, hips_offset=(0.02, -0.03, -0.06))

arm = rig.armature
arm.location = pose.location
arm.rotation_euler = (0.0, 0.0, math.radians(pose.yaw))
pbs = arm.pose.bones
pbs["hips"].location = _local_vector(rests["hips"], pose.hips_offset)
for name, euler in joints.items():
    pbs[name].rotation_quaternion = _local_rotation(rests[name], euler)
bpy.context.view_layer.update()

mw = arm.matrix_world
heads = {b.name: list(mw @ b.head) for b in pbs}
contacts = {}
for foot, pts in k.CONTACT_POINTS.items():
    pb = pbs[foot]
    rest = arm.data.bones[foot]
    # a point fixed to the bone: rest point -> bone-local -> posed
    contacts[foot] = {n: list(mw @ (pb.matrix @ (rest.matrix_local.inverted() @ __import__("mathutils").Vector(p))))
                      for n, p in pts.items()}
print("PROBE " + json.dumps({"joints": joints, "pose": {"location": pose.location, "yaw": pose.yaw,
                                                          "hips_offset": pose.hips_offset},
                             "heads": heads, "contacts": contacts}))
