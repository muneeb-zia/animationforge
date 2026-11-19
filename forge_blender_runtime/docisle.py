"""The Flannan Isles in 3D (bpy): one island world filmed from named views, for the 3D version of the lighthouse Short.

A shot is ``{"kind": "isle", "view": "hero", "seconds": 2.1}``; a ``camera`` list overrides the view's own. Rooms are
``{"kind": "isle_room", "view": "beds"}``. ``views()`` lists them. ``lightning`` ([seconds]) flashes the sky.

Everything comes from free sources: Poly Haven CC0 textures, sky and models, the Quaternius characters and their Animation
Library (CC0), and Blender's own ocean simulation. The island's height is one function (``isle_z``), so the paths, the
stairs, the people and the cameras all stand on the same ground.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from forge_blender_runtime.docshots import _collection, _hazed, _library
from forge_blender_runtime.isleplan import (
    EAST,
    GATE,
    HOUSE,
    TOWER,
    WALL,
    WEST,
    A,
    B,
    _edge,
    _fbm,
    _step,
    anchors,
    edge_point,
    isle_z,
    path_points,
    stairs_line,
)

Rgb = tuple[float, float, float]
_HAZE: dict[str, Any] = {}  # set per shot: the air between the camera and anything far (EEVEE's world fog would swallow the sky)

# ── materials ─────────────────────────────────────────────────────────────────────────────────────────────────────────
class _N:
    def __init__(self, mat: bpy.types.Material) -> None:
        mat.use_nodes = True
        self.nt = mat.node_tree
        self.nt.nodes.clear()
        self.new, self.link = self.nt.nodes.new, self.nt.links.new

    def out(self, shader: Any) -> None:
        if _HAZE:
            shader = _hazed(self.nt, self.new, self.link, shader, _HAZE["rgb"], _HAZE["m"])
        o = self.new("ShaderNodeOutputMaterial")
        self.link(shader, o.inputs["Surface"])


def _image(path: Path, colour: bool = True) -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=True)
    if not colour:
        img.colorspace_settings.name = "Non-Color"
    return img


def _pbr_parts(n: _N, tex: str, scale: float, coord: Any = None) -> tuple[Any, Any, Any]:
    """(colour, roughness, height) of a Poly Haven texture laid on by box projection, so cliffs do not stretch."""
    folder = _library() / "textures" / tex
    if coord is None:
        tc = n.new("ShaderNodeTexCoord")
        coord = tc.outputs["Object"]
    mapping = n.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1 / scale, 1 / scale, 1 / scale)
    n.link(coord, mapping.inputs["Vector"])
    outs = []
    for name, colour in (("diff", True), ("rough", False)):
        node = n.new("ShaderNodeTexImage")
        node.image = _image(folder / f"{name}.jpg", colour)
        node.projection, node.projection_blend = "BOX", 0.3
        n.link(mapping.outputs[0], node.inputs["Vector"])
        outs.append(node.outputs["Color"])
    bw = n.new("ShaderNodeRGBToBW")
    n.link(outs[0], bw.inputs[0])
    return outs[0], outs[1], bw.outputs[0]


def _bump(n: _N, height: Any, strength: float, distance: float = 0.05) -> Any:
    b = n.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    b.inputs["Distance"].default_value = distance
    n.link(height, b.inputs["Height"])
    return b.outputs["Normal"]


def _tinted(n: _N, colour: Any, tint: Rgb, fac: float) -> Any:
    mix = n.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs["Factor"].default_value = fac
    mix.inputs["B"].default_value = (*tint, 1.0)
    n.link(colour, mix.inputs["A"])
    return mix.outputs["Result"]


def pbr(name: str, tex: str, scale: float, tint: Rgb = (1.0, 1.0, 1.0), bump: float = 0.35, rough_gain: float = 1.0, wet: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    n = _N(mat)
    colour, rough, height = _pbr_parts(n, tex, scale)
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    n.link(_tinted(n, colour, tint, 1.0), bsdf.inputs["Base Color"])
    gain = n.new("ShaderNodeMath")
    gain.operation, gain.use_clamp = "MULTIPLY", True
    gain.inputs[1].default_value = rough_gain * (1.0 - 0.6 * wet)
    n.link(rough, gain.inputs[0])
    n.link(gain.outputs[0], bsdf.inputs["Roughness"])
    n.link(_bump(n, height, bump), bsdf.inputs["Normal"])
    n.out(bsdf.outputs[0])
    return mat


def plain(name: str, rgb: Rgb, rough: float = 0.6, metal: float = 0.0, emit: float = 0.0, alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    n = _N(mat)
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit:
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    n.out(bsdf.outputs[0])
    return mat


def _glass(name: str = "glass", tint: Rgb = (0.75, 0.82, 0.85), alpha: float = 0.22) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    n = _N(mat)
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*tint, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.03
    bsdf.inputs["Alpha"].default_value = alpha
    bsdf.inputs["Specular IOR Level"].default_value = 0.9
    mat.surface_render_method = "BLENDED"
    if hasattr(mat, "use_transparency_overlap"):
        mat.use_transparency_overlap = True
    n.out(bsdf.outputs[0])
    return mat


def _frame_driver(socket: Any, scale: float, offset: float = 0.0, fps: float = 24.0) -> None:
    fc = socket.driver_add("default_value")
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = f"{offset} + (frame - 1) / {fps} * {scale}"


def _ground_material() -> bpy.types.Material:
    """Grass on the flat, wet dark rock on anything steep, slick black rock where the sea reaches."""
    mat = bpy.data.materials.new("isle_ground")
    n = _N(mat)
    tc = n.new("ShaderNodeTexCoord")
    rock_c, rock_r, rock_h = _pbr_parts(n, "cliff_side", 3.5, tc.outputs["Object"])
    grass_c, grass_r, grass_h = _pbr_parts(n, "aerial_grass_rock", 6.0, tc.outputs["Object"])
    geo, sep, steep = n.new("ShaderNodeNewGeometry"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeMapRange")
    n.link(geo.outputs["Normal"], sep.inputs[0])
    steep.inputs["From Min"].default_value, steep.inputs["From Max"].default_value = 0.72, 0.86
    noise = n.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.08
    n.link(tc.outputs["Object"], noise.inputs["Vector"])
    nudge = n.new("ShaderNodeMath")
    nudge.operation = "MULTIPLY_ADD"
    nudge.inputs[1].default_value, nudge.inputs[2].default_value = 0.16, -0.08
    n.link(noise.outputs["Fac"], nudge.inputs[0])
    plus = n.new("ShaderNodeMath")
    plus.operation = "ADD"
    n.link(sep.outputs["Z"], plus.inputs[0])
    n.link(nudge.outputs[0], plus.inputs[1])
    n.link(plus.outputs[0], steep.inputs["Value"])
    pos = n.new("ShaderNodeSeparateXYZ")
    n.link(geo.outputs["Position"], pos.inputs[0])
    low = n.new("ShaderNodeMapRange")
    low.inputs["From Min"].default_value, low.inputs["From Max"].default_value = 1.0, 9.0
    n.link(pos.outputs["Z"], low.inputs["Value"])
    grass_tint = _tinted(n, grass_c, (0.62, 0.7, 0.5), 1.0)
    grey = n.new("ShaderNodeHueSaturation")
    grey.inputs["Saturation"].default_value = 0.25
    n.link(rock_c, grey.inputs["Color"])
    rock_tint = _tinted(n, grey.outputs["Color"], (0.42, 0.42, 0.44), 1.0)
    wet_rock = _tinted(n, grey.outputs["Color"], (0.13, 0.13, 0.14), 1.0)
    col = n.new("ShaderNodeMix")
    col.data_type = "RGBA"
    n.link(steep.outputs[0], col.inputs["Factor"])
    n.link(rock_tint, col.inputs["A"])
    n.link(grass_tint, col.inputs["B"])
    col2 = n.new("ShaderNodeMix")
    col2.data_type = "RGBA"
    n.link(low.outputs[0], col2.inputs["Factor"])
    n.link(wet_rock, col2.inputs["A"])
    n.link(col.outputs["Result"], col2.inputs["B"])
    rough = n.new("ShaderNodeMix")
    n.link(steep.outputs[0], rough.inputs["Factor"])
    n.link(rock_r, rough.inputs["A"])
    n.link(grass_r, rough.inputs["B"])
    wet_r = n.new("ShaderNodeMath")
    wet_r.operation = "MULTIPLY"
    n.link(rough.outputs["Result"], wet_r.inputs[0])
    n.link(low.outputs[0], wet_r.inputs[1])
    height = n.new("ShaderNodeMix")
    n.link(steep.outputs[0], height.inputs["Factor"])
    n.link(rock_h, height.inputs["A"])
    n.link(grass_h, height.inputs["B"])
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    n.link(col2.outputs["Result"], bsdf.inputs["Base Color"])
    n.link(wet_r.outputs[0], bsdf.inputs["Roughness"])
    n.link(_bump(n, height.outputs["Result"], 0.9, 0.25), bsdf.inputs["Normal"])
    n.out(bsdf.outputs[0])
    return mat


def _water_material(calm: bool) -> bpy.types.Material:
    mat = bpy.data.materials.new("isle_sea")
    n = _N(mat)
    attr = n.new("ShaderNodeAttribute")
    attr.attribute_name = "foam"
    foam = n.new("ShaderNodeMapRange")
    foam.inputs["From Min"].default_value, foam.inputs["From Max"].default_value = 0.25, 0.9
    n.link(attr.outputs["Fac"], foam.inputs["Value"])
    streak = n.new("ShaderNodeTexNoise")
    streak.inputs["Scale"].default_value = 0.35
    streak.inputs["Detail"].default_value = 8.0
    both = n.new("ShaderNodeMath")
    both.operation, both.use_clamp = "MULTIPLY", True
    n.link(foam.outputs[0], both.inputs[0])
    boost = n.new("ShaderNodeMapRange")
    boost.inputs["From Min"].default_value, boost.inputs["From Max"].default_value = 0.35, 0.65
    n.link(streak.outputs["Fac"], boost.inputs["Value"])
    n.link(boost.outputs[0], both.inputs[1])
    water = n.new("ShaderNodeBsdfPrincipled")
    water.inputs["Base Color"].default_value = (0.006, 0.022, 0.026, 1.0) if not calm else (0.01, 0.03, 0.04, 1.0)
    water.inputs["Roughness"].default_value = 0.09 if not calm else 0.05
    water.inputs["IOR"].default_value = 1.33
    water.inputs["Subsurface Weight"].default_value = 0.0
    white = n.new("ShaderNodeBsdfPrincipled")
    white.inputs["Base Color"].default_value = (0.72, 0.76, 0.78, 1.0)
    white.inputs["Roughness"].default_value = 0.85
    mix = n.new("ShaderNodeMixShader")
    n.link(both.outputs[0], mix.inputs[0])
    n.link(water.outputs[0], mix.inputs[1])
    n.link(white.outputs[0], mix.inputs[2])
    n.out(mix.outputs[0])
    return mat


def _foam_material(name: str, fps: float, speed: float = 0.4, scale: float = 0.18, rgb: Rgb = (0.78, 0.8, 0.82)) -> bpy.types.Material:
    """Surf: white water whose alpha is noise that boils, times the mesh's own fade (colour attribute ``fade``)."""
    mat = bpy.data.materials.new(name)
    n = _N(mat)
    tc = n.new("ShaderNodeTexCoord")
    noise = n.new("ShaderNodeTexNoise")
    noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 9.0
    noise.inputs["Roughness"].default_value = 0.62
    n.link(tc.outputs["Object"], noise.inputs["Vector"])
    _frame_driver(noise.inputs["W"], speed, 0.0, fps)
    cut = n.new("ShaderNodeMapRange")
    cut.inputs["From Min"].default_value, cut.inputs["From Max"].default_value = 0.45, 0.7
    n.link(noise.outputs["Fac"], cut.inputs["Value"])
    attr = n.new("ShaderNodeAttribute")
    attr.attribute_name = "fade"
    alpha = n.new("ShaderNodeMath")
    alpha.operation, alpha.use_clamp = "MULTIPLY", True
    n.link(cut.outputs[0], alpha.inputs[0])
    n.link(attr.outputs["Fac"], alpha.inputs[1])
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.8
    n.link(alpha.outputs[0], bsdf.inputs["Alpha"])
    mat.surface_render_method = "DITHERED"
    n.out(bsdf.outputs[0])
    return mat


# ── meshes ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _grid_mesh(name: str, xs: np.ndarray, ys: np.ndarray, zs: np.ndarray, mat: bpy.types.Material, col: bpy.types.Collection,
               attrs: dict[str, np.ndarray] | None = None) -> bpy.types.Object:
    ny, nx = zs.shape
    verts = np.stack([xs.ravel(), ys.ravel(), zs.ravel()], axis=1)
    ii, jj = np.meshgrid(np.arange(nx - 1), np.arange(ny - 1))
    a = (jj * nx + ii).ravel()
    faces = np.stack([a, a + 1, a + nx + 1, a + nx], axis=1)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts.tolist(), [], faces.tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    for key, values in (attrs or {}).items():
        layer = me.color_attributes.new(key, "FLOAT_COLOR", "POINT")
        v = np.repeat(values.ravel()[:, None], 4, axis=1)
        v[:, 3] = 1.0
        layer.data.foreach_set("color", v.ravel().astype(np.float32))
    me.update()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def _box(name: str, size: Sequence[float], at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection, rz: float = 0.0, rx: float = 0.0) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    sx, sy, sz = (s / 2 for s in size)
    v = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz), (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me.from_pydata(v, [], f)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location = at
    ob.rotation_euler = (rx, 0.0, rz)
    col.objects.link(ob)
    return ob


def _lathe(name: str, profile: Sequence[tuple[float, float]], at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection,
           seg: int = 48, smooth: bool = True, cap: bool = True) -> bpy.types.Object:
    """A solid of revolution from ``[(radius, z), ...]``."""
    verts, faces = [], []
    n = len(profile)
    for k in range(seg):
        a = 2 * math.pi * k / seg
        for r, z in profile:
            verts.append((r * math.cos(a), r * math.sin(a), z))
    for k in range(seg):
        k2 = (k + 1) % seg
        for i in range(n - 1):
            faces.append((k * n + i, k2 * n + i, k2 * n + i + 1, k * n + i + 1))
    if cap:
        faces.append(tuple(k * n + n - 1 for k in range(seg)))
        faces.append(tuple(k * n for k in reversed(range(seg))))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location = at
    col.objects.link(ob)
    return ob


BALL = [(math.sin(math.pi * k / 12), -math.cos(math.pi * k / 12)) for k in range(13)]  # a round ball's profile for _lathe


def _tube(name: str, a: Sequence[float], b: Sequence[float], radius: float, mat: bpy.types.Material, col: bpy.types.Collection, seg: int = 8) -> bpy.types.Object:
    a, b = Vector(a), Vector(b)
    length = (b - a).length
    ob = _lathe(name, [(radius, 0.0), (radius, length)], (0, 0, 0), mat, col, seg=seg)
    ob.location = a
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = (b - a).normalized().to_track_quat("Z", "Y")
    return ob


def _import(rel: str, col: bpy.types.Collection, at: Sequence[float], rz: float = 0.0, scale: float = 1.0, decimate: float = 0.0) -> bpy.types.Object:
    """A Poly Haven model, under one empty that carries its place."""
    path = _library() / "objects" / rel / f"{rel}.gltf"
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(f"{rel}_root", None)
    col.objects.link(root)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        if o.parent is None:
            o.parent = root
        if decimate and o.type == "MESH":
            mod = o.modifiers.new("lighter", "DECIMATE")
            mod.ratio = decimate
    root.location = at
    root.rotation_euler = (0.0, 0.0, rz)
    root.scale = (scale,) * 3
    return root


# ── sky, light and air ────────────────────────────────────────────────────────────────────────────────────────────────
SKY = {
    "storm": {"hdri": "kloofendal_overcast_puresky_2k.hdr", "strength": 0.55, "tint": (0.62, 0.68, 0.76), "sun": 0.7, "haze_m": 420.0, "exposure": 0.2},
    "dusk": {"hdri": "kloofendal_overcast_puresky_2k.hdr", "strength": 0.22, "tint": (0.55, 0.6, 0.82), "sun": 0.25, "haze_m": 650.0, "exposure": 0.4},
    "night": {"hdri": "kloofendal_overcast_puresky_2k.hdr", "strength": 0.05, "tint": (0.4, 0.5, 0.9), "sun": 0.08, "haze_m": 900.0, "exposure": 0.9},
    "calm": {"hdri": "kloofendal_48d_partly_cloudy_puresky_1k.hdr", "strength": 0.75, "tint": (0.85, 0.86, 0.9), "sun": 1.4, "haze_m": 1500.0, "exposure": 0.0},
}


def _world(scene: bpy.types.Scene, sky: str, flashes: Sequence[float], fps: float, fog: bool = True) -> dict[str, Any]:
    """The sky, its key light and lightning. ``fog``: far things fade into the colour of the horizon."""
    s = SKY[sky]
    _HAZE.clear()
    if fog:
        _HAZE.update(rgb=tuple(c * s["strength"] * 0.85 for c in s["tint"]), m=s["haze_m"])
    world = bpy.data.worlds.new(f"isle_{sky}")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    env, bg, out, mix = new("ShaderNodeTexEnvironment"), new("ShaderNodeBackground"), new("ShaderNodeOutputWorld"), new("ShaderNodeMix")
    env.image = _image(_library() / "hdri" / s["hdri"])
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    mix.inputs["B"].default_value = (*s["tint"], 1.0)
    link(env.outputs["Color"], mix.inputs["A"])
    link(mix.outputs["Result"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = s["strength"]
    link(bg.outputs[0], out.inputs["Surface"])
    scene.world = world
    sun = bpy.data.lights.new("isle_sun", "SUN")
    sun.energy, sun.color, sun.angle = s["sun"], (0.86, 0.9, 1.0), math.radians(12.0)
    sun.specular_factor = 0.6 if sky == "calm" else 0.1  # an overcast sky has no sun to glint
    ob = bpy.data.objects.new("isle_sun", sun)
    scene.collection.objects.link(ob)
    ob.rotation_euler = (math.radians(52), 0.0, math.radians(-140))
    for t in flashes:  # lightning: two quick pulses, the sky and the key light together
        for dt, k in ((-0.05, 0.0), (0.0, 1.0), (0.07, 0.25), (0.13, 0.85), (0.32, 0.0)):
            f = 1 + (t + dt) * fps
            bg.inputs["Strength"].default_value = s["strength"] * (1.0 + 9.0 * k)
            bg.inputs["Strength"].keyframe_insert("default_value", frame=f)
            sun.energy = s["sun"] * (1.0 + 14.0 * k)
            sun.keyframe_insert("energy", frame=f)
    return s


# ── the sea ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _sea(col: bpy.types.Collection, fps: float, calm: bool, centre: Sequence[float] = (0.0, 0.0), size: int = 120, repeat: int = 5) -> bpy.types.Object:
    me = bpy.data.meshes.new("sea")
    ob = bpy.data.objects.new("sea", me)
    col.objects.link(ob)
    mod = ob.modifiers.new("ocean", "OCEAN")
    mod.geometry_mode = "GENERATE"
    mod.spatial_size = size
    mod.repeat_x = mod.repeat_y = repeat
    mod.resolution = 12 if not calm else 10
    if hasattr(mod, "viewport_resolution"):
        mod.viewport_resolution = 4
    mod.wave_scale = 3.2 if not calm else 0.45
    mod.choppiness = 1.45 if not calm else 0.6
    mod.wind_velocity = 30.0 if not calm else 9.0
    mod.wave_alignment = 0.45
    mod.wave_direction = math.radians(20)
    mod.random_seed = 7
    mod.use_normals = True
    mod.use_foam = True
    mod.foam_layer_name = "foam"
    mod.foam_coverage = 0.25 if not calm else -0.2
    fc = mod.driver_add("time")
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = f"20 + (frame - 1) / {fps}"
    ob.location = (centre[0] - size * repeat / 2, centre[1] - size * repeat / 2, 0.0)
    me.materials.append(_water_material(calm))
    far = _grid_mesh("sea_far", *np.meshgrid(np.linspace(-6000, 6000, 3), np.linspace(-6000, 6000, 3)), np.full((3, 3), -0.6), me.materials[0], col)
    far.location = (centre[0], centre[1], 0.0)
    return ob


def _surf(col: bpy.types.Collection, fps: float, wide: float = 16.0) -> None:
    """Boiling white water round the foot of the cliffs."""
    th = np.linspace(-math.pi, math.pi, 900)
    d = np.linspace(0.0, wide, 9)
    T, D = np.meshgrid(th, d)
    e = _edge(T)
    x0, y0 = A * np.cos(T) * e, B * np.sin(T) * e
    nx, ny = np.cos(T) / A, np.sin(T) / B
    norm = np.sqrt(nx ** 2 + ny ** 2)
    xs, ys = x0 + nx / norm * (D - 2.0), y0 + ny / norm * (D - 2.0)
    zs = 0.35 + 0.15 * np.sin(T * 7)
    fade = (1.0 - D / wide) ** 1.4 * (0.75 + 0.25 * _fbm(T * 6, D, 11, 3))
    _grid_mesh("surf", xs, ys, zs, _foam_material("surf_foam", fps, 0.5, 0.14), col, {"fade": np.clip(fade, 0, 1)})


# ── the island and its buildings ──────────────────────────────────────────────────────────────────────────────────────
def _island(col: bpy.types.Collection, step: float = 0.8, around: Sequence[float] | None = None, reach: float = 0.0) -> bpy.types.Object:
    """The ground. ``around``/``reach`` keep only a square of it, at a finer step, for close shots."""
    if around is not None and reach:
        xs = np.arange(around[0] - reach, around[0] + reach, step)
        ys = np.arange(around[1] - reach, around[1] + reach, step)
    else:
        xs = np.arange(-A * 1.25, A * 1.25, step)
        ys = np.arange(-B * 1.3, B * 1.3, step)
    X, Y = np.meshgrid(xs, ys)
    return _grid_mesh("island", X, Y, isle_z(X, Y), _ground_material(), col)


def _lighthouse(col: bpy.types.Collection, lit: bool = False) -> dict[str, Any]:
    tx, ty = TOWER
    gz = float(isle_z(tx, ty)) - 0.3
    white = pbr("tower_paint", "whitewashed_brick", 2.5, (1.05, 1.04, 1.0), 0.15, 1.1)
    black = plain("iron_black", (0.02, 0.022, 0.025), 0.45, 0.6)
    dome = plain("dome", (0.03, 0.04, 0.04), 0.35, 0.8)
    h = 17.0
    _lathe("tower", [(2.5, 0.0), (2.45, 1.0), (2.0, h - 0.4), (2.05, h)], (tx, ty, gz), white, col)
    _lathe("gallery", [(2.75, h), (2.75, h + 0.25), (0.0, h + 0.25)], (tx, ty, gz), plain("stone_grey", (0.35, 0.35, 0.34), 0.8), col, cap=False)
    for k in range(28):  # gallery railing
        a = 2 * math.pi * k / 28
        _tube(f"g_post{k}", (tx + 2.6 * math.cos(a), ty + 2.6 * math.sin(a), gz + h + 0.25), (tx + 2.6 * math.cos(a), ty + 2.6 * math.sin(a), gz + h + 1.25), 0.025, black, col, 6)
    _lathe("g_rail", [(2.58, h + 1.2), (2.62, h + 1.2), (2.62, h + 1.27), (2.58, h + 1.27)], (tx, ty, gz), black, col, cap=False)
    _lathe("lantern_base", [(1.55, h + 0.25), (1.55, h + 1.0)], (tx, ty, gz), white, col)
    glass = _glass("lantern_glass", (0.6, 0.66, 0.7), 0.3)
    _lathe("lantern_glass", [(1.5, h + 1.0), (1.5, h + 3.1)], (tx, ty, gz), glass, col, seg=12, smooth=False, cap=False)
    for k in range(12):
        a = 2 * math.pi * (k + 0.5) / 12
        _tube(f"astragal{k}", (tx + 1.52 * math.cos(a), ty + 1.52 * math.sin(a), gz + h + 1.0), (tx + 1.52 * math.cos(a), ty + 1.52 * math.sin(a), gz + h + 3.1), 0.035, black, col, 6)
    _lathe("dome", [(1.65, h + 3.1), (1.4, h + 3.6), (0.8, h + 4.0), (0.2, h + 4.2), (0.0, h + 4.25)], (tx, ty, gz), dome, col, cap=False)
    _lathe("vent", [(0.22, h + 4.2), (0.25, h + 4.45), (0.0, h + 4.7)], (tx, ty, gz), dome, col)
    _tube("finial", (tx, ty, gz + h + 4.6), (tx, ty, gz + h + 5.3), 0.03, black, col, 6)
    lens = plain("lens_lit" if lit else "lens_dark", (1.0, 0.85, 0.55) if lit else (0.08, 0.09, 0.08), 0.15, 0.0, 30.0 if lit else 0.0)
    _lathe("lens", [(0.0, h + 1.2), (0.55, h + 1.4), (0.62, h + 2.0), (0.55, h + 2.6), (0.0, h + 2.8)], (tx, ty, gz), lens, col)
    return {"top": (tx, ty, gz + h + 2.0), "base": (tx, ty, gz)}


def _house(col: bpy.types.Collection, door_open: float = 0.0, fps: float = 24.0, door_at: float = 0.0) -> None:
    cx, cy, length, depth = HOUSE
    gz = float(isle_z(cx, cy)) - 0.2
    walls = pbr("house_walls", "whitewashed_brick", 2.0, (1.0, 1.0, 0.97), 0.25)
    roof = pbr("house_roof", "roof_slates_02", 2.0, (0.55, 0.58, 0.62), 0.6)
    _box("house", (length, depth, 3.4), (cx, cy, gz + 1.7), walls, col)
    for side in (-1, 1):  # a pitched slate roof
        r = _box(f"roof{side}", (length + 0.6, depth / 2 + 0.6, 0.18), (cx, cy + side * depth / 4.2, gz + 4.3), roof, col)
        r.rotation_euler = (side * math.radians(-30), 0.0, 0.0)
    _box("gable_w", (0.2, depth, 2.0), (cx - length / 2, cy, gz + 4.0), walls, col)
    _box("gable_e", (0.2, depth, 2.0), (cx + length / 2, cy, gz + 4.0), walls, col)
    for x in (cx - length / 2 + 1.0, cx + length / 2 - 1.0):
        _box("chimney", (0.8, 0.8, 1.8), (x, cy, gz + 5.2), walls, col)
    dark = plain("window_dark", (0.02, 0.025, 0.03), 0.1)
    frame = plain("window_frame", (0.8, 0.8, 0.78), 0.5)
    for x in (cx - 5.5, cx - 2.8, cx + 2.8, cx + 5.5):
        _box("win_frame", (1.0, 0.1, 1.3), (x, cy - depth / 2 - 0.02, gz + 1.9), frame, col)
        _box("win", (0.85, 0.12, 1.15), (x, cy - depth / 2 - 0.03, gz + 1.9), dark, col)
    wood = pbr("door_wood", "dark_wooden_planks", 1.2, (0.55, 0.42, 0.32), 0.5)
    hinge = bpy.data.objects.new("door_hinge", None)
    col.objects.link(hinge)
    hinge.location = (cx - 0.55, cy - depth / 2 - 0.08, gz)
    door = _box("door", (1.1, 0.09, 2.15), (0.55, 0.0, 1.075), wood, col)
    door.parent = hinge
    _box("door_frame", (1.35, 0.06, 2.3), (cx, cy - depth / 2 - 0.02, gz + 1.12), frame, col)
    if door_open:
        hinge.rotation_euler = (0.0, 0.0, 0.0)
        hinge.keyframe_insert("rotation_euler", frame=1 + door_at * fps)
        hinge.rotation_euler = (0.0, 0.0, math.radians(-door_open))
        hinge.keyframe_insert("rotation_euler", frame=1 + (door_at + 0.8) * fps)


def _wall_and_gate(col: bpy.types.Collection, gate_open: float = 0.0, gate_at: float = 0.0, fps: float = 24.0) -> None:
    x0, y0, x1, y1 = WALL
    stone = pbr("wall_stone", "castle_wall_slates", 1.4, (0.75, 0.75, 0.72), 0.6)
    gx = GATE[0]
    runs = [((x0, y0), (gx - 0.75, y0)), ((gx + 0.75, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
    for i, (a, b) in enumerate(runs):
        n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 1.0))
        for k in range(n):  # in short pieces, so the wall follows the ground
            u0, u1 = k / n, (k + 1) / n
            p = (a[0] + (b[0] - a[0]) * (u0 + u1) / 2, a[1] + (b[1] - a[1]) * (u0 + u1) / 2)
            seg = math.hypot(b[0] - a[0], b[1] - a[1]) / n
            z = float(isle_z(*p))
            _box(f"wall{i}_{k}", (seg + 0.05, 0.5, 1.4), (p[0], p[1], z + 0.45), stone, col, rz=math.atan2(b[1] - a[1], b[0] - a[0]))
    gz = float(isle_z(gx, y0))
    post = pbr("gate_post", "whitewashed_brick", 1.0, (1.0, 1.0, 0.97), 0.2)
    for side in (-1, 1):
        _box("gate_post", (0.5, 0.55, 1.75), (gx + side * 0.95, y0, gz + 0.6), post, col)
    hinge = bpy.data.objects.new("gate_hinge", None)
    col.objects.link(hinge)
    hinge.location = (gx - 0.72, y0, gz - 0.25)
    gate = _import("large_iron_gate", col, (0.0, 0.0, 0.0), 0.0, 0.49)
    gate.parent = hinge
    gate.location = (0.72, 0.0, 0.0)
    if gate_open:
        hinge.keyframe_insert("rotation_euler", frame=1 + gate_at * fps)
        hinge.rotation_euler = (0.0, 0.0, math.radians(gate_open))
        hinge.keyframe_insert("rotation_euler", frame=1 + (gate_at + 1.0) * fps)


def _strip(name: str, points: Sequence[tuple[float, float]], width: float, mat: bpy.types.Material, col: bpy.types.Collection, lift: float = 0.06) -> None:
    pts = []
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        n = max(2, int(math.hypot(bx - ax, by - ay) / 1.0))
        pts += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
    pts.append(points[-1])
    P = np.array(pts)
    d = np.gradient(P, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    side = np.stack([-d[:, 1], d[:, 0]], axis=1)
    xs = np.stack([P[:, 0] - side[:, 0] * width / 2, P[:, 0] + side[:, 0] * width / 2], axis=0)
    ys = np.stack([P[:, 1] - side[:, 1] * width / 2, P[:, 1] + side[:, 1] * width / 2], axis=0)
    _grid_mesh(name, xs, ys, isle_z(xs, ys) + lift, mat, col)


def _railing(col: bpy.types.Collection, a: Sequence[float], b: Sequence[float], bent: bool, seed: int = 4) -> None:
    """Iron posts and two rails along the cliff top, from *a* to *b* (x, y). Bent: torn over towards the land."""
    iron = plain("rail_iron", (0.05, 0.045, 0.04), 0.55, 0.7)
    rng = np.random.default_rng(seed)
    n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 1.6))
    dx, dy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    inward = Vector((-dy, dx, 0.0)).normalized()
    tops = []
    for k in range(n + 1):
        x, y = a[0] + dx * k, a[1] + dy * k
        z = float(isle_z(x, y))
        foot = Vector((x, y, z))
        lean = float(rng.uniform(0.45, 0.8)) * (0.7 + 0.3 * math.sin(k * 1.3)) if bent else 0.0
        top = foot + Vector((0, 0, 1.1)) * math.cos(lean) + inward * 1.1 * math.sin(lean) + (Vector((dx, dy, 0)).normalized() * float(rng.normal(0, 0.2)) if bent else Vector())
        _tube(f"post{k}", foot, top, 0.03, iron, col, 6)
        tops.append((foot, top))
    for level in (0.55, 1.0):
        for k in range(n):
            p = tops[k][0].lerp(tops[k][1], level)
            q = tops[k + 1][0].lerp(tops[k + 1][1], level)
            if bent and rng.random() < 0.3:
                continue  # torn away
            _tube(f"rail{k}_{level}", p, q, 0.022, iron, col, 6)


def _west_landing(col: bpy.types.Collection, bent: bool) -> dict[str, Any]:
    w = anchors()["west"]
    out = Vector((math.cos(WEST), math.sin(WEST), 0.0))
    across = Vector((-out.y, out.x, 0.0))
    concrete = pbr("landing_concrete", "brushed_concrete", 2.0, (0.6, 0.6, 0.6), 0.3, 0.9)
    plat = _box("west_landing", (6.0, 9.0, 0.6), (w[0], w[1], w[2] - 0.15), concrete, col, rz=WEST)
    a = Vector(w[:2] + (0,)) + out * 2.8 - across * 4.4
    b = Vector(w[:2] + (0,)) + out * 2.8 + across * 4.4
    _railing(col, a[:2], b[:2], bent)
    iron = plain("crane_iron", (0.06, 0.05, 0.045), 0.6, 0.6)
    c = Vector(w) - across * 2.5
    _tube("crane_post", c, c + Vector((0, 0, 4.2)), 0.12, iron, col, 10)
    _tube("crane_jib", c + Vector((0, 0, 3.8)), c + Vector((0, 0, 4.4)) + out * 4.0, 0.08, iron, col, 8)
    return {"platform": plat, "out": out, "across": across}


def _stairs(col: bpy.types.Collection) -> list[tuple[float, float, float]]:
    """Concrete steps up the east gully, with an iron rail; returns the walking line."""
    an = anchors()
    top, foot = Vector(an["stairs_top"]), Vector(an["stairs_foot"])
    concrete = pbr("stair_concrete", "brushed_concrete", 1.5, (0.55, 0.55, 0.55), 0.3, 0.8)
    iron = plain("stair_iron", (0.05, 0.045, 0.04), 0.55, 0.7)
    line = stairs_line(120)
    n = len(line) - 1
    run = top - foot
    side = Vector((-run.y, run.x, 0.0)).normalized()
    zs = [p[2] for p in line]
    for k in range(n):  # each step a slab, set level
        p, q = Vector(line[k]), Vector(line[k + 1])
        mid = (p + q) / 2
        _box(f"step{k}", ((q - p).xy.length + 0.05, 1.3, max(0.25, q.z - p.z + 0.25)), (mid.x, mid.y, max(zs[k], zs[k + 1]) - 0.12), concrete, col,
             rz=math.atan2(run.y, run.x))
    for k in range(0, n, 4):
        p = Vector(line[k]) + side * 0.6
        q = Vector(line[min(n, k + 4)]) + side * 0.6
        _tube(f"spost{k}", p, p + Vector((0, 0, 0.95)), 0.025, iron, col, 6)
        _tube(f"srail{k}", p + Vector((0, 0, 0.95)), q + Vector((0, 0, 0.95)), 0.02, iron, col, 6)
    _box("jetty", (6.0, 4.0, 1.4), (foot.x, foot.y, 0.9), concrete, col, rz=math.atan2(run.y, run.x))
    return line


def _box_of_ropes(col: bpy.types.Collection) -> tuple[float, float, float]:
    b = anchors()["box"]
    out = Vector((math.cos(WEST), math.sin(WEST), 0.0))
    _box("ledge", (3.2, 3.6, 1.4), (b[0] + out.x * 0.6, b[1] + out.y * 0.6, b[2] - 0.7), pbr("ledge_rock", "cliff_side", 2.0, (0.3, 0.3, 0.32), 0.9), col, rz=WEST)
    crate = _import("wooden_crate_02", col, (b[0], b[1], b[2] + 0.25), WEST + 1.2, 1.0)
    crate.rotation_euler = (math.radians(18), math.radians(-12), WEST + 1.2)
    lid = _import("wooden_crate_02", col, (b[0] + 1.4, b[1] - 0.6, b[2] - 0.9), WEST, 0.5)
    lid.rotation_euler = (math.radians(70), 0.0, WEST + 0.4)
    rope = plain("rope", (0.32, 0.25, 0.16), 0.9)
    rng = np.random.default_rng(5)
    for k in range(5):  # coils and loose ends spilled down the rock
        r = float(rng.uniform(0.18, 0.32))
        x, y = b[0] + float(rng.uniform(-1.5, 1.8)), b[1] + float(rng.uniform(-1.5, 1.5))
        ob = _lathe(f"coil{k}", [(r, 0.0), (r + 0.05, 0.03), (r, 0.06), (r - 0.05, 0.03)], (x, y, float(isle_z(x, y)) + 0.05), rope, col, seg=24, cap=False)
        ob.rotation_euler = (float(rng.uniform(-0.5, 0.5)), float(rng.uniform(-0.5, 0.5)), 0.0)
    return b


# ── boats ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _steamer(col: bpy.types.Collection, name: str, length: float, funnels: int, fps: float, frames: int, path: Sequence[Sequence[float]], pitch: float,
             lights: bool) -> bpy.types.Object:
    """A plain 1900 steamship: black hull, red below the water, white deckhouse, tall funnels, smoke."""
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    beam, depth, free = length * 0.14, length * 0.08, length * 0.055
    xs = np.linspace(-0.5, 0.5, 41)
    verts, faces = [], []
    ring = 13
    for x in xs:
        u = x / 0.5
        half = beam / 2 * max(0.02, 1 - abs(u) ** (2.0 if u > 0 else 4.0)) ** 0.55
        deck = free + 0.06 * length * u ** 2
        for k in range(ring):
            a = math.pi * k / (ring - 1)
            c = math.cos(a)
            y = half * math.copysign(abs(c) ** 0.4, c)
            z = deck - (deck + depth) * math.sin(a) ** 1.8
            verts.append((x * length, y, z))
    for i in range(len(xs) - 1):
        for k in range(ring - 1):
            faces.append((i * ring + k, (i + 1) * ring + k, (i + 1) * ring + k + 1, i * ring + k + 1))
    for i in range(len(xs) - 1):  # the deck
        faces.append((i * ring + ring - 1, (i + 1) * ring + ring - 1, (i + 1) * ring, i * ring))
    me = bpy.data.meshes.new(f"{name}_hull")
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    hull_mat = bpy.data.materials.new(f"{name}_hull")
    n = _N(hull_mat)
    tc, sep, cut = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeMath")
    n.link(tc.outputs["Object"], sep.inputs[0])
    cut.operation = "GREATER_THAN"
    cut.inputs[1].default_value = 0.15
    n.link(sep.outputs["Z"], cut.inputs[0])
    paint = n.new("ShaderNodeMix")
    paint.data_type = "RGBA"
    paint.inputs["A"].default_value = (0.25, 0.05, 0.03, 1.0)
    paint.inputs["B"].default_value = (0.018, 0.018, 0.02, 1.0)
    n.link(cut.outputs[0], paint.inputs["Factor"])
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.45
    n.link(paint.outputs["Result"], bsdf.inputs["Base Color"])
    n.out(bsdf.outputs[0])
    me.materials.append(hull_mat)
    hull = bpy.data.objects.new(f"{name}_hull", me)
    col.objects.link(hull)
    hull.parent = root
    white = plain(f"{name}_white", (0.75, 0.74, 0.7), 0.6)
    black = plain(f"{name}_black", (0.02, 0.02, 0.02), 0.5)
    red = plain(f"{name}_red", (0.4, 0.06, 0.03), 0.6)
    deck = free + 0.0
    house = _box(f"{name}_house", (length * 0.22, beam * 0.6, length * 0.06), (-length * 0.02, 0.0, deck + length * 0.03), white, col)
    house.parent = root
    bridge = _box(f"{name}_bridge", (length * 0.06, beam * 0.75, length * 0.05), (length * 0.08, 0.0, deck + length * 0.08), white, col)
    bridge.parent = root
    for k in range(funnels):
        fx = -length * 0.05 - k * length * 0.09
        f = _lathe(f"{name}_funnel{k}", [(length * 0.025, 0.0), (length * 0.025, length * 0.16)], (fx, 0.0, deck + length * 0.05), black, col, seg=16)
        f.parent = root
        band = _lathe(f"{name}_band{k}", [(length * 0.0255, length * 0.11), (length * 0.0255, length * 0.135)], (fx, 0.0, deck + length * 0.05), red, col, seg=16, cap=False)
        band.parent = root
    for mx in (length * 0.3, -length * 0.32):
        m = _tube(f"{name}_mast", (mx, 0.0, deck), (mx, 0.0, deck + length * 0.3), length * 0.004, black, col, 6)
        m.parent = root
    if lights:
        glow = plain(f"{name}_glow", (1.0, 0.72, 0.4), 0.4, 0.0, 6.0)
        for k in range(6):
            w = _box(f"{name}_win{k}", (length * 0.012, 0.05, length * 0.01), (-length * 0.1 + k * length * 0.035, -beam * 0.3 - 0.03, deck + length * 0.03), glow, col)
            w.parent = root
    smoke = plain(f"{name}_smoke", (0.08, 0.08, 0.085), 1.0, 0.0, 0.0, 0.5)
    rng = np.random.default_rng(len(name))
    puffs = []
    for k in range(10):
        p = _lathe(f"{name}_puff{k}", BALL, (0, 0, 0), smoke, col, seg=28)
        puffs.append((p, k, float(rng.uniform(0.7, 1.3))))
    p0 = Vector(path[0])
    p1 = Vector(path[-1])
    heading = math.atan2(p1.y - p0.y, p1.x - p0.x)
    funnel_top = Vector((-length * 0.05, 0.0, deck + length * 0.21))
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        u = (f - 1) / max(1, frames - 1)
        pos = p0.lerp(p1, u)
        root.location = (pos.x, pos.y, 0.25 * math.sin(t * 1.1) * pitch)
        root.rotation_euler = (math.radians(3.5 * pitch) * math.sin(t * 0.9 + 1.0), math.radians(2.5 * pitch) * math.sin(t * 1.2), heading)
        root.keyframe_insert("location", frame=f)
        root.keyframe_insert("rotation_euler", frame=f)
        top = root.matrix_world @ funnel_top if f == 1 else Vector((pos.x, pos.y, 0.0)) + Matrix.Rotation(heading, 4, "Z") @ funnel_top
        for p, k, sz in puffs:  # a trail of smoke that grows and drifts downwind
            age = (k * 0.6 + t) % 6.0
            back = Matrix.Rotation(heading, 4, "Z") @ Vector((-1.0, 0.0, 0.0))
            p.location = top + back * age * length * 0.04 + Vector((age * 1.5, age * 2.5, age * 1.2))
            s = (0.6 + age * 0.9) * sz * length / 60
            p.scale = (s * 1.6, s, s * 0.8)
            p.keyframe_insert("location", frame=f)
            p.keyframe_insert("scale", frame=f)
    return root


# ── people ────────────────────────────────────────────────────────────────────────────────────────────────────────────
UAL = {"ual1": "quaternius/universal-animation-library-v3/Universal Animation Library[Standard]/Unreal-Godot/UAL1_Standard.glb",
       "ual2": "quaternius/universal-animation-library-2/Universal Animation Library 2 [Standard]/Unreal-Godot/UAL2_Standard.glb"}
CLIPS = {"walk": ("ual1", "Walk_Loop", 1.25), "jog": ("ual1", "Jog_Fwd_Loop", 3.1), "sprint": ("ual1", "Sprint_Loop", 5.6), "idle": ("ual1", "Idle_Loop", 0.0),
         "push": ("ual1", "Push_Loop", 0.6), "lantern": ("ual2", "Idle_Lantern_Loop", 0.0), "flinch": ("ual2", "Hit_Knockback", 0.0)}
LOOKS = {"coat": {"primary": "#1B2230", "secondary": "#20201E", "hair": "#4A3A2C", "accessories": ["beard", "cap"]},
         "oilskin": {"primary": "#141A16", "secondary": "#1C1C1A", "hair": "#2E2620", "accessories": ["beard"]},
         "shirt": {"primary": "#CFCBC0", "secondary": "#2A2A2C", "hair": "#5A4632", "accessories": ["moustache"]}}
_SOURCES: dict[str, bpy.types.Object] = {}


def _source(pack: str) -> bpy.types.Object:
    if pack not in _SOURCES:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(_library() / UAL[pack]))
        new = [o for o in bpy.data.objects if o not in before]
        arm = next(o for o in new if o.type == "ARMATURE")
        for o in new:
            if o is not arm:
                bpy.data.objects.remove(o, do_unlink=True)
        for c in list(arm.users_collection):
            c.objects.unlink(arm)
        arm.animation_data_clear()
        _SOURCES[pack] = arm
    return _SOURCES[pack]


def _curves(action: bpy.types.Action) -> dict[str, dict[str, list[Any]]]:
    out: dict[str, dict[str, list[Any]]] = {}
    bags = []
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                bags += list(strip.channelbags)
    fcs = [fc for bag in bags for fc in bag.fcurves] or list(getattr(action, "fcurves", []))
    for fc in fcs:
        if not fc.data_path.startswith('pose.bones["'):
            continue
        bone = fc.data_path.split('"')[1]
        prop = fc.data_path.rsplit(".", 1)[1]
        slot = out.setdefault(bone, {"rotation_quaternion": [None] * 4, "location": [None] * 3})
        if prop in slot:
            slot[prop][fc.array_index] = fc
    return out


def _order(arm: bpy.types.Object) -> list[str]:
    names = []

    def walk(bone: Any) -> None:
        names.append(bone.name)
        for child in bone.children:
            walk(child)

    for bone in arm.data.bones:
        if bone.parent is None:
            walk(bone)
    return names


def bake_clip(kit: bpy.types.Object, clip: str, frames: int, fps: float, offset: float = 0.0, rate: float = 1.0) -> None:
    """Play an Animation Library clip on a kit character: each bone takes the clip's turn away from the clip's own rest pose,
    so the kit's slightly different rest (spine, thumbs) does not bend the pose."""
    pack, name, _ = CLIPS[clip]
    src = _source(pack)
    action = bpy.data.actions[name]
    curves = _curves(action)
    a0, a1 = action.frame_range
    span = max(1.0, a1 - a0)
    rs = {b.name: b.matrix_local.copy() for b in src.data.bones}
    rk = {b.name: b.matrix_local.copy() for b in kit.data.bones}
    order = [n for n in _order(kit) if n in rs]
    parent = {b.name: (b.parent.name if b.parent else None) for b in kit.data.bones}
    pelvis_gain = rk["pelvis"].translation.z / max(1e-3, rs["pelvis"].translation.z) if "pelvis" in rk and "pelvis" in rs else 1.0
    last: dict[str, Quaternion] = {}
    for f in range(frames):
        sf = a0 + ((offset + f / fps) * fps * rate) % span
        ms: dict[str, Matrix] = {}
        mk: dict[str, Matrix] = {}
        for bone in order:
            c = curves.get(bone)
            q = Quaternion((1, 0, 0, 0))
            loc = Vector((0, 0, 0))
            if c:
                if all(c["rotation_quaternion"]):
                    q = Quaternion([fc.evaluate(sf) for fc in c["rotation_quaternion"]]).normalized()
                if all(c["location"]):
                    loc = Vector([fc.evaluate(sf) for fc in c["location"]])
            p = parent.get(bone)
            chain_s = ms[p] @ (rs[p].inverted() @ rs[bone]) if p in ms else rs[bone]
            ms[bone] = chain_s @ Matrix.Translation(loc) @ q.to_matrix().to_4x4()
            want = (ms[bone].to_3x3() @ rs[bone].to_3x3().inverted()) @ rk[bone].to_3x3()
            chain_k = mk[p] @ (rk[p].inverted() @ rk[bone]) if p in mk else rk[bone]
            basis = (chain_k.to_3x3().inverted() @ want).to_quaternion()
            if bone in last and last[bone].dot(basis) < 0:
                basis.negate()
            last[bone] = basis
            move = loc * pelvis_gain if bone == "pelvis" else Vector((0, 0, 0))
            mk[bone] = chain_k @ Matrix.Translation(move) @ basis.to_matrix().to_4x4()
            pb = kit.pose.bones[bone]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = basis
            pb.keyframe_insert("rotation_quaternion", frame=f + 1)
            if bone == "pelvis":
                pb.location = move
                pb.keyframe_insert("location", frame=f + 1)


DRESS = {"coat": ((0.22, 0.22, 0.26), 0.75), "oilskin": ((0.12, 0.13, 0.12), 0.32), "shirt": ((1.0, 1.0, 1.0), 0.7)}


def _dress(meshes: Sequence[bpy.types.Object], look: str) -> None:
    """The kit's outfit is a light tunic: a 1900 keeper wears dark wool or black oilskin, so darken it (and make oilskin shine)."""
    shade, rough = DRESS.get(look, DRESS["coat"])
    for ob in meshes:
        if "Peasant" not in ob.name or "Body" not in ob.name and "Legs" not in ob.name and "Arms" not in ob.name:
            continue
        for slot in ob.material_slots:
            mat = slot.material
            if mat is None or not mat.use_nodes or mat.get("isle_dressed"):
                continue
            bsdf = next((nd for nd in mat.node_tree.nodes if nd.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            nt = mat.node_tree
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs["B"].default_value = (*shade, 1.0)
            src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].links else None
            if src is not None:
                nt.links.new(src, mix.inputs["A"])
            else:
                mix.inputs["A"].default_value = bsdf.inputs["Base Color"].default_value
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
            for link in list(bsdf.inputs["Roughness"].links):
                nt.links.remove(link)
            bsdf.inputs["Roughness"].default_value = rough
            mat["isle_dressed"] = True


def _person(col: bpy.types.Collection, spec: dict[str, Any], fps: float, frames: int, ground: Callable[[float, float], float]) -> bpy.types.Object:
    """``{"id", "look": coat|oilskin|shirt, "clip": walk|jog|..., "path": [[x, y], ...] or "line", "start": s, "rate": 1.0, "face": radians}``."""
    from forge_blender_runtime.kit import build_kit_character
    from forge_blender_runtime.kitplan import plan_kit

    look = LOOKS[spec.get("look", "coat")]
    ident = {"id": spec["id"], "gender": "male", "age": "adult", "skin": spec.get("skin", "#D8A888"), **look}
    rig = build_kit_character(ident, _library(), col, plan_kit(ident))
    arm = rig.armature
    arm.rotation_mode = "XYZ"  # imported armatures turn by quaternion: a keyed Euler yaw would be ignored
    _dress(rig.meshes, spec.get("look", "coat"))
    clip = spec.get("clip", "walk")
    bake_clip(arm, clip, frames, fps, float(spec.get("offset", 0.0)), float(spec.get("rate", 1.0)))
    speed = CLIPS[clip][2] * float(spec.get("rate", 1.0))
    pts = [Vector((p[0], p[1], p[2] if len(p) > 2 else ground(p[0], p[1]))) for p in spec["path"]]
    lengths = [0.0]
    for a, b in zip(pts, pts[1:], strict=False):
        lengths.append(lengths[-1] + (b - a).length)
    start = float(spec.get("start", 0.0))
    for f in range(frames):
        t = f / fps
        d = max(0.0, (t - start) * speed) if len(pts) > 1 else 0.0
        d = min(d, lengths[-1])
        k = max(0, min(len(pts) - 2, int(np.searchsorted(lengths, d, side="right")) - 1)) if len(pts) > 1 else 0
        if len(pts) > 1:
            seg = max(1e-6, lengths[k + 1] - lengths[k])
            pos = pts[k].lerp(pts[k + 1], (d - lengths[k]) / seg)
            head = pts[k + 1] - pts[k]
            yaw = math.atan2(head.y, head.x) + math.pi / 2
        else:
            pos = pts[0]
            yaw = float(spec.get("face", 0.0))
        if not (len(spec["path"][0]) > 2):
            pos.z = ground(pos.x, pos.y)
        if spec.get("gone") is not None and t >= float(spec["gone"]):
            pos = Vector((pos.x, pos.y, -500.0))  # taken by the sea, under the spray
        arm.location = pos
        arm.rotation_euler = (0.0, 0.0, yaw)
        arm.keyframe_insert("location", frame=f + 1)
        arm.keyframe_insert("rotation_euler", frame=f + 1)
    return arm


# ── the giant wave ────────────────────────────────────────────────────────────────────────────────────────────────────
def _surge(col: bpy.types.Collection, fps: float, frames: int, hit: float, rise: float) -> None:
    """The sea comes up the west cliff: white water erupts from its foot, climbs past the landing at *hit* seconds and hangs in the air."""
    w = Vector(anchors()["west"])
    out = Vector((math.cos(WEST), math.sin(WEST), 0.0))
    across = Vector((-out.y, out.x, 0.0))
    spray = _foam_material("surge", fps, 1.4, 0.22, (0.86, 0.88, 0.9))
    rng = np.random.default_rng(9)
    for k in range(96):
        p = _lathe(f"surge{k}", BALL, (0, 0, 0), spray, col, seg=28)
        layer = p.data.color_attributes.new("fade", "FLOAT_COLOR", "POINT")
        layer.data.foreach_set("color", np.tile([1.0, 1.0, 1.0, 1.0], len(p.data.vertices)).astype(np.float32))
        side = float(rng.uniform(-32, 32))
        top = float(rng.uniform(10, 58)) * (1.0 - 0.45 * abs(side) / 32)
        start = hit - rise + float(rng.uniform(0.0, rise * 0.7))
        grow = float(rng.uniform(0.45, 0.85))
        base = Vector((w.x, w.y, -2.0)) + out * float(6 + rng.uniform(0, 7)) + across * side
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            g = min(1.0, max(0.0, (t - start) / grow))
            e = 1.0 - (1.0 - g) ** 3
            after = max(0.0, t - start - grow)
            r = 0.01 if t < start else 1.5 + 5.0 * e + after * 2.0
            p.location = base - out * (7.0 * e) + Vector((0.0, 0.0, top * e + after * 2.0))
            p.scale = (r, r, r * 1.25)
            p.keyframe_insert("location", frame=f)
            p.keyframe_insert("scale", frame=f)


# ── views ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _cam(t: float, pos: Sequence[float], aim: Sequence[float], lens: float) -> dict[str, Any]:
    return {"t": t, "pos": [round(float(v), 2) for v in pos], "aim": [round(float(v), 2) for v in aim], "lens": lens}


def _off(p: Sequence[float], dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> list[float]:
    return [p[0] + dx, p[1] + dy, p[2] + dz]


def _exterior_views(seconds: float) -> dict[str, dict[str, Any]]:
    an = anchors()
    tw, door, gate, west, box = (an[k] for k in ("tower", "door", "gate", "west", "box"))
    s = seconds
    wout = (math.cos(WEST), math.sin(WEST))
    up = list(edge_point(EAST, 1.05)) + [0.0]
    line = stairs_line(120)
    run = Vector(line[-1]) - Vector(line[0])
    side = Vector((-run.y, run.x, 0.0)).normalized()

    def along(p: Sequence[float], outward: float, sideways: float, dz: float) -> list[float]:
        """From a point on the west side: so far out to sea, so far along the cliff, so far up."""
        return [p[0] + wout[0] * outward - wout[1] * sideways, p[1] + wout[1] * outward + wout[0] * sideways, p[2] + dz]

    def sea_of(outward: float, dz: float) -> list[float]:
        """Out at sea below the landing stairs."""
        return [line[0][0] + math.cos(EAST) * outward, line[0][1] + math.sin(EAST) * outward, dz]

    def on(u: float, dz: float = 0.0, aside: float = 0.0) -> list[float]:
        p = Vector(line[int(round(u * (len(line) - 1)))]) + side * aside
        return [p.x, p.y, p.z + dz]

    hit = 0.42 * s
    return {
        "hero": {"sky": "storm", "camera": [_cam(0, _off(tw, -62, -225, -12), _off(tw, 0, 0, 9), 115), _cap(s, _off(tw, -55, -198, -11), _off(tw, 0, 0, 10), 115)]},
        "hero_out": {"sky": "storm", "camera": [_cam(0, _off(tw, -52, -190, -11), _off(tw, 0, 0, 10), 115), _cap(s, _off(tw, -70, -255, -13), _off(tw, 0, 0, 8), 95)]},
        "door_out": {"sky": "storm", "camera": [_cam(0, _off(door, 0, -6.5, 1.6), _off(door, 0, 0, 1.2), 50), _cap(s, _off(door, 0, -4.6, 1.5), _off(door, 0, 0, 1.2), 50)]},
        "sea": {"sky": "storm", "near": (-260.0, -160.0), "camera": [_cam(0, [-260, -160, 4.5], [-330, -60, 3.5], 28), _cap(s, [-262, -150, 5.2], [-330, -50, 3.8], 28)]},
        "aerial": {"sky": "storm", "camera": [_cam(0, [60, -260, 190], [0, 0, 10], 40), _cap(s, [80, -330, 260], [0, 0, 5], 40)]},
        "steamer": {"sky": "night", "ship": {"length": 70, "funnels": 2, "path": [[-62, -420], [-50, -420]], "pitch": 1.0, "lights": True},
                    "camera": [_cam(0, [-10, -545, 7], [-45, -420, 12], 38), _cap(s, [-6, -545, 7.2], [-40, -420, 12], 38)]},
        "dark_lantern": {"sky": "night", "camera": [_cam(0, _off(tw, -8, -30, 18), _off(tw, 0, 0, 19), 85), _cap(s, _off(tw, -6, -22, 18.5), _off(tw, 0, 0, 19), 85)]},
        "tender": {"sky": "storm", "ship": {"length": 34, "funnels": 1, "path": [[up[0] + 60, up[1] - 45], [up[0] + 53.6, up[1] - 40.2]], "pitch": 2.2, "lights": False},
                   "camera": [_cam(0, [up[0] + 80, up[1] - 10, 9.0], [up[0] + 50, up[1] - 50, 4], 40), _cap(s, [up[0] + 78, up[1] - 8, 9.5], [up[0] + 47, up[1] - 46, 4.5], 40)]},
        "climb": {"sky": "storm", "people": [{"id": "moore", "look": "coat", "clip": "walk", "path": "stairs", "from": 0.33, "rate": 0.85}],
                  "camera": [_cam(0, sea_of(28.0, 11.0), on(0.4, 0.8), 75), _cap(s, sea_of(26.0, 12.5), on(0.44, 1.0), 75)]},
        "gate": {"sky": "storm", "people": [{"id": "moore", "look": "coat", "clip": "walk", "path": [[gate[0] + 0.3, gate[1] - 7], [gate[0], gate[1] - 0.9]], "rate": 0.85}],
                 "camera": [_cam(0, _off(gate, 1.6, -11, 1.7), _off(gate, 0, 0, 1.1), 35), _cap(s, _off(gate, 1.2, -8.5, 1.7), _off(gate, 0, 0, 1.1), 35)]},
        "door_reach": {"sky": "storm", "people": [{"id": "moore", "look": "coat", "clip": "walk", "path": [[door[0] + 0.4, door[1] - 6], [door[0] + 0.1, door[1] - 1.1]], "rate": 0.8}],
                       "camera": [_cam(0, _off(door, 2.2, -9.0, 1.7), _off(door, 0, 0, 1.3), 35), _cap(s, _off(door, 1.6, -6.8, 1.7), _off(door, 0, 0, 1.3), 35)]},
        "storm_path": {"sky": "storm", "camera": [_cam(0, _off(gate, 6, -4, 3.5), [-60, -12, 34], 24), _cap(s, _off(gate, 3, -6, 3.0), [-62, -13, 34], 24)]},
        "walk_out": {"sky": "storm", "door": {"open": 80, "at": 0.0}, "gate": {"open": 70, "at": 0.0},
                     "people": [{"id": "keeper", "look": "shirt", "clip": "jog", "path": [[gate[0] + 0.3, gate[1] + 4.5], [gate[0], gate[1] - 1.0], [-6, -6], [-14, -9], [-40, -13]], "rate": 0.75}],
                     "camera": [_cam(0, _off(gate, 1.4, 8.0, 1.9), _off(gate, -0.5, -4, 0.9), 32), _cap(s, _off(gate, 0.8, 4.5, 1.9), _off(gate, -6, -8, 0.6), 32)]},
        "rule": {"sky": "dusk", "camera": [_cam(0, _off(tw, -14, -12, 15), _off(tw, 0, 0, 18.5), 40), _cap(s, _off(tw, -18, -4, 17), _off(tw, 0, 0, 19), 40)]},
        "railings": {"sky": "storm", "bent": True,
                     "camera": [_cam(0, along(west, 1.2, -6.5, 1.3), along(west, 2.9, 3.0, 0.4), 24), _cap(s, along(west, 1.4, -5.2, 1.2), along(west, 2.9, 3.5, 0.2), 24)]},
        "box": {"sky": "storm", "bent": True, "box": True,
                "camera": [_cam(0, along(box, 6.5, -2.5, 2.4), _off(box, 0, 0, 0.4), 30),
                           _cap(s, along(box, 7.5, -3.0, 3.4), along(box, 1.5, 0.0, -4.0), 30)]},
        "wave": {"sky": "storm", "bent": False, "wave": {"hit": hit, "rise": 0.35 * s},
                 "people": [{"id": f"k{i}", "look": "oilskin", "clip": "idle", "path": [[west[0] + dx, west[1] + dy]], "face": WEST + math.pi / 2, "offset": i * 0.4, "gone": hit + 0.25}
                            for i, (dx, dy) in enumerate(((0.8, -1.5), (-0.4, 0.3), (0.5, 1.8)))],
                 "camera": [_cam(0, [west[0] + wout[0] * 85, west[1] + wout[1] * 85 - 35, 12], _off(west, 0, 0, -8), 40),
                            _cap(s, [west[0] + wout[0] * 80, west[1] + wout[1] * 80 - 33, 14], _off(west, 0, 0, -3), 40)]},
        "calm": {"sky": "calm", "calm": True, "camera": [_cam(0, [-520, -640, 7], [0, 0, 20], 120), _cap(s, [-520, -640, 7.5], [0, 0, 22], 125)]},
    }


def _cap(t: float, pos: Sequence[float], aim: Sequence[float], lens: float) -> dict[str, Any]:
    return _cam(max(0.01, t), pos, aim, lens)


def _mix(a: Sequence[float], b: Sequence[float], u: float, dz: float = 0.0) -> list[float]:
    return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u + dz]


def views() -> list[str]:
    return sorted(_exterior_views(1.0)) + [f"room:{r}" for r in sorted(ROOMS)]


def _ground(x: float, y: float) -> float:
    return float(isle_z(x, y))


def _build_isle(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    seconds = frames / fps
    view = _exterior_views(seconds)[spec.get("view", "hero")]
    col = _collection(scene, "isle")
    sky = _world(scene, view["sky"], [float(t) for t in spec.get("lightning", [])], fps)
    calm = bool(view.get("calm"))
    near = view.get("near")
    _sea(col, fps, calm, centre=near or (0.0, 0.0))
    _island(col, 0.8)
    _surf(col, fps)
    _lighthouse(col)
    _house(col, **({"door_open": view["door"]["open"], "door_at": view["door"]["at"], "fps": fps} if view.get("door") else {}))
    _wall_and_gate(col, **({"gate_open": view["gate"]["open"], "gate_at": view["gate"]["at"], "fps": fps} if view.get("gate") else {}))
    _strip("path", path_points(), 1.4, pbr("path_concrete", "brushed_concrete", 2.0, (0.6, 0.6, 0.6), 0.3, 0.8), col)
    _west_landing(col, bool(view.get("bent", True)))
    line = _stairs(col)
    if view.get("box"):
        _box_of_ropes(col)
    if view.get("ship"):
        sh = view["ship"]
        _steamer(col, "ship", sh["length"], sh["funnels"], fps, frames, sh["path"], sh["pitch"], sh["lights"])
    if view.get("wave"):
        wv = view["wave"]
        _surge(col, fps, frames, wv["hit"], wv["rise"])
    cast = _collection(scene, "cast")
    for person in view.get("people", []):
        p = dict(person)
        if p["path"] == "stairs":
            k0 = int(len(line) * float(p.get("from", 0.0)))
            p["path"] = [list(v) for v in line[k0:]]
        _person(cast, p, fps, frames, _ground)
    return {"camera": view["camera"], "raytrace": True, "samples": 16, "exposure": sky["exposure"], "clip": (0.1, 14000.0)}


# ── rooms ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
ROOMS = ("beds", "clock", "kitchen", "hall", "oilskin", "lamp", "stairs", "door_in")


def _room_shell(col: bpy.types.Collection, w: float, d: float, h: float, window: Sequence[float] | None, light: float = 900.0) -> None:
    plaster = pbr("plaster", "whitewashed_brick", 2.2, (0.9, 0.9, 0.87), 0.12, 1.0)
    floor = pbr("floor", "wood_floor_worn", 2.0, (0.6, 0.55, 0.5), 0.4)
    _box("floor", (w, d, 0.1), (0, 0, -0.05), floor, col)
    _box("ceiling", (w, d, 0.1), (0, 0, h + 0.05), plaster, col)
    beams = pbr("beams", "dark_wooden_planks", 1.0, (0.4, 0.33, 0.27), 0.4)
    for k in range(int(d / 1.2)):
        _box(f"beam{k}", (w, 0.18, 0.2), (0, -d / 2 + 0.6 + k * 1.2, h - 0.1), beams, col)
    for name, size, at in (("wall_n", (w, 0.2, h), (0, d / 2, h / 2)), ("wall_s", (w, 0.2, h), (0, -d / 2, h / 2)),
                           ("wall_e", (0.2, d, h), (w / 2, 0, h / 2)), ("wall_w", (0.2, d, h), (-w / 2, 0, h / 2))):
        _box(name, size, at, plaster, col)
    if window:
        x, y, z = window
        _box("window_light", (0.9, 0.05, 1.1), (x, y, z), plain("sky_window", (0.62, 0.68, 0.74), 0.4, 0.0, 1.1), col)
        frame = plain("window_frame", (0.85, 0.85, 0.82), 0.5)
        for dz in (-0.58, 0.0, 0.58):
            _box("wf_h", (1.0, 0.08, 0.05), (x, y - 0.03 * (1 if y > 0 else -1), z + dz), frame, col)
        for dx in (-0.48, 0.0, 0.48):
            _box("wf_v", (0.05, 0.08, 1.2), (x + dx, y - 0.03 * (1 if y > 0 else -1), z), frame, col)
        area = bpy.data.lights.new("window_light", "AREA")
        area.energy, area.size, area.color = light, 1.2, (0.78, 0.84, 0.95)
        ob = bpy.data.objects.new("window_light", area)
        col.objects.link(ob)
        ob.location = (x, y * 0.96, z)
        ob.rotation_euler = (math.radians(90) if y > 0 else math.radians(-90), 0.0, 0.0) if abs(y) > abs(x) else (0.0, math.radians(-90 if x > 0 else 90), 0.0)
    fill = bpy.data.lights.new("fill", "POINT")
    fill.energy, fill.color = 35.0, (0.8, 0.85, 0.95)
    ob = bpy.data.objects.new("fill", fill)
    col.objects.link(ob)
    ob.location = (0, -d / 4, h * 0.8)


def _blanket(col: bpy.types.Collection, at: Sequence[float], seed: int) -> None:
    xs, ys = np.meshgrid(np.linspace(-0.48, 0.48, 30), np.linspace(-0.6, 0.95, 40))
    rng = np.random.default_rng(seed)
    zs = 0.06 * _fbm(xs * 3 + seed, ys * 3, seed, 3) + 0.04 * np.sin(ys * 9 + rng.uniform(0, 6))
    zs += np.where(ys < -0.3, 0.12 * _step(-0.6, -0.3, -ys), 0.0)  # thrown back in a heap
    ob = _grid_mesh(f"blanket{seed}", xs, ys, zs, plain(f"wool{seed}", ((0.32, 0.1, 0.07), (0.16, 0.18, 0.24), (0.3, 0.26, 0.2))[seed % 3], 0.95), col)
    ob.location = at


def _build_room(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = spec.get("view", "beds")
    s = frames / fps
    col = _collection(scene, "room")
    _world(scene, "storm", [], fps, fog=False)
    cams: list[dict[str, Any]]
    if view == "beds":
        _room_shell(col, 5.0, 5.5, 2.7, (0.0, 2.74, 1.5))
        for k, x in enumerate((-1.6, 0.0, 1.6)):
            _import("old_bed_frame", col, (x, 1.2, 0.0), math.pi, 1.0)
            _box(f"mattress{k}", (0.84, 1.86, 0.16), (x, 1.2, 0.5), plain(f"ticking{k}", (0.62, 0.6, 0.55), 0.9), col)
            _box(f"pillow{k}", (0.6, 0.32, 0.12), (x, 1.95, 0.64), plain(f"pillow{k}", (0.72, 0.71, 0.68), 0.9), col, rx=0.2)
            _blanket(col, (x, 1.15, 0.6), k)
        cams = [_cam(0, [1.8, -2.4, 1.5], [-0.3, 1.0, 0.6], 24), _cap(s, [0.6, -2.5, 1.45], [-0.6, 1.0, 0.6], 24)]
    elif view in ("kitchen", "clock"):
        _room_shell(col, 5.0, 5.0, 2.7, (2.49, 0.6, 1.5))
        table = _import("WoodenTable_01", col, (0.0, 0.3, 0.0), 0.0, 1.0)
        table.scale = (1.0, 1.25, 1.42)
        for x, y, r in ((-0.7, -0.35, 0.1), (0.6, -0.4, -0.15), (0.0, 1.05, math.pi)):
            _import("painted_wooden_chair_01", col, (x, y, 0.0), r, 1.0)
        _import("barrel_stove", col, (-1.9, 2.0, 0.0), 0.0, 1.0)
        _import("Shelf_01", col, (1.3, 2.35, 0.0), 0.0, 1.0)
        _import("pot_enamel_01", col, (1.1, 2.3, 1.06), 0.0, 1.0)
        _import("brass_pot_01", col, (1.55, 2.3, 1.44), 0.0, 1.0)
        _box("mantel", (0.9, 0.28, 0.05), (-0.2, 2.3, 1.5), pbr("mantel_wood", "dark_wooden_planks", 0.6, (0.5, 0.38, 0.3), 0.3), col)
        _import("mantel_clock_01", col, (-0.2, 2.3, 1.525), 0.0, 1.0)
        if view == "kitchen":
            cams = [_cam(0, [1.6, -2.3, 1.55], [-0.2, 0.8, 0.7], 24), _cap(s, [0.9, -2.35, 1.5], [-0.4, 0.8, 0.7], 24)]
        else:
            cams = [_cam(0, [-0.1, 1.35, 1.72], [-0.2, 2.3, 1.64], 50), _cap(s, [-0.15, 1.62, 1.7], [-0.2, 2.3, 1.64], 50)]
    elif view in ("hall", "oilskin", "door_in"):
        _room_shell(col, 1.7, 9.0, 2.6, None)
        lamp = bpy.data.lights.new("shaft", "SPOT")
        lamp.energy, lamp.spot_size, lamp.color = 400.0, math.radians(35), (0.8, 0.85, 0.95)
        ob = bpy.data.objects.new("shaft", lamp)
        col.objects.link(ob)
        ob.location = (0.7, 1.0, 2.5)
        ob.rotation_euler = (math.radians(35), math.radians(20), 0.0)
        wood = pbr("pegs", "dark_wooden_planks", 0.6, (0.45, 0.35, 0.27), 0.3)
        for k, x in enumerate((-0.45, 0.0, 0.45)):
            _box(f"peg{k}", (0.05, 0.16, 0.05), (x, 4.38, 1.75), wood, col, rx=math.radians(-20))
        coat = plain("oilskin", (0.02, 0.022, 0.02), 0.25)
        prof = [(0.0, 0.0), (0.09, -0.05), (0.2, -0.2), (0.24, -0.5), (0.27, -0.9), (0.31, -1.25), (0.0, -1.3)]
        c = _lathe("coat", prof, (-0.45, 4.3, 1.78), coat, col, seg=24)
        c.scale = (1.0, 0.45, 1.0)
        door = pbr("hall_door", "dark_wooden_planks", 1.0, (0.5, 0.38, 0.3), 0.5)
        _box("front_door", (1.0, 0.08, 2.1), (0.0, -4.42, 1.05), door, col)
        _box("bolt", (0.35, 0.05, 0.05), (0.2, -4.36, 1.3), plain("bolt_iron", (0.05, 0.05, 0.05), 0.4, 0.8), col)
        if view == "hall":
            cast = _collection(scene, "cast")
            _person(cast, {"id": "moore", "look": "coat", "clip": "idle", "path": [[0.05, 1.2, 0.0]], "face": math.pi}, fps, frames, lambda x, y: 0.0)
            cams = [_cam(0, [0.25, -2.4, 1.7], [0.0, 3.0, 1.5], 28), _cap(s, [0.15, -0.6, 1.72], [-0.3, 4.3, 1.4], 35)]
        elif view == "oilskin":
            cams = [_cam(0, [-0.1, 3.1, 1.45], [-0.25, 4.38, 1.35], 40), _cap(s, [-0.1, 3.45, 1.45], [-0.2, 4.38, 1.35], 40)]
        else:
            cams = [_cam(0, [0.1, -1.6, 1.5], [0.0, -4.4, 1.1], 30), _cap(s, [0.1, -2.6, 1.45], [0.0, -4.4, 1.1], 30)]
    elif view == "lamp":
        _world(scene, "dusk", [], fps, fog=False)
        brass = plain("brass", (0.55, 0.4, 0.15), 0.3, 1.0)
        glass = _glass("lens_glass", (0.8, 0.9, 0.92), 0.35)
        _lathe("lens_body", [(0.0, 0.0), (0.7, 0.1), (0.78, 0.7), (0.7, 1.3), (0.0, 1.4)], (0, 0, 0.9), glass, col, seg=48)
        for k in range(9):
            z = 1.0 + k * 0.14
            r = 0.74 + 0.05 * math.sin(k / 8 * math.pi)
            _lathe(f"prism{k}", [(r, z), (r + 0.06, z + 0.05), (r, z + 0.1)], (0, 0, 0), glass, col, seg=48, cap=False)
        for k in range(8):
            a = 2 * math.pi * k / 8
            _tube(f"brass{k}", (0.85 * math.cos(a), 0.85 * math.sin(a), 0.85), (0.85 * math.cos(a), 0.85 * math.sin(a), 2.35), 0.025, brass, col, 8)
        _lathe("pedestal", [(0.5, 0.0), (0.42, 0.85), (0.6, 0.9)], (0, 0, 0), brass, col)
        _import("vintage_oil_lamp", col, (0.0, 0.0, 1.05), 0.0, 0.9)
        floor = pbr("lantern_floor", "brushed_concrete", 1.0, (0.4, 0.4, 0.4), 0.3)
        _box("lantern_floor", (5, 5, 0.1), (0, 0, -0.05), floor, col)
        g = _glass("storm_panes", (0.3, 0.34, 0.38), 0.12)
        _lathe("panes", [(1.6, 0.6), (1.6, 3.2)], (0, 0, 0), g, col, seg=12, smooth=False, cap=False)
        iron = plain("lantern_iron", (0.03, 0.03, 0.03), 0.4, 0.7)
        for k in range(12):
            a = 2 * math.pi * (k + 0.5) / 12
            _tube(f"bar{k}", (1.62 * math.cos(a), 1.62 * math.sin(a), 0.6), (1.62 * math.cos(a), 1.62 * math.sin(a), 3.2), 0.04, iron, col, 6)
        cams = [_cam(0, [1.25, -0.9, 1.6], [0.0, 0.0, 1.55], 30), _cap(s, [1.0, -0.55, 1.55], [0.0, 0.0, 1.6], 30)]
    elif view == "stairs":
        plaster = pbr("tower_inside", "whitewashed_brick", 1.8, (0.85, 0.85, 0.82), 0.15)
        tube = _lathe("tower_inside", [(2.3, 0.0), (2.3, 15.0)], (0, 0, 0), plaster, col, seg=48, cap=False)
        for poly in tube.data.polygons:
            poly.flip()
        iron = plain("stair_iron_in", (0.04, 0.04, 0.04), 0.5, 0.7)
        _tube("column", (0, 0, 0), (0, 0, 15), 0.12, iron, col, 12)
        for k in range(70):
            a = k * math.radians(22)
            z = k * 0.2
            st = _box(f"tread{k}", (2.0, 0.55, 0.05), (1.1 * math.cos(a), 1.1 * math.sin(a), z), iron, col, rz=a)
            st.rotation_euler = (0.0, 0.0, a)
            _tube(f"baluster{k}", (2.05 * math.cos(a), 2.05 * math.sin(a), z), (2.05 * math.cos(a), 2.05 * math.sin(a), z + 0.95), 0.012, iron, col, 5)
        _box("high_window", (0.5, 0.1, 0.8), (0.0, 2.25, 11.0), plain("tower_window", (0.7, 0.76, 0.82), 0.4, 0.0, 6.0), col)
        sp = bpy.data.lights.new("tower_light", "AREA")
        sp.energy, sp.size = 1500.0, 0.6
        ob = bpy.data.objects.new("tower_light", sp)
        col.objects.link(ob)
        ob.location = (0.0, 2.1, 11.0)
        ob.rotation_euler = (math.radians(-90), 0.0, 0.0)
        floor = pbr("tower_floor", "brushed_concrete", 1.0, (0.45, 0.45, 0.45), 0.3)
        _box("tower_floor", (5, 5, 0.1), (0, 0, -0.05), floor, col)
        cams = [_cam(0, [0.6, -1.7, 0.4], [0.0, 0.3, 12.0], 16), _cap(s, [0.5, -1.5, 0.9], [0.0, 0.3, 12.0], 13)]
    else:
        raise ValueError(f"unknown room view {view!r}: {ROOMS}")
    return {"camera": cams, "raytrace": True, "samples": 16, "exposure": -0.4 if view == "lamp" else 0.6, "clip": (0.02, 200.0)}


BUILDERS: dict[str, Callable[[bpy.types.Scene, dict[str, Any], float, int], dict[str, Any]]] = {"isle": _build_isle, "isle_room": _build_room}

__all__ = ["BUILDERS", "anchors", "bake_clip", "edge_point", "isle_z", "views"]
