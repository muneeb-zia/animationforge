"""Faceless documentary shots (bpy): places and events with nobody in them, for history and science Shorts.

A shot is a small document, ``{"kind": "forest", "seconds": 5.0, "camera": [...], ...}``:

* ``forest``: a taiga at dawn. ``blast_at`` sends a shock wave out from the middle, every tree falling away from it;
  ``state`` "after" starts with the forest already down, and ``fireball`` crosses the sky. ``winters`` runs the seasons.
* ``porch``: a log cabin when the shock arrives. ``paper``: a newspaper read by the light of the sky, with the lamp unlit.
* ``comet``, ``black_hole``, ``saucer``: quick pictures of a theory. ``diagram``: a side view of a body breaking up in the air.

The falling forest is one mesh per tree picture, rewritten every frame from numpy, so tens of thousands of triangles cost
about a millisecond; each tree has its own moment, from its distance to the blast.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Quaternion, Vector

HAZE_M = 620.0
WAVE_MS = 120.0      # how fast the shock crosses the forest
STANDING_M = 62.0    # right under the blast the trees stay up, stripped
Rgb = tuple[float, float, float]
SKIES: dict[str, dict[str, Any]] = {
    "dawn": {"stops": [(0.0, (1.0, 0.42, 0.18)), (0.06, (0.95, 0.5, 0.36)), (0.26, (0.3, 0.3, 0.55)), (1.0, (0.05, 0.1, 0.28))],
             "horizon": (0.82, 0.42, 0.26), "sun": (1.0, 0.62, 0.38), "sun_energy": 3.2, "sun_dir": (0.75, 0.55, 0.11), "fill": 0.9},
    "ash": {"stops": [(0.0, (0.46, 0.38, 0.33)), (0.2, (0.3, 0.27, 0.27)), (1.0, (0.1, 0.11, 0.14))],
            "horizon": (0.38, 0.32, 0.29), "sun": (0.9, 0.75, 0.62), "sun_energy": 1.6, "sun_dir": (0.5, -0.4, 0.3), "fill": 1.0},
    "day": {"stops": [(0.0, (0.72, 0.8, 0.88)), (0.3, (0.32, 0.5, 0.78)), (1.0, (0.1, 0.24, 0.55))],
            "horizon": (0.68, 0.76, 0.84), "sun": (1.0, 0.93, 0.82), "sun_energy": 3.6, "sun_dir": (0.4, -0.5, 0.7), "fill": 1.0},
    "night_glow": {"stops": [(0.0, (1.0, 0.58, 0.3)), (0.14, (0.95, 0.34, 0.42)), (0.5, (0.34, 0.14, 0.42)), (1.0, (0.05, 0.05, 0.16))],
                   "horizon": (0.8, 0.4, 0.34), "sun": (1.0, 0.56, 0.4), "sun_energy": 1.2, "sun_dir": (0.1, 0.9, 0.3), "fill": 0.9},
    "space": {"stops": [(0.0, (0.004, 0.005, 0.012)), (1.0, (0.004, 0.005, 0.012))], "horizon": (0.0, 0.0, 0.0), "sun": (1.0, 0.95, 0.9),
              "sun_energy": 3.0, "sun_dir": (0.6, -0.6, 0.5), "fill": 0.2, "stars": 1.0},
    "slate": {"stops": [(0.0, (0.2, 0.3, 0.46)), (0.35, (0.09, 0.16, 0.34)), (1.0, (0.03, 0.06, 0.18))],
              "horizon": (0.2, 0.3, 0.46), "sun": (1.0, 0.93, 0.82), "sun_energy": 2.5, "sun_dir": (0.4, -0.5, 0.7), "fill": 1.0},
    "night": {"stops": [(0.0, (0.05, 0.07, 0.14)), (0.4, (0.012, 0.02, 0.06)), (1.0, (0.003, 0.005, 0.02))], "horizon": (0.05, 0.07, 0.13),
              "sun": (0.5, 0.6, 1.0), "sun_energy": 0.9, "sun_dir": (-0.4, -0.5, 0.6), "fill": 1.4, "stars": 0.9},
}


def _library() -> Path:
    return Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")


def _collection(scene: bpy.types.Scene, name: str) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


def _key(socket: Any, points: Sequence[tuple[float, float]], fps: float) -> None:
    """Keyframes on a node socket, ``[(seconds, value), ...]``."""
    for t, v in points:
        socket.default_value = v
        socket.keyframe_insert("default_value", frame=1 + t * fps)


def _smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def _nodes(mat: bpy.types.Material) -> tuple[Any, Callable[..., Any], Callable[[Any, Any], Any]]:
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    return nt, nt.nodes.new, nt.links.new


def _dither(mat: bpy.types.Material) -> None:
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = True


def _solid(name: str, rgb: Rgb, rough: float = 0.85, metal: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    return mat


def _facing(new: Callable[..., Any], link: Callable[[Any, Any], Any], power: float) -> Any:
    """1 where a surface looks at the camera, 0 at its outline: a shell drawn this way has no hard edge."""
    weight, left, curve = new("ShaderNodeLayerWeight"), new("ShaderNodeMath"), new("ShaderNodeMath")
    weight.inputs["Blend"].default_value = 0.5
    left.operation = "SUBTRACT"
    left.use_clamp = True
    left.inputs[0].default_value = 1.0
    link(weight.outputs["Facing"], left.inputs[1])
    curve.operation = "POWER"
    curve.inputs[1].default_value = power
    link(left.outputs[0], curve.inputs[0])
    return curve.outputs[0]


def _glow(name: str, rgb: Rgb, strength: float, soft: float = 0.0) -> tuple[bpy.types.Material, Any]:
    mat = bpy.data.materials.new(name)
    nt, new, link = _nodes(mat)
    out, em = new("ShaderNodeOutputMaterial"), new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rgb, 1.0)
    em.inputs["Strength"].default_value = strength
    if soft:
        _dither(mat)
        mix, clear = new("ShaderNodeMixShader"), new("ShaderNodeBsdfTransparent")
        link(_facing(new, link, soft), mix.inputs[0])
        link(clear.outputs[0], mix.inputs[1])
        link(em.outputs[0], mix.inputs[2])
        link(mix.outputs[0], out.inputs["Surface"])
    else:
        link(em.outputs[0], out.inputs["Surface"])
    return mat, em.inputs["Strength"]


def _ember(name: str, hot: Rgb, rim: Rgb, rim_strength: float, edge: float = 2.6) -> tuple[bpy.types.Material, Any]:
    """One shell from a white-hot middle out to a red rim and then nothing. Glows nested inside each other hide their own middles. Returns the heat socket."""
    mat = bpy.data.materials.new(name)
    _dither(mat)
    nt, new, link = _nodes(mat)
    out, shade, fade, clear = new("ShaderNodeOutputMaterial"), new("ShaderNodeMixShader"), new("ShaderNodeMixShader"), new("ShaderNodeBsdfTransparent")
    red, white = new("ShaderNodeEmission"), new("ShaderNodeEmission")
    red.inputs["Color"].default_value, red.inputs["Strength"].default_value = (*rim, 1.0), rim_strength
    white.inputs["Color"].default_value, white.inputs["Strength"].default_value = (*hot, 1.0), 1.0
    link(_facing(new, link, 14.0), shade.inputs[0])
    link(red.outputs[0], shade.inputs[1])
    link(white.outputs[0], shade.inputs[2])
    link(_facing(new, link, edge), fade.inputs[0])
    link(clear.outputs[0], fade.inputs[1])
    link(shade.outputs[0], fade.inputs[2])
    link(fade.outputs[0], out.inputs["Surface"])
    return mat, white.inputs["Strength"]


def _vapour(name: str, rgb: Rgb, density: float, scale: float = 3.0, emit: float = 0.0, along: bool = False, world: bool = False, soft: float = 0.0) -> tuple[bpy.types.Material, Any]:
    """Dust and smoke: noise cut against a threshold and dithered, far cheaper than blended volumes. Returns the density socket."""
    mat = bpy.data.materials.new(name)
    _dither(mat)
    nt, new, link = _nodes(mat)
    out, mix, clear = new("ShaderNodeOutputMaterial"), new("ShaderNodeMixShader"), new("ShaderNodeBsdfTransparent")
    if emit:
        surf = new("ShaderNodeEmission")
        surf.inputs["Color"].default_value = (*rgb, 1.0)
        surf.inputs["Strength"].default_value = emit
    else:
        surf = new("ShaderNodeBsdfDiffuse")
        surf.inputs["Color"].default_value = (*rgb, 1.0)
    coord, noise = new("ShaderNodeTexCoord"), new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 6.0
    link(new("ShaderNodeNewGeometry").outputs["Position"] if world else coord.outputs["Object"], noise.inputs["Vector"])
    ramp = new("ShaderNodeMapRange")
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.34, 0.68
    link(noise.outputs[0], ramp.inputs["Value"])
    amount = new("ShaderNodeMath")
    amount.operation = "MULTIPLY"
    amount.inputs[1].default_value = density
    link(ramp.outputs[0], amount.inputs[0])
    factor = amount.outputs[0]
    if along:  # a tail: full at its root, nothing at its tip
        sep, left, fade = new("ShaderNodeSeparateXYZ"), new("ShaderNodeMath"), new("ShaderNodeMath")
        link(coord.outputs["Object"], sep.inputs[0])
        left.operation = "SUBTRACT"
        left.use_clamp = True
        left.inputs[0].default_value = 1.0
        link(sep.outputs["Z"], left.inputs[1])
        fade.operation = "MULTIPLY"
        link(amount.outputs[0], fade.inputs[0])
        link(left.outputs[0], fade.inputs[1])
        factor = fade.outputs[0]
    if soft:
        edge = new("ShaderNodeMath")
        edge.operation = "MULTIPLY"
        link(factor, edge.inputs[0])
        link(_facing(new, link, soft), edge.inputs[1])
        factor = edge.outputs[0]
    link(factor, mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(surf.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])
    return mat, amount.inputs[1]


def _hazed(nt: Any, new: Callable[..., Any], link: Callable[[Any, Any], Any], surface: Any, horizon: Rgb, haze_m: float) -> Any:
    """The far distance dissolves into the colour of the horizon."""
    cam, ratio, neg, expo, invert = new("ShaderNodeCameraData"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath")
    ratio.operation = "DIVIDE"
    ratio.inputs[1].default_value = haze_m
    link(cam.outputs["View Distance"], ratio.inputs[0])
    neg.operation = "MULTIPLY"
    neg.inputs[1].default_value = -1.0
    link(ratio.outputs[0], neg.inputs[0])
    expo.operation = "EXPONENT"
    link(neg.outputs[0], expo.inputs[0])
    invert.operation = "SUBTRACT"
    invert.inputs[0].default_value = 1.0
    link(expo.outputs[0], invert.inputs[1])
    air, mix = new("ShaderNodeEmission"), new("ShaderNodeMixShader")
    air.inputs["Color"].default_value = (*horizon, 1.0)
    air.inputs["Strength"].default_value = 1.0
    link(invert.outputs[0], mix.inputs[0])
    link(surface, mix.inputs[1])
    link(air.outputs[0], mix.inputs[2])
    return mix.outputs[0]


def _sky(scene: bpy.types.Scene, name: str, flash: Sequence[tuple[float, float]], fps: float, sun_dir: Sequence[float] | None = None, flash_gain: float = 34.0) -> dict[str, Any]:
    sky = {**SKIES[name], **({"sun_dir": tuple(sun_dir)} if sun_dir else {})}
    world = bpy.data.worlds.new("doc_sky")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    out, bg, coord, sep, rng, ramp = (new("ShaderNodeOutputWorld"), new("ShaderNodeBackground"), new("ShaderNodeTexCoord"), new("ShaderNodeSeparateXYZ"),
                                      new("ShaderNodeMapRange"), new("ShaderNodeValToRGB"))
    link(coord.outputs["Generated"], sep.inputs[0])
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = 0.0, 0.85
    link(sep.outputs["Z"], rng.inputs["Value"])
    link(rng.outputs[0], ramp.inputs["Fac"])
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = sky["stops"][0][0], (*sky["stops"][0][1], 1.0)
    els[-1].position, els[-1].color = sky["stops"][-1][0], (*sky["stops"][-1][1], 1.0)
    for pos, rgb in sky["stops"][1:-1]:
        els.new(pos).color = (*rgb, 1.0)
    colour = ramp.outputs["Color"]
    if sky.get("stars"):
        vor, less, some, both, add = new("ShaderNodeTexVoronoi"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMix")
        vor.inputs["Scale"].default_value = 130.0  # about a pixel wide at 720 across
        link(coord.outputs["Generated"], vor.inputs["Vector"])
        less.operation = "LESS_THAN"
        less.inputs[1].default_value = 0.09
        link(vor.outputs["Distance"], less.inputs[0])
        some.operation = "GREATER_THAN"  # one cell in twelve has a star
        some.inputs[1].default_value = 0.8
        link(vor.outputs["Color"], some.inputs[0])
        both.operation = "MULTIPLY"
        link(less.outputs[0], both.inputs[0])
        link(some.outputs[0], both.inputs[1])
        add.data_type, add.blend_type = "RGBA", "ADD"
        glint = sky["stars"] / sky["fill"]  # the world's strength multiplies this
        add.inputs["B"].default_value = (glint, glint, glint, 1.0)
        link(both.outputs[0], add.inputs["Factor"])
        link(colour, add.inputs["A"])
        colour = add.outputs["Result"]
    else:  # long thin clouds, catching the light
        scale, noise, cut, mix = new("ShaderNodeMapping"), new("ShaderNodeTexNoise"), new("ShaderNodeMapRange"), new("ShaderNodeMix")
        scale.inputs["Scale"].default_value = (1.2, 1.2, 7.0)
        link(coord.outputs["Generated"], scale.inputs["Vector"])
        link(scale.outputs[0], noise.inputs["Vector"])
        noise.inputs["Scale"].default_value = 3.2
        noise.inputs["Detail"].default_value = 7.0
        cut.inputs["From Min"].default_value, cut.inputs["From Max"].default_value = 0.52, 0.72
        cut.inputs["To Max"].default_value = 0.55
        link(noise.outputs[0], cut.inputs["Value"])
        mix.data_type = "RGBA"
        mix.inputs["B"].default_value = (*sky["horizon"], 1.0)
        link(cut.outputs[0], mix.inputs["Factor"])
        link(colour, mix.inputs["A"])
        colour = mix.outputs["Result"]
    white = new("ShaderNodeMix")
    white.data_type = "RGBA"
    white.inputs["B"].default_value = (1.0, 0.93, 0.8, 1.0)
    link(colour, white.inputs["A"])
    _key(white.inputs["Factor"], [(t, min(1.0, v)) for t, v in flash] or [(0.0, 0.0)], fps)
    link(white.outputs["Result"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = sky["fill"]
    if flash:
        _key(bg.inputs["Strength"], [(t, sky["fill"] * (1.0 + flash_gain * v)) for t, v in flash], fps)
    link(bg.outputs[0], out.inputs["Surface"])
    scene.world = world
    sun = bpy.data.lights.new("doc_sun", "SUN")
    sun.color, sun.energy, sun.angle = sky["sun"], sky["sun_energy"], math.radians(3.0)
    obj = bpy.data.objects.new("doc_sun", sun)
    scene.collection.objects.link(obj)
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector(sky["sun_dir"]).normalized().to_track_quat("Z", "Y")
    return sky


def _camera(scene: bpy.types.Scene, keys: Sequence[dict[str, Any]], fps: float, frames: int, shake: Sequence[tuple[float, float]] = ()) -> bpy.types.Object:
    """A camera along ``[{"t", "pos", "aim", "lens"}, ...]``, eased between keys. ``shake``: ``[(seconds, metres), ...]``."""
    data = bpy.data.cameras.new("doc_cam")
    data.clip_start, data.clip_end = 0.1, 9000.0
    cam = bpy.data.objects.new("doc_cam", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.rotation_mode = "QUATERNION"
    rng = np.random.default_rng(11)
    wob = rng.normal(0.0, 1.0, (frames + 12, 3))
    wob = np.apply_along_axis(lambda c: np.convolve(c, np.ones(3) / 3, mode="same"), 0, wob)
    amp_t = [p[0] for p in shake] or [0.0]
    amp_v = [p[1] for p in shake] or [0.0]
    last: Quaternion | None = None
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        a = keys[0]
        b = keys[-1]
        for k0, k1 in zip(keys, keys[1:], strict=False):
            if k0["t"] <= t <= k1["t"]:
                a, b = k0, k1
                break
        u = _smooth((t - a["t"]) / max(1e-4, b["t"] - a["t"])) if b is not a else 0.0
        pos = Vector(a["pos"]).lerp(Vector(b["pos"]), u) + Vector(wob[f]) * float(np.interp(t, amp_t, amp_v))
        aim = Vector(a["aim"]).lerp(Vector(b["aim"]), u)
        cam.location = pos
        q = (aim - pos).to_track_quat("-Z", "Y")
        if last is not None and last.dot(q) < 0:
            q.negate()
        last = q
        cam.rotation_quaternion = q
        data.lens = a["lens"] + (b["lens"] - a["lens"]) * u
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
        data.keyframe_insert("lens", frame=f)
    return cam


def _mesh(name: str, verts: Any, faces: Sequence[Sequence[int]], mat: bpy.types.Material, col: bpy.types.Collection, smooth: bool = False) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(float(c) for c in v) for v in verts], [], [tuple(f) for f in faces])
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    me.update()
    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    return obj


def _box(name: str, size: Sequence[float], at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection, rot: Sequence[float] = (0, 0, 0)) -> bpy.types.Object:
    x, y, z = size[0] / 2, size[1] / 2, size[2] / 2
    verts = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    obj = _mesh(name, verts, faces, mat, col)
    obj.location = at
    obj.rotation_euler = rot
    return obj


def _sphere(name: str, radius: float, at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection, seg: int = 24) -> bpy.types.Object:
    verts, faces = [], []
    rings = seg // 2
    for i in range(rings + 1):
        th = math.pi * i / rings
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            verts.append((radius * math.sin(th) * math.cos(ph), radius * math.sin(th) * math.sin(ph), radius * math.cos(th)))
    for i in range(rings):
        for j in range(seg):
            a, b = i * seg + j, i * seg + (j + 1) % seg
            faces.append((a, a + seg, b + seg, b))
    obj = _mesh(name, verts, faces, mat, col, smooth=True)
    obj.location = at
    return obj


def _cylinder(name: str, radius: float, length: float, at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection,
              rot: Sequence[float] = (0, 0, 0), seg: int = 12, top: float | None = None) -> bpy.types.Object:
    tip = radius if top is None else top
    verts = [(radius * math.cos(2 * math.pi * j / seg), radius * math.sin(2 * math.pi * j / seg), -length / 2) for j in range(seg)]
    verts += [(tip * math.cos(2 * math.pi * j / seg), tip * math.sin(2 * math.pi * j / seg), length / 2) for j in range(seg)]
    faces: list[tuple[int, ...]] = [(j, (j + 1) % seg, seg + (j + 1) % seg, seg + j) for j in range(seg)]
    faces += [tuple(range(seg - 1, -1, -1)), tuple(range(seg, 2 * seg))]
    obj = _mesh(name, verts, faces, mat, col, smooth=True)
    obj.location = at
    obj.rotation_euler = rot
    return obj


def _text(name: str, body: str, at: Sequence[float], size: float, mat: bpy.types.Material, col: bpy.types.Collection, rot: Sequence[float] = (0, 0, 0),
          align: str = "CENTER", font: str = "") -> bpy.types.Object:
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.size, cu.align_x = body, size, align
    path = _library() / "fonts" / font if font else None
    if path is not None and path.is_file():
        cu.font = bpy.data.fonts.load(str(path), check_existing=True)
    cu.materials.append(mat)
    obj = bpy.data.objects.new(name, cu)
    col.objects.link(obj)
    obj.location, obj.rotation_euler = at, rot
    return obj


def ground_z(x: Any, y: Any) -> Any:
    return 3.2 * np.sin(x / 83.0 + 0.7) * np.cos(y / 71.0) + 1.5 * np.sin(x / 37.0 - y / 53.0)


def _ground(col: bpy.types.Collection, horizon: Rgb, reach: Sequence[tuple[float, float]], snow: Sequence[tuple[float, float]], fps: float, half: float = 1500.0, ash: float = 0.14, lift: float = 1.0) -> None:
    mat = bpy.data.materials.new("taiga_floor")
    nt, new, link = _nodes(mat)
    out, bsdf, geo, noise, noise2 = (new("ShaderNodeOutputMaterial"), new("ShaderNodeBsdfDiffuse"), new("ShaderNodeNewGeometry"),
                                     new("ShaderNodeTexNoise"), new("ShaderNodeTexNoise"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 0.035, 8.0
    noise2.inputs["Scale"].default_value, noise2.inputs["Detail"].default_value = 0.45, 6.0
    link(geo.outputs["Position"], noise.inputs["Vector"])
    link(geo.outputs["Position"], noise2.inputs["Vector"])
    moss = new("ShaderNodeMix")
    moss.data_type = "RGBA"
    moss.inputs["A"].default_value = (0.022 * lift, 0.05 * lift, 0.016 * lift, 1.0)
    moss.inputs["B"].default_value = (0.085 * lift, 0.09 * lift, 0.03 * lift, 1.0)
    link(noise.outputs[0], moss.inputs["Factor"])
    peat = new("ShaderNodeMix")
    peat.data_type, peat.blend_type = "RGBA", "MULTIPLY"
    peat.inputs["Factor"].default_value = 0.8
    link(moss.outputs["Result"], peat.inputs["A"])
    grain = new("ShaderNodeValToRGB")
    grain.color_ramp.elements[0].position, grain.color_ramp.elements[1].position = 0.32, 0.68
    grain.color_ramp.elements[0].color, grain.color_ramp.elements[1].color = (0.35, 0.33, 0.3, 1.0), (1.3, 1.25, 1.1, 1.0)
    link(noise2.outputs[0], grain.inputs["Fac"])
    link(grain.outputs["Color"], peat.inputs["B"])
    length, burnt, soften, scorch = new("ShaderNodeVectorMath"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMix")
    length.operation = "LENGTH"
    flat = new("ShaderNodeVectorMath")
    flat.operation = "MULTIPLY"
    flat.inputs[1].default_value = (1.0, 1.0, 0.0)
    link(geo.outputs["Position"], flat.inputs[0])
    link(flat.outputs[0], length.inputs[0])
    burnt.operation = "SUBTRACT"
    link(length.outputs["Value"], burnt.inputs[1])
    _key(burnt.inputs[0], reach, fps)
    soften.operation = "DIVIDE"
    soften.use_clamp = True
    soften.inputs[1].default_value = 18.0
    link(burnt.outputs[0], soften.inputs[0])
    scorch.data_type = "RGBA"
    scorch.inputs["B"].default_value = (ash, ash * 0.82, ash * 0.64, 1.0)
    link(soften.outputs[0], scorch.inputs["Factor"])
    link(peat.outputs["Result"], scorch.inputs["A"])
    white = new("ShaderNodeMix")
    white.data_type = "RGBA"
    white.inputs["B"].default_value = (0.86, 0.9, 0.98, 1.0)
    _key(white.inputs["Factor"], snow or [(0.0, 0.0)], fps)
    link(scorch.outputs["Result"], white.inputs["A"])
    link(white.outputs["Result"], bsdf.inputs["Color"])
    link(_hazed(nt, new, link, bsdf.outputs[0], horizon, HAZE_M), out.inputs["Surface"])
    n = 200
    xs, ys = np.meshgrid(np.linspace(-half, half, n), np.linspace(-half, half, n))
    zs = ground_z(xs, ys)
    verts = np.stack([xs.ravel(), ys.ravel(), zs.ravel()], axis=1)
    faces = [(i + j * n, i + 1 + j * n, i + 1 + (j + 1) * n, i + (j + 1) * n) for j in range(n - 1) for i in range(n - 1)]
    _mesh("taiga_floor", verts, faces, mat, col, smooth=True)


def _tree_material(name: str, path: Path, horizon: Rgb, snow: Sequence[tuple[float, float]], fps: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    _dither(mat)
    nt, new, link = _nodes(mat)
    out, tex, coord = new("ShaderNodeOutputMaterial"), new("ShaderNodeTexImage"), new("ShaderNodeTexCoord")
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    tex.extension = "CLIP"
    link(coord.outputs["UV"], tex.inputs["Vector"])
    keep = new("ShaderNodeMath")
    keep.operation = "GREATER_THAN"
    keep.inputs[1].default_value = 0.42
    link(tex.outputs["Alpha"], keep.inputs[0])
    rnd, hsv = new("ShaderNodeAttribute"), new("ShaderNodeHueSaturation")
    rnd.attribute_name = "rnd"

    def over(a: float, b: float) -> Any:
        m = new("ShaderNodeMapRange")
        m.inputs["To Min"].default_value, m.inputs["To Max"].default_value = a, b
        link(rnd.outputs["Fac"], m.inputs["Value"])
        return m.outputs["Result"]

    link(over(0.46, 0.54), hsv.inputs["Hue"])
    link(over(0.8, 1.2), hsv.inputs["Saturation"])
    link(over(0.55, 1.0), hsv.inputs["Value"])
    link(tex.outputs["Color"], hsv.inputs["Color"])
    white = new("ShaderNodeMix")
    white.data_type = "RGBA"
    white.inputs["B"].default_value = (0.85, 0.9, 0.98, 1.0)
    _key(white.inputs["Factor"], [(t, v * 0.75) for t, v in snow] or [(0.0, 0.0)], fps)
    link(hsv.outputs["Color"], white.inputs["A"])
    bsdf, geo, add, unit = new("ShaderNodeBsdfDiffuse"), new("ShaderNodeNewGeometry"), new("ShaderNodeVectorMath"), new("ShaderNodeVectorMath")
    link(white.outputs["Result"], bsdf.inputs["Color"])
    add.inputs[1].default_value = (0.0, 0.0, 1.0)
    link(geo.outputs["Incoming"], add.inputs[0])
    unit.operation = "NORMALIZE"
    link(add.outputs[0], unit.inputs[0])
    link(unit.outputs[0], bsdf.inputs["Normal"])  # a crossed picture lit like a soft crown, not like three flat cards
    clear, mix = new("ShaderNodeBsdfTransparent"), new("ShaderNodeMixShader")
    link(keep.outputs[0], mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(_hazed(nt, new, link, bsdf.outputs[0], horizon, HAZE_M), mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])
    return mat


class Forest:
    """Every tree's picture and trunk, rewritten each frame from how far the shock has gone."""

    def __init__(self, col: bpy.types.Collection, spec: dict[str, Any], horizon: Rgb, snow: Sequence[tuple[float, float]], fps: float) -> None:
        rng = np.random.default_rng(int(spec.get("seed", 5)))
        self.blast = spec.get("blast_at")
        self.state = spec.get("state", "before")
        self.parts: list[dict[str, Any]] = []
        meta = json.loads((_library() / "foliage" / "fir_tree_01.json").read_text(encoding="utf-8"))["plants"]
        far = int(spec.get("trees", 9000))
        near = int(spec.get("near_trees", 2600))
        spot = np.array(spec.get("near", (0.0, 0.0)), dtype=float)
        r = np.concatenate([np.sqrt(rng.uniform(0.0, 1.0, far)) * float(spec.get("radius", 980.0)), np.sqrt(rng.uniform(0.0, 1.0, near)) * 150.0])
        a = rng.uniform(0.0, 2 * math.pi, far + near)
        x, y = r * np.cos(a), r * np.sin(a)
        x[far:] += spot[0]
        y[far:] += spot[1]
        keep = np.array([not any(abs(x[i] - c[0]) < c[2] and abs(y[i] - c[1]) < c[2] for c in spec.get("clear", ())) for i in range(far + near)])
        if spec.get("cull_to_camera") and spec.get("camera"):  # a vertical frame sees a narrow wedge: the rest only fills the 4 GB card
            pos, aim = spec["camera"][0]["pos"], spec["camera"][0]["aim"]
            look = math.atan2(aim[1] - pos[1], aim[0] - pos[0])
            off = np.abs((np.arctan2(y - pos[1], x - pos[0]) - look + math.pi) % (2 * math.pi) - math.pi)
            keep &= off < math.radians(float(spec.get("cull_degrees", 62.0)))
        x, y = x[keep], y[keep]
        n = len(x)
        z = ground_z(x, y)
        dist = np.hypot(x, y)
        kind = rng.integers(0, len(meta), n)
        scale = rng.uniform(0.82, 1.3, n)
        spin = rng.uniform(0.0, math.pi, n)
        away = np.stack([x, y], axis=1) / np.maximum(dist[:, None], 1e-3)
        lean = rng.normal(0.0, 0.07, n)  # no forest falls perfectly
        away = np.stack([away[:, 0] * np.cos(lean) - away[:, 1] * np.sin(lean), away[:, 0] * np.sin(lean) + away[:, 1] * np.cos(lean)], axis=1)
        start = dist / WAVE_MS + rng.uniform(0.0, 0.12, n)
        length = rng.uniform(0.42, 0.75, n)
        tilt = rng.uniform(1.38, 1.53, n)
        stands = dist < STANDING_M * rng.uniform(0.75, 1.25, n)
        trunk_mat = _bark(bool(spec.get("trunk_boost")))
        trunk_seg = 6
        fat = float(spec.get("trunk_boost", 1.0))  # seen from far above, a true-to-scale trunk is less than a pixel wide
        self.base = np.stack([x, y, z], axis=1)
        for k, p in enumerate(meta):
            ids = np.where(kind == k)[0]
            path = _library() / "foliage" / p["file"]
            if not len(ids) or not path.is_file():
                continue
            wide, tall, pivot = float(p["wide"]), float(p["tall"]), float(p["pivot"])
            left, right = -wide * pivot, wide * (1 - pivot)
            v0, f0, uv0 = [], [], []
            for q in range(3):
                ang = q / 3 * math.pi + 0.3
                c, s = math.cos(ang), math.sin(ang)
                b = len(v0)
                v0 += [(left * c, left * s, -0.08), (right * c, right * s, -0.08), (right * c, right * s, tall), (left * c, left * s, tall)]
                f0.append((b, b + 1, b + 2, b + 3))
                uv0 += [(0, 0), (1, 0), (1, 1), (0, 1)]
            template = np.array(v0, dtype=np.float32)
            local = self._placed(template, spin[ids], scale[ids])
            mesh = bpy.data.meshes.new(f"crowns_{k}")
            count = len(template)
            faces = [tuple(c + i * count for c in fa) for i in range(len(ids)) for fa in f0]
            mesh.from_pydata((local + self.base[ids][:, None, :]).reshape(-1, 3).tolist(), [], faces)
            uv = mesh.uv_layers.new(name="UVMap")
            flat_uv = np.tile(np.array(uv0, dtype=np.float32), (len(ids), 1))
            loops = np.zeros(len(mesh.loops), dtype=np.int32)
            mesh.loops.foreach_get("vertex_index", loops)
            uv.data.foreach_set("uv", flat_uv[loops].ravel())
            attr = mesh.attributes.new("rnd", "FLOAT", "POINT")
            attr.data.foreach_set("value", np.repeat(rng.uniform(0.0, 1.0, len(ids)), count).astype(np.float32))
            mesh.materials.append(_tree_material(f"crowns_{k}", path, horizon, snow, fps))
            mesh.update()
            col.objects.link(bpy.data.objects.new(f"crowns_{k}", mesh))
            ring = np.array([(0.42 * fat * math.cos(2 * math.pi * j / trunk_seg), 0.42 * fat * math.sin(2 * math.pi * j / trunk_seg), -0.1) for j in range(trunk_seg)] +
                            [(0.09 * fat * math.cos(2 * math.pi * j / trunk_seg), 0.09 * fat * math.sin(2 * math.pi * j / trunk_seg), tall * 0.92) for j in range(trunk_seg)],
                            dtype=np.float32)
            trunk_local = self._placed(ring, spin[ids], scale[ids])
            tmesh = bpy.data.meshes.new(f"trunks_{k}")
            tfaces = [(i * 12 + j, i * 12 + (j + 1) % 6, i * 12 + 6 + (j + 1) % 6, i * 12 + 6 + j) for i in range(len(ids)) for j in range(6)]
            tmesh.from_pydata((trunk_local + self.base[ids][:, None, :]).reshape(-1, 3).tolist(), [], tfaces)
            tmesh.materials.append(trunk_mat)
            tmesh.update()
            col.objects.link(bpy.data.objects.new(f"trunks_{k}", tmesh))
            self.parts.append({"crowns": mesh, "trunks": tmesh, "local": local, "trunk_local": trunk_local, "base": self.base[ids], "away": away[ids], "start": start[ids],
                               "length": length[ids], "tilt": tilt[ids], "stands": stands[ids]})

    @staticmethod
    def _placed(template: np.ndarray, spin: np.ndarray, scale: np.ndarray) -> np.ndarray:
        c, s = np.cos(spin)[:, None], np.sin(spin)[:, None]
        out = np.empty((len(spin), len(template), 3), dtype=np.float32)
        out[..., 0] = (template[:, 0] * c - template[:, 1] * s) * scale[:, None]
        out[..., 1] = (template[:, 0] * s + template[:, 1] * c) * scale[:, None]
        out[..., 2] = template[:, 2] * scale[:, None]
        return out

    def update(self, t: float) -> None:
        for p in self.parts:
            if self.state == "after":
                u = np.ones(len(p["start"]))
                crown_gone = np.ones(len(p["start"]))
            elif self.blast is None:
                u = np.zeros(len(p["start"]))
                crown_gone = np.zeros(len(p["start"]))
            else:
                u = np.clip((t - self.blast - p["start"]) / p["length"], 0.0, 1.0)
                crown_gone = np.clip((u - 0.3) / 0.5, 0.0, 1.0)
            ease = u * u * (3 - 2 * u)
            theta = np.where(p["stands"], 0.0, p["tilt"] * ease)
            sn, cs = np.sin(theta)[:, None], np.cos(theta)[:, None]
            for key, mesh, shrink in (("local", p["crowns"], 1.0 - crown_gone), ("trunk_local", p["trunks"], None)):
                loc = p[key]
                along = loc[..., 0] * p["away"][:, 0, None] + loc[..., 1] * p["away"][:, 1, None]
                z = loc[..., 2]
                a2 = along * cs + z * sn
                z2 = -along * sn + z * cs
                out = loc.copy()
                out[..., 0] += p["away"][:, 0, None] * (a2 - along)
                out[..., 1] += p["away"][:, 1, None] * (a2 - along)
                out[..., 2] = z2
                if shrink is not None:
                    out *= shrink[:, None, None]
                mesh.vertices.foreach_set("co", (out + p["base"][:, None, :]).astype(np.float32).ravel())
                mesh.update()


def _bark(dark: bool = False) -> bpy.types.Material:
    mat = bpy.data.materials.new("charred_trunk")
    nt, new, link = _nodes(mat)
    out, bsdf, geo, noise, ramp = (new("ShaderNodeOutputMaterial"), new("ShaderNodeBsdfDiffuse"), new("ShaderNodeNewGeometry"), new("ShaderNodeTexNoise"), new("ShaderNodeValToRGB"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.2, 8.0
    link(geo.outputs["Position"], noise.inputs["Vector"])
    link(noise.outputs[0], ramp.inputs["Fac"])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.34, 0.66
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (0.018, 0.015, 0.014, 1.0), (0.05, 0.04, 0.035, 1.0) if dark else (0.22, 0.17, 0.13, 1.0)
    link(ramp.outputs["Color"], bsdf.inputs["Color"])
    link(_hazed(nt, new, link, bsdf.outputs[0], (0.5, 0.36, 0.3), HAZE_M), out.inputs["Surface"])
    return mat


def _build_forest(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "forest")
    blast = spec.get("blast_at")
    seconds = frames / fps
    flash: list[tuple[float, float]] = []
    if blast is not None:
        flash = [(max(0.0, blast - 0.04), 0.0), (blast, 1.0), (blast + 0.22, 0.75), (blast + 1.2, 0.08), (blast + 2.4, 0.0)]
    fb = spec.get("fireball")
    if fb and blast is None:
        hit = fb["t1"]
        flash = [(max(0.0, hit - 0.06), 0.0), (hit, 1.0)]
    sky = _sky(scene, spec.get("sky", "dawn"), flash, fps, flash_gain=float(spec.get("flash_gain", 34.0)))
    if spec.get("state") == "after":
        reach = [(0.0, 5000.0)]
    elif blast is not None:
        reach = [(blast, 0.0), (blast + 1200.0 / WAVE_MS, 1200.0)]
    else:
        reach = [(0.0, -50.0)]
    snow: list[tuple[float, float]] = []
    winters = int(spec.get("winters", 0))
    if winters:
        for i in range(winters):
            step = seconds / winters
            snow += [(i * step, 0.0), ((i + 0.3) * step, 1.0), ((i + 0.72) * step, 1.0), ((i + 1) * step - 0.02, 0.0)]
    _ground(col, sky["horizon"], reach, snow, fps, ash=float(spec.get("ash", 0.14)))
    forest = Forest(col, spec, sky["horizon"], snow, fps)
    if blast is not None:
        height = float(spec.get("blast_height", 200.0))
        _fire_burst(col, (0.0, 0.0, height), blast, fps)
        seg, rows = 96, 9
        lip = [(1.0 + 0.17 * math.cos(math.pi * i / (rows - 1)), math.sin(math.pi * i / (rows - 1))) for i in range(rows)]  # a rolling bank of dust, in cross-section
        for k, (gain, rise) in enumerate(((1.0, 1.0), (0.965, 1.7), (1.03, 0.6))):
            ring_mat, ring_density = _vapour(f"dust_wall_{k}", (0.3, 0.22, 0.16), 1.0, scale=0.045 + k * 0.03, world=True, soft=1.5)
            verts = [(r0 * math.cos(2 * math.pi * j / seg), r0 * math.sin(2 * math.pi * j / seg), z) for r0, z in lip for j in range(seg)]
            faces = [(i * seg + j, i * seg + (j + 1) % seg, (i + 1) * seg + (j + 1) % seg, (i + 1) * seg + j) for i in range(rows - 1) for j in range(seg)]
            ring = _mesh(f"dust_wall_{k}", verts, faces, ring_mat, col, smooth=True)
            steps = max(2, int((seconds - blast) * 6))
            for i in range(steps + 1):
                t = blast + i / steps * (seconds - blast)
                r = max(0.1, (t - blast) * WAVE_MS * gain)
                ring.scale = (r, r, (7.0 + 0.035 * r) * rise)
                ring.keyframe_insert("scale", frame=1 + t * fps)
            _key(ring_density, [(blast, 0.0), (blast + 0.5, 0.5), (blast + 1.4, 0.7), (blast + 5.0, 0.42), (blast + 12.0, 0.15)], fps)
    if fb:
        _fireball(col, fb, fps)
    update = forest.update

    def handler(sc: bpy.types.Scene, _deps: Any = None) -> None:
        update((sc.frame_current - 1) / fps)

    bpy.app.handlers.frame_change_pre.clear()
    bpy.app.handlers.frame_change_pre.append(handler)
    update(0.0)
    return {"trees": int(sum(len(p["start"]) for p in forest.parts))}


def _fire_burst(col: bpy.types.Collection, at: tuple[float, float, float], blast: float, fps: float, size: float = 1.0) -> None:
    """A torn, billowing cloud of fire with a hot middle. It fades out rather than going dark, so it can never leave a black disc behind."""
    core_mat, core_power = _glow("blast_core", (1.0, 0.86, 0.66), 1.0, soft=2.4)
    core = _sphere("blast_core", 1.0, at, core_mat, col)
    fire_mat, fire_den = _vapour("blast_fire", (1.0, 0.3, 0.05), 1.0, scale=4.6, emit=6.0, soft=2.2)
    fire = _sphere("blast_fire", 1.0, at, fire_mat, col, seg=32)
    lumps = np.random.default_rng(21)
    for i in range(36):  # billows, so the edge of the cloud is torn and not a circle
        d = lumps.normal(0.0, 1.0, 3)
        d = d / np.linalg.norm(d) * lumps.uniform(0.45, 1.05)
        lump = _sphere(f"blast_lump_{i}", float(lumps.uniform(0.22, 0.6)), tuple(float(v) for v in d), fire_mat, col, seg=18)
        lump.parent = fire
    _key(core_power, [(blast, 0.0), (blast + 0.03, 26.0), (blast + 0.5, 12.0), (blast + 1.3, 2.0)], fps)
    _key(fire_den, [(blast, 0.0), (blast + 0.06, 1.0), (blast + 0.9, 0.62), (blast + 1.9, 0.0)], fps)
    for ob, stops in ((core, ((0.0, 0.001), (max(0.0, blast - 0.01), 0.001), (blast, 1.0), (blast + 0.1, 38.0), (blast + 0.8, 50.0), (blast + 1.3, 0.001))),
                      (fire, ((0.0, 0.001), (max(0.0, blast - 0.01), 0.001), (blast, 1.0), (blast + 0.14, 44.0), (blast + 1.0, 70.0), (blast + 1.9, 92.0), (blast + 1.94, 0.001)))):
        for t, s in stops:
            v = s * size if s > 0.01 else s
            ob.scale = (v, v, v)
            ob.keyframe_insert("scale", frame=1 + t * fps)


def _shock_ring(col: bpy.types.Collection, at: tuple[float, float, float], blast: float, speed: float, fps: float, seconds: float) -> None:
    """Seen from the side, the blast on its way down: a soft circle of pressure growing out of the burst."""
    mat = bpy.data.materials.new("shock_ring")
    _dither(mat)
    nt, new, link = _nodes(mat)
    out, mix, clear, glow = new("ShaderNodeOutputMaterial"), new("ShaderNodeMixShader"), new("ShaderNodeBsdfTransparent"), new("ShaderNodeEmission")
    glow.inputs["Color"].default_value, glow.inputs["Strength"].default_value = (1.0, 0.86, 0.68, 1.0), 2.4
    length = new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    link(new("ShaderNodeTexCoord").outputs["Object"], length.inputs[0])
    rise, fall, band, amount = new("ShaderNodeMapRange"), new("ShaderNodeMapRange"), new("ShaderNodeMath"), new("ShaderNodeMath")
    rise.inputs["From Min"].default_value, rise.inputs["From Max"].default_value = 0.74, 0.96
    fall.inputs["From Min"].default_value, fall.inputs["From Max"].default_value = 0.96, 1.0
    fall.inputs["To Min"].default_value, fall.inputs["To Max"].default_value = 1.0, 0.0
    link(length.outputs["Value"], rise.inputs["Value"])
    link(length.outputs["Value"], fall.inputs["Value"])
    band.operation = amount.operation = "MULTIPLY"
    link(rise.outputs[0], band.inputs[0])
    link(fall.outputs[0], band.inputs[1])
    link(band.outputs[0], amount.inputs[0])
    link(amount.outputs[0], mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(glow.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])
    ring = _mesh("shock_ring", [(-1.0, 0.0, -1.0), (1.0, 0.0, -1.0), (1.0, 0.0, 1.0), (-1.0, 0.0, 1.0)], [(0, 1, 2, 3)], mat, col)
    ring.location = at
    end = min(seconds, blast + 2.2)
    steps = max(2, int((end - blast) * fps / 2))
    for i in range(steps + 1):
        when = blast + i / steps * (end - blast)
        r = max(0.1, (when - blast) * speed)
        ring.scale = (r, 1.0, r)
        ring.keyframe_insert("scale", frame=1 + when * fps)
    _key(amount.inputs[1], [(blast, 0.0), (blast + 0.06, 0.85), (blast + 1.1, 0.4), (end, 0.0)], fps)


def _fireball(col: bpy.types.Collection, fb: dict[str, Any], fps: float) -> None:
    a, b = Vector(fb["from"]), Vector(fb["to"])
    t0, t1 = float(fb["t0"]), float(fb["t1"])
    size = float(fb.get("size", 16.0))
    mat, power = _ember("fireball", (1.0, 0.9, 0.7), (1.0, 0.3, 0.05), 2.2, edge=1.9)
    glows = [_sphere("fireball", size * 2.6, a, mat, col)]
    tail_mat, tail_den = _vapour("fire_tail", (1.0, 0.34, 0.07), 1.0, scale=7.0, emit=2.6, along=True, soft=2.4)
    length = (b - a).length
    seg = 18
    verts = [(0.0, 0.0, 1.0)] + [(math.cos(2 * math.pi * j / seg), math.sin(2 * math.pi * j / seg), 0.0) for j in range(seg)]
    faces = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    tail = _mesh("fire_tail", verts, faces, tail_mat, col, smooth=True)
    smoke_mat, smoke_den = _vapour("fire_smoke", (0.3, 0.26, 0.24), 0.8, scale=9.0, along=True, soft=1.3)
    smoke = _mesh("fire_smoke", verts, faces, smoke_mat, col, smooth=True)
    back = (a - b).normalized()
    q = back.to_track_quat("Z", "Y")
    for ob in (tail, smoke):
        ob.rotation_mode = "QUATERNION"
        ob.rotation_quaternion = q
    frames = max(2, int((t1 - t0) * fps))
    smoke_w = float(fb.get("smoke", 4.0))
    reach = float(fb.get("tail", 0.42))
    for i in range(frames + 1):
        u = i / frames
        t = t0 + u * (t1 - t0)
        p = a.lerp(b, u)
        for ob in (*glows, tail, smoke):
            ob.location = p
            ob.keyframe_insert("location", frame=1 + t * fps)
        tail.scale = (size * 1.8, size * 1.8, max(1.0, length * reach * min(1.0, u / 0.1)))  # it arrives already trailing fire
        smoke.scale = (size * smoke_w, size * smoke_w, max(1.0, length * 0.9 * u))
        tail.keyframe_insert("scale", frame=1 + t * fps)
        smoke.keyframe_insert("scale", frame=1 + t * fps)
    for ob in glows:  # at its end the head is gone, not left hanging in the sky
        ob.scale = (1.0, 1.0, 1.0)
        ob.keyframe_insert("scale", frame=1 + t1 * fps)
        ob.scale = (0.001, 0.001, 0.001)
        ob.keyframe_insert("scale", frame=2 + t1 * fps)
    _key(power, [(t0, 8.0), (t1, 22.0)], fps)
    _key(tail_den, [(t0, 0.0), (t0 + 0.2, 1.0), (t1, 1.0), (t1 + 0.6, 0.0)], fps)
    _key(smoke_den, [(t1, 0.8), (t1 + 2.5, 0.0)], fps)


def _build_porch(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "porch")
    hit = float(spec.get("hit_at", 1.5))
    sky = _sky(scene, "dawn", [(hit - 0.3, 0.0), (hit - 0.05, 0.75), (hit + 0.5, 0.12), (hit + 1.4, 0.0)], fps, sun_dir=(0.55, -0.7, 0.32))
    _ground(col, sky["horizon"], [(0.0, -50.0)], [], fps, lift=2.6)
    fill = bpy.data.lights.new("porch_fill", "SUN")
    fill.color, fill.energy, fill.angle = (1.0, 0.78, 0.6), 1.1, math.radians(25.0)
    fill_ob = bpy.data.objects.new("porch_fill", fill)
    col.objects.link(fill_ob)
    fill_ob.rotation_mode = "QUATERNION"
    fill_ob.rotation_quaternion = Vector((-0.25, -0.85, 0.75)).normalized().to_track_quat("Z", "Y")
    logs, plank, dark = _solid("log", (0.15, 0.08, 0.04)), _solid("plank", (0.2, 0.12, 0.06)), _solid("dark", (0.012, 0.01, 0.01))
    z0 = float(ground_z(np.array(1.0), np.array(4.0)))
    for i in range(10):
        _cylinder(f"wall_log_{i}", 0.17, 9.0, (0.0, 4.0, z0 + 0.25 + i * 0.3), logs, col, rot=(0, math.pi / 2, 0))
    _box("door", (1.05, 0.08, 2.05), (-1.9, 3.8, z0 + 1.2), dark, col)
    roof = _box("roof", (10.0, 4.0, 0.14), (0.0, 2.6, z0 + 3.5), plank, col, rot=(math.radians(-14), 0, 0))
    roof.name = "roof"
    glow_mat, window_power = _glow("window_light", (1.0, 0.5, 0.18), 0.9)
    _key(window_power, [(0.0, 0.9), (hit, 0.9), (hit + 0.05, 0.015)], fps)
    _box("window_glow", (1.3, 0.05, 0.95), (1.75, 3.84, z0 + 1.65), glow_mat, col)
    for sx, sz, at in ((1.5, 0.1, (1.75, 3.76, z0 + 2.17)), (1.5, 0.1, (1.75, 3.76, z0 + 1.13)), (0.1, 1.1, (1.0, 3.76, z0 + 1.65)), (0.1, 1.1, (2.5, 3.76, z0 + 1.65))):
        _box("window_frame", (sx, 0.08, sz), at, plank, col)
    for i in range(14):
        _box(f"deck_{i}", (0.34, 3.0, 0.07), (-3.9 + i * 0.6, 2.2, z0 + 0.5), plank, col, rot=(0, 0, math.radians(float(np.sin(i * 7) * 1.2))))
    for x in (-4.0, -1.0, 1.0, 4.0):
        _cylinder("post", 0.08, 3.0, (x, 0.8, z0 + 1.98), logs, col)
    rng = np.random.default_rng(4)
    glass_mat = _solid("glass", (0.8, 0.9, 1.0), rough=0.08)
    for i in range(46):
        shard = _box(f"glass_{i}", (rng.uniform(0.04, 0.16), 0.01, rng.uniform(0.05, 0.2)), (1.75 + rng.uniform(-0.62, 0.62), 3.72, z0 + 1.65 + rng.uniform(-0.45, 0.45)), glass_mat, col)
        start, vel = Vector(shard.location), Vector((rng.uniform(-4.5, 4.5), rng.uniform(-8.5, -4.0), rng.uniform(-0.2, 4.0)))
        spin = Vector((rng.uniform(-20, 20), rng.uniform(-20, 20), rng.uniform(-20, 20)))
        shard.hide_render = False
        for f in range(1, frames + 1):
            t = max(0.0, (f - 1) / fps - hit)
            shard.scale = (1.0, 1.0, 1.0) if (f - 1) / fps >= hit else (0.001, 0.001, 0.001)  # until it breaks the window is one pane
            shard.keyframe_insert("scale", frame=f)
            shard.location = start + vel * t + Vector((0, 0, -4.9 * t * t))
            if shard.location.z < z0 + 0.53:
                shard.location.z = z0 + 0.53
            shard.rotation_euler = tuple(spin * t)
            shard.keyframe_insert("location", frame=f)
            shard.keyframe_insert("rotation_euler", frame=f)
    chair = _chair(col, plank, (-0.3, 2.1, z0 + 0.54))
    bucket = _cylinder("bucket", 0.2, 0.32, (0.95, 1.4, z0 + 0.7), _solid("zinc", (0.42, 0.42, 0.44), rough=0.5, metal=0.8), col, top=0.25)
    lantern_mat = _solid("iron", (0.03, 0.03, 0.03), rough=0.5)
    lantern = _box("lantern", (0.16, 0.16, 0.28), (-1.0, 1.0, z0 + 2.9), lantern_mat, col)
    for ob, vel, spin, grav in ((chair, (-7.5, -3.8, 3.4), (5.0, 7.0, 3.0), 9.8), (bucket, (-6.0, -6.5, 2.4), (9.0, 2.0, 7.0), 9.8)):
        p0 = Vector(ob.location)
        for f in range(1, frames + 1):
            t = max(0.0, (f - 1) / fps - hit - 0.05)
            ob.location = p0 + Vector(vel) * t + Vector((0, 0, -0.5 * grav * t * t))
            if ob.location.z < z0 - 0.3:
                ob.location.z = z0 - 0.3
            ob.rotation_euler = (spin[0] * t, spin[1] * t, spin[2] * t)
            ob.keyframe_insert("location", frame=f)
            ob.keyframe_insert("rotation_euler", frame=f)
    p0 = Vector(lantern.location)
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        swing = 0.0 if t < hit else 0.5 * math.exp(-(t - hit) * 0.9) * math.sin((t - hit) * 7.5)
        lantern.location = p0 + Vector((swing * 0.5, 0.0, abs(swing) * 0.1))
        lantern.rotation_euler = (0.0, swing, 0.0)
        lantern.keyframe_insert("location", frame=f)
        lantern.keyframe_insert("rotation_euler", frame=f)
    dust_mat, dust_density = _vapour("porch_dust", (0.55, 0.42, 0.3), 1.0, scale=0.55)
    dust = _sphere("porch_dust", 1.0, (14.0, 0.5, z0 + 1.5), dust_mat, col, seg=20)
    for t, x, s in ((hit - 0.15, 22.0, 3.0), (hit + 0.22, 1.5, 7.0), (hit + 2.2, -12.0, 13.0)):
        dust.location = (x, 0.5, z0 + 1.5)
        dust.scale = (s * 1.2, 5.0, s * 0.7)
        dust.keyframe_insert("location", frame=1 + t * fps)
        dust.keyframe_insert("scale", frame=1 + t * fps)
    _key(dust_density, [(hit - 0.15, 0.0), (hit + 0.08, 0.82), (hit + 0.7, 0.42), (hit + 1.9, 0.05)], fps)
    Forest(_collection(scene, "backdrop"), {"trees": 1500, "near_trees": 0, "seed": 9, "clear": [(0.0, 4.0, 18.0), (0.0, -10.0, 22.0)]}, sky["horizon"], [], fps)
    return {"z0": z0}


def _chair(col: bpy.types.Collection, mat: bpy.types.Material, at: Sequence[float]) -> bpy.types.Object:
    seat = _box("chair", (0.48, 0.48, 0.05), (at[0], at[1], at[2] + 0.45), mat, col)
    parts = [((0.05, 0.05, 0.45), (-0.2, -0.2, -0.24)), ((0.05, 0.05, 0.45), (0.2, -0.2, -0.24)), ((0.05, 0.05, 0.45), (-0.2, 0.2, -0.24)), ((0.05, 0.05, 0.45), (0.2, 0.2, -0.24)),
             ((0.05, 0.05, 0.6), (-0.2, 0.22, 0.3)), ((0.05, 0.05, 0.6), (0.2, 0.22, 0.3)), ((0.48, 0.05, 0.14), (0.0, 0.22, 0.55))]
    for i, (size, off) in enumerate(parts):
        part = _box(f"chair_{i}", size, off, mat, col)
        part.parent = seat
    return seat


def _build_paper(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "paper")
    _sky(scene, "night_glow", [], fps)
    wood, frame = _solid("table", (0.09, 0.05, 0.028), rough=0.55), _solid("frame", (0.012, 0.01, 0.012))
    _box("table", (2.2, 1.6, 0.06), (0.0, 0.0, 0.76), wood, col)
    _box("wall", (9.0, 0.2, 7.0), (-4.5 - 0.72, 2.3, 2.0), frame, col)
    _box("wall2", (9.0, 0.2, 7.0), (4.5 + 0.72, 2.3, 2.0), frame, col)
    _box("wall3", (3.0, 0.2, 1.1), (0.0, 2.3, 0.55), frame, col)
    _box("wall4", (3.0, 0.2, 3.0), (0.0, 2.3, 4.2), frame, col)
    _box("bar_v", (0.06, 0.1, 2.0), (0.0, 2.25, 1.75), frame, col)
    _box("bar_h", (1.4, 0.1, 0.06), (0.0, 2.25, 1.75), frame, col)
    for i, (x, w, h) in enumerate(((-12, 9, 7), (-3, 7, 10), (5, 8, 6), (13, 9, 9))):
        _box(f"town_{i}", (w, 5, h), (x, 34.0, h / 2 - 2.0), frame, col)
        _box(f"gable_{i}", (w * 0.74, 5.0, w * 0.74), (x, 34.0, h - 2.0), frame, col, rot=(0, math.radians(45), 0))
    paper = _solid("newsprint", (0.74, 0.69, 0.58), rough=0.92)
    ink = _solid("ink", (0.012, 0.012, 0.012), rough=0.6)
    _box("paper", (0.62, 0.84, 0.006), (0.0, -0.08, 0.795), paper, col, rot=(0, 0, math.radians(-4)))
    flat = (0.0, 0.0, math.radians(-4))
    z = 0.8
    _text("masthead", "THE DAILY COURIER", (0.0, 0.25, z), 0.066, ink, col, rot=flat)
    _box("rule", (0.56, 0.006, 0.0015), (0.012, 0.22, z), ink, col, rot=flat)
    _text("date", "WEDNESDAY, JULY 1, 1908", (0.012, 0.19, z), 0.018, ink, col, rot=flat)
    _text("head", "STRANGE LIGHT\nIN THE NORTHERN SKY", (0.015, 0.11, z), 0.05, ink, col, rot=flat)
    rng = np.random.default_rng(2)
    for col_i in range(3):
        for line in range(26):
            w = 0.155 * float(rng.uniform(0.82, 1.0))
            x = -0.19 + col_i * 0.19
            y = -0.05 - line * 0.0145
            _box(f"text_{col_i}_{line}", (w, 0.0042, 0.001), (x + 0.0032 * (-line * 0.0 + 1), y + x * math.tan(flat[2]) * 0.0, z), ink, col, rot=flat)
    brass = _solid("brass", (0.55, 0.36, 0.1), rough=0.32, metal=1.0)
    glass = _solid("lamp_glass", (0.6, 0.65, 0.62), rough=0.1)
    _cylinder("lamp_base", 0.11, 0.1, (0.62, 0.34, 0.84), brass, col, top=0.07)
    _sphere("lamp_font", 0.09, (0.62, 0.34, 0.95), brass, col)
    _cylinder("lamp_chimney", 0.045, 0.26, (0.62, 0.34, 1.16), glass, col, top=0.03)
    key = bpy.data.lights.new("sky_key", "AREA")
    key.shape, key.size, key.size_y, key.energy, key.color = "RECTANGLE", 1.6, 2.2, 42.0, (1.0, 0.62, 0.46)
    ob = bpy.data.objects.new("sky_key", key)
    col.objects.link(ob)
    ob.location = (0.0, 1.9, 1.9)
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = (Vector((0.0, -0.08, 0.8)) - ob.location).to_track_quat("-Z", "Y")
    return {}


def _build_theory(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, spec["kind"])
    kind = spec["kind"]
    if kind == "comet":
        _sky(scene, "space", [], fps)
        rock = _solid("ice_rock", (0.3, 0.3, 0.34), rough=0.9)
        nucleus = _sphere("nucleus", 0.55, (0.0, 0.0, 0.0), rock, col, seg=36)
        nucleus.scale = (1.0, 0.82, 0.74)
        coma, _ = _vapour("coma", (0.6, 0.85, 1.0), 0.95, scale=2.2, emit=4.0, soft=1.5)
        _sphere("coma", 1.5, (0.0, 0.0, 0.0), coma, col)
        tail, _ = _vapour("tail", (0.42, 0.72, 1.0), 0.9, scale=9.0, emit=3.0, along=True, soft=1.3)
        seg = 24
        verts = [(0.0, 0.0, 0.0)] + [(math.cos(2 * math.pi * j / seg), math.sin(2 * math.pi * j / seg), 1.0) for j in range(seg)]
        ob = _mesh("tail", verts, [(0, 1 + j, 1 + (j + 1) % seg) for j in range(seg)], tail, col, smooth=True)
        ob.scale = (4.2, 4.2, 44.0)
        ob.rotation_euler = (0.0, math.radians(-27), 0.0)
    elif kind == "black_hole":
        _sky(scene, "space", [], fps)
        _sphere("horizon", 2.2, (0.0, 0.0, 0.0), _solid("void", (0.0, 0.0, 0.0), rough=1.0), col, seg=48)
        mat = bpy.data.materials.new("disk")
        nt, new, link = _nodes(mat)
        out, em, geo = new("ShaderNodeOutputMaterial"), new("ShaderNodeEmission"), new("ShaderNodeNewGeometry")
        length, ramp, rng_node = new("ShaderNodeVectorMath"), new("ShaderNodeValToRGB"), new("ShaderNodeMapRange")
        length.operation = "LENGTH"
        link(geo.outputs["Position"], length.inputs[0])
        rng_node.inputs["From Min"].default_value, rng_node.inputs["From Max"].default_value = 2.6, 8.0
        link(length.outputs["Value"], rng_node.inputs["Value"])
        link(rng_node.outputs[0], ramp.inputs["Fac"])
        ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (1.0, 0.78, 0.5, 1.0), (0.18, 0.02, 0.005, 1.0)
        ramp.color_ramp.elements.new(0.35).color = (1.0, 0.42, 0.08, 1.0)
        # streaks that run around the hole: slow across the angle, quick across the radius, and with no seam
        unit, sep, plus, rise, comb, gas, cut = (new("ShaderNodeVectorMath"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeCombineXYZ"),
                                                 new("ShaderNodeTexNoise"), new("ShaderNodeMapRange"))
        unit.operation = "NORMALIZE"
        link(geo.outputs["Position"], unit.inputs[0])
        link(unit.outputs[0], sep.inputs[0])
        link(sep.outputs["Y"], plus.inputs[0])
        link(sep.outputs["Z"], plus.inputs[1])
        rise.operation = "MULTIPLY"
        rise.inputs[1].default_value = 2.2
        link(length.outputs["Value"], rise.inputs[0])
        link(sep.outputs["X"], comb.inputs["X"])
        link(plus.outputs[0], comb.inputs["Y"])
        link(rise.outputs[0], comb.inputs["Z"])
        link(comb.outputs[0], gas.inputs["Vector"])
        gas.inputs["Scale"].default_value, gas.inputs["Detail"].default_value, gas.inputs["Roughness"].default_value = 1.6, 8.0, 0.62
        cut.inputs["From Min"].default_value, cut.inputs["From Max"].default_value = 0.3, 0.72
        cut.inputs["To Min"].default_value, cut.inputs["To Max"].default_value = 0.15, 1.0
        link(gas.outputs[0], cut.inputs["Value"])
        inner, curve, gain, plus2, strength = new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath"), new("ShaderNodeMath")
        inner.operation = "SUBTRACT"
        inner.use_clamp = True
        inner.inputs[0].default_value = 1.0
        link(rng_node.outputs[0], inner.inputs[1])
        curve.operation, curve.inputs[1].default_value = "POWER", 1.8
        link(inner.outputs[0], curve.inputs[0])
        gain.operation, gain.inputs[1].default_value = "MULTIPLY", 6.0
        link(curve.outputs[0], gain.inputs[0])
        plus2.operation, plus2.inputs[1].default_value = "ADD", 0.05
        link(gain.outputs[0], plus2.inputs[0])
        strength.operation = "MULTIPLY"
        link(plus2.outputs[0], strength.inputs[0])
        link(cut.outputs[0], strength.inputs[1])
        link(ramp.outputs["Color"], em.inputs["Color"])
        link(strength.outputs[0], em.inputs["Strength"])
        link(em.outputs[0], out.inputs["Surface"])
        seg = 128
        verts = [(r * math.cos(2 * math.pi * j / seg), r * math.sin(2 * math.pi * j / seg), 0.0) for r in (2.6, 8.0) for j in range(seg)]
        disk = _mesh("disk", verts, [(j, (j + 1) % seg, seg + (j + 1) % seg, seg + j) for j in range(seg)], mat, col, smooth=True)
        disk.rotation_euler = (math.radians(6), 0.0, 0.0)
        arc_verts = [(r * math.cos(2 * math.pi * j / seg), 0.3, r * math.sin(2 * math.pi * j / seg)) for r in (2.7, 3.7) for j in range(seg)]
        _mesh("bent_light", arc_verts, [(j, (j + 1) % seg, seg + (j + 1) % seg, seg + j) for j in range(seg)], mat, col, smooth=True)
        verts_ring = [((2.5 + w) * math.cos(2 * math.pi * j / seg), 0.0, (2.5 + w) * math.sin(2 * math.pi * j / seg)) for w in (0.0, 0.18) for j in range(seg)]
        halo, _ = _glow("photon_ring", (1.0, 0.82, 0.55), 26.0)
        _mesh("photon_ring", verts_ring, [(j, (j + 1) % seg, seg + (j + 1) % seg, seg + j) for j in range(seg)], halo, col)
    else:  # saucer
        sky = _sky(scene, "night", [], fps)
        _ground(col, sky["horizon"], [(0.0, -50.0)], [], fps)
        Forest(col, {"trees": 7000, "near_trees": 900, "seed": 2, "clear": [(0.0, 0.0, 34.0)]}, sky["horizon"], [], fps)
        metal = _solid("saucer", (0.72, 0.74, 0.8), rough=0.22, metal=1.0)
        seg = 64
        profile = [(0.0, 0.62), (2.2, 0.42), (5.0, 0.06), (5.5, 0.0), (5.0, -0.1), (2.0, -0.48), (0.0, -0.54)]
        verts = [(r * math.cos(2 * math.pi * j / seg), r * math.sin(2 * math.pi * j / seg), z) for r, z in profile for j in range(seg)]
        n = len(profile)
        faces = [(i * seg + j, i * seg + (j + 1) % seg, (i + 1) * seg + (j + 1) % seg, (i + 1) * seg + j) for i in range(n - 1) for j in range(seg)]
        body = _mesh("saucer", verts, faces, metal, col, smooth=True)
        body.location = (0.0, 30.0, 25.0)
        lamp, _ = _glow("saucer_lamp", (0.45, 1.0, 0.82), 42.0)
        for j in range(14):
            a = 2 * math.pi * j / 14
            _sphere(f"lamp_{j}", 0.22, (5.0 * math.cos(a), 30.0 + 5.0 * math.sin(a), 24.9), lamp, col, seg=10)
        beam, _ = _vapour("beam", (0.5, 1.0, 0.85), 0.16, scale=7.0, emit=1.4)
        ob = _mesh("beam", [(0.0, 0.0, 0.0)] + [(math.cos(2 * math.pi * j / 32), math.sin(2 * math.pi * j / 32), -1.0) for j in range(32)],
                   [(0, 1 + j, 1 + (j + 1) % 32) for j in range(32)], beam, col, smooth=True)
        ob.location, ob.scale = (0.0, 30.0, 24.4), (6.5, 6.5, 25.0)
        under, _ = _glow("saucer_under", (0.45, 1.0, 0.82), 2.4)
        verts_u = [(0.0, 30.0, 24.46)] + [(2.0 * math.cos(2 * math.pi * j / 32), 30.0 + 2.0 * math.sin(2 * math.pi * j / 32), 24.46) for j in range(32)]
        _mesh("saucer_under", verts_u, [(0, 1 + (j + 1) % 32, 1 + j) for j in range(32)], under, col)
    return {}


def _build_diagram(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """Side view, not to scale: a stony body comes in at about 30 degrees and breaks up in the air, over the forest."""
    col = _collection(scene, "diagram")
    burst = float(spec.get("burst_at", 2.2))
    _sky(scene, str(spec.get("sky", "slate")), [(burst - 0.04, 0.0), (burst, 0.72), (burst + 0.5, 0.12), (burst + 1.3, 0.0)], fps, flash_gain=float(spec.get("flash_gain", 34.0)))
    earth = _solid("earth_cut", (0.03, 0.035, 0.022))
    _box("earth", (420.0, 6.0, 90.0), (0.0, 0.0, -45.0), earth, col)
    white, _ = _glow("label", (1.0, 0.97, 0.88), 2.6)
    alt = 58.0
    RING_MS = 75.0  # not to scale: at the true speed it would leave the frame in a third of a second
    rng = np.random.default_rng(6)
    trunk = _solid("tree", (0.05, 0.03, 0.02))
    leaf = _solid("needles", (0.03, 0.08, 0.035))
    trees = []
    for i in range(190):
        x = -130.0 + i * (260.0 / 190.0) + float(rng.uniform(-0.5, 0.5))
        h = float(rng.uniform(4.2, 6.8))
        tr = _cylinder(f"t_{i}", 0.2, h, (x, 0.0, h / 2), trunk, col, seg=5, top=0.05)
        cr = _cylinder(f"c_{i}", 1.1, h * 0.9, (0.0, 0.0, 0.35), leaf, col, seg=6, top=0.03)
        cr.parent = tr
        trees.append((tr, x, h, cr))
    for tr, x, h, cr in trees:
        dist = abs(x)
        when = burst + (alt + dist) / RING_MS
        fall = 0.0 if dist < 9.0 else math.copysign(math.radians(float(rng.uniform(78, 88))), x)
        for t, ang in ((when, 0.0), (when + 0.32, fall)):
            tr.rotation_euler = (0.0, ang, 0.0)
            tr.location = (x + math.sin(ang) * h / 2, 0.0, math.cos(ang) * h / 2)
            tr.keyframe_insert("rotation_euler", frame=max(1, 1 + t * fps))
            tr.keyframe_insert("location", frame=max(1, 1 + t * fps))
        for t, s in ((when, 1.0), (when + 0.2, 0.0)):
            cr.scale = (s, s, s)
            cr.keyframe_insert("scale", frame=max(1, 1 + t * fps))
    angle = math.radians(30.0)
    entry = float(spec.get("entry", 80.0))  # how far off to the side it starts: the frame is about 54 m wide each way
    _fireball(col, {"from": [entry, -0.5, alt + entry * math.tan(angle)], "to": [0.0, -0.5, alt], "t0": 0.0, "t1": burst, "size": 2.3, "smoke": 1.6, "tail": 1.0}, fps)
    _fire_burst(col, (0.0, -0.5, alt), burst, fps, size=0.22)
    _shock_ring(col, (0.0, -1.2, alt), burst, RING_MS, fps, frames / fps)
    for i in range(14):
        _box(f"dash_{i}", (4.5, 0.2, 0.42), (-48.0 + i * 8.0, -3.0, alt), white, col)
    _text("alt_label", "5–10 KM UP", (-36.0, -3.0, alt + 3.0), 11.0, white, col, rot=(math.radians(90), 0, 0), font="Anton-Regular.ttf")
    return {}


BUILDERS = {"forest": _build_forest, "porch": _build_porch, "paper": _build_paper, "comet": _build_theory, "black_hole": _build_theory, "saucer": _build_theory,
            "diagram": _build_diagram}


def build_doc_shot(scene: bpy.types.Scene, spec: dict[str, Any], fps: float) -> dict[str, Any]:
    """Build one documentary shot into *scene*: sets, lights, camera. Returns how many frames it has and what it made."""
    kind = spec["kind"]
    if kind not in BUILDERS:
        from forge_blender_runtime import (  # they build on the helpers above
            benzworld,
            catseye,
            docisle,
            docworlds,
            flystory,
            moonworld,
            pondstory,
            porscheworld,
            snowstory,
        )

        BUILDERS.update(docworlds.BUILDERS)
        BUILDERS.update(docisle.BUILDERS)
        BUILDERS.update(moonworld.BUILDERS)
        BUILDERS.update(benzworld.BUILDERS)
        BUILDERS.update(porscheworld.BUILDERS)
        BUILDERS.update(snowstory.BUILDERS)
        BUILDERS.update(flystory.BUILDERS)
        BUILDERS.update(pondstory.BUILDERS)
        BUILDERS.update(catseye.BUILDERS)
    if kind not in BUILDERS:
        raise ValueError(f"unknown documentary shot {kind!r}: {sorted(BUILDERS)}")
    frames = max(1, int(round(float(spec["seconds"]) * fps)))
    global HAZE_M
    HAZE_M = float(spec.get("haze", 620.0))
    info = BUILDERS[kind](scene, spec, fps, frames)
    if info.get("own_camera"):  # a stage that flew its own camera (carstage.fly)
        scene.render.use_lock_interface = True
        return {"frames": frames, **info}
    cam = _camera(scene, spec.get("camera") or info["camera"], fps, frames, [tuple(p) for p in spec.get("shake", ())])  # a world may offer named views
    near, far = spec.get("clip") or info.get("clip") or (0.1, 9000.0)
    cam.data.clip_start, cam.data.clip_end = float(near), float(far)
    if spec.get("dof"):
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = float(spec["dof"]["focus"])
        cam.data.dof.aperture_fstop = float(spec["dof"].get("fstop", 2.8))
    scene.render.use_lock_interface = True
    return {"frames": frames, **info}


__all__ = ["BUILDERS", "build_doc_shot", "ground_z"]
