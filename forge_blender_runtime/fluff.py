"""Small furry storybook characters (bpy): a round chick with real strands of down, and a snowflake with a face.

Everything about a pose is a handful of numbers (``Pose``), written per frame by ``Chick.act``: where it stands, how squashed
it is, where it looks, how far its lids, beak and wings are open. What follows on its own is worked out, not posed: blinks,
down that lags behind a move and settles, a scarf end that swings, eyes that both turn to the same point (and so cross when
it sits on the beak).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from forge_blender_runtime import carstage as cs

R = 0.16                 # the ball of down, metres
LEG = 0.030
EYE_R = 0.0485
EYE_AT = (22.5, 12.0)    # degrees to the side, degrees up
GOLD, CREAM, BLUSH, BEAK, TEAL = (1.0, 0.47, 0.055), (1.0, 0.83, 0.55), (1.0, 0.36, 0.25), (1.0, 0.29, 0.02), (0.010, 0.27, 0.32)


SPEECH: dict[str, list[list[float]]] = {}  # who says what when in this shot: ``{"pom": [[from, to], ...]}``, one row a word


def talking(who: str, t: float) -> float | None:
    """How far a speaker's mouth is open: a word opens it about once a syllable. None for somebody with nothing to say here."""
    rows = SPEECH.get(who)
    if not rows:
        return None
    for a, b in rows:
        if a <= t <= b:
            beats = max(1, round((b - a) / 0.17))
            return 0.25 + 0.75 * abs(math.sin(math.pi * beats * (t - a) / max(0.05, b - a)))
    return 0.0


def direction(side: float, up: float) -> Vector:
    a, e = math.radians(side), math.radians(up)
    return Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)))


def _shape(n: np.ndarray) -> np.ndarray:
    """A direction from the middle to the skin: a ball, a little narrower on top and fuller below."""
    k = 1.0 - 0.085 * n[:, 2:3]
    return n * R * np.concatenate([k * 0.95, k * 0.95, np.full_like(k, 1.05)], axis=1)


def skin(d: Vector) -> Vector:
    return Vector(_shape(np.array([[d.x, d.y, d.z]]))[0].tolist())


def _strands(name: str, col: bpy.types.Collection, roots: np.ndarray, normals: np.ndarray, comb: np.ndarray, length: np.ndarray, colour: np.ndarray, mat: bpy.types.Material,
             width: float, seed: int, lag: bool = True) -> bpy.types.Object:
    """Thin tapering blades, shaded with the skin's own normals so together they look soft. Three shape keys bend the tips along
    each axis: that is how the down follows a movement."""
    rng = np.random.default_rng(seed)
    n = len(roots)

    def unit(v: np.ndarray) -> np.ndarray:
        return v / np.maximum(1e-9, np.linalg.norm(v, axis=1, keepdims=True))

    jitter = rng.normal(0, 1, (n, 3))
    d0 = unit(normals + 0.55 * comb + 0.26 * jitter)
    d1 = unit(d0 + 0.75 * comb + 0.20 * rng.normal(0, 1, (n, 3)))
    side = unit(np.cross(d0, unit(jitter + 0.01)))
    ln, w = length[:, None], width * (0.7 + 0.6 * rng.random((n, 1)))
    mid = roots + d0 * ln * 0.55
    tip = mid + d1 * ln * 0.55
    verts = np.stack([roots - side * w, roots + side * w, mid - side * w * 0.72, mid + side * w * 0.72, tip], axis=1).reshape(-1, 3)
    base = np.arange(n) * 5
    loops = np.stack([base, base + 1, base + 3, base + 2, base + 2, base + 3, base + 4], axis=1).ravel()
    starts = np.stack([np.arange(n) * 7, np.arange(n) * 7 + 4], axis=1).ravel()
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(verts))
    mesh.vertices.foreach_set("co", verts.astype(np.float32).ravel())
    mesh.loops.add(len(loops))
    mesh.loops.foreach_set("vertex_index", loops.astype(np.int32))
    mesh.polygons.add(2 * n)
    mesh.polygons.foreach_set("loop_start", starts.astype(np.int32))
    mesh.polygons.foreach_set("use_smooth", [True] * (2 * n))
    mesh.update(calc_edges=True)
    tone = np.repeat(colour, 5, axis=0) * np.tile(np.array([[0.78], [0.78], [0.98], [0.98], [1.12]]), (n, 1)) * np.repeat(0.88 + 0.24 * rng.random((n, 1)), 5, axis=0)
    layer = mesh.attributes.new("tint", "FLOAT_COLOR", "POINT")
    layer.data.foreach_set("color", np.concatenate([np.clip(tone, 0, 1), np.ones((5 * n, 1))], axis=1).astype(np.float32).ravel())
    shade = np.repeat(unit(normals + 0.18 * jitter), 5, axis=0)
    mesh.normals_split_custom_set_from_vertices(shade.tolist())
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    col.objects.link(o)
    if lag:
        o.shape_key_add(name="Basis")
        reach = np.repeat(length, 5) * np.tile(np.array([0, 0, 0.35, 0.35, 1.0]), n)
        for axis, key in enumerate(("x", "y", "z")):
            k = o.shape_key_add(name=key)
            k.slider_min, k.slider_max = -2.0, 2.0
            moved = verts.copy()
            moved[:, axis] += reach
            k.data.foreach_set("co", moved.astype(np.float32).ravel())
    return o


def _down() -> bpy.types.Material:
    mat = bpy.data.materials.get("down")
    if mat:
        return mat
    mat = bpy.data.materials.new("down")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    a = nt.nodes.new("ShaderNodeAttribute")
    a.attribute_name = "tint"
    nt.links.new(a.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.85
    b.inputs["Specular IOR Level"].default_value = 0.15
    b.inputs["Sheen Weight"].default_value = 0.35
    b.inputs["Sheen Roughness"].default_value = 0.4
    nt.links.new(a.outputs["Color"], b.inputs["Emission Color"])  # light passing through the down: a touch of its own colour in the shadows
    b.inputs["Emission Strength"].default_value = 0.17
    return mat


def _plain(name: str, rgb: Sequence[float], rough: float = 0.5, coat: float = 0.0, emit: float = 0.0, metal: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value, b.inputs["Metallic"].default_value = rough, coat, metal
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return mat


def ball(col: bpy.types.Collection, name: str, radius: float, mat: bpy.types.Material, parent: Any = None, at: Sequence[float] = (0, 0, 0), scale: Sequence[float] = (1, 1, 1),
         half: bool = False, seg: int = 40) -> bpy.types.Object:
    rings = seg // 2
    v, f = [], []
    top = rings if not half else rings // 2
    for i in range(top + 1):
        th = math.pi * i / rings
        for k in range(seg):
            a = 2 * math.pi * k / seg
            v.append((radius * scale[0] * math.sin(th) * math.cos(a), radius * scale[1] * math.sin(th) * math.sin(a), radius * scale[2] * math.cos(th)))
    for i in range(top):
        for k in range(seg):
            f.append((i * seg + k, (i + 1) * seg + k, (i + 1) * seg + (k + 1) % seg, i * seg + (k + 1) % seg))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(v, [], f)
    mesh.polygons.foreach_set("use_smooth", [True] * len(f))
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    o.location = at
    if parent is not None:
        o.parent = parent
    col.objects.link(o)
    return o


def _eye_material() -> bpy.types.Material:
    """Pupil, iris and white drawn by the angle from the way the eye looks (its own +X)."""
    mat = bpy.data.materials.get("eye")
    if mat:
        return mat
    mat = bpy.data.materials.new("eye")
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
    stops = ((0.0, (0.93, 0.92, 0.90)), (0.455, (0.93, 0.92, 0.90)), (0.475, (0.030, 0.010, 0.004)), (0.58, (0.13, 0.040, 0.008)), (0.69, (0.32, 0.105, 0.018)), (0.725, (0.004, 0.003, 0.003)), (1.0, (0.002, 0.002, 0.002)))
    e[0].position, e[0].color = stops[0][0], (*stops[0][1], 1)
    e[1].position, e[1].color = stops[-1][0], (*stops[-1][1], 1)
    for pos, rgb in stops[1:-1]:
        e.new(pos).color = (*rgb, 1)
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.12
    b.inputs["Coat Weight"].default_value = 1.0
    b.inputs["Coat Roughness"].default_value = 0.02
    return mat


@dataclass
class Pose:
    """One moment of the chick. Angles in degrees; ``look`` is a point in the world."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    lean: float = 0.0     # forward
    roll: float = 0.0     # towards its left
    squash: float = 1.0   # height; it keeps its volume
    look: tuple[float, float, float] | None = None
    lid: float = 0.0      # 0 wide open, 1 shut
    smile: float = 0.0    # the lower lids push up
    brow: float = 0.0     # -1 worried (inner ends up), +1 cross
    lift: float = 0.0     # the brows go up
    beak: float = 0.0
    wing_l: float = 0.0   # 0 folded, 1 straight out, above 1 raised
    wing_r: float = 0.0
    feet: float = 1.0     # 0 tucks them away (sitting, sliding)
    flip: float = 0.0     # the whole bird, feet and all, turned head over heels about its middle
    legs: float = 0.0     # the legs stretched by this many metres, for when they wave in the air
    kick: float = 0.0     # and scissored by this many degrees


CUT = 0.25  # metres in one frame: nobody moves like that, so it is a new take, and his down must not be blown over his scarf


@dataclass
class Chick:
    root: Any
    squash: Any
    body: Any
    fur: list[Any]
    eyes: list[Any]
    lids: list[tuple[Any, Any]]
    glints: list[Any]
    brows: list[Any]
    jaw: Any
    wings: list[Any]
    feet: list[Any]
    scarf: list[Any] = field(default_factory=list)
    tuft: Any = None

    def act(self, scene: bpy.types.Scene, frames: int, fps: float, at: Callable[[float], Pose], blinks: Sequence[float] = (), seed: int = 1) -> None:
        """Write every frame. ``blinks``: times in seconds; with none given it blinks by itself every two or three seconds."""
        rng = np.random.default_rng(seed)
        times = list(blinks)
        if not blinks:
            t = 0.7 + 1.2 * rng.random()
            while t < frames / fps:
                times.append(t)
                t += 1.7 + 1.9 * rng.random()
        lag, speed, last, lastv = Vector(), Vector(), None, Vector()
        swing = swing_v = 0.0
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            p = at(t)
            shut = max([0.0, *(1 - abs((t - b) / 0.085) if abs(t - b) < 0.085 else 0.0 for b in times)])
            shut = min(1.0, shut * 1.5)
            s = max(0.3, p.squash)
            middle = Vector((0, 0, (R * 1.05 + LEG) * s))
            over = Matrix.Rotation(math.radians(p.yaw), 3, "Z") @ Matrix.Rotation(math.radians(p.flip), 3, "Y")
            stand = Vector((p.x, p.y, p.z)) + middle - over @ middle
            self.root.location = stand
            self.root.rotation_euler = (0, math.radians(p.flip), math.radians(p.yaw))
            self.squash.scale = (s**-0.5, s**-0.5, s)
            self.body.rotation_euler = (math.radians(-p.roll), math.radians(p.lean), 0)
            here = Vector((p.x, p.y, p.z + (R * 1.05 + LEG) * s))
            if last is not None and (here - last).length > CUT:
                lag, speed, last, lastv, swing, swing_v = Vector(), Vector(), None, Vector(), 0.0, 0.0
            v = (here - last) * fps if last is not None else Vector()
            push = (v - lastv) * 0.5 + v * 0.35 if last is not None else Vector()
            last, lastv = here, v
            for _ in range(4):  # a damped spring, four small steps a frame
                dt = 1 / (4 * fps)
                speed += ((-push * 1.1 - lag) * 210.0 - speed * 13.0) * dt
                lag += speed * dt
                swing_v += ((-push.length * 0.9 - swing) * 90.0 - swing_v * 7.0) * dt
                swing += swing_v * dt
            local = over.inverted() @ lag
            for o in self.fur:
                for axis, key in enumerate(("x", "y", "z")):
                    k = o.data.shape_keys.key_blocks[key]
                    k.value = max(-1.0, min(1.0, local[axis]))
                    k.keyframe_insert("value", frame=f)
            to_body = (Matrix.Translation(stand) @ over.to_4x4() @ Matrix.Diagonal((s**-0.5, s**-0.5, s, 1)) @ Matrix.Translation(self.body.location)
                       @ Matrix.Rotation(math.radians(p.lean), 4, "Y") @ Matrix.Rotation(math.radians(-p.roll), 4, "X"))
            target = to_body.inverted() @ Vector(p.look) if p.look else Vector((3.0, 0, 0.3))
            for i, eye in enumerate(self.eyes):
                d = (target - eye.location).normalized()
                home = 1 if eye.location.y > 0 else -1
                yaw = max(-34.0, min(34.0, math.degrees(math.atan2(d.y, max(0.05, d.x)))))
                pitch = max(-26.0, min(30.0, math.degrees(math.asin(max(-1, min(1, d.z))))))
                eye.rotation_euler = (0, math.radians(-pitch), math.radians(yaw))
                close = max(p.lid, shut)
                upper, lower = self.lids[i]
                upper.rotation_euler = (0, math.radians((-52 - 6 * p.lift) * (1 - close) + 29 * close), math.radians(home * 14))
                lower.rotation_euler = (0, math.radians(180 + (52 - 34 * p.smile) * (1 - close) + 24 * close), math.radians(home * 14))
                glint = self.glints[i]
                glint.scale = (max(0.001, 1 - 1.6 * close),) * 3  # a shut eye has no spark in it
                glint.keyframe_insert("scale", frame=f)
                brow = self.brows[i]
                brow.location = brow["home"][:]
                brow.location.z += 0.012 * p.lift - 0.004 * abs(p.brow)
                brow.rotation_euler = (math.radians(home * (28 * p.brow - 7)), 0, math.radians(home * EYE_AT[0]))
                for o in (eye, upper, lower, brow):
                    o.keyframe_insert("rotation_euler", frame=f)
                brow.keyframe_insert("location", frame=f)
            said = talking("pom", t)
            self.jaw.rotation_euler = (0, math.radians(4 + 34 * (p.beak if said is None else 0.15 * p.beak + 0.85 * said)), 0)
            self.jaw.keyframe_insert("rotation_euler", frame=f)
            for wing, amount, side in zip(self.wings, (p.wing_l, p.wing_r), (1, -1), strict=True):
                wing.rotation_euler = (math.radians(side * (100.0 * amount - 6.0)), math.radians(8 * (1 - amount)), math.radians(side * -14 * amount))
                wing.keyframe_insert("rotation_euler", frame=f)
            for foot in self.feet:
                foot.scale = (max(0.01, p.feet),) * 3
                foot.location.z = -p.legs
                foot.rotation_euler = (0, math.radians(p.kick if foot.location.y > 0 else -p.kick), 0)
                for path in ("scale", "location", "rotation_euler"):
                    foot.keyframe_insert(path, frame=f)
            for k, o in enumerate(self.scarf):
                o.rotation_euler = (math.radians(6 * math.sin(t * 2.3 + k) + 30 * local.y), math.radians(14 - 70 * max(-0.9, min(0.9, local.x + 0.35 * swing)) * (0.6 + 0.6 * k)), 0)
                o.keyframe_insert("rotation_euler", frame=f)
            if self.tuft:
                self.tuft.rotation_euler = (math.radians(42 * local.y), math.radians(-46 * local.x + 5 * math.sin(t * 3.1)), 0)
                self.tuft.keyframe_insert("rotation_euler", frame=f)
            for o, paths in ((self.root, ("location", "rotation_euler")), (self.squash, ("scale",)), (self.body, ("rotation_euler",))):
                for path in paths:
                    o.keyframe_insert(path, frame=f)

    @staticmethod
    def beak_tip(p: Pose) -> Vector:
        """Where the end of the beak is in a pose: what lands there must know."""
        s = p.squash
        m = (Matrix.Translation((p.x, p.y, p.z)) @ Matrix.Rotation(math.radians(p.yaw), 4, "Z") @ Matrix.Diagonal((s**-0.5, s**-0.5, s, 1)) @ Matrix.Translation((0, 0, R * 1.05 + LEG))
             @ Matrix.Rotation(math.radians(p.lean), 4, "Y") @ Matrix.Rotation(math.radians(-p.roll), 4, "X"))
        return m @ (skin(direction(0, -3)) + Vector((0.052, 0, 0.004)))


def chick(col: bpy.types.Collection, strands: int = 92000, scarf: bool = True) -> Chick:
    """Pom: +X is forward, the feet are on z = 0."""
    down = _down()
    root = cs._empty(col, "pom")
    squash = cs._empty(col, "pom_squash", root)
    body = cs._empty(col, "pom_body", squash, Vector((0, 0, R * 1.05 + LEG)))
    rng = np.random.default_rng(7)
    n = rng.normal(0, 1, (strands, 3))
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    side = np.degrees(np.arctan2(n[:, 1], n[:, 0]))
    up = np.degrees(np.arcsin(np.clip(n[:, 2], -1, 1)))

    def away(s0: float, u0: float) -> np.ndarray:
        d = direction(s0, u0)
        return np.degrees(np.arccos(np.clip(n @ np.array([d.x, d.y, d.z]), -1, 1)))

    eye_d = np.minimum(away(*EYE_AT), away(-EYE_AT[0], EYE_AT[1]))
    beak_d = away(0, -3)
    length = 0.036 * np.ones(strands)
    length *= np.clip((eye_d - 15.0) / 16.0, 0.0, 1.0) ** 0.8
    length *= np.clip((beak_d - 7.0) / 14.0, 0.0, 1.0) ** 0.7
    length *= 1.0 - 0.34 * np.exp(-(away(0, 5) / 38.0) ** 2)
    length *= 1.0 + 0.45 * np.clip((up - 55) / 35, 0, 1)
    keep = length > 0.004
    face = np.clip(1.25 - np.maximum(np.abs(side) / 52.0, np.abs(up + 2) / 34.0), 0, 0.35) / 0.35
    brow_dip = np.exp(-(side / 11.0) ** 2) * np.clip((up - 14) / 12.0, 0, 1)  # the gold comes down between the eyes: a heart-shaped face
    belly = np.clip((-up - 4) / 22.0, 0, 1) * np.clip((78 - np.abs(side)) / 26.0, 0, 1)
    pale = np.clip(np.maximum(face * (1 - brow_dip), belly), 0, 1)[:, None]
    colour = np.array(GOLD) * (1 - pale) + np.array(CREAM) * pale
    blush = np.exp(-(np.minimum(away(47, -9), away(-47, -9)) / 9.5) ** 2)[:, None] * 0.62
    colour = colour * (1 - blush) + np.array(BLUSH) * blush
    comb = np.stack([-0.50 * np.ones(strands), 0.25 * np.sign(n[:, 1]) * np.abs(n[:, 1]), -0.42 * np.ones(strands)], axis=1)
    for s0 in (EYE_AT[0], -EYE_AT[0]):  # combed away from the eyes, so none hangs over them
        d = direction(s0, EYE_AT[1])
        k = np.exp(-((away(s0, EYE_AT[1]) - 20) / 12.0) ** 2)[:, None]
        comb = comb * (1 - k) + 1.6 * k * (n - np.array([d.x, d.y, d.z]))
    fur = [_strands("pom_down", col, _shape(n)[keep] * 0.985, n[keep], comb[keep], length[keep], colour[keep], down, 0.00078, 3)]
    fur[0].parent = body

    skin_mat = _plain("pom_skin", (0.95, 0.52, 0.14), 0.9)
    inner = ball(col, "pom_ball", 1.0, skin_mat, body, seg=64)
    co = np.empty(len(inner.data.vertices) * 3)
    inner.data.vertices.foreach_get("co", co)
    inner.data.vertices.foreach_set("co", (_shape(co.reshape(-1, 3)) * 0.985).ravel())
    # the face around the eyes is cream under the down too
    cream = _plain("pom_face", (1.0, 0.80, 0.52), 0.9)
    inner.data.materials.append(cream)
    for poly in inner.data.polygons:
        c = poly.center.normalized()
        if abs(math.degrees(math.atan2(c.y, c.x))) < 50 and -34 < math.degrees(math.asin(max(-1, min(1, c.z)))) < 30:
            poly.material_index = 1

    eyes, lids, glints, brows = [], [], [], []
    lash_mat = _plain("pom_lash", (0.055, 0.016, 0.006), 0.8)
    lid_mat, brow_mat = _plain("pom_lid", (1.0, 0.56, 0.17), 0.8), _plain("pom_brow", (0.34, 0.10, 0.018), 0.9)
    for home in (1, -1):
        d = direction(home * EYE_AT[0], EYE_AT[1])
        c = skin(d) * 0.80
        eye = ball(col, "pom_eye", EYE_R, _eye_material(), body, c, seg=56)
        eyes.append(eye)
        pair = [ball(col, "pom_lid", EYE_R * 1.045, lid_mat, body, c, half=True, seg=48) for _ in range(2)]
        pair[1].data.materials[0] = cream  # the lower lid is part of the pale face
        lids.append((pair[0], pair[1]))
        line = bpy.data.curves.new("pom_lash", "CURVE")  # along the edge of the upper lid: it frames an open eye and draws a shut one
        line.dimensions, line.bevel_depth, line.bevel_resolution = "3D", 0.0024, 3
        sp = line.splines.new("POLY")
        sp.points.add(28)
        for i, q in enumerate(sp.points):
            a = math.radians(-82 + 164 * i / 28)
            q.co = (EYE_R * 1.10 * math.cos(a), EYE_R * 1.10 * math.sin(a), 0, 1)
            q.radius = 0.25 + 0.75 * math.cos(a) ** 0.5
        line.materials.append(lash_mat)
        lash = bpy.data.objects.new("pom_lash", line)
        lash.parent = pair[0]
        col.objects.link(lash)
        m = 5200  # the same down on the lid, so a shut eye is part of the face and not a ball
        q = rng.normal(0, 1, (m, 3))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        q[:, 2] = np.abs(q[:, 2])
        gold = np.clip((q[:, 2:3] - 0.15) / 0.6, 0, 1)
        fuzz = _strands("pom_lid_down", col, q * EYE_R * 1.04, q, np.tile([[0.55, 0.0, -0.35]], (m, 1)), 0.0085 * (0.6 + 0.6 * rng.random(m)), np.array(CREAM) * (1 - gold) + np.array(GOLD) * gold, down, 0.0007, 17 + home, lag=False)
        fuzz.parent = pair[0]
        glint = ball(col, "pom_glint", 0.0082, _plain("glint", (1, 1, 1), 0.2, emit=3.0), body, c + direction(home * 6, 38) * EYE_R * 1.0, (0.35, 1, 1), seg=16)
        glint.rotation_euler = (0, math.radians(-38), math.radians(home * 6))
        glints.append(glint)
        b = ball(col, "pom_brow", 0.017, brow_mat, body, scale=(0.28, 1.0, 0.27), seg=20)
        at = c + direction(home * 27, 62) * EYE_R * 1.28
        b.location = at
        b["home"] = at[:]
        brows.append(b)

    beak_mat = _plain("pom_beak", BEAK, 0.42, 0.12, emit=0.06)

    def cone(name: str, long: float, wide: float, tall: float, hook: float) -> bpy.types.Object:
        v, f, seg, rings = [], [], 28, 9
        for i in range(rings + 1):
            u = i / rings
            k = (1 - u**1.7) if i < rings else 0.0
            for a in range(seg):
                th = 2 * math.pi * a / seg
                v.append((long * u, wide * k * math.cos(th), tall * k * math.sin(th) + hook * u * u))
        for i in range(rings):
            for a in range(seg):
                f.append((i * seg + a, i * seg + (a + 1) % seg, (i + 1) * seg + (a + 1) % seg, (i + 1) * seg + a))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(v, [], f)
        mesh.polygons.foreach_set("use_smooth", [True] * len(f))
        mesh.materials.append(beak_mat)
        o = bpy.data.objects.new(name, mesh)
        o.parent = body
        col.objects.link(o)
        return o

    root_at = skin(direction(0, -3)) - Vector((0.012, 0, 0))
    upper = cone("pom_beak", 0.064, 0.021, 0.0145, -0.008)
    upper.location = root_at + Vector((0, 0, 0.005))
    jaw = cone("pom_jaw", 0.050, 0.0175, 0.0085, 0.001)
    jaw.location = root_at + Vector((0, 0, -0.004))
    ball(col, "pom_mouth", 0.0125, _plain("pom_mouth", (0.35, 0.03, 0.03), 0.6), body, root_at + Vector((0.012, 0, 0)), (1, 1.15, 0.55), seg=20)

    wings = []
    for home in (1, -1):
        d = direction(home * 97, -2)
        pivot = cs._empty(col, "pom_wing", body, skin(direction(home * 97, 14)) * 0.93)
        m = 9000
        q = rng.normal(0, 1, (m, 3))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        size = np.array([0.062, 0.020, 0.074])
        roots = q * size + np.array([0, home * 0.010, -0.062])
        nn = q / size
        nn /= np.linalg.norm(nn, axis=1, keepdims=True)
        tone = np.repeat(np.array([GOLD]) * 0.92, m, axis=0)
        w = _strands("pom_wing_down", col, roots, nn, np.tile([[-0.25, 0.0, -0.95]], (m, 1)), np.full(m, 0.028), tone, down, 0.00082, 11 + home)
        w.parent = pivot
        fur.append(w)
        ball(col, "pom_wing_core", 1.0, skin_mat, pivot, (0, home * 0.010, -0.062), tuple(size * 0.97), seg=28)
        wings.append(pivot)
        assert d

    feet = []
    for home in (1, -1):
        foot = cs._empty(col, "pom_foot", root, Vector((0.026, home * 0.052, 0)))
        ball(col, "pom_shin", 0.0085, beak_mat, foot, (-0.006, 0, 0.030), (1, 1, 3.6), seg=16)
        for turn in (-32, 0, 32):
            toe = ball(col, "pom_toe", 0.0095, beak_mat, foot, (0, 0, 0), (2.7, 0.9, 0.78), seg=18)
            a = math.radians(turn)
            toe.location = (0.024 * math.cos(a), 0.024 * math.sin(a), 0.0075)
            toe.rotation_euler = (0, 0, a)
        feet.append(foot)

    # three soft plumes on the crown
    tuft = cs._empty(col, "pom_tuft", body, skin(direction(180, 84)))
    m = 900
    t0 = rng.random(m)
    fan = rng.normal(0, 0.22, m)
    ang = np.choose(rng.integers(0, 3, m), [-0.55, 0.0, 0.5]) + fan * 0.5
    roots = np.stack([-0.022 * t0 - 0.006 * rng.random(m), 0.045 * np.sin(ang) * t0, 0.062 * t0 * np.cos(ang)], axis=1)
    nn = np.stack([-0.4 * np.ones(m), np.sin(ang), np.cos(ang)], axis=1)
    plume = _strands("pom_plume", col, roots, nn / np.linalg.norm(nn, axis=1, keepdims=True), np.tile([[-0.45, 0, 0.35]], (m, 1)), 0.030 * (0.6 + 0.6 * rng.random(m)), np.repeat([GOLD], m, axis=0), down, 0.0012, 5, lag=False)
    plume.parent = tuft

    ends = _scarf(col, body) if scarf else []
    return Chick(root, squash, body, fur, eyes, lids, glints, brows, jaw, wings, feet, ends, tuft)


def _knit() -> bpy.types.Material:
    """Rows of little V stitches."""
    mat = bpy.data.materials.get("knit")
    if mat:
        return mat
    mat = _plain("knit", TEAL, 0.95)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]

    def math_node(op: str, one: Any, two: Any = None) -> Any:
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((one, two)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                nt.links.new(v, n.inputs[i])
        return n.outputs[0]

    uv, sep = nt.nodes.new("ShaderNodeUVMap"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs[0], sep.inputs[0])
    across = math_node("PINGPONG", math_node("MULTIPLY", sep.outputs[1], 8.0), 0.5)  # 0 between two columns, 0.5 on the spine of one
    along = math_node("ADD", math_node("MULTIPLY", sep.outputs[0], 7.0), math_node("MULTIPLY", across, 1.5))
    stitch = math_node("MULTIPLY", math_node("PINGPONG", along, 0.5), 2.0)
    groove = math_node("MINIMUM", math_node("MULTIPLY", across, 5.0), 1.0)
    high = math_node("MULTIPLY", math_node("POWER", stitch, 0.6), groove)
    bump, mix = nt.nodes.new("ShaderNodeBump"), nt.nodes.new("ShaderNodeMix")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 1.0, 0.004
    mix.data_type = "RGBA"
    mix.inputs[6].default_value, mix.inputs[7].default_value = (TEAL[0] * 0.30, TEAL[1] * 0.30, TEAL[2] * 0.30, 1), (TEAL[0] * 1.9, TEAL[1] * 1.6, TEAL[2] * 1.6, 1)
    nt.links.new(high, bump.inputs["Height"])
    nt.links.new(high, mix.inputs[0])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    nt.links.new(bump.outputs[0], b.inputs["Normal"])
    b.inputs["Sheen Weight"].default_value = 0.6
    return mat


def _scarf(col: bpy.types.Collection, body: Any) -> list[Any]:
    """A knitted ring below the face and two short ends, each on its own hinge."""
    mat = _knit()
    seg, ring = 72, 16
    v, f, uv = [], [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        c = skin(direction(math.degrees(a), -31 - 7 * math.cos(a)))
        out = Vector((c.x, c.y, 0)).normalized()
        c = c + out * 0.012 + Vector((0, 0, 0.004 * math.sin(4 * a)))
        for k in range(ring):
            b = 2 * math.pi * k / ring
            r = 0.0235 * (1 + 0.07 * math.sin(3 * a + 1.3) + 0.05 * math.sin(2 * b + 5 * a))
            v.append(tuple(c + out * r * 1.05 * math.cos(b) + Vector((0, 0, 1)) * r * math.sin(b)))
            uv.append((i / 5.0, k / ring * 1.3))
    for i in range(seg):
        for k in range(ring):
            f.append((i * ring + k, ((i + 1) % seg) * ring + k, ((i + 1) % seg) * ring + (k + 1) % ring, i * ring + (k + 1) % ring))
    mesh = bpy.data.meshes.new("scarf")
    mesh.from_pydata(v, [], f)
    layer = mesh.uv_layers.new(name="UVMap")
    for p in mesh.polygons:  # by face, so the seam does not smear
        i, k = p.index // ring, p.index % ring
        for li, (du, dk) in zip(p.loop_indices, ((0, 0), (1, 0), (1, 1), (0, 1)), strict=True):
            layer.data[li].uv = ((i + du) / 5.0, (k + dk) / ring * 1.3)
    mesh.polygons.foreach_set("use_smooth", [True] * len(f))
    mesh.materials.append(mat)
    o = bpy.data.objects.new("scarf", mesh)
    o.parent = body
    col.objects.link(o)
    ends = []
    for side, long in ((27, 0.082), (40, 0.064)):
        hinge = cs._empty(col, "scarf_end", body, skin(direction(side, -36)) + direction(side, 0) * 0.036)
        w, t = 0.021, 0.0065
        n = 8
        vv, ff = [], []
        for i in range(n + 1):
            z = -long * i / n
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                vv.append((sy * t + 0.010 * math.sin(i / n * 2.0), sx * w * (0.75 + 0.25 * i / n), z))
        for i in range(n):
            for s in range(4):
                a, b = i * 4 + s, i * 4 + (s + 1) % 4
                ff.append((a, b, b + 4, a + 4))
        ff += [(0, 1, 2, 3), (n * 4, n * 4 + 3, n * 4 + 2, n * 4 + 1)]
        em = bpy.data.meshes.new("scarf_end")
        em.from_pydata(vv, [], ff)
        el = em.uv_layers.new(name="UVMap")
        for loop in em.loops:
            c = em.vertices[loop.vertex_index].co
            el.data[loop.index].uv = (-c.z * 15, c.y * 17)
        em.materials.append(mat)
        e = bpy.data.objects.new("scarf_end", em)
        bev = e.modifiers.new("round", "BEVEL")
        bev.width, bev.segments = 0.004, 2
        e.rotation_euler = (0, 0, math.radians(side))
        e.parent = hinge
        col.objects.link(e)
        ends.append(hinge)
    return ends


# ── the snowflake ────────────────────────────────────────


@dataclass
class Flake:
    root: Any
    face: Any
    halo: Any
    lamp: Any
    lids: list[Any]
    mouth: Any
    size: float

    def act(self, scene: bpy.types.Scene, frames: int, fps: float, at: Callable[[float], dict[str, Any]], blinks: Sequence[float] = (1.1, 3.4, 5.9)) -> None:
        """``at(t)``: ``pos``, ``spin`` (degrees), ``face`` (azimuth it faces), ``tilt``, ``scale``, ``glow`` and ``droop`` (0-1, melting)."""
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            k = at(t)
            size = float(k.get("scale", 1.0))
            droop = float(k.get("droop", 0.0))
            self.root.location = k["pos"]
            self.root.rotation_euler = (math.radians(k.get("spin", 0.0)), math.radians(k.get("tilt", 0.0)), math.radians(k.get("face", 0.0)))
            self.root.scale = (size, size * (1 + 0.10 * droop), size * (1 - 0.25 * droop))
            self.face.rotation_euler = (math.radians(-k.get("spin", 0.0)), 0, 0)  # the arms turn, the face stays upright
            g = float(k.get("glow", 1.0))
            self.lamp.data.energy = 1.1 * g * size**2
            self.halo.scale = (size * (0.9 + 0.1 * g),) * 3
            self.halo.location = k["pos"]
            self.halo.hide_render = g < 0.02 or size < 0.02
            shut = any(abs(t - b) < 0.07 for b in blinks)
            for lid in self.lids:
                lid.scale = (1, 1, 0.12 if shut or k.get("sleep") else 1.0)
                lid.keyframe_insert("scale", frame=f)
            said = talking("lumi", t) or 0.0
            self.mouth.scale = (1, 0.65 + 0.35 * said, max(0.02, said))
            self.mouth.keyframe_insert("scale", frame=f)
            for o, path in ((self.root, "location"), (self.root, "rotation_euler"), (self.root, "scale"), (self.face, "rotation_euler"), (self.halo, "scale"), (self.halo, "location"),
                            (self.halo, "hide_render"), (self.lamp.data, "energy")):
                o.keyframe_insert(path, frame=f)


def flake(scene: bpy.types.Scene, col: bpy.types.Collection, size: float = 0.066) -> Flake:
    """Lumi: a six-armed crystal in the plane across +X, with a small face that always stays upright."""
    root = cs._empty(col, "lumi")
    ice = _plain("ice", (0.30, 0.66, 1.0), 0.16, 0.8, emit=0.50)
    b = ice.node_tree.nodes["Principled BSDF"]
    b.inputs["Emission Color"].default_value = (0.16, 0.54, 1.0, 1)

    def bar(p: tuple[float, float], q: tuple[float, float], w0: float, w1: float, thick: float) -> None:
        d = Vector((q[0] - p[0], q[1] - p[1]))
        nrm = Vector((-d.y, d.x)).normalized()
        end = Vector(q) + d.normalized() * w1 * 0.9
        ring = [Vector(p) + nrm * w0, Vector(q) + nrm * w1, end, Vector(q) - nrm * w1, Vector(p) - nrm * w0]
        v = [(x, c.x * size, c.y * size) for x in (-thick * size, thick * size) for c in ring]
        f = [tuple(range(5)), tuple(range(9, 4, -1)), *[(i, 5 + i, 5 + (i + 1) % 5, (i + 1) % 5) for i in range(5)]]
        mesh = bpy.data.meshes.new("arm")
        mesh.from_pydata(v, [], f)
        mesh.materials.append(ice)
        o = bpy.data.objects.new("arm", mesh)
        m = o.modifiers.new("round", "BEVEL")
        m.width, m.segments = 0.03 * size, 3
        o.parent = root
        col.objects.link(o)

    for i in range(6):
        a = math.radians(30 + 60 * i)

        def pt(r: float, off: float = 0.0, base: float = a) -> tuple[float, float]:
            return (r * math.cos(base) - off * math.sin(base), r * math.sin(base) + off * math.cos(base))

        bar(pt(0.2), pt(0.97), 0.085, 0.052, 0.062)
        for r, long in ((0.50, 0.27), (0.74, 0.18)):
            for s in (1, -1):
                bar(pt(r), pt(r + long * 0.62, s * long * 0.80), 0.045, 0.034, 0.05)
    ball(col, "lumi_heart", 0.37 * size, ice, root, (0, 0, 0), (0.42, 1, 1), seg=36)
    face = cs._empty(col, "lumi_face", root)
    dark, pink = _plain("lumi_eye", (0.006, 0.012, 0.035), 0.12, 1.0), _plain("lumi_cheek", (0.95, 0.42, 0.55), 0.6, emit=0.25)
    lids = []
    for s in (1, -1):
        e = ball(col, "lumi_eye", 0.066 * size, dark, face, (0.145 * size, s * 0.135 * size, 0.045 * size), (0.5, 1, 1.35), seg=20)
        ball(col, "lumi_glint", 0.018 * size, _plain("glint", (1, 1, 1), 0.2, emit=3.0), e, (0.035 * size, 0.018 * size, 0.045 * size), seg=10)
        ball(col, "lumi_cheek", 0.05 * size, pink, face, (0.128 * size, s * 0.225 * size, -0.055 * size), (0.3, 1, 0.7), seg=16)
        lids.append(e)
    data = bpy.data.curves.new("smile", "CURVE")
    data.dimensions, data.bevel_depth, data.bevel_resolution = "3D", 0.014 * size, 3
    sp = data.splines.new("POLY")
    sp.points.add(12)
    for i, p in enumerate(sp.points):
        a = math.radians(205 + 130 * i / 12)
        p.co = (0.162 * size, 0.085 * size * math.cos(a), -0.015 * size + 0.085 * size * math.sin(a), 1)
    data.materials.append(dark)
    smile = bpy.data.objects.new("smile", data)
    smile.parent = face
    col.objects.link(smile)

    mouth = ball(col, "lumi_mouth", 0.075 * size, dark, face, (0.135 * size, 0, -0.095 * size), (0.45, 1, 0.85), seg=20)

    lamp_data = bpy.data.lights.new("lumi_light", "POINT")
    lamp_data.color, lamp_data.shadow_soft_size, lamp_data.specular_factor = (0.45, 0.78, 1.0), 0.03, 0.0  # no hard dot in his pupils
    lamp = bpy.data.objects.new("lumi_light", lamp_data)
    lamp.parent = root
    lamp.location = (0.05, 0, 0)
    col.objects.link(lamp)

    mesh = bpy.data.meshes.new("halo")
    h = size * 2.3
    mesh.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    mat = bpy.data.materials.new("halo")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tc, ln, ramp, clear, shine, mix, out = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "VectorMath", "MapRange", "BsdfTransparent", "Emission", "MixShader", "OutputMaterial"))
    ln.operation = "LENGTH"
    ramp.interpolation_type = "SMOOTHERSTEP"
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = h * 0.98, h * 0.10
    ramp.inputs["To Max"].default_value = 0.26
    shine.inputs["Color"].default_value, shine.inputs["Strength"].default_value = (0.42, 0.76, 1.0, 1), 1.0
    nt.links.new(tc.outputs["Object"], ln.inputs[0])
    nt.links.new(ln.outputs["Value"], ramp.inputs["Value"])
    nt.links.new(ramp.outputs[0], mix.inputs[0])
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(shine.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    mat.surface_render_method = "BLENDED"
    mesh.materials.append(mat)
    halo = bpy.data.objects.new("halo", mesh)
    halo.visible_shadow = False
    col.objects.link(halo)
    return Flake(root, face, halo, lamp, lids, mouth, size)


# ── the bee ──────────────────────────────────────────────

BEE = np.array([0.060, 0.052, 0.050])  # half its length, width and height, metres


@dataclass
class Bee:
    root: Any
    body: Any
    fur: Any
    eyes: list[Any]
    lids: list[tuple[Any, Any]]
    wings: list[Any]
    feelers: list[Any]
    legs: list[Any]
    mouth: Any

    def act(self, frames: int, fps: float, at: Callable[[float], dict[str, Any]], blinks: Sequence[float] = (0.9, 2.6, 4.7)) -> None:
        """``at(t)``: ``pos``, ``yaw``, ``pitch`` and ``roll`` in degrees, ``look`` (a point), ``lid`` (0-1), ``rest`` (its wings are still)."""
        lag, speed, last, lastv = Vector(), Vector(), None, Vector()
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            k = at(t)
            here = Vector(k["pos"])
            turn = (math.radians(k.get("roll", 0.0)), math.radians(k.get("pitch", 0.0)), math.radians(k.get("yaw", 0.0)))
            self.root.location, self.root.rotation_euler = here, turn
            if last is not None and (here - last).length > CUT:
                lag, speed, last, lastv = Vector(), Vector(), None, Vector()
            v = (here - last) * fps if last is not None else Vector()
            push = (v - lastv) * 0.5 + v * 0.35 if last is not None else Vector()
            last, lastv = here, v
            for _ in range(4):
                speed += ((-push * 0.9 - lag) * 230.0 - speed * 12.0) / (4 * fps)
                lag += speed / (4 * fps)
            facing = Matrix.LocRotScale(here, Euler(turn), None)
            local = facing.to_3x3().inverted() @ lag
            for axis, key in enumerate(("x", "y", "z")):
                block = self.fur.data.shape_keys.key_blocks[key]
                block.value = max(-1.0, min(1.0, local[axis]))
                block.keyframe_insert("value", frame=f)
            target = facing.inverted() @ Vector(k["look"]) if k.get("look") else Vector((3.0, 0, 0))
            shut = min(1.0, max([0.0, *(1.5 * (1 - abs(t - b) / 0.085) for b in blinks if abs(t - b) < 0.085)]))
            close = max(float(k.get("lid", 0.0)), shut)
            for i, eye in enumerate(self.eyes):
                d = (target - eye.location).normalized()
                yaw = max(-36.0, min(36.0, math.degrees(math.atan2(d.y, max(0.05, d.x)))))
                up = max(-28.0, min(32.0, math.degrees(math.asin(max(-1, min(1, d.z))))))
                eye.rotation_euler = (0, math.radians(-up), math.radians(yaw))
                upper, lower = self.lids[i]
                upper.rotation_euler = (0, math.radians(-58 * (1 - close) + 29 * close), 0)
                lower.rotation_euler = (0, math.radians(180 + 42 * (1 - close) + 24 * close), 0)
                for o in (eye, upper, lower):
                    o.keyframe_insert("rotation_euler", frame=f)
            for i, wing in enumerate(self.wings):  # too fast to follow: another angle in every frame
                beat = -24.0 if k.get("rest") else (30, -26, 14, -34, 24)[(f + 2 * i) % 5]
                side = 1 if i % 2 == 0 else -1
                wing.rotation_euler = (math.radians(side * (46 + beat)), math.radians(-16), math.radians(side * (16 if i < 2 else 44)))
                wing.keyframe_insert("rotation_euler", frame=f)
            for i, o in enumerate((*self.feelers, *self.legs)):
                o.rotation_euler = (math.radians(26 * local.y + 4 * math.sin(5 * t + i)), math.radians(-60 * max(-0.8, min(0.8, local.x)) + 5 * math.sin(4 * t + 2 * i)), 0)
                o.keyframe_insert("rotation_euler", frame=f)
            said = talking("bizz", t) or 0.0
            self.mouth.scale = (1, 0.7 + 0.3 * said, max(0.02, said))
            self.mouth.keyframe_insert("scale", frame=f)
            for path in ("location", "rotation_euler"):
                self.root.keyframe_insert(path, frame=f)


def bee(col: bpy.types.Collection, strands: int = 30000) -> Bee:
    """Bizz: round, striped and much too heavy for four very small wings. +X is forward, the origin is his middle."""
    root = cs._empty(col, "bizz")
    down = _down()
    rng = np.random.default_rng(23)
    n = rng.normal(0, 1, (strands, 3))
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    side, up = np.degrees(np.arctan2(n[:, 1], n[:, 0])), np.degrees(np.arcsin(np.clip(n[:, 2], -1, 1)))
    eye_at = (25.0, 15.0)

    def away(s0: float, u0: float) -> np.ndarray:
        d = direction(s0, u0)
        return np.degrees(np.arccos(np.clip(n @ np.array([d.x, d.y, d.z]), -1, 1)))

    length = 0.0125 * np.clip((np.minimum(away(*eye_at), away(-eye_at[0], eye_at[1])) - 16) / 12, 0, 1) * np.clip((away(0, -20) - 13) / 12, 0, 1)
    keep = length > 0.0012
    band = -np.sin((n[:, 0] - 0.02) * math.pi * 3.1)  # brown and gold hoops over the back
    brown = (np.clip((-n[:, 0] + 0.06) / 0.08, 0, 1) * np.clip(band * 6 + 0.9, 0, 1))[:, None]
    face = np.clip(1.3 - np.maximum(np.abs(side) / 50, np.abs(up) / 44), 0, 0.4)[:, None] / 0.4
    colour = (np.array(GOLD) * 1.0) * (1 - face) + np.array(CREAM) * face
    colour = colour * (1 - brown) + np.array([[0.060, 0.022, 0.010]]) * brown
    blush = np.exp(-(np.minimum(away(50, -10), away(-50, -10)) / 10) ** 2)[:, None] * 0.7
    colour = colour * (1 - blush) + np.array(BLUSH) * blush
    normals = n / BEE
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    fur = _strands("bizz_down", col, (n * BEE)[keep] * 0.985, normals[keep], np.tile([[-0.75, 0.0, -0.18]], (int(keep.sum()), 1)), length[keep], colour[keep], down, 0.00048, 29)
    fur.parent = root
    ball(col, "bizz_ball", 1.0, _plain("bizz_skin", (0.90, 0.60, 0.26), 0.9), root, scale=tuple(BEE * 0.985), seg=40)
    eyes, lids = [], []
    lid_mat, dark = _plain("pom_lid", (1.0, 0.56, 0.17), 0.8), _plain("bizz_dark", (0.030, 0.012, 0.008), 0.35, 0.6)
    r = 0.0195
    for home in (1, -1):
        d = direction(home * eye_at[0], eye_at[1])
        c = Vector((d.x * BEE[0], d.y * BEE[1], d.z * BEE[2])) * 0.80
        eye = ball(col, "bizz_eye", r, _eye_material(), root, c, seg=44)
        eyes.append(eye)
        pair = [ball(col, "bizz_lid", r * 1.05, lid_mat, root, c, half=True, seg=36) for _ in range(2)]
        lids.append((pair[0], pair[1]))
        ball(col, "bizz_glint", 0.0036, _plain("glint", (1, 1, 1), 0.2, emit=3.0), root, c + direction(home * 6, 38) * r * 1.02, seg=12)
    smile = bpy.data.curves.new("bizz_smile", "CURVE")
    smile.dimensions, smile.bevel_depth, smile.bevel_resolution = "3D", 0.0011, 3
    sp = smile.splines.new("POLY")
    sp.points.add(12)
    for i, q in enumerate(sp.points):
        a = math.radians(205 + 130 * i / 12)
        q.co = (0, 0.0115 * math.cos(a), 0.0095 * math.sin(a), 1)
    smile.materials.append(dark)
    line = bpy.data.objects.new("bizz_smile", smile)
    line.location, line.parent = (BEE[0] * 0.985, 0, -0.0085), root
    col.objects.link(line)
    mouth = ball(col, "bizz_mouth", 0.0088, _plain("bizz_mouth", (0.22, 0.02, 0.025), 0.5), root, (BEE[0] * 0.955, 0, -0.0175), (0.45, 1.05, 0.95), seg=20)
    glass = bpy.data.materials.new("bizz_wing")
    glass.use_nodes = True
    b = glass.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value, b.inputs["Alpha"].default_value, b.inputs["Roughness"].default_value = (0.86, 0.95, 1.0, 1), 0.50, 0.15
    b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (0.80, 0.93, 1.0, 1), 0.38
    glass.surface_render_method = "BLENDED"
    wings = []
    for long, wide, x in ((0.092, 0.034, 0.004), (0.062, 0.025, -0.016)):
        for home in (1, -1):
            hinge = cs._empty(col, "bizz_wing", root, Vector((x, home * 0.016, BEE[2] * 0.90)))
            pts: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
            for i in range(25):
                a = math.pi * i / 24
                u = 0.5 - 0.5 * math.cos(a)
                pts.append((-0.004 * u + wide * math.sin(a) ** 0.8 * (0.35 + 0.65 * u), home * long * u, 0.012 * u))
            for i in range(24, -1, -1):
                a = math.pi * i / 24
                u = 0.5 - 0.5 * math.cos(a)
                pts.append((-0.004 * u - wide * 0.75 * math.sin(a) ** 0.8 * (0.35 + 0.65 * u), home * long * u, 0.012 * u))
            mesh = bpy.data.meshes.new("bizz_wing")
            mesh.from_pydata(pts, [], [tuple(range(1, 51))])
            mesh.materials.append(glass)
            o = bpy.data.objects.new("bizz_wing", mesh)
            o.parent, o.visible_shadow = hinge, False
            col.objects.link(o)
            wings.append(hinge)
    feelers, legs = [], []
    for home in (1, -1):
        hinge = cs._empty(col, "bizz_feeler", root, Vector((BEE[0] * 0.42, home * 0.013, BEE[2] * 0.86)))
        wire = bpy.data.curves.new("bizz_feeler", "CURVE")
        wire.dimensions, wire.bevel_depth, wire.bevel_resolution = "3D", 0.0011, 2
        sp = wire.splines.new("POLY")
        sp.points.add(8)
        for i, q in enumerate(sp.points):
            u = i / 8
            q.co = (0.020 * u * u, home * 0.012 * u, 0.036 * u - 0.008 * u * u, 1)
        wire.materials.append(dark)
        o = bpy.data.objects.new("bizz_feeler", wire)
        o.parent = hinge
        col.objects.link(o)
        ball(col, "bizz_bob", 0.0040, dark, hinge, (0.020, home * 0.012, 0.028), seg=14)
        feelers.append(hinge)
        for x in (0.018, -0.012):
            leg = cs._empty(col, "bizz_leg", root, Vector((x, home * 0.020, -BEE[2] * 0.82)))
            ball(col, "bizz_leg", 0.0034, dark, leg, (0, 0, -0.010), (1, 1, 3.4), seg=12)
            legs.append(leg)
    return Bee(root, root, fur, eyes, lids, wings, feelers, legs, mouth)


def face_camera(o: Any, cam: Any) -> None:
    c = o.constraints.new("COPY_ROTATION")
    c.target = cam


# ── acting ───────────────────────────────────────────────


def keys(rows: Sequence[tuple[float, float]], t: float, snap: float = 0.0) -> float:
    """A value from ``(time, value)`` rows, eased from one to the next. ``snap`` overshoots each arrival a little and settles."""
    if t <= rows[0][0]:
        return rows[0][1]
    for (t0, v0), (t1, v1) in zip(rows, rows[1:], strict=False):
        if t < t1:
            u = (t - t0) / max(1e-6, t1 - t0)
            return v0 + (v1 - v0) * (u * u * (3 - 2 * u))
    t1, v1 = rows[-1]
    out = v1
    if snap:
        for (_, v0), (ta, va) in zip(rows, rows[1:], strict=False):
            if t >= ta:
                out = va + (va - v0) * snap * math.sin((t - ta) * 17.0) * math.exp(-(t - ta) * 6.5) if (ta, va) == rows[-1] else out
    return out


def hop(t: float, start: float, long: float, high: float) -> tuple[float, float]:
    """One hop: ``(height, squash)`` at *t*. It gathers itself before, stretches in the air and gives on landing."""
    pre, post = 0.13, 0.20
    if start - pre < t < start:
        return 0.0, 1.0 - 0.20 * math.sin((t - start + pre) / pre * math.pi / 2)
    if start <= t < start + long:
        u = (t - start) / long
        return 4 * high * u * (1 - u), 1.0 + 0.14 * abs(1 - 2 * u) - 0.02
    if start + long <= t < start + long + post:
        u = (t - start - long) / post
        return 0.0, 1.0 - 0.22 * math.cos(u * math.pi * 1.5) * (1 - u)
    return 0.0, 1.0
