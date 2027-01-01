"""Plip (bpy): a small green frog with a slow voice. Round, smooth and a little shiny, next to all of Pom's down."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import fluff

EYE = 0.0235
EYE_AT = (0.030, 0.0385, 0.1345)
GREEN, DARK, PALE = (0.105, 0.420, 0.060), (0.030, 0.190, 0.040), (0.90, 0.86, 0.46)


@dataclass
class Pose:
    """One moment of the frog. Angles in degrees; ``look`` is a point in the world."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    lean: float = 0.0
    roll: float = 0.0
    squash: float = 1.0
    look: tuple[float, float, float] | None = None
    lid: float = 0.30     # he is never in a hurry
    puff: float = 0.0     # the throat, 0 to 1


def _frog_eye() -> bpy.types.Material:
    mat = bpy.data.materials.new("plip_eye")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, norm, dot, ramp = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "VectorMath", "VectorMath", "ValToRGB"))
    norm.operation, dot.operation = "NORMALIZE", "DOT_PRODUCT"
    dot.inputs[1].default_value = (1, 0, 0)
    nt.links.new(tc.outputs["Object"], norm.inputs[0])
    nt.links.new(norm.outputs[0], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], ramp.inputs[0])
    e = ramp.color_ramp.elements
    stops = ((0.0, (0.95, 0.90, 0.66)), (0.22, (0.95, 0.90, 0.66)), (0.27, (0.16, 0.06, 0.004)), (0.34, (0.95, 0.46, 0.02)), (0.66, (1.0, 0.66, 0.06)), (0.72, (0.004, 0.004, 0.003)), (1.0, (0.002, 0.002, 0.002)))
    e[0].position, e[0].color = stops[0][0], (*stops[0][1], 1)
    e[1].position, e[1].color = stops[-1][0], (*stops[-1][1], 1)
    for pos, rgb in stops[1:-1]:
        e.new(pos).color = (*rgb, 1)
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.1, 1.0, 0.02
    return mat


def _skin() -> bpy.types.Material:
    """Green above, cream below, darker spots on the back; damp, and a little light comes through it."""
    mat = bpy.data.materials.new("plip_skin")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tint = nt.nodes.new("ShaderNodeAttribute")
    tint.attribute_name = "tint"
    nt.links.new(tint.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.42, 0.55, 0.18
    b.inputs["Subsurface Weight"].default_value, b.inputs["Subsurface Scale"].default_value = 0.18, 0.012
    return mat


def _melted(col: bpy.types.Collection, name: str, lumps: Sequence[tuple[Sequence[float], Sequence[float]]], mat: bpy.types.Material, parent: Any) -> bpy.types.Object:
    """Ellipsoids melted into one smooth skin."""
    parts = [fluff.ball(col, "lump", 1.0, mat, None, at, size, seg=32) for at, size in lumps]
    bpy.context.view_layer.update()
    verts: list[Any] = []
    faces: list[Any] = []
    for o in parts:
        base = len(verts)
        verts += [(o.matrix_world @ v.co)[:] for v in o.data.vertices]
        faces += [tuple(base + i for i in p.vertices) for p in o.data.polygons]
        bpy.data.objects.remove(o)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    o = bpy.data.objects.new(name, mesh)
    col.objects.link(o)
    melt, calm = o.modifiers.new("melt", "REMESH"), o.modifiers.new("calm", "SMOOTH")
    melt.mode, melt.voxel_size = "VOXEL", 0.0026
    calm.factor, calm.iterations = 0.6, 14
    bpy.context.view_layer.update()
    done = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    o.modifiers.clear()
    o.data = done
    done.polygons.foreach_set("use_smooth", [True] * len(done.polygons))
    done.materials.clear()
    done.materials.append(mat)
    o.parent = parent
    return o


@dataclass
class Plip:
    root: Any
    squash: Any
    body: Any
    eyes: list[Any]
    lids: list[tuple[Any, Any]]
    throat: Any
    mouth: Any

    def act(self, frames: int, fps: float, at: Callable[[float], Pose], blinks: Sequence[float] = ()) -> None:
        """Write every frame. His blinks are slow: a third of a second each."""
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            p = at(t)
            s = p.squash
            self.root.location = (p.x, p.y, p.z)
            self.root.rotation_euler = (0, 0, math.radians(p.yaw))
            self.squash.scale = (s**-0.5, s**-0.5, s)
            self.body.rotation_euler = (math.radians(-p.roll), math.radians(p.lean), 0)
            for o, path in ((self.root, "location"), (self.root, "rotation_euler"), (self.squash, "scale"), (self.body, "rotation_euler")):
                o.keyframe_insert(path, frame=f)
            shut = max([0.0, *(min(1.0, 1.6 * (1 - abs(t - b) / 0.17)) for b in blinks if abs(t - b) < 0.17)])
            close = max(p.lid, shut)
            a = math.radians(p.yaw)
            for i, eye in enumerate(self.eyes):
                home = 1 if i == 0 else -1
                if p.look:
                    d = Vector(p.look) - Vector((p.x, p.y, p.z + EYE_AT[2] * s))
                    fx, fy = d.x * math.cos(a) + d.y * math.sin(a), -d.x * math.sin(a) + d.y * math.cos(a)
                    side = math.degrees(math.atan2(fy, max(0.02, fx)))
                    high = math.degrees(math.atan2(d.z, max(0.02, math.hypot(fx, fy)))) + p.lean
                else:
                    side, high = 0.0, 5.0
                eye.rotation_euler = (0, math.radians(-max(-24.0, min(46.0, high))), math.radians(max(-36.0, min(36.0, side)) + home * 9))
                up, low = self.lids[i]
                up.rotation_euler = (0, math.radians(-58 * (1 - close) + 26 * close), math.radians(home * 20))
                low.rotation_euler = (0, math.radians(180 + 46 * (1 - close) + 22 * close), math.radians(home * 20))
                for o in (eye, up, low):
                    o.keyframe_insert("rotation_euler", frame=f)
            said = fluff.talking("plip", t) or 0.0
            k = 1.0 + 0.30 * max(p.puff, 0.55 * said)
            self.throat.scale = (k, k, k)
            self.throat.keyframe_insert("scale", frame=f)
            self.mouth.value = said
            self.mouth.keyframe_insert("value", frame=f)


def _mouth(col: bpy.types.Collection, body: Any, on: Callable[[float, float], Vector], wide: float = 0.031, deep: float = 0.0165) -> Any:
    """It opens downwards from the smile itself: the upper lip stays, the lower one drops, and a tongue lies in it. Returns the
    shape key that opens it, 0 to 1."""
    across, down = 32, 9

    def skin(y: float, z: float) -> float:  # the throat swells when he speaks, and the mouth lies on top of it
        room = 1 - (y / 0.034) ** 2 - ((z - 0.064) / 0.0193) ** 2
        return max(on(y, z).x, 0.030 + 0.0275 * math.sqrt(room) if room > 0 else -1.0) + 0.0013

    shut, wide_open, faces, slots = [], [], [], []
    for j in range(down + 1):
        for i in range(across + 1):
            u = -1 + 2 * i / across
            y = wide * u
            s = y / 0.047
            lip = 0.0865 + 0.0105 * s**4 + 0.0015 * s * s
            z = lip - deep * (j / down) * (1 - u * u) ** 0.62
            shut.append((skin(y, lip), y, lip))
            wide_open.append((skin(y, z), y, z))
    for j in range(down):
        for i in range(across):
            a = j * (across + 1) + i
            faces.append((a, a + 1, a + across + 2, a + across + 1))
            u = abs(-1 + 2 * (i + 0.5) / across)
            slots.append(2 if j == down - 1 else 1 if (u / 0.62) ** 2 + ((down - j) / 5.0) ** 2 < 1 else 0)
    mesh = bpy.data.meshes.new("plip_mouth")
    mesh.from_pydata(shut, [], faces)
    for mat in (fluff._plain("plip_mouth", (0.085, 0.008, 0.012), 0.6), fluff._plain("plip_tongue", (0.52, 0.115, 0.125), 0.45, 0.3), fluff._plain("plip_line", (0.020, 0.075, 0.018), 0.6)):
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index", slots)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    o = bpy.data.objects.new("plip_mouth", mesh)
    o.parent = body
    col.objects.link(o)
    o.shape_key_add(name="shut", from_mix=False)
    key = o.shape_key_add(name="open", from_mix=False)
    key.data.foreach_set("co", np.array(wide_open, dtype=np.float32).ravel())
    return key


def plip(col: bpy.types.Collection) -> Plip:
    """He sits at the origin, looking along +X, 16 cm tall with his eyes."""
    root = cs._empty(col, "plip_root")
    squash = cs._empty(col, "plip_squash", root)
    body = cs._empty(col, "plip_body", squash)
    skin = _skin()
    lumps: list[tuple[Sequence[float], Sequence[float]]] = [((-0.016, 0, 0.056), (0.060, 0.052, 0.050)), ((0.016, 0, 0.098), (0.056, 0.064, 0.038)), ((0.004, 0, 0.078), (0.050, 0.050, 0.040))]
    for h in (1, -1):
        lumps += [((-0.026, h * 0.052, 0.034), (0.043, 0.022, 0.033)), ((EYE_AT[0] - 0.006, h * EYE_AT[1], 0.126), (0.025, 0.0245, 0.0265)), ((0.036, h * 0.041, 0.050), (0.0125, 0.0125, 0.034)),
                  ((0.046, h * 0.047, 0.020), (0.0095, 0.0095, 0.024)), ((0.012, h * 0.070, 0.0085), (0.036, 0.010, 0.0085))]
    shape = _melted(col, "plip_skin", lumps, skin, body)
    mesh = shape.data
    n = len(mesh.vertices)
    co, no = np.empty(n * 3), np.empty(n * 3)
    mesh.vertices.foreach_get("co", co)
    mesh.vertices.foreach_get("normal", no)
    co, no = np.reshape(co, (-1, 3)), np.reshape(no, (-1, 3))
    pale = np.clip((no @ np.array([0.62, 0.0, -0.78]) - 0.02) / 0.34, 0, 1) * np.clip((0.100 - co[:, 2]) / 0.012, 0, 1) * (np.abs(co[:, 1]) < 0.060)
    spot = np.zeros(n)
    rng = np.random.default_rng(3)
    for _ in range(17):  # soft dark spots on his back and head
        c = np.array([rng.uniform(-0.075, 0.03), rng.uniform(-0.06, 0.06), rng.uniform(0.06, 0.14)])
        spot = np.maximum(spot, np.clip(1.6 - np.linalg.norm(co - c, axis=1) / rng.uniform(0.007, 0.013), 0, 1))
    spot *= np.clip((no[:, 2] - 0.1) / 0.3, 0, 1)
    tone = np.array(GREEN) * (1 - spot[:, None]) + np.array(DARK) * spot[:, None]
    tone = tone * (1 - pale[:, None]) + np.array(PALE) * pale[:, None]
    cheek = np.exp(-(np.minimum(np.linalg.norm(co - [0.052, 0.046, 0.093], axis=1), np.linalg.norm(co - [0.052, -0.046, 0.093], axis=1)) / 0.011) ** 2)[:, None] * 0.55
    tone = tone * (1 - cheek) + np.array([[0.95, 0.30, 0.20]]) * cheek
    layer = mesh.attributes.new("tint", "FLOAT_COLOR", "POINT")
    layer.data.foreach_set("color", np.concatenate([tone, np.ones((n, 1))], axis=1).astype(np.float32).ravel())

    hit = BVHTree.FromPolygons(co.tolist(), [tuple(p.vertices) for p in mesh.polygons])

    def on(y: float, z: float) -> Vector:
        found = hit.ray_cast(Vector((0.3, y, z)), Vector((-1, 0, 0)))[0]
        return found if found else Vector((0.05, y, z))

    line = bpy.data.curves.new("plip_smile", "CURVE")
    line.dimensions, line.bevel_depth, line.bevel_resolution = "3D", 0.00125, 3
    sp = line.splines.new("POLY")
    sp.points.add(40)
    for i, q in enumerate(sp.points):
        u = -1 + 2 * i / 40
        p = on(0.047 * u, 0.0865 + 0.0105 * u**4 + 0.0015 * u * u)
        q.co = (p.x + 0.0003, p.y, p.z, 1)
        q.radius = (1 - u**6) ** 0.5 * 0.85 + 0.15
    line.materials.append(fluff._plain("plip_line", (0.020, 0.075, 0.018), 0.6))
    smile = bpy.data.objects.new("plip_smile", line)
    smile.parent = body
    col.objects.link(smile)
    mouth = _mouth(col, body, on)
    throat = fluff.ball(col, "plip_throat", 1.0, fluff._plain("plip_throat", PALE, 0.45, 0.4), cs._empty(col, "plip_neck", body, Vector((0.030, 0, 0.064))), (0, 0, 0), (0.0235, 0.029, 0.0165), seg=32)

    lid_mat, eye_mat, spark = fluff._plain("plip_lid", tuple(0.85 * v for v in GREEN), 0.45, 0.4), _frog_eye(), fluff._plain("glint", (1, 1, 1), 0.2, emit=3.0)
    eyes, lids = [], []
    for h in (1, -1):
        at = Vector((EYE_AT[0], h * EYE_AT[1], EYE_AT[2]))
        eyes.append(fluff.ball(col, "plip_eye", EYE, eye_mat, body, at, seg=48))
        lids.append(tuple(fluff.ball(col, "plip_lid", EYE * 1.055, lid_mat, body, at, half=True, seg=44) for _ in range(2)))
        glint = fluff.ball(col, "plip_glint", 0.0036, spark, body, at + fluff.direction(h * 16, 26) * EYE * 1.01, (0.4, 1, 1), seg=14)
        glint.rotation_euler = (0, math.radians(-26), math.radians(h * 16))
    for h in (1, -1):  # fingers and toes, with round tips
        for (x, y, z), ways, long in (((0.048, h * 0.049, 0.0042), (-28, 4, 34), 0.017), ((0.046, h * 0.071, 0.0042), (-20, 8, 36), 0.021)):
            for turn in ways:
                a = math.radians(h * turn)
                toe = fluff.ball(col, "plip_toe", 0.0036, lid_mat, body, (x + 0.5 * long * math.cos(a), y + 0.5 * long * math.sin(a), z), (0.5 * long / 0.0036, 0.85, 0.8), seg=14)
                toe.rotation_euler = (0, 0, a)
                fluff.ball(col, "plip_tip", 0.0052, lid_mat, body, (x + long * math.cos(a), y + long * math.sin(a), z), (1, 1, 0.72), seg=16)
    return Plip(root, squash, body, eyes, lids, throat, mouth)


__all__ = ["Plip", "Pose", "plip"]
