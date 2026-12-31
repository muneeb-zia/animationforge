"""People of the 1880s for a documentary shot (bpy): a lady in a travelling dress and two boys in caps.

They are made to be seen from behind or from above, and have no faces: a film about a real person should not invent hers.
Each garment is a few simple forms melted into one skin and lightly creased, so that it hangs like cloth.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import bpy
from mathutils import Vector

from forge_blender_runtime import carstage as cs

Point = tuple[float, float, float]


def _limb(points: Sequence[Point], radii: Sequence[float], seg: int = 14) -> tuple[list[Point], list[tuple[int, ...]]]:
    """A closed tube through *points*, its thickness given at each one."""
    pts = [Vector(p) for p in points]
    first = (pts[1] - pts[0]).normalized()
    last = (pts[-1] - pts[-2]).normalized()
    rings = [(pts[0] - first * radii[0] * 0.8, radii[0] * 0.45), *zip(pts, radii, strict=True), (pts[-1] + last * radii[-1] * 0.8, radii[-1] * 0.45)]
    verts: list[Point] = []
    for i, (c, r) in enumerate(rings):
        way = (rings[min(i + 1, len(rings) - 1)][0] - rings[max(i - 1, 0)][0]).normalized()
        side = way.cross(Vector((0.13, 0.21, 0.97))).normalized() if abs(way.z) < 0.95 else way.cross(Vector((0, 1, 0))).normalized()
        up = side.cross(way)
        verts += [tuple(c + (side * math.cos(2 * math.pi * k / seg) + up * math.sin(2 * math.pi * k / seg)) * r) for k in range(seg)]
    return verts, _skin(len(rings), seg)


def _loft(rings: Sequence[tuple[float, float, float, float, float]], seg: int = 24) -> tuple[list[Point], list[tuple[int, ...]]]:
    """A closed stack of ovals, each ``(x, y, z, half length, half width)``."""
    verts = [(x + a * math.cos(2 * math.pi * k / seg), y + b * math.sin(2 * math.pi * k / seg), z) for x, y, z, a, b in rings for k in range(seg)]
    return verts, _skin(len(rings), seg)


def _skin(rings: int, seg: int) -> list[tuple[int, ...]]:
    faces: list[tuple[int, ...]] = [(i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k) for i in range(rings - 1) for k in range(seg)]
    return [*faces, tuple(range(seg - 1, -1, -1)), tuple((rings - 1) * seg + k for k in range(seg))]


def _cloth(name: str, rgb: Sequence[float], rough: float = 0.92, weave: float = 900.0, sheen: float = 0.5) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value, b.inputs["Sheen Weight"].default_value, b.inputs["Specular IOR Level"].default_value = rough, sheen, 0.2
    tc, noise, bump = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexNoise", "Bump"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = weave, 2.0
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.35, 0.002
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], b.inputs["Normal"])
    return mat


def _garment(col: bpy.types.Collection, name: str, forms: Sequence[tuple[list[Point], list[tuple[int, ...]]]], mat: bpy.types.Material, parent: Any, voxel: float = 0.011, soften: int = 7, crease: float = 0.010) -> bpy.types.Object:
    verts: list[Point] = []
    faces: list[tuple[int, ...]] = []
    for v, f in forms:
        faces += [tuple(i + len(verts) for i in one) for one in f]
        verts += v
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    o.parent = parent
    col.objects.link(o)
    melt = o.modifiers.new("melt", "REMESH")
    melt.mode, melt.voxel_size, melt.use_smooth_shade = "VOXEL", voxel, True
    soft = o.modifiers.new("soft", "SMOOTH")
    soft.factor, soft.iterations = 0.6, soften
    if crease:
        tex = bpy.data.textures.get("crease") or bpy.data.textures.new("crease", "CLOUDS")
        tex.noise_scale, tex.noise_depth = 0.11, 2
        fold = o.modifiers.new("fold", "DISPLACE")
        fold.texture, fold.strength, fold.mid_level = tex, crease * 2, 0.5
    return o


@dataclass
class Person:
    root: Any
    torso: Any
    head: Any
    legs: list[tuple[Any, Any]] = field(default_factory=list)
    phase: float = 0.0


SKIN, HAIR = (0.60, 0.34, 0.23), (0.075, 0.034, 0.014)


def _head(col: bpy.types.Collection, torso: Any, z: float) -> Any:
    head = cs._empty(col, "head", torso, Vector((0.012, 0, z)))
    skin, hair = _cloth("skin", SKIN, 0.55, 300, 0.1), _cloth("hair", HAIR, 0.5, 240, 0.2)
    _garment(col, "neck", [_limb([(0, 0, -0.06), (0.008, 0, 0.07)], [0.050, 0.046]), _loft([(0.018, 0, z1, a, b) for z1, a, b in ((0.03, 0.03, 0.03), (0.06, 0.075, 0.058), (0.12, 0.092, 0.072), (0.18, 0.088, 0.074), (0.225, 0.05, 0.045))])], skin, head, 0.009, 4, 0)
    _garment(col, "hair", [_loft([(-0.004, 0, z1, a, b) for z1, a, b in ((0.055, 0.045, 0.045), (0.085, 0.078, 0.072), (0.14, 0.096, 0.083), (0.19, 0.092, 0.081), (0.235, 0.052, 0.048))])], hair, head, 0.008, 3, 0.003)
    return head


def lady(col: bpy.types.Collection, parent: Any, at: Point) -> Person:
    """Seated, her hands forward on the tiller. The origin is where she sits; she faces +X."""
    root = cs._empty(col, "lady", parent, Vector(at))
    torso = cs._empty(col, "lady_torso", root)
    dress, trim, straw, silk = _cloth("dress", (0.055, 0.085, 0.24)), _cloth("trim", (0.80, 0.74, 0.62), 0.9), _cloth("straw", (0.78, 0.56, 0.24), 0.85, 420, 0.2), _cloth("silk", (0.50, 0.025, 0.035), 0.42, 700, 0.8)
    _garment(col, "skirt", [
        _loft([(-0.02, 0, z, a, b) for z, a, b in ((-0.06, 0.17, 0.20), (0.04, 0.19, 0.205), (0.12, 0.13, 0.145), (0.17, 0.10, 0.115))]),
        *[_limb([(0.0, s * 0.09, 0.055), (0.22, s * 0.10, 0.085), (0.42, s * 0.10, 0.075)], [0.115, 0.115, 0.11]) for s in (-1, 1)],
        _loft([(0.42 + x, 0, z, a, b) for x, z, a, b in ((0.10, -0.56, 0.20, 0.27), (0.08, -0.40, 0.17, 0.25), (0.03, -0.15, 0.14, 0.225), (0.0, 0.05, 0.12, 0.205), (-0.02, 0.13, 0.08, 0.17))]),
    ], dress, root, 0.014, 9, 0.022)
    arms = []
    for s in (-1, 1):
        arms += [_limb([(0.0, s * 0.165, 0.435), (0.012, s * 0.215, 0.41), (0.035, s * 0.235, 0.34)], [0.070, 0.085, 0.066]), _limb([(0.03, s * 0.235, 0.36), (0.10, s * 0.235, 0.20), (0.36, s * 0.075, 0.235)], [0.055, 0.046, 0.034])]
    _garment(col, "bodice", [_loft([(0.0, 0, z, a, b) for z, a, b in ((0.08, 0.135, 0.150), (0.16, 0.103, 0.118), (0.27, 0.118, 0.146), (0.38, 0.115, 0.168), (0.455, 0.092, 0.155), (0.50, 0.058, 0.085), (0.545, 0.050, 0.055))]), *arms], dress, torso, 0.010, 6, 0.010)
    _garment(col, "collar", [_loft([(0.004, 0, z, a, a) for z, a in ((0.525, 0.060), (0.545, 0.063), (0.575, 0.060), (0.585, 0.052))])], trim, torso, 0.007, 2, 0)
    _garment(col, "gloves", [_limb([(0.35, s * 0.08, 0.235), (0.415, s * 0.045, 0.24)], [0.034, 0.036]) for s in (-1, 1)], trim, torso, 0.008, 3, 0)
    head = _head(col, torso, 0.565)
    _garment(col, "bun", [_loft([(-0.105, 0, z, a, a) for z, a in ((0.085, 0.02), (0.10, 0.042), (0.13, 0.052), (0.16, 0.042), (0.175, 0.02))])], bpy.data.materials["hair"], head, 0.007, 2, 0.004)
    hat = cs._empty(col, "hat", head, Vector((0.0, 0, 0.205)))
    hat.rotation_euler = (0, math.radians(7), 0)
    _garment(col, "brim", [_loft([(0.0, 0, z, a, a * 0.96) for z, a in ((-0.012, 0.175), (-0.010, 0.205), (0.002, 0.205), (0.006, 0.10), (0.030, 0.093), (0.080, 0.088), (0.092, 0.070))], 40)], straw, hat, 0.007, 2, 0.006)
    _garment(col, "band", [_loft([(0.0, 0, z, a, a) for z, a in ((0.008, 0.100), (0.012, 0.106), (0.038, 0.101), (0.042, 0.095))], 40)], silk, hat, 0.0055, 1, 0)
    _garment(col, "tails", [_limb([(-0.10, s * 0.012, 0.022), (-0.17, s * 0.03, 0.0), (-0.225, s * 0.05, -0.075), (-0.235, s * 0.06, -0.17)], [0.014, 0.015, 0.017, 0.019]) for s in (-1, 1)], silk, hat, 0.0065, 2, 0.006)
    return Person(root, torso, head)


COATS = (((0.17, 0.085, 0.035), (0.060, 0.040, 0.028)), ((0.12, 0.13, 0.125), (0.040, 0.042, 0.050)))


def boy(col: bpy.types.Collection, parent: Any, at: Point, look: int = 0, push: bool = False) -> Person:
    """A boy in a short coat and a cap. Seated; or standing at *at* (his feet) and leaning on his hands, with legs that can walk."""
    root = cs._empty(col, "boy", parent, Vector(at))
    coat_rgb, leg_rgb = COATS[look % 2]
    coat, wool, cap, boot = _cloth(f"coat{look}", coat_rgb), _cloth(f"wool{look}", leg_rgb), _cloth(f"cap{look}", tuple(1.5 * c for c in leg_rgb), 0.95, 500), _cloth("boot", (0.020, 0.013, 0.010), 0.4, 300, 0.0)
    k = 0.92 - 0.05 * look
    torso = cs._empty(col, "boy_torso", root, Vector((0, 0, 0.80 * k if push else 0.0)))
    torso.rotation_euler = (0, math.radians(40 if push else 4), 0)
    reach = [((0.03, 0.20, 0.36), (0.16, 0.21, 0.29), (0.40, 0.17, 0.36)), ((0.02, 0.20, 0.34), (0.09, 0.22, 0.17), (0.28, 0.11, 0.10))][0 if push else 1]
    arms = [_limb([(p[0] * k, s * p[1] * k, p[2] * k) for p in ((0.0, 0.15, 0.42), *reach)], [0.064, 0.058, 0.048, 0.040]) for s in (-1, 1)]
    _garment(col, "coat", [_loft([(0.0, 0, z * k, a * k, b * k) for z, a, b in ((-0.10, 0.135, 0.165), (0.05, 0.125, 0.155), (0.20, 0.118, 0.150), (0.36, 0.115, 0.165), (0.45, 0.088, 0.145), (0.50, 0.055, 0.075), (0.53, 0.048, 0.050))]), *arms], coat, torso, 0.010, 6, 0.012)
    head = _head(col, torso, 0.545 * k)
    if push:
        head.rotation_euler = (0, math.radians(-8), 0)
    _garment(col, "cap", [_loft([(0.0, 0, z, a, a) for z, a in ((0.185, 0.090), (0.20, 0.108), (0.225, 0.118), (0.25, 0.104), (0.262, 0.055))], 32), _loft([(0.095, 0, z, a, b) for z, a, b in ((0.182, 0.045, 0.062), (0.194, 0.048, 0.066))], 24)], cap, head, 0.0065, 2, 0.006)
    legs = []
    for s in (-1, 1):
        hip = cs._empty(col, "hip", root, Vector((0, s * 0.075 * k, (0.80 if push else 0.04) * k)))
        knee = cs._empty(col, "knee", hip, Vector((0, 0, -0.40 * k)))
        _garment(col, "thigh", [_limb([(0, 0, 0.02), (0, 0, -0.20 * k), (0, 0, -0.41 * k)], [0.080, 0.074, 0.060])], wool, hip, 0.010, 3, 0.012)
        _garment(col, "shin", [_limb([(0, 0, 0.0), (-0.01, 0, -0.12 * k), (0, 0, -0.30 * k)], [0.057, 0.050, 0.036])], wool, knee, 0.009, 3, 0.006)
        _garment(col, "boot", [_limb([(0, 0, -0.27 * k), (0.0, 0, -0.35 * k), (0.05, 0, -0.365 * k), (0.13, 0, -0.37 * k)], [0.040, 0.040, 0.038, 0.028])], boot, knee, 0.008, 2, 0)
        if not push:
            hip.rotation_euler, knee.rotation_euler = (0, math.radians(-88), 0), (0, math.radians(84), 0)
        legs.append((hip, knee))
    return Person(root, torso, head, legs, phase=1.7 * look)


def ride(people: Sequence[Person], frames: int, fps: float, rough: float = 1.0) -> None:
    """They sway and nod with the road, each in their own time."""
    for i, p in enumerate(people):
        lean, nod = p.torso.rotation_euler.copy(), p.head.rotation_euler.copy()
        for f in range(1, frames + 1):
            t, a = (f - 1) / fps, 2.1 * i + p.phase
            p.torso.rotation_euler = (lean.x + rough * math.radians(1.7 * math.sin(6.3 * t + a) + 0.7 * math.sin(15.1 * t + a)), lean.y + rough * math.radians(1.3 * math.sin(7.9 * t + 1.3 * a)), lean.z)
            p.head.rotation_euler = (nod.x - rough * math.radians(1.6 * math.sin(6.3 * t + a - 0.5)), nod.y + rough * math.radians(1.8 * math.sin(7.9 * t + a - 0.6)), nod.z + math.radians(9 * math.sin(0.9 * t + a)))
            for part in (p.torso, p.head):
                part.keyframe_insert("rotation_euler", frame=f)


def shove(people: Sequence[Person], frames: int, fps: float, speed: float, floor: Callable[[float], float] | None = None) -> None:
    """They push: long slow steps, the weight going into each one."""
    stride = 0.52
    for p in people:
        base = p.torso.location.copy()
        lean = p.torso.rotation_euler.y
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            w = math.pi * speed * t / stride + p.phase
            for i, (hip, knee) in enumerate(p.legs):
                a = w + math.pi * i
                swing = max(0.0, math.cos(a))
                hip.rotation_euler = (0, math.radians(2 - 27 * math.sin(a)), 0)
                knee.rotation_euler = (0, math.radians(14 + 46 * swing), 0)
                hip.keyframe_insert("rotation_euler", frame=f)
                knee.keyframe_insert("rotation_euler", frame=f)
            p.torso.location = base + Vector((0.012 * math.sin(2 * w), 0, 0.016 * math.cos(2 * w)))
            p.torso.rotation_euler = (math.radians(2.4 * math.sin(w)), lean + math.radians(2.5 * math.sin(2 * w)), 0)
            p.torso.keyframe_insert("location", frame=f)
            p.torso.keyframe_insert("rotation_euler", frame=f)
            if floor is not None:
                p.root.location.z = floor(t)
                p.root.keyframe_insert("location", index=2, frame=f)


def family(col: bpy.types.Collection, car: cs.Vehicle, frames: int, fps: float, rough: float = 1.0) -> list[Person]:
    """The three of them on the bench of the Patent-Motorwagen."""
    seat = 1.30
    people = [lady(col, car.body, (-0.20, 0.0, seat)), boy(col, car.body, (-0.20, -0.345, seat - 0.01), 0), boy(col, car.body, (-0.20, 0.345, seat - 0.01), 1)]
    ride(people, frames, fps, rough)
    return people



__all__ = ["Person", "boy", "family", "lady", "ride", "shove"]
