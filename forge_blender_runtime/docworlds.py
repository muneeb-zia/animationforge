"""More documentary worlds (bpy): oceans and volcanoes, the whole Earth, the Sun, auroras, old machines, the deep rock.

A shot is the same small document as in ``docshots``: ``{"kind": "sea", "seconds": 4.0, "camera": [...], ...}``.

* ``sea``: open water to the horizon. ``island`` can smoke or blow apart, with a real volume of ash, lightning in it, flying
  rock, a condensation dome and a ring over the water. ``ship`` rides the swell, ``tsunami`` comes in over a shore.
* ``globe``: the Earth from NASA's maps, with its night side lit. ``rings`` run round it, ``route`` draws a dotted line.
* ``barograph``: a pen on a paper drum, drawing the spikes it is told to.
* ``sun``, ``aurora``, ``telegraph``: a star with flares, curtains of light over mountains, a Morse key that arcs.
* ``strata``, ``capsite``: a cut through the Earth's crust with a drill going down it, and the rusted cap on the hole.
* ``gears``, ``seabed``: bronze clockwork, plain or X-rayed, and a wreck on the sea floor.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime.docshots import (
    SKIES,
    Rgb,
    _collection,
    _cylinder,
    _dither,
    _glow,
    _hazed,
    _key,
    _library,
    _mesh,
    _nodes,
    _sky,
    _smooth,
    _solid,
    _sphere,
    _text,
    _vapour,
)

SKIES.update({
    "tropic": {"stops": [(0.0, (0.68, 0.82, 0.95)), (0.16, (0.25, 0.54, 0.95)), (1.0, (0.05, 0.19, 0.66))], "horizon": (0.62, 0.78, 0.92),
               "sun": (1.0, 0.95, 0.86), "sun_energy": 4.4, "sun_dir": (0.35, -0.55, 0.62), "fill": 1.15},
    "blood": {"stops": [(0.0, (1.0, 0.4, 0.09)), (0.07, (0.95, 0.2, 0.07)), (0.3, (0.4, 0.07, 0.15)), (1.0, (0.035, 0.025, 0.09))], "horizon": (0.95, 0.3, 0.1),
              "sun": (1.0, 0.36, 0.13), "sun_energy": 2.8, "sun_dir": (0.08, 0.96, 0.1), "fill": 1.0},
    "ashfall": {"stops": [(0.0, (0.3, 0.2, 0.14)), (0.22, (0.15, 0.12, 0.12)), (1.0, (0.035, 0.035, 0.055))], "horizon": (0.26, 0.18, 0.14),
                "sun": (0.95, 0.62, 0.42), "sun_energy": 1.0, "sun_dir": (0.25, 0.75, 0.3), "fill": 1.0},
    "ash_day": {"stops": [(0.0, (0.86, 0.62, 0.4)), (0.18, (0.5, 0.38, 0.32)), (0.55, (0.2, 0.19, 0.22)), (1.0, (0.06, 0.07, 0.1))], "horizon": (0.8, 0.6, 0.42),
                "sun": (1.0, 0.82, 0.62), "sun_energy": 2.6, "sun_dir": (0.25, -0.6, 0.55), "fill": 1.25},
    "storm": {"stops": [(0.0, (0.26, 0.31, 0.36)), (0.3, (0.13, 0.17, 0.22)), (1.0, (0.04, 0.05, 0.08))], "horizon": (0.28, 0.33, 0.38),
              "sun": (0.8, 0.85, 0.95), "sun_energy": 1.2, "sun_dir": (-0.4, -0.3, 0.8), "fill": 1.0},
    "void": {"stops": [(0.0, (0.008, 0.009, 0.012)), (1.0, (0.008, 0.009, 0.012))], "horizon": (0.0, 0.0, 0.0), "sun": (1.0, 0.95, 0.88),
             "sun_energy": 0.0, "sun_dir": (0.5, -0.6, 0.6), "fill": 0.25},
    "deep_blue": {"stops": [(0.0, (0.0, 0.08, 0.13)), (0.4, (0.0, 0.2, 0.3)), (1.0, (0.08, 0.5, 0.65))], "horizon": (0.0, 0.14, 0.21),
                  "sun": (0.6, 0.85, 1.0), "sun_energy": 2.6, "sun_dir": (0.15, 0.25, 0.95), "fill": 1.6},
    "studio": {"stops": [(0.0, (0.02, 0.02, 0.025)), (0.5, (0.5, 0.44, 0.36)), (1.0, (1.1, 1.0, 0.86))], "horizon": (0.0, 0.0, 0.0), "sun": (1.0, 0.95, 0.88),
               "sun_energy": 0.0, "sun_dir": (0.5, -0.6, 0.6), "fill": 1.1},
    "arctic": {"stops": [(0.0, (0.72, 0.68, 0.66)), (0.3, (0.48, 0.5, 0.56)), (1.0, (0.22, 0.26, 0.34))], "horizon": (0.68, 0.66, 0.66),
               "sun": (0.95, 0.85, 0.75), "sun_energy": 3.0, "sun_dir": (0.5, -0.7, 0.3), "fill": 1.15},
})


class _G:
    """Shorthand for shader graphs, which otherwise take a line a node. Numbers and sockets can be mixed freely."""

    def __init__(self, tree: Any) -> None:
        self.tree, self.new, self.link = tree, tree.nodes.new, tree.links.new

    def put(self, socket: Any, value: Any) -> None:
        if isinstance(value, (int, float)):
            socket.default_value = value
        elif isinstance(value, (tuple, list)):
            socket.default_value = tuple(value)
        else:
            self.link(value, socket)

    def m(self, op: str, a: Any, b: Any = None, clamp: bool = False) -> Any:
        node = self.new("ShaderNodeMath")
        node.operation, node.use_clamp = op, clamp
        self.put(node.inputs[0], a)
        if b is not None:
            self.put(node.inputs[1], b)
        return node.outputs[0]

    def remap(self, value: Any, a: float, b: float, c: Any = 0.0, d: Any = 1.0, smooth: bool = False) -> Any:
        node = self.new("ShaderNodeMapRange")
        node.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
        self.put(node.inputs["Value"], value)
        node.inputs["From Min"].default_value, node.inputs["From Max"].default_value = a, b
        self.put(node.inputs["To Min"], c)
        self.put(node.inputs["To Max"], d)
        return node.outputs[0]

    def noise(self, vector: Any, scale: float, detail: float = 5.0, rough: float = 0.55, w: Any = None) -> Any:
        node = self.new("ShaderNodeTexNoise")
        if w is not None:
            node.noise_dimensions = "4D"
            self.put(node.inputs["W"], w)
        self.put(node.inputs["Vector"], vector)
        node.inputs["Scale"].default_value, node.inputs["Detail"].default_value, node.inputs["Roughness"].default_value = scale, detail, rough
        return node.outputs[0]

    def xyz(self, vector: Any) -> tuple[Any, Any, Any]:
        node = self.new("ShaderNodeSeparateXYZ")
        self.put(node.inputs[0], vector)
        return node.outputs["X"], node.outputs["Y"], node.outputs["Z"]

    def vec(self, x: Any, y: Any, z: Any) -> Any:
        node = self.new("ShaderNodeCombineXYZ")
        for socket, value in zip(node.inputs, (x, y, z), strict=True):
            self.put(socket, value)
        return node.outputs[0]

    def v(self, op: str, a: Any, b: Any = None) -> Any:
        node = self.new("ShaderNodeVectorMath")
        node.operation = op
        self.put(node.inputs[0], a)
        if b is not None:
            self.put(node.inputs[1], b)
        return node.outputs["Value"] if op in ("LENGTH", "DOT_PRODUCT", "DISTANCE") else node.outputs["Vector"]

    def ramp(self, f: Any, stops: Sequence[tuple[float, Sequence[float]]]) -> Any:
        node = self.new("ShaderNodeValToRGB")
        els = node.color_ramp.elements
        els[0].position, els[0].color = stops[0][0], (*stops[0][1], 1.0)
        els[-1].position, els[-1].color = stops[-1][0], (*stops[-1][1], 1.0)
        for pos, rgb in stops[1:-1]:
            els.new(pos).color = (*rgb, 1.0)
        self.put(node.inputs["Fac"], f)
        return node.outputs["Color"]

    def mix(self, f: Any, a: Any, b: Any) -> Any:
        node = self.new("ShaderNodeMix")
        node.data_type = "RGBA"
        self.put(node.inputs["Factor"], f)
        self.put(node.inputs["A"], (*a, 1.0) if isinstance(a, tuple) else a)
        self.put(node.inputs["B"], (*b, 1.0) if isinstance(b, tuple) else b)
        return node.outputs["Result"]

    def value(self, v: float = 0.0) -> Any:
        node = self.new("ShaderNodeValue")
        node.outputs[0].default_value = v
        return node.outputs[0]

    def shader_mix(self, f: Any, a: Any, b: Any) -> Any:
        node = self.new("ShaderNodeMixShader")
        self.put(node.inputs[0], f)
        self.link(a, node.inputs[1])
        self.link(b, node.inputs[2])
        return node.outputs[0]

    def emit(self, colour: Any, strength: Any) -> Any:
        node = self.new("ShaderNodeEmission")
        self.put(node.inputs["Color"], (*colour, 1.0) if isinstance(colour, tuple) else colour)
        self.put(node.inputs["Strength"], strength)
        return node.outputs[0]

    def clear(self) -> Any:
        return self.new("ShaderNodeBsdfTransparent").outputs[0]

    def rim(self, power: float) -> Any:
        weight = self.new("ShaderNodeLayerWeight")
        weight.inputs["Blend"].default_value = 0.5
        return self.m("POWER", weight.outputs["Facing"], power)

    def bump(self, height: Any, strength: float, distance: float) -> Any:
        node = self.new("ShaderNodeBump")
        node.inputs["Strength"].default_value, node.inputs["Distance"].default_value = strength, distance
        self.put(node.inputs["Height"], height)
        return node.outputs[0]

    def output(self, surface: Any = None, volume: Any = None) -> None:
        node = self.new("ShaderNodeOutputMaterial")
        if surface is not None:
            self.link(surface, node.inputs["Surface"])
        if volume is not None:
            self.link(volume, node.inputs["Volume"])


def _material(name: str, dither: bool = False, blend: bool = False) -> tuple[bpy.types.Material, _G]:
    """``dither``: see-through by speckle, which sorts itself. ``blend``: truly see-through, for smooth glows over a surface, where speckle would show."""
    mat = bpy.data.materials.new(name)
    if dither:
        _dither(mat)
    if blend and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    nt, _new, _link = _nodes(mat)
    return mat, _G(nt)


def _clock(socket: Any, per_second: float, fps: float) -> None:
    """A socket that counts by itself, for what drifts for the whole shot."""
    curve = socket.driver_add("default_value")
    curve.driver.expression = f"(frame-1)*{per_second / fps:.7f}"


def _rate(ob: bpy.types.Object, path: str, index: int, offset: float, per_second: float, fps: float) -> None:
    curve = ob.driver_add(path, index)
    curve.driver.expression = f"{offset:.6f}+(frame-1)*{per_second / fps:.7f}"


def _track(socket: Any, times: Sequence[float], values: Sequence[float], fps: float, frames: int, step: int = 2) -> None:
    """Straight-line animation of a socket: keyed often, because keys ease by default."""
    for f in range(1, frames + 2, step):
        socket.default_value = float(np.interp((f - 1) / fps, times, values))
        socket.keyframe_insert("default_value", frame=f)


def _empty(name: str, col: bpy.types.Collection, at: Sequence[float] = (0, 0, 0)) -> bpy.types.Object:
    ob = bpy.data.objects.new(name, None)
    col.objects.link(ob)
    ob.location = at
    return ob


def _grid(name: str, x: np.ndarray, y: np.ndarray, z: np.ndarray, mat: bpy.types.Material, col: bpy.types.Collection, polar: bool = False) -> bpy.types.Object:
    """A surface from rows of points. ``polar``: rows run outward and columns around, which winds the other way."""
    nj, ni = x.shape
    idx = np.arange(nj * ni).reshape(nj, ni)
    corners = [idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]] if polar else [idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]]
    quads = np.stack(corners, axis=-1).reshape(-1, 4)
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.stack([x.ravel(), y.ravel(), z.ravel()], 1).tolist(), [], quads.tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    me.update()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    return ob


def _fbm(x: np.ndarray, y: np.ndarray, rng: np.random.Generator, octaves: int = 5) -> np.ndarray:
    out, amp, freq = np.zeros_like(x), 1.0, 1.0
    for _ in range(octaves):
        for _k in range(7):
            a, phase = rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi)
            out = out + amp / 7 * np.sin(freq * (x * math.cos(a) + y * math.sin(a)) + phase)
        amp *= 0.52
        freq *= 2.05
    return out


def _unit_cube(name: str, mat: bpy.types.Material, col: bpy.types.Collection) -> bpy.types.Object:
    verts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    return _mesh(name, verts, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat, col)


def _light(col: bpy.types.Collection, kind: str, at: Sequence[float], aim: Sequence[float], energy: float, rgb: Rgb, size: float = 1.0) -> bpy.types.Object:
    data = bpy.data.lights.new(f"doc_{kind}", kind)
    data.energy, data.color = energy, rgb
    if kind == "AREA":
        data.size = size
    elif kind == "SPOT":
        data.spot_size, data.spot_blend, data.shadow_soft_size = math.radians(size), 0.6, 0.08
    ob = bpy.data.objects.new(f"doc_{kind}", data)
    col.objects.link(ob)
    ob.location = at
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = (Vector(at) - Vector(aim)).normalized().to_track_quat("Z", "Y")
    return ob


def _pop(ob: bpy.types.Object, t: float, fps: float, size: float = 1.0) -> None:
    """Nothing until *t*, then there."""
    for frame, s in ((1, 0.0001), (max(1, 1 + t * fps - 1), 0.0001), (1 + t * fps, size)):
        ob.scale = (s, s, s)
        ob.keyframe_insert("scale", frame=frame)


def _drift(col: bpy.types.Collection, name: str, mat: bpy.types.Material, centre: Sequence[float], half: Sequence[float], n: int, size: float, per_second: Sequence[float],
           fps: float, seconds: float, seed: int) -> None:
    """Motes, flakes or embers: one mesh of small specks in a box, moving at one speed, leapfrogged so it never runs out."""
    rng = np.random.default_rng(seed)
    pts = rng.uniform(-1.0, 1.0, (n, 3)) * np.array(half)
    verts, faces = [], []
    for i, p in enumerate(pts):
        s = size * float(rng.uniform(0.5, 1.4))
        verts += [(p[0] + s * a, p[1] + s * b, p[2] + s * c) for a, b, c in ((1, 0, -0.5), (-0.5, 0.86, -0.5), (-0.5, -0.86, -0.5), (0, 0, 1))]
        k = 4 * i
        faces += [(k, k + 1, k + 2), (k, k + 3, k + 1), (k + 1, k + 3, k + 2), (k + 2, k + 3, k)]
    v = Vector(per_second)
    span = v.length * seconds
    for copy in range(2):
        ob = _mesh(f"{name}_{copy}", verts, faces, mat, col)
        start = Vector(centre) - v.normalized() * span * copy * 0.5 if span else Vector(centre)
        ob.location = start
        ob.keyframe_insert("location", frame=1)
        ob.location = start + v * seconds
        ob.keyframe_insert("location", frame=1 + seconds * fps)


# ── the sea and what happens on it ────────────────────────────────────────────────────────────────────────────────────


def _water(sky: dict[str, Any], haze: float, fps: float, deep: Rgb = (0.008, 0.06, 0.11), foam_at: float | None = None) -> bpy.types.Material:
    mat, g = _material("water")
    p = g.new("ShaderNodeNewGeometry").outputs["Position"]
    t = g.value()
    _clock(t, 1.0, fps)
    swell = g.noise(p, 0.012, 3.0, 0.5, g.m("MULTIPLY", t, 0.14))
    chop = g.noise(p, 0.085, 4.0, 0.55, g.m("MULTIPLY", t, 0.42))
    ripple = g.noise(p, 0.7, 3.0, 0.5, g.m("MULTIPLY", t, 1.3))
    height = g.m("ADD", g.m("MULTIPLY", swell, 3.2), g.m("ADD", g.m("MULTIPLY", chop, 0.55), g.m("MULTIPLY", ripple, 0.09)))
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    colour: Any = (*deep, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.13
    bsdf.inputs["IOR"].default_value = 1.33
    bsdf.inputs["Specular IOR Level"].default_value = 0.75
    g.link(g.bump(height, 0.55, 1.0), bsdf.inputs["Normal"])
    if foam_at is not None:
        wx, wy, z = g.xyz(p)
        churn = g.noise(p, 0.16, 6.0, 0.62, g.m("MULTIPLY", t, 0.9))
        level = g.m("ADD", z, g.m("MULTIPLY", g.m("SUBTRACT", churn, 0.5), foam_at * 1.1))
        crest = g.remap(level, foam_at * 1.05, foam_at * 1.45, smooth=True)
        running = g.noise(g.vec(g.m("MULTIPLY", wx, 0.35), g.m("MULTIPLY", wy, 0.35), g.m("MULTIPLY", z, 0.04)), 1.0, 5.0, 0.6)  # water pouring down the face
        streaks = g.m("MULTIPLY", g.remap(z, foam_at * 0.25, foam_at * 0.9), g.remap(running, 0.56, 0.72, smooth=True))
        foam = g.m("MAXIMUM", crest, streaks)
        body = g.mix(g.remap(z, 0.0, foam_at * 1.2), deep, (0.06, 0.34, 0.32))
        colour = g.mix(foam, body, (0.92, 0.95, 0.97))
        g.put(bsdf.inputs["Roughness"], g.remap(foam, 0.0, 1.0, 0.13, 0.75))
        g.put(bsdf.inputs["Base Color"], colour)
        add = g.new("ShaderNodeAddShader")
        g.link(bsdf.outputs[0], add.inputs[0])
        g.link(g.emit((0.06, 0.36, 0.33), g.remap(z, 0.0, foam_at, 0.0, 0.42)), add.inputs[1])
        g.output(_hazed(g.tree, g.new, g.link, add.outputs[0], sky["horizon"], haze))
        return mat
    g.put(bsdf.inputs["Base Color"], colour)
    g.output(_hazed(g.tree, g.new, g.link, bsdf.outputs[0], sky["horizon"], haze))
    return mat


def _island(col: bpy.types.Collection, at: Sequence[float], radius: float, height: float, seed: int, sky: dict[str, Any], haze: float) -> bpy.types.Object:
    rng = np.random.default_rng(seed)
    rr = np.linspace(0.0, 1.35, 150) ** 1.15
    th = np.linspace(0.0, 2 * math.pi, 320)
    r, a = np.meshgrid(rr, th, indexing="ij")
    px, py = r * np.cos(a), r * np.sin(a)
    shore = 1.0 + 0.2 * np.sin(3 * a + 1.1) + 0.1 * np.sin(7 * a + 2.3)
    rho = r / shore
    cone = np.clip(1.0 - rho, 0.0, 1.0) ** 1.75
    rough = _fbm(px * 3.0, py * 3.0, rng, 3)
    z = height * (cone * (1.0 + 0.22 * rough) + 0.018 * rough * np.clip(1.15 - rho, 0.0, 1.0)) - 0.03 * height * np.clip(rho - 0.9, 0.0, 1.0) * 6
    z -= 0.28 * height * np.exp(-((rho / 0.09) ** 2))  # the crater
    z = np.where(rho > 1.0, np.minimum(z, 0.0) - (rho - 1.0) * height * 0.4, z)
    mat, g = _material("island")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    _x, _y, oz = g.xyz(co)
    tone = g.noise(co, 0.035, 6.0, 0.6)
    level = g.m("ADD", g.m("DIVIDE", oz, height), g.m("MULTIPLY", g.m("SUBTRACT", tone, 0.5), 0.09))
    colour = g.ramp(level, [(0.0, (0.5, 0.42, 0.28)), (0.012, (0.8, 0.7, 0.48)), (0.026, (0.05, 0.2, 0.05)), (0.34, (0.09, 0.27, 0.07)), (0.56, (0.14, 0.17, 0.08)),
                            (0.74, (0.13, 0.11, 0.1)), (1.0, (0.05, 0.045, 0.045))])
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.link(colour, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    g.link(g.bump(g.noise(co, 0.02, 5.0, 0.55), 0.8, 12.0), bsdf.inputs["Normal"])
    g.output(_hazed(g.tree, g.new, g.link, bsdf.outputs[0], sky["horizon"], haze))
    ob = _grid("island", px * radius, py * radius, z, mat, col, polar=True)
    ob.location = (at[0], at[1], 0.0)
    return ob


def _plume(col: bpy.types.Collection, base: Sequence[float], width: float, height: float, start: float, seconds: float, fps: float, heat: float = 1.0, ash: Rgb = (0.1, 0.085, 0.08),
           begun: float = 0.0, tip: float = 0.92) -> None:
    """A column of ash as a real volume: narrow at the vent, spreading into an umbrella at the top, rolling as it climbs."""
    mat, g = _material("ash_column")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    x, y, z = g.xyz(co)
    u = g.m("MULTIPLY", g.m("ADD", z, 1.0), 0.5)
    r = g.m("SQRT", g.m("ADD", g.m("POWER", x, 2.0), g.m("POWER", y, 2.0)))
    prof = g.m("ADD", g.m("ADD", 0.11, g.m("MULTIPLY", g.m("POWER", u, 0.7), 0.3)), g.remap(u, 0.68, 0.96, 0.0, 0.3, smooth=True))
    t = g.value()
    _clock(t, 1.0, fps)
    aspect = height / width
    flow = g.vec(g.m("MULTIPLY", x, 1.0), g.m("MULTIPLY", y, 1.0), g.m("SUBTRACT", g.m("MULTIPLY", z, aspect), g.m("MULTIPLY", t, 0.16)))
    billow = g.noise(flow, 3.4, 8.0, 0.62, g.m("MULTIPLY", t, 0.05))
    edge = g.m("ADD", g.m("SUBTRACT", prof, r), g.m("MULTIPLY", g.m("SUBTRACT", billow, 0.5), 0.5))
    front = g.value(begun)
    _key(front, [(start, begun), (start + 0.45, max(begun, 0.3)), (start + min(seconds, 3.0), tip), (start + 30.0, tip + 0.06)], fps)
    top = g.remap(g.m("SUBTRACT", front, u), 0.0, 0.1, smooth=True)
    inside = g.m("MULTIPLY", g.m("MULTIPLY", g.remap(edge, 0.0, 0.13, smooth=True), top), g.remap(u, 0.0, 0.03, smooth=True))  # emission ignores density: it has to be told where the smoke is
    amount = g.m("MULTIPLY", inside, 7.0 / width)
    vol = g.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (*ash, 1.0)
    vol.inputs["Anisotropy"].default_value = 0.35
    g.link(amount, vol.inputs["Density"])
    low = g.m("MULTIPLY", g.remap(u, 0.03, 0.15, 1.0, 0.0, smooth=True), g.remap(billow, 0.5, 0.78, smooth=True))
    g.link(g.m("MULTIPLY", g.m("MULTIPLY", low, inside), heat * 26.0 / width), vol.inputs["Emission Strength"])
    vol.inputs["Emission Color"].default_value = (1.0, 0.27, 0.05, 1.0)
    g.output(volume=vol.outputs[0])
    ob = _unit_cube("ash_column", mat, col)
    ob.location = (base[0], base[1], base[2] + height / 2)
    ob.scale = (width, width, height / 2)


def _dome(col: bpy.types.Collection, at: Sequence[float], blast: float, speed: float, end: float, fps: float, rgb: Rgb = (1.0, 0.96, 0.9), strength: float = 2.4) -> None:
    """The shock in the air, seen by the mist it makes: a thin sphere that shows only at its edge."""
    mat, g = _material("shock_dome", blend=True)
    amount = g.value()
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    _x, _y, z = g.xyz(co)
    mist = g.remap(g.noise(co, 3.0, 4.0, 0.5), 0.36, 0.68, 0.6, 1.0, smooth=True)
    low = g.remap(z, 0.0, 0.85, 1.0, 0.25, smooth=True)  # thickest along the water, thinning overhead
    soft_edge = g.m("SUBTRACT", 1.0, g.rim(3.5))  # a razor outline reads as a glass bowl: the facing ratio needs a wide falloff, since it only nears 1 in the last sliver of the disc
    veil = g.m("MULTIPLY", g.m("MULTIPLY", g.rim(1.2), soft_edge), g.m("MULTIPLY", mist, low))
    g.output(g.shader_mix(g.m("MULTIPLY", veil, amount, clamp=True), g.clear(), g.emit(rgb, strength * 0.5)))
    _key(amount, [(blast, 0.0), (blast + 0.08, 0.9), (blast + (end - blast) * 0.6, 0.55), (end, 0.0)], fps)
    ob = _sphere("shock_dome", 1.0, at, mat, col, seg=64)
    ob.visible_shadow = False
    n = max(2, int((end - blast) * fps / 2))
    for i in range(n + 1):
        when = blast + (end - blast) * i / n
        s = max(0.1, (when - blast) * speed)
        ob.scale = (s, s, s)
        ob.keyframe_insert("scale", frame=1 + when * fps)
    _pop_before(ob, blast, fps)


def _pop_before(ob: bpy.types.Object, t: float, fps: float) -> None:
    ob.scale = (0.0001, 0.0001, 0.0001)
    ob.keyframe_insert("scale", frame=max(1, 1 + t * fps - 1))


def _ring_on_water(col: bpy.types.Collection, at: Sequence[float], blast: float, speed: float, end: float, fps: float, rgb: Rgb = (1.0, 0.9, 0.75)) -> None:
    mat, g = _material("water_ring", blend=True)
    r = g.v("LENGTH", g.new("ShaderNodeTexCoord").outputs["Object"])
    band = g.m("MULTIPLY", g.remap(r, 0.86, 0.975, smooth=True), g.remap(r, 0.975, 1.0, 1.0, 0.0))
    amount = g.value()
    g.output(g.shader_mix(g.m("MULTIPLY", band, amount), g.clear(), g.emit(rgb, 1.4)))
    _key(amount, [(blast, 0.0), (blast + 0.06, 0.95), (end, 0.35)], fps)
    ob = _mesh("water_ring", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], mat, col)
    ob.location = (at[0], at[1], 1.2)
    n = max(2, int((end - blast) * fps / 2))
    for i in range(n + 1):
        when = blast + (end - blast) * i / n
        s = max(0.1, (when - blast) * speed)
        ob.scale = (s, s, 1.0)
        ob.keyframe_insert("scale", frame=1 + when * fps)
    _pop_before(ob, blast, fps)


def _bolts(col: bpy.types.Collection, at: Sequence[float], width: float, height: float, times: Sequence[float], fps: float, seed: int) -> None:
    mat, _ = _glow("bolt", (0.75, 0.82, 1.0), 26.0)
    rng = np.random.default_rng(seed)
    for k, when in enumerate(times):
        pts = [Vector((at[0] + float(rng.uniform(-0.3, 0.3)) * width, at[1] - width * 0.45, at[2] + height * float(rng.uniform(0.25, 0.7))))]
        for _ in range(11):
            step = Vector((float(rng.uniform(-0.18, 0.18)) * width, 0.0, -float(rng.uniform(0.02, 0.05)) * height))
            pts.append(pts[-1] + step)
        verts, faces = [], []
        w = max(2.0, width * 0.0016)
        for i, p in enumerate(pts):
            verts += [p + Vector((-w, 0.0, 0.0)), p + Vector((w, 0.0, 0.0))]
            if i:
                k2 = 2 * i
                faces.append((k2 - 2, k2 - 1, k2 + 1, k2))
        ob = _mesh(f"bolt_{k}", [tuple(v) for v in verts], faces, mat, col)
        for t, s in ((0.0, 0.0), (when - 0.01, 0.0), (when, 1.0), (when + 0.05, 0.3), (when + 0.09, 1.0), (when + 0.14, 0.0)):
            ob.hide_render = s == 0.0
            ob.keyframe_insert("hide_render", frame=max(1, 1 + t * fps))


def _bombs(col: bpy.types.Collection, at: Sequence[float], blast: float, fps: float, n: int, speed: float, size: float, seed: int, end: float) -> None:
    mat, _ = _glow("lava_bomb", (1.0, 0.36, 0.07), 28.0)
    rng = np.random.default_rng(seed)
    g = 9.81 * float(speed / 90.0)  # sped up with the scene
    for i in range(n):
        ob = _sphere(f"bomb_{i}", size * float(rng.uniform(0.5, 1.5)), at, mat, col, seg=8)
        heading = float(rng.uniform(0, 2 * math.pi))
        lean = float(rng.uniform(0.15, 0.85))
        vel = np.array([math.cos(heading) * lean, math.sin(heading) * lean, 1.0]) * speed * float(rng.uniform(0.45, 1.05))
        delay = float(rng.uniform(0.0, 0.5))
        when = blast + delay
        ob.location = at
        _pop_before(ob, when, fps)
        ob.scale = (1, 1, 1)
        ob.keyframe_insert("scale", frame=1 + when * fps)
        steps = max(2, int((end - when) * fps / 2))
        for k in range(steps + 1):
            dt = (end - when) * k / steps
            p = np.array(at) + vel * dt + np.array([0.0, 0.0, -0.5 * g * dt * dt * 40.0])
            ob.location = tuple(float(v) for v in p)
            ob.keyframe_insert("location", frame=1 + (when + dt) * fps)


def _ship(col: bpy.types.Collection, at: Sequence[float], yaw: float, scale: float, fps: float, frames: int, seed: int) -> None:
    dark = _solid("ship_hull", (0.02, 0.02, 0.025), rough=0.7)
    upper = _solid("ship_upper", (0.09, 0.08, 0.07), rough=0.8)
    root = _empty("ship", col, (at[0], at[1], 0.0))
    root.rotation_mode = "XYZ"
    outline = [(-50.0, -5.0), (30.0, -7.0), (46.0, -3.5), (56.0, 0.0), (46.0, 3.5), (30.0, 7.0), (-50.0, 5.0), (-56.0, 0.0)]
    n = len(outline)
    verts = [(x, y, 8.0) for x, y in outline] + [(x * 0.92, y * 0.72, -3.0) for x, y in outline]
    faces = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    parts = [_mesh("hull", verts, faces, dark, col)]
    def box(size: Sequence[float], where: Sequence[float]) -> None:
        x, y, z = size[0] / 2, size[1] / 2, size[2] / 2
        v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
        ob = _mesh("deck", v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], upper, col)
        ob.location = where
        parts.append(ob)
    box((46.0, 8.0, 6.0), (-5.0, 0.0, 11.0))
    box((14.0, 7.0, 5.0), (8.0, 0.0, 16.5))
    parts.append(_cylinder("funnel", 3.0, 18.0, (-6.0, 0.0, 22.0), dark, col, seg=16))
    for x, h in ((32.0, 34.0), (-36.0, 30.0)):
        parts.append(_cylinder("mast", 0.5, h, (x, 0.0, 8.0 + h / 2), dark, col, seg=8, top=0.25))
    for p in parts:
        p.parent = root
    root.scale = (scale, scale, scale)
    rng = np.random.default_rng(seed)
    phase_a, phase_b = float(rng.uniform(0, 6)), float(rng.uniform(0, 6))
    for f in range(1, frames + 2, 3):
        t = (f - 1) / fps
        root.rotation_euler = (math.radians(4.0 * math.sin(t * 1.1 + phase_a)), math.radians(1.6 * math.sin(t * 0.8 + phase_b)), math.radians(yaw))
        root.location = (at[0], at[1], 2.2 * math.sin(t * 0.9 + phase_b))
        root.keyframe_insert("rotation_euler", frame=f)
        root.keyframe_insert("location", frame=f)


def _wave_in(col: bpy.types.Collection, spec: dict[str, Any], water: bpy.types.Material, fps: float) -> Any:
    """A wall of water coming ashore. Returns the function that rewrites it each frame."""
    near, far = float(spec.get("near", -260.0)), float(spec.get("far", 1500.0))
    half = float(spec.get("half", 760.0))
    xs, ys = np.meshgrid(np.linspace(-half, half, 460), np.linspace(near, far, 540), indexing="xy")
    rng = np.random.default_rng(int(spec.get("seed", 3)))
    across = xs[0]
    ragged = 1.0 + 0.2 * _fbm(across / 70.0, np.zeros_like(across), rng, 3) + 0.07 * _fbm(across / 12.0, np.ones_like(across), rng, 3)  # the crest is never one height
    bulge = 22.0 * _fbm(across / 70.0, np.full_like(across, 2.0), rng, 3) + 6.0 * _fbm(across / 14.0, np.full_like(across, 3.0), rng, 2)  # nor one straight line
    amp, t0, dur, y0, y1 = float(spec.get("height", 30.0)), float(spec.get("t0", 0.0)), float(spec.get("dur", 3.0)), float(spec.get("from", far * 0.4)), float(spec.get("to", near))
    ob = _grid("tsunami", xs, ys, np.zeros_like(xs), water, col)
    verts = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], 1)
    mist, m = _material("spray", blend=True)
    where = m.new("ShaderNodeNewGeometry").outputs["Position"]
    clock = m.value()
    _clock(clock, 1.0, fps)
    puffs = m.remap(m.noise(where, 0.05, 6.0, 0.6, m.m("MULTIPLY", clock, 1.1)), 0.42, 0.7, smooth=True)
    inward = m.m("POWER", m.m("SUBTRACT", 1.0, m.new("ShaderNodeLayerWeight").outputs["Facing"]), 1.6)
    m.output(m.shader_mix(m.m("MULTIPLY", m.m("MULTIPLY", puffs, inward), 0.85), m.clear(), m.emit((0.85, 0.88, 0.9), 0.9)))
    banks = []
    for i in range(6):
        bank = _sphere(f"spray_{i}", 1.0, (0.0, 0.0, 0.0), mist, col, seg=32)
        bank.visible_shadow = False
        bank.scale = (float(rng.uniform(170.0, 340.0)), float(rng.uniform(20.0, 34.0)), float(rng.uniform(0.3, 0.5)) * amp)
        banks.append((bank, float(rng.uniform(-half * 0.55, half * 0.55)), float(rng.uniform(-8.0, 12.0))))

    def update(t: float) -> None:
        u = max(0.0, min(1.25, (t - t0) / dur))
        front = y0 + (y1 - y0) * u ** 1.2
        grow = 0.62 + 0.38 * min(1.0, u * 1.3)
        d = ys - front - bulge
        shape = np.where(d >= 0, np.exp(-((d / 260.0) ** 2)), np.exp(-((d / 30.0) ** 2)))  # long back, steep face
        lap = 1.0 + 0.04 * np.sin(across / 17.0 + t * 5.0)
        verts[:, 2] = (amp * grow * ragged * lap * shape).ravel()
        ob.data.vertices.foreach_set("co", verts.ravel())
        ob.data.update()
        for bank, x, dy in banks:
            bank.location = (x, front + dy, amp * grow * 0.98)

    update(0.0)
    return update


def _shore(col: bpy.types.Collection, spec: dict[str, Any], rng: np.random.Generator, sky: dict[str, Any], t_hit: Any) -> None:
    sand, g = _material("shore_sand")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.put(bsdf.inputs["Base Color"], g.mix(g.remap(g.noise(co, 0.09, 6.0, 0.6), 0.3, 0.7), (0.26, 0.21, 0.14), (0.55, 0.47, 0.33)))
    bsdf.inputs["Roughness"].default_value = 0.95
    g.link(g.bump(g.noise(co, 1.1, 6.0, 0.62), 0.8, 0.25), bsdf.inputs["Normal"])
    g.output(bsdf.outputs[0])
    edge = float(spec.get("y", 0.0))
    verts = [(-3000.0, edge - 900.0, 1.4), (3000.0, edge - 900.0, 1.4), (3000.0, edge, 0.4), (-3000.0, edge, 0.4)]
    _mesh("shore", verts, [(0, 1, 2, 3)], sand, col)
    dark = _solid("hut", (0.07, 0.05, 0.035), rough=0.9)
    leaf = _solid("palm", (0.02, 0.07, 0.03), rough=0.8)
    for i in range(70):
        x, y = float(rng.uniform(-260, 260)), float(rng.uniform(edge - 130, edge - 14))
        if i % 2:
            trunk = _cylinder(f"palm_{i}", 0.5, 16.0, (x, y, 8.0), dark, col, seg=6, top=0.25, rot=(float(rng.uniform(-0.15, 0.15)), float(rng.uniform(-0.15, 0.15)), 0.0))
            crown = _sphere(f"crown_{i}", 4.5, (0.0, 0.0, 8.5), leaf, col, seg=8)
            crown.scale = (1.0, 1.0, 0.35)
            crown.parent = trunk
        else:
            hut = _cylinder(f"hut_{i}", 5.0, 5.5, (x, y, 3.0), dark, col, seg=4, top=4.5, rot=(0.0, 0.0, float(rng.uniform(0, 1.5))))
            roof = _cylinder(f"roof_{i}", 6.4, 4.0, (0.0, 0.0, 4.6), leaf, col, seg=4, top=0.2)
            roof.parent = hut


def _build_sea(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "sea")
    seconds = frames / fps
    blast = spec.get("blast_at")
    named = spec.get("flash", True)
    flash = [(float(a), float(b)) for a, b in named] if isinstance(named, list) else [(blast - 0.04, 0.0), (blast, 0.8), (blast + 0.22, 0.25), (blast + 0.9, 0.0)] if blast is not None and named else []
    sky = _sky(scene, str(spec.get("sky", "tropic")), flash, fps, sun_dir=spec.get("sun_dir"), flash_gain=float(spec.get("flash_gain", 5.0)))
    haze = float(spec.get("haze", 26000.0))
    if spec.get("sun_disc"):
        disc, _ = _glow("sun_disc", (1.0, 0.62, 0.3), 14.0, soft=0.7)
        _sphere("sun_disc", float(spec["sun_disc"]), tuple(Vector(spec.get("sun_dir", sky["sun_dir"])).normalized() * 60000.0), disc, col, seg=48)
    tsunami = spec.get("tsunami")
    water = _water(sky, haze, fps, tuple(spec.get("deep", (0.008, 0.06, 0.11))), foam_at=float(tsunami.get("height", 30.0)) * 0.55 if tsunami else None)
    _mesh("sea", [(-90000, -90000, 0), (90000, -90000, 0), (90000, 90000, 0), (-90000, 90000, 0)], [(0, 1, 2, 3)], water, col)
    rng = np.random.default_rng(int(spec.get("seed", 3)))
    made: dict[str, Any] = {"motion_blur": True}
    isl = spec.get("island")
    if isl:
        at = isl["at"]
        radius, height = float(isl.get("radius", 1500.0)), float(isl.get("height", 640.0))
        state = str(isl.get("state", "calm"))
        if state != "gone":
            _island(col, at, radius, height * (0.3 if state == "stump" else 1.0), int(isl.get("seed", 7)), sky, haze)
        vent = (at[0], at[1], height * 0.72)
        if state == "smoking":
            _plume(col, vent, float(isl.get("plume_width", 900.0)), float(isl.get("plume_height", 2400.0)), 0.0, 90.0, fps, heat=0.25, ash=(0.34, 0.31, 0.29), begun=0.74, tip=0.9)
            made["volumes"] = {"end": float(isl.get("volume_end", 22000.0)), "tile": 8}
        elif state == "erupting":
            start = float(blast if blast is not None else 0.0)
            pw, ph = float(isl.get("plume_width", 5200.0)), float(isl.get("plume_height", 19000.0))
            _plume(col, (at[0], at[1], height * 0.35), pw, ph, start, seconds - start, fps, heat=float(isl.get("heat", 1.0)), begun=float(isl.get("begun", 0.0)))
            made["volumes"] = {"end": float(isl.get("volume_end", 42000.0)), "tile": 4}
            if spec.get("bolts", True):
                _bolts(col, (at[0], at[1], height), pw * 0.55, ph * 0.6, [float(x) for x in rng.uniform(start + 0.35, max(start + 0.4, seconds), int(spec.get("bolt_count", 7)))], fps, int(spec.get("seed", 3)))
            if spec.get("bombs", True):
                _bombs(col, vent, start, fps, int(spec.get("bomb_count", 90)), float(isl.get("bomb_speed", 900.0)), float(isl.get("bomb_size", 18.0)), int(spec.get("seed", 3)) + 1, seconds)
    if blast is not None and spec.get("dome", True) and isl:
        ground = (isl["at"][0], isl["at"][1], 200.0)
        speed, end = float(spec.get("shock_speed", 2600.0)), min(seconds, blast + float(spec.get("shock_seconds", 3.2)))
        _dome(col, ground, blast, speed, end, fps)
        _ring_on_water(col, ground, blast, speed, end, fps)
    if spec.get("ship"):
        s = spec["ship"]
        _ship(col, s["at"], float(s.get("yaw", 20.0)), float(s.get("scale", 1.0)), fps, frames, int(spec.get("seed", 3)))
    if spec.get("ashfall"):
        ash, _ = _vapour("ash_flake", (0.2, 0.18, 0.17), 1.0, scale=40.0)
        _drift(col, "ash", ash, spec["ashfall"]["at"], spec["ashfall"].get("half", (70, 70, 40)), int(spec["ashfall"].get("n", 1800)), float(spec["ashfall"].get("size", 0.16)), (2.0, 0.0, -9.0), fps, seconds, 5)
    if spec.get("embers"):
        ember, _ = _glow("ember_fleck", (1.0, 0.4, 0.09), 14.0)
        _drift(col, "embers", ember, spec["embers"]["at"], spec["embers"].get("half", (70, 70, 40)), int(spec["embers"].get("n", 700)), float(spec["embers"].get("size", 0.1)), (5.0, 0.0, 12.0), fps, seconds, 8)
    if tsunami:
        update = _wave_in(col, tsunami, water, fps)
        if tsunami.get("shore", True):
            _shore(col, tsunami, rng, sky, None)

        def handler(sc: bpy.types.Scene, _deps: Any = None) -> None:
            update((sc.frame_current - 1) / fps)

        bpy.app.handlers.frame_change_pre.clear()
        bpy.app.handlers.frame_change_pre.append(handler)
        made["motion_blur"] = False
    return made


# ── the whole Earth ───────────────────────────────────────────────────────────────────────────────────────────────────


def _lat_lon(lat: float, lon: float, r: float = 1.0) -> tuple[float, float, float]:
    la, lo = math.radians(lat), math.radians(lon)
    return (r * math.cos(la) * math.cos(lo), r * math.cos(la) * math.sin(lo), r * math.sin(la))


def _uv_ball(name: str, radius: float, mat: bpy.types.Material, col: bpy.types.Collection, lat_steps: int = 128, lon_steps: int = 256) -> bpy.types.Object:
    verts = [_lat_lon(-90.0 + 180.0 * j / lat_steps, -180.0 + 360.0 * i / lon_steps, radius) for j in range(lat_steps + 1) for i in range(lon_steps + 1)]
    w = lon_steps + 1
    faces = [(j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i) for j in range(lat_steps) for i in range(lon_steps)]
    ob = _mesh(name, verts, faces, mat, col, smooth=True)
    layer = ob.data.uv_layers.new(name="UVMap")
    uv = [(i / lon_steps, j / lat_steps) for j in range(lat_steps + 1) for i in range(lon_steps + 1)]
    coords = np.empty(len(ob.data.loops) * 2)
    index = np.empty(len(ob.data.loops), dtype=np.int32)
    ob.data.loops.foreach_get("vertex_index", index)
    coords[0::2] = [uv[int(v)][0] for v in index]
    coords[1::2] = [uv[int(v)][1] for v in index]
    layer.data.foreach_set("uv", coords)
    ob.data.update()
    return ob


def _map(g: _G, file: str, srgb: bool = True) -> Any:
    node = g.new("ShaderNodeTexImage")
    image = bpy.data.images.load(str(_library() / "textures" / "earth" / file), check_existing=True)
    image.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    node.image = image
    node.interpolation = "Cubic"
    uv = g.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    g.link(uv.outputs[0], node.inputs["Vector"])
    return node.outputs["Color"]


def _earth(col: bpy.types.Collection, sun_dir: Vector, spec: dict[str, Any], fps: float) -> bpy.types.Object:
    mat, g = _material("earth")
    day = _map(g, "earth_day_8k.jpg")
    night = _map(g, "earth_night_4k.jpg")
    normal = g.new("ShaderNodeNewGeometry").outputs["Normal"]
    lit = g.remap(g.v("DOT_PRODUCT", normal, tuple(sun_dir)), -0.14, 0.2, 0.0, 1.0, smooth=True)
    sep = g.new("ShaderNodeSeparateColor")
    g.link(day, sep.inputs[0])
    sea = g.remap(g.m("SUBTRACT", sep.outputs[2], sep.outputs[0]), 0.015, 0.06, smooth=True)
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.link(day, bsdf.inputs["Base Color"])
    g.link(g.remap(sea, 0.0, 1.0, 0.86, 0.3), bsdf.inputs["Roughness"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    glow_amount = g.value(float(spec.get("city_lights", 1.0)))
    if spec.get("lights_off"):
        _key(glow_amount, [(float(t), float(v)) for t, v in spec["lights_off"]], fps)
    towns = g.emit(night, g.m("MULTIPLY", g.m("MULTIPLY", g.m("SUBTRACT", 1.0, lit), 5.5), glow_amount))
    add = g.new("ShaderNodeAddShader")
    g.link(bsdf.outputs[0], add.inputs[0])
    g.link(towns, add.inputs[1])
    g.output(add.outputs[0])
    ball = _uv_ball("earth", 1.0, mat, col)
    cloud_mat, c = _material("clouds", blend=True)
    co = c.new("ShaderNodeTexCoord").outputs["Object"]
    t = c.value()
    _clock(t, 0.012, fps)
    x, y, z = c.xyz(co)
    stretched = c.vec(c.m("MULTIPLY", x, 1.0), c.m("MULTIPLY", y, 1.0), c.m("MULTIPLY", z, 1.9))
    body = c.noise(stretched, 3.1, 9.0, 0.6, t)
    cover = c.remap(body, 0.5, 0.67, smooth=True)
    shell = c.new("ShaderNodeBsdfDiffuse")
    shell.inputs["Color"].default_value = (0.95, 0.96, 1.0, 1.0)
    cloud = c.shader_mix(c.m("MULTIPLY", cover, float(spec.get("cloud", 0.82))), c.clear(), shell.outputs[0])
    c.output(cloud)
    clouds = _uv_ball("clouds", 1.0055, cloud_mat, col, 96, 192)
    clouds.visible_shadow = False
    clouds.parent = ball
    air, a = _material("air", blend=True)
    lit_side = a.remap(a.v("DOT_PRODUCT", a.new("ShaderNodeNewGeometry").outputs["Normal"], tuple(sun_dir)), -0.35, 0.3, 0.05, 1.0, smooth=True)
    a.output(a.shader_mix(a.m("MULTIPLY", a.rim(3.4), lit_side, clamp=True), a.clear(), a.emit((0.32, 0.56, 1.0), 2.0)))
    sky_shell = _uv_ball("air", 1.024, air, col, 64, 128)
    sky_shell.parent = ball
    sky_shell.visible_shadow = False
    return ball


def _ring_shell(col: bpy.types.Collection, earth: bpy.types.Object, ring: dict[str, Any], fps: float, frames: int, index: int) -> None:
    """A wave on the sphere: a band at a set angle from its centre. ``laps`` runs it there and back round the world; ``theta`` names the angle directly."""
    mat, g = _material(f"ring_{index}", blend=True)
    centre = _lat_lon(float(ring["lat"]), float(ring["lon"]))
    p = g.v("NORMALIZE", g.new("ShaderNodeTexCoord").outputs["Object"])
    angle = g.m("ARCCOSINE", g.v("DOT_PRODUCT", p, centre))
    now = g.value()
    t0, dur = float(ring.get("t0", 0.0)), float(ring.get("dur", frames / fps))
    if ring.get("theta"):
        times = [float(a) for a, _ in ring["theta"]]
        values = [math.radians(float(b)) for _, b in ring["theta"]]
    else:
        laps = float(ring.get("laps", 1.0))
        n = 240
        times = [t0 + dur * i / n for i in range(n + 1)]
        values = []
        for i in range(n + 1):  # out to the far side of the planet and back again, as the wave really did
            x = laps * 2.0 * i / n
            k = x % 2.0
            values.append(math.pi * (k if k <= 1.0 else 2.0 - k))
    _track(now, times, values, fps, frames, step=1)
    width = math.radians(float(ring.get("width", 5.0)))
    off = g.m("ABSOLUTE", g.m("SUBTRACT", angle, now))
    band = g.m("POWER", g.remap(off, 0.0, width, 1.0, 0.0, smooth=True), 3.0)
    trail = g.m("MULTIPLY", g.remap(g.m("SUBTRACT", now, angle), 0.0, width * 4.0, 0.16, 0.0, smooth=True), g.m("LESS_THAN", g.m("SUBTRACT", 0.0, g.m("SUBTRACT", now, angle)), 0.0))
    fade = g.value(1.0)
    _key(fade, [(t0 - 0.02, 0.0), (t0 + 0.04, 1.0), (t0 + dur, 1.0), (t0 + dur + 0.5, 0.0)] if not ring.get("theta") else [(times[0] - 0.02, 0.0), (times[0] + 0.06, 1.0)], fps)
    texture = g.remap(g.noise(p, 11.0, 5.0, 0.6), 0.32, 0.7, float(ring.get("patchy", 1.0)), 1.0)
    amount = g.m("MULTIPLY", g.m("MULTIPLY", g.m("ADD", band, trail, clamp=True), fade), texture)
    rgb = tuple(ring.get("rgb", (1.0, 0.5, 0.12)))
    g.output(g.shader_mix(g.m("MINIMUM", amount, 1.0), g.clear(), g.emit(rgb, float(ring.get("strength", 2.4)))))
    band_shell = _uv_ball(f"ring_{index}", 1.016 + 0.002 * index, mat, col, 128, 256)
    band_shell.parent = earth
    band_shell.visible_shadow = False


def _build_globe(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "globe")
    sun_dir = Vector(spec.get("sun_dir", (0.5, -0.82, 0.26))).normalized()
    _sky(scene, "space", [], fps, sun_dir=tuple(sun_dir))
    bpy.data.objects["doc_sun"].data.energy = float(spec.get("sun", 5.5))
    earth = _earth(col, sun_dir, spec, fps)
    earth.rotation_mode = "ZYX"
    views = spec.get("view", [[0.0, 0.0, 0.0]])  # [seconds, lat, lon] at the middle of the picture
    times, lats, lons = [float(v[0]) for v in views], [float(v[1]) for v in views], [float(v[2]) for v in views]
    for f in range(1, frames + 2):
        t = (f - 1) / fps
        earth.rotation_euler = (math.radians(float(np.interp(t, times, lats))), 0.0, math.radians(-90.0 - float(np.interp(t, times, lons))))
        earth.keyframe_insert("rotation_euler", frame=f)
    for i, ring in enumerate(spec.get("rings", [])):
        _ring_shell(col, earth, ring, fps, frames, i)
    dot, _ = _glow("pin", (1.0, 0.85, 0.5), 22.0)
    for i, pin in enumerate(spec.get("pins", [])):
        ob = _sphere(f"pin_{i}", float(pin.get("size", 0.014)), _lat_lon(float(pin["lat"]), float(pin["lon"]), 1.018), dot, col, seg=16)
        ob.parent = earth
        _pop(ob, float(pin.get("t", 0.0)), fps)
    if spec.get("route"):
        r = spec["route"]
        a, b = Vector(_lat_lon(*r["from"])), Vector(_lat_lon(*r["to"]))
        n = int(r.get("dots", 34))
        t0, dur = float(r.get("t0", 0.2)), float(r.get("dur", 1.8))
        for i in range(n):
            u = i / (n - 1)
            p = a.slerp(b, u) if abs(a.dot(b)) < 0.9999 else a
            ob = _sphere(f"route_{i}", 0.006, tuple(p.normalized() * 1.021), dot, col, seg=8)
            ob.parent = earth
            _pop(ob, t0 + dur * u, fps)
    if spec.get("cme"):
        c = spec["cme"]
        cloud, density = _vapour("cme", (1.0, 0.3, 0.04), 1.0, scale=4.2, emit=3.8, soft=1.5)
        ob = _sphere("cme", 1.0, tuple(sun_dir * 7.0), cloud, col, seg=48)
        hit, end = float(c.get("hit", 1.2)), frames / fps
        ob.scale = (0.9, 0.9, 0.9)
        ob.keyframe_insert("scale", frame=1)
        ob.keyframe_insert("location", frame=1)
        ob.location = tuple(c.get("to", (0.0, 0.0, 0.0)))
        ob.scale = (1.45, 1.45, 1.45)
        ob.keyframe_insert("location", frame=1 + hit * fps)
        ob.keyframe_insert("scale", frame=1 + hit * fps)
        _key(density, [(0.0, 0.9), (hit, 0.8), (min(end, hit + 0.9), 0.0)], fps)
        shield, s = _material("bow_shock", dither=True)
        rim_amount = s.value()
        _key(rim_amount, [(hit - 0.15, 0.0), (hit + 0.05, 1.0), (end, 0.45)], fps)
        s.output(s.shader_mix(s.m("MULTIPLY", s.rim(2.2), rim_amount, clamp=True), s.clear(), s.emit((0.5, 0.75, 1.0), 4.0)))
        bow = _sphere("bow_shock", 1.55, (sun_dir.x * 0.25, sun_dir.y * 0.25, sun_dir.z * 0.25), shield, col, seg=64)
        bow.scale = (1.0, 1.0, 1.15)
        if c.get("miss"):
            bow.hide_render = True
    return {"motion_blur": False, "clip": (0.02, 400.0)}


# ── a pen on a paper drum ─────────────────────────────────────────────────────────────────────────────────────────────


def _build_barograph(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    col = _collection(scene, "barograph")
    _sky(scene, "void", [], fps)
    seconds = frames / fps
    speed = float(spec.get("speed", 0.16))
    half = max(4.0, speed * seconds + 1.4)
    paper, p = _material("chart")
    co = p.new("ShaderNodeTexCoord").outputs["Object"]
    x, _y, z = p.xyz(co)
    def lines(v: Any, every: float, wide: float) -> Any:
        return p.m("LESS_THAN", p.m("ABSOLUTE", p.m("SUBTRACT", p.m("FRACT", p.m("DIVIDE", v, every)), 0.5)), wide)
    grid = p.m("MAXIMUM", p.m("MAXIMUM", lines(x, 0.1, 0.022), lines(z, 0.1, 0.022)), p.m("MULTIPLY", p.m("MAXIMUM", lines(x, 0.5, 0.008), lines(z, 0.5, 0.008)), 1.6))
    age = p.remap(p.noise(co, 3.0, 6.0, 0.6), 0.3, 0.7)
    base = p.mix(age, (0.74, 0.65, 0.46), (0.6, 0.5, 0.33))
    ink_line = p.mix(p.m("MULTIPLY", grid, 0.42), base, (0.55, 0.2, 0.14))
    bsdf = p.new("ShaderNodeBsdfPrincipled")
    p.link(ink_line, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.8
    p.output(bsdf.outputs[0])
    sheet = _mesh("chart", [(-half, 0, -2.4), (half, 0, -2.4), (half, 0, 2.4), (-half, 0, 2.4)], [(0, 1, 2, 3)], paper, col)
    sheet.location = (0.0, 0.0, 0.0)
    for f in (1, frames + 1):
        sheet.location = (-speed * (f - 1) / fps, 0.0, 0.0)
        sheet.keyframe_insert("location", frame=f)
        for fc in _curves_of(sheet):
            fc.keyframe_points[-1].interpolation = "LINEAR"
    spikes = spec.get("spikes", [[0.4, 0.5]])  # [seconds when the pen reaches it, height]
    def curve(xv: np.ndarray) -> np.ndarray:
        y = 0.018 * np.sin(xv * 9.0 + 1.0) + 0.009 * np.sin(xv * 31.0)
        for when, tall in spikes:
            d = xv - speed * float(when)
            y = y + float(tall) * np.exp(-((d / 0.022) ** 2)) - float(tall) * 0.4 * np.exp(-(((d - 0.05) / 0.03) ** 2))
        return y - 0.25
    xs = np.linspace(-half, half, int(half * 2 / 0.004))
    zs = curve(xs)
    w = 0.009
    verts = [(float(a), -0.002, float(b - w)) for a, b in zip(xs, zs, strict=True)] + [(float(a), -0.002, float(b + w)) for a, b in zip(xs, zs, strict=True)]
    n = len(xs)
    faces = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
    ink, q = _material("ink")
    seen = q.m("LESS_THAN", q.xyz(q.new("ShaderNodeNewGeometry").outputs["Position"])[0], 0.0)
    q.output(q.shader_mix(seen, q.clear(), q.emit((0.03, 0.02, 0.05), 1.0)))
    _dither(ink)
    trace = _mesh("ink", verts, faces, ink, col)
    trace.parent = sheet
    brass = _solid("brass", (0.72, 0.5, 0.22), rough=0.3, metal=1.0)
    arm = _cylinder("pen_arm", 0.012, 2.4, (0.0, -0.05, 0.0), brass, col, rot=(0.0, math.radians(-90), 0.0), seg=12)
    nib = _cylinder("pen_nib", 0.022, 0.09, (-1.2, 0.0, 0.0), brass, col, rot=(0.0, math.radians(-90), 0.0), seg=12, top=0.002)
    nib.parent = arm
    for f in range(1, frames + 2):
        t = (f - 1) / fps
        zpen = float(curve(np.array([speed * t]))[0])
        arm.location = (1.2, -0.05, zpen)
        arm.keyframe_insert("location", frame=f)
    _cylinder("drum", 1.1, 2.0, (0.0, 1.16, 0.0), brass, col, seg=64)
    _light(col, "SPOT", (-1.6, -3.0, 2.0), (0.0, 0.0, -0.1), float(spec.get("light", 700.0)), (1.0, 0.86, 0.66), size=48.0)
    _light(col, "AREA", (2.2, -1.2, -1.2), (0.0, 0.0, 0.0), 30.0, (0.5, 0.65, 1.0), size=2.0)
    return {"motion_blur": True}


def _curves_of(ob: bpy.types.Object) -> list[Any]:
    """The animation curves of an object, however this Blender stores them."""
    action = ob.animation_data.action if ob.animation_data else None
    if action is None:
        return []
    if hasattr(action, "fcurves"):
        try:
            return list(action.fcurves)
        except (AttributeError, RuntimeError):
            pass
    out: list[Any] = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out += list(bag.fcurves)
    return out


# ── the Sun ───────────────────────────────────────────────────────────────────────────────────────────────────────────


def _arc(name: str, a: Vector, b: Vector, lift: float, radius: float, mat: bpy.types.Material, col: bpy.types.Collection, steps: int = 36, around: int = 8) -> bpy.types.Object:
    """A tube along a loop that leaves one point of a sphere and comes back at another."""
    verts, faces = [], []
    for i in range(steps + 1):
        u = i / steps
        centre = a.slerp(b, u).normalized() * (1.0 + lift * math.sin(math.pi * u))
        along = (b - a).normalized()
        side = centre.normalized().cross(along).normalized()
        up = along.cross(side).normalized()
        r = radius * (0.4 + 0.6 * math.sin(math.pi * u))
        verts += [tuple(centre + (side * math.cos(2 * math.pi * j / around) + up * math.sin(2 * math.pi * j / around)) * r) for j in range(around)]
    for i in range(steps):
        for j in range(around):
            faces.append((i * around + j, i * around + (j + 1) % around, (i + 1) * around + (j + 1) % around, (i + 1) * around + j))
    return _mesh(name, verts, faces, mat, col, smooth=True)


def _halo(col: bpy.types.Collection, reach: float, rgb: Rgb, strength: float, fps: float) -> None:
    """Glow around a sphere of radius 1: a flat disc through its middle, so the sphere itself is left alone, with rays running out of it."""
    mat, g = _material("corona", blend=True)
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    r = g.v("LENGTH", co)
    t = g.value()
    _clock(t, 0.05, fps)
    unit = g.v("NORMALIZE", co)
    rays = g.remap(g.noise(g.vec(g.m("MULTIPLY", g.xyz(unit)[0], 4.0), g.m("MULTIPLY", g.xyz(unit)[2], 4.0), t), 1.0, 5.0, 0.55), 0.3, 0.7, 0.45, 1.0)
    fall = g.m("POWER", g.remap(r, 0.25, 1.0, 1.0, 0.0), 2.6)
    amount = g.m("MINIMUM", g.m("MULTIPLY", fall, rays), 1.0)
    g.output(g.shader_mix(amount, g.clear(), g.emit(rgb, strength)))
    ob = _mesh("corona", [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)], [(0, 1, 2, 3)], mat, col)
    ob.scale = (reach, 1.0, reach)
    ob.visible_shadow = False


def _build_sun(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """``flare_at``: two white beads burst out of the sunspots, and ``cme_at`` throws a shell of plasma at the camera. ``moon`` slides a black disc across."""
    col = _collection(scene, "sun")
    _sky(scene, "space", [], fps)
    mat, g = _material("sun_surface")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    t = g.value()
    _clock(t, 0.09, fps)
    grain = g.noise(co, 42.0, 6.0, 0.62, g.m("MULTIPLY", t, 3.0))
    cells = g.noise(co, 9.0, 5.0, 0.55, t)
    pores = g.new("ShaderNodeTexVoronoi")  # the real surface is bright granules with dark lanes between them
    pores.voronoi_dimensions = "4D"
    pores.feature = "DISTANCE_TO_EDGE"
    pores.inputs["Scale"].default_value = float(spec.get("granules", 120.0))
    cx, cy, cz = g.xyz(co)
    shove = g.m("MULTIPLY", g.m("SUBTRACT", g.noise(co, 60.0, 3.0, 0.5), 0.5), 0.05)  # straight cell walls read as cracked tile
    g.link(g.vec(g.m("ADD", cx, shove), g.m("SUBTRACT", cy, shove), g.m("ADD", cz, shove)), pores.inputs["Vector"])
    g.link(g.m("MULTIPLY", t, 2.0), pores.inputs["W"])
    granule = g.remap(pores.outputs["Distance"], 0.0, 0.35, smooth=True)
    heat = g.m("ADD", g.m("ADD", g.m("MULTIPLY", grain, 0.28), g.m("MULTIPLY", cells, 0.5)), g.m("MULTIPLY", granule, 0.13))
    colour = g.ramp(g.remap(heat, 0.34, 0.74), [(0.0, (0.6, 0.05, 0.0)), (0.4, (1.0, 0.2, 0.01)), (0.75, (1.0, 0.46, 0.05)), (1.0, (1.0, 0.8, 0.28))])
    p = g.v("NORMALIZE", co)
    spots = 1.0
    for lat, lon, wide in spec.get("spots", [[37, -128, 6], [20, -126, 3.5], [35, -100, 3.5], [10, -98, 5]]):  # longitude -90 faces a camera on -y
        away = g.m("ARCCOSINE", g.v("DOT_PRODUCT", p, _lat_lon(float(lat), float(lon))))
        rough = g.m("ADD", away, g.m("MULTIPLY", g.m("SUBTRACT", g.noise(co, 26.0, 4.0), 0.5), 0.09))
        spot = g.remap(rough, math.radians(float(wide)) * 0.55, math.radians(float(wide)), 0.03, 1.0, smooth=True)
        spots = g.m("MULTIPLY", spots, spot)
    limb = g.remap(g.m("POWER", g.new("ShaderNodeLayerWeight").outputs["Facing"], 1.8), 0.0, 1.0, 1.0, 0.42)
    bright = g.m("MULTIPLY", g.m("MULTIPLY", spots, limb), float(spec.get("brightness", 2.4)))
    surface = g.emit(colour, bright)
    flare_at = spec.get("flare_at")
    if flare_at is not None:
        power = g.value()
        _key(power, [(flare_at - 0.05, 0.0), (flare_at + 0.08, 1.0), (flare_at + 1.8, 0.75), (flare_at + 4.0, 0.2)], fps)
        beads = 0.0
        bead_places = spec.get("beads", [[29, -119], [25, -107]])  # beside the spots, as Carrington drew them: over a spot the glare turns grey
        for lat, lon in bead_places:
            away = g.m("ADD", g.m("ARCCOSINE", g.v("DOT_PRODUCT", p, _lat_lon(float(lat), float(lon)))), g.m("MULTIPLY", g.m("SUBTRACT", g.noise(co, 16.0, 4.0, 0.6), 0.5), 0.09))  # Carrington drew ragged patches, not discs
            beads = g.m("MAXIMUM", beads, g.remap(away, 0.0, math.radians(5.0), 1.0, 0.0, smooth=True))
        hot = g.emit((1.0, 0.97, 0.9), 7.0)
        surface = g.shader_mix(g.m("MULTIPLY", beads, power), surface, hot)
        for k, (lat, lon) in enumerate(bead_places):  # the glare round each one, so it reads as light and not as a white dot
            glare, s = _material(f"flare_glare_{k}", blend=True)
            r = s.v("LENGTH", s.new("ShaderNodeTexCoord").outputs["Object"])
            lit = s.value()
            _key(lit, [(flare_at - 0.05, 0.0), (flare_at + 0.08, 1.0), (flare_at + 0.5, 0.45), (flare_at + 1.8, 0.3), (flare_at + 4.0, 0.08)], fps)
            s.output(s.shader_mix(s.m("MULTIPLY", s.m("POWER", s.remap(r, 0.0, 1.0, 1.0, 0.0), 3.0), lit), s.clear(), s.emit((1.0, 0.96, 0.88), 4.0)))
            sprite = _mesh(f"flare_glare_{k}", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], glare, col)
            out = Vector(_lat_lon(float(lat), float(lon)))
            sprite.location = tuple(out * 1.01)
            sprite.rotation_mode = "QUATERNION"
            sprite.rotation_quaternion = out.to_track_quat("Z", "Y")
            sprite.scale = (float(spec.get("glare", 0.22)),) * 3
            sprite.visible_shadow = False
    g.output(surface)
    star = _sphere("sun", 1.0, (0.0, 0.0, 0.0), mat, col, seg=128)
    _halo(col, 2.3, (1.0, 0.34, 0.06), float(spec.get("corona", 1.3)), fps)
    loop, _ = _glow("prominence", (1.0, 0.3, 0.05), 3.2)
    rng = np.random.default_rng(int(spec.get("seed", 3)))
    for i in range(int(spec.get("loops", 10))):
        lat, lon = float(rng.uniform(-48, 48)), float(rng.uniform(-200, 20))
        a = Vector(_lat_lon(lat, lon))
        b = Vector(_lat_lon(lat + float(rng.uniform(-10, 10)), lon + float(rng.uniform(8, 18))))
        ob = _arc(f"prominence_{i}", a, b, float(rng.uniform(0.05, 0.2)), float(rng.uniform(0.006, 0.014)), loop, col)
        ob.parent = star
    star.rotation_euler = (0.0, 0.0, 0.0)
    cme_at = spec.get("cme_at")
    if cme_at is not None:
        cloud, density = _vapour("cme", (1.0, 0.56, 0.2), 1.0, scale=3.6, emit=3.4, soft=1.2)
        shell = _sphere("cme", 1.0, (0.1, -0.7, 0.2), cloud, col, seg=48)
        grow = float(spec.get("cme_speed", 11.0))
        for f in range(1, frames + 2, 2):
            t2 = (f - 1) / fps
            s = max(0.001, (t2 - cme_at) * grow) if t2 >= cme_at else 0.001
            shell.scale = (s, s, s)
            shell.keyframe_insert("scale", frame=f)
        _key(density, [(cme_at, 0.0), (cme_at + 0.12, 0.95), (cme_at + 1.4, 0.5), (cme_at + 3.2, 0.0)], fps)
    if spec.get("moon"):
        m = spec["moon"]
        black = _sphere("moon", float(m.get("radius", 1.02)), tuple(m["from"]), _solid("moon", (0.0, 0.0, 0.0), rough=1.0), col, seg=64)
        for t2, where in ((0.0, m["from"]), (frames / fps, m["to"])):
            black.location = where
            black.keyframe_insert("location", frame=1 + t2 * fps)
    return {"motion_blur": False, "clip": (0.02, 400.0)}


# ── curtains of light ─────────────────────────────────────────────────────────────────────────────────────────────────


def _curtain(col: bpy.types.Collection, index: int, y: float, half: float, low: float, high: float, seed: int, fps: float, power: float) -> None:
    rng = np.random.default_rng(seed + index)
    a, b, c = float(rng.uniform(0.0, 6.0)), float(rng.uniform(0.0, 6.0)), float(rng.uniform(0.6, 1.3))
    xs = np.linspace(-half, half, 260)
    ys = y + half * 0.18 * np.sin(xs / half * 3.0 * c + a) + half * 0.07 * np.sin(xs / half * 8.0 + b)
    n = len(xs)
    verts = [(float(x), float(v), low) for x, v in zip(xs, ys, strict=True)] + [(float(x), float(v), high) for x, v in zip(xs, ys, strict=True)]
    faces = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
    mat, g = _material(f"curtain_{index}", blend=True)
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    x, _y, z = g.xyz(co)
    u = g.m("DIVIDE", g.m("SUBTRACT", z, low), high - low)
    t = g.value()
    _clock(t, 1.0, fps)
    rays = g.noise(g.vec(g.m("DIVIDE", x, half / 42.0), g.m("MULTIPLY", t, 0.22 + 0.05 * index), float(index)), 1.0, 3.0, 0.5)
    sweep = g.noise(g.vec(g.m("DIVIDE", x, half / 3.2), g.m("MULTIPLY", t, 0.18), float(index) * 3.0), 1.0, 2.0, 0.5)
    stripes = g.m("MULTIPLY", g.remap(rays, 0.34, 0.74), g.remap(sweep, 0.3, 0.7, 0.15, 1.0))
    fade = g.m("MULTIPLY", g.remap(u, 0.0, 0.1, smooth=True), g.remap(u, 0.14, 1.0, 1.0, 0.0, smooth=True))
    tone = g.ramp(u, [(0.0, (0.2, 1.0, 0.55)), (0.4, (0.1, 0.95, 0.5)), (0.72, (0.5, 0.32, 0.95)), (1.0, (0.85, 0.2, 0.75))])
    g.output(g.shader_mix(g.m("MINIMUM", g.m("MULTIPLY", g.m("MULTIPLY", stripes, fade), 1.2), 1.0), g.clear(), g.emit(tone, power)))
    _mesh(f"curtain_{index}", verts, faces, mat, col).visible_shadow = False


def _cones(col: bpy.types.Collection, name: str, rng: np.random.Generator, n: int, xr: Sequence[float], yr: Sequence[float], height: Sequence[float], mat: bpy.types.Material, ground: Any = None, keep_clear: Sequence[float] | None = None) -> None:
    """A whole treeline as one mesh."""
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    seg = 6
    for _ in range(n):
        x, y, h = float(rng.uniform(*xr)), float(rng.uniform(*yr)), float(rng.uniform(*height))
        if keep_clear and keep_clear[0] < x < keep_clear[1]:
            continue
        z0 = float(ground(np.array([x]), np.array([y]))[0]) if ground else 0.0
        k = len(verts)
        verts += [(x, y, z0 + h)] + [(x + 0.24 * h * math.cos(2 * math.pi * j / seg), y + 0.24 * h * math.sin(2 * math.pi * j / seg), z0) for j in range(seg)]
        faces += [(k, k + 1 + j, k + 1 + (j + 1) % seg) for j in range(seg)]
    _mesh(name, verts, faces, mat, col)


def _build_aurora(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """Curtains of light over snow. ``cabin`` adds a miners' hut with a lit window; ``poles`` a telegraph line, its insulators throwing sparks at ``sparks``."""
    col = _collection(scene, "aurora")
    sky = _sky(scene, str(spec.get("sky", "night")), [], fps, sun_dir=(-0.3, 0.6, 0.45))
    rng = np.random.default_rng(int(spec.get("seed", 4)))

    def land(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        wave = 1.6 * np.sin(x / 34.0 + 0.5) + 1.1 * np.sin(y / 27.0 + x / 60.0)
        far = np.clip((y - 90.0) / 300.0, 0.0, 1.0)
        return wave + 60.0 * far ** 1.4 * (1.2 + np.sin(x / 90.0 + 1.0) * 0.5 + np.sin(x / 37.0) * 0.32)

    x, y = np.meshgrid(np.linspace(-700, 700, 240), np.linspace(-120, 620, 160), indexing="xy")
    snow, s = _material("aurora_snow")
    bsdf = s.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = tuple(spec.get("ground", (0.5, 0.56, 0.68))) + (1.0,)
    bsdf.inputs["Roughness"].default_value = 0.62
    s.output(_hazed(s.tree, s.new, s.link, bsdf.outputs[0], sky["horizon"], 900.0))
    _grid("aurora_snow", x, y, land(x, y), snow, col)
    tree = _solid("aurora_tree", (0.012, 0.018, 0.02), rough=0.9)
    _cones(col, "aurora_trees", rng, 900, (-400, 400), (-20, 180), (7.0, 17.0), tree, land, keep_clear=(float(spec["poles"].get("x", 6.0)) - 18.0, float(spec["poles"].get("x", 6.0)) + 18.0) if spec.get("poles") else None)
    power = float(spec.get("power", 3.6))
    for i in range(int(spec.get("curtains", 5))):
        _curtain(col, i, 300.0 + i * 70.0, 900.0, 130.0 + i * 12, 460.0 + i * 20, int(spec.get("seed", 4)), fps, power)
    glow = bpy.data.lights.new("aurora_light", "SUN")
    glow.color, glow.energy, glow.use_shadow = (0.25, 1.0, 0.55), float(spec.get("wash", 1.0)), False
    wash = bpy.data.objects.new("aurora_light", glow)
    col.objects.link(wash)
    wash.rotation_euler = (math.radians(70), 0.0, 0.0)
    if spec.get("cabin"):
        at = spec["cabin"]["at"]
        z0 = float(land(np.array([at[0]]), np.array([at[1]]))[0])
        wood = _solid("cabin", (0.09, 0.06, 0.04), rough=0.9)
        roof = _solid("roof", (0.3, 0.33, 0.4), rough=0.8)
        body = _cylinder("cabin", 3.4, 3.1, (at[0], at[1], z0 + 1.5), wood, col, seg=4, rot=(0.0, 0.0, math.radians(45)))
        body.scale = (1.3, 0.9, 1.0)
        top = _cylinder("roof", 4.6, 2.1, (at[0], at[1], z0 + 4.1), roof, col, seg=4, top=0.3, rot=(0.0, 0.0, math.radians(45)))
        top.scale = (1.3, 0.9, 1.0)
        lamp, _ = _glow("window", (1.0, 0.68, 0.28), 16.0)
        for dx in (-1.4, 1.4):
            _box_at(lamp, (0.9, 0.05, 1.0), (at[0] + dx, at[1] - 2.42, z0 + 1.7), col)
        _light(col, "POINT", (at[0], at[1] - 3.5, z0 + 1.4), (at[0], at[1], z0), 90.0, (1.0, 0.62, 0.3))
    if spec.get("poles"):
        p = spec["poles"]
        wood = _solid("pole", (0.03, 0.022, 0.018), rough=0.9)
        wire_mat = _solid("wire", (0.02, 0.02, 0.022), rough=0.6)
        spark, _ = _glow("spark", (0.72, 0.85, 1.0), 40.0)
        tops = []
        for i in range(int(p.get("count", 9))):
            y2 = float(p.get("start", -25.0)) + i * float(p.get("every", 26.0))
            x2 = float(p.get("x", 6.0))
            z0 = float(land(np.array([x2]), np.array([y2]))[0])
            _cylinder(f"pole_{i}", 0.19, 9.0, (x2, y2, z0 + 4.4), wood, col, seg=8)
            _cylinder(f"arm_{i}", 0.08, 2.4, (x2, y2, z0 + 8.3), wood, col, rot=(0.0, math.radians(90), 0.0), seg=6)
            tops.append(Vector((x2 + 1.0, y2, z0 + 8.45)))
        for i, (a, b) in enumerate(zip(tops, tops[1:], strict=False)):
            n = 18
            verts = []
            for k in range(n + 1):
                u = k / n
                q = a.lerp(b, u) + Vector((0.0, 0.0, -1.3 * 4.0 * u * (1 - u)))
                verts += [tuple(q + Vector((-0.024, 0.0, 0.0))), tuple(q + Vector((0.024, 0.0, 0.0)))]
            _mesh(f"wire_{i}", verts, [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(n)], wire_mat, col)
        times = [float(v) for v in spec.get("sparks", [])]
        for i, top2 in enumerate(tops):
            for k, when in enumerate(times):
                for j in range(9):
                    dot = _sphere(f"spark_{i}_{k}_{j}", 0.05, tuple(top2), spark, col, seg=6)
                    _pop_before(dot, when, fps)
                    heading = Vector(tuple(rng.normal(0.0, 1.0, 3))).normalized()
                    dot.scale = (1, 1, 1)
                    dot.keyframe_insert("scale", frame=1 + when * fps)
                    dot.location = tuple(top2)
                    dot.keyframe_insert("location", frame=1 + when * fps)
                    dot.location = tuple(top2 + heading * float(rng.uniform(1.2, 3.5)) + Vector((0.0, 0.0, -1.4)))
                    dot.scale = (0.2, 0.2, 0.2)
                    dot.keyframe_insert("location", frame=1 + (when + 0.42) * fps)
                    dot.keyframe_insert("scale", frame=1 + (when + 0.42) * fps)
                    dot.scale = (0.0001, 0.0001, 0.0001)
                    dot.keyframe_insert("scale", frame=2 + (when + 0.42) * fps)
    return {"motion_blur": True, "clip": (0.3, 4000.0)}


def _box_at(mat: bpy.types.Material, size: Sequence[float], at: Sequence[float], col: bpy.types.Collection) -> bpy.types.Object:
    x, y, z = size[0] / 2, size[1] / 2, size[2] / 2
    v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    ob = _mesh("part", v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat, col)
    ob.location = at
    return ob


# ── a telegraph key ───────────────────────────────────────────────────────────────────────────────────────────────────


def _arcing(col: bpy.types.Collection, a: Vector, b: Vector, times: Sequence[float], fps: float, seed: int, wide: float, name: str = "arc") -> None:
    """Lightning between two contacts, a new jagged path for each flicker."""
    mat, _ = _glow(name, (0.65, 0.8, 1.0), 60.0)
    rng = np.random.default_rng(seed)
    for k, when in enumerate(times):
        pts = [a.lerp(b, i / 10) + Vector(tuple(rng.normal(0.0, wide, 3))) * (0.0 if i in (0, 10) else 1.0) for i in range(11)]
        w = wide * 0.22
        verts, faces = [], []
        for i, p in enumerate(pts):
            verts += [tuple(p + Vector((-w, 0, 0))), tuple(p + Vector((w, 0, 0)))]
            if i:
                faces.append((2 * i - 2, 2 * i - 1, 2 * i + 1, 2 * i))
        ob = _mesh(f"{name}_{k}", verts, faces, mat, col)
        for t, hide in ((0.0, True), (when, False), (when + 0.08, True)):
            ob.hide_render = hide
            ob.keyframe_insert("hide_render", frame=max(1, 1 + t * fps))


def _flames(col: bpy.types.Collection, places: Sequence[Sequence[float]], size: float, base: float, fps: float, frames: int, face: Sequence[float] = (0.0, -3.0, 0.5)) -> None:
    """Tongues of fire: cards turned to the camera at *face*, each a rising noise cut to a flame's shape, so the outline licks and tears as fire does. A solid cone always reads as a cone."""
    mat, g = _material("flame", blend=True)
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    x, _y, z = g.xyz(co)
    s = g.m("MULTIPLY", g.new("ShaderNodeObjectInfo").outputs["Random"], 40.0)
    t = g.value()
    _clock(t, 1.0, fps)
    rise = g.m("ADD", g.m("SUBTRACT", g.m("MULTIPLY", z, 2.4), g.m("MULTIPLY", t, 3.4)), s)
    wander = g.noise(g.vec(g.m("ADD", g.m("MULTIPLY", x, 1.6), s), rise, s), 1.0, 4.0, 0.55)
    bend = g.m("MULTIPLY", g.m("SUBTRACT", wander, 0.5), g.m("MULTIPLY", z, 1.7))
    off = g.m("ABSOLUTE", g.m("ADD", x, bend))
    waist = g.m("MULTIPLY", g.m("MINIMUM", g.m("ADD", g.m("MULTIPLY", z, 14.0), 0.35), 1.0), g.m("POWER", g.m("MAXIMUM", g.m("SUBTRACT", 1.0, z), 0.0), 0.8))
    edge = g.m("SUBTRACT", g.m("MULTIPLY", waist, 0.55), off)
    tear = g.noise(g.vec(g.m("MULTIPLY", x, 5.0), g.m("SUBTRACT", g.m("MULTIPLY", z, 5.0), g.m("MULTIPLY", t, 5.5)), s), 1.0, 3.0, 0.6)
    body = g.m("SUBTRACT", g.remap(edge, 0.0, 0.2, smooth=True), g.m("MULTIPLY", g.remap(tear, 0.55, 0.8), g.m("MULTIPLY", z, 0.5)))
    rooted = g.m("MULTIPLY", g.m("MAXIMUM", body, 0.0), g.remap(z, 0.0, 0.07, smooth=True))  # cards must not show where they start
    alpha = g.m("MINIMUM", g.m("MULTIPLY", rooted, 1.4), 1.0)
    heat = g.m("MULTIPLY", alpha, g.remap(z, 0.0, 1.0, 0.8, 0.2))
    colour = g.ramp(heat, [(0.0, (0.55, 0.03, 0.0)), (0.3, (1.0, 0.14, 0.01)), (0.6, (1.0, 0.36, 0.02)), (0.85, (1.0, 0.62, 0.1)), (1.0, (1.0, 0.85, 0.4))])
    g.output(g.shader_mix(alpha, g.clear(), g.emit(colour, 2.2)))
    for i, at in enumerate(places):
        f = _mesh(f"flame_{i}", [(-1, 0, 0), (1, 0, 0), (1, 0, 1), (-1, 0, 1)], [(0, 1, 2, 3)], mat, col)
        f.location = at
        f.rotation_euler = (0.0, 0.0, math.atan2(face[0] - at[0], at[1] - face[1]))
        f.visible_shadow = False
        _pop_before(f, base + i * 0.05, fps)
        tall = 0.75 + 0.6 * abs(math.sin(i * 1.9 + 0.6))
        for k in range(1, frames + 2, 2):
            t2 = (k - 1) / fps
            if t2 >= base + i * 0.05:
                grow = min(1.0, (t2 - base - i * 0.05) / 0.35)
                h = size * grow * (1.0 + 0.07 * math.sin(t2 * 9.0 + i * 2.1))
                f.scale = (h * 1.5, 1.0, h * tall * 3.0)
                f.keyframe_insert("scale", frame=k)


def _build_telegraph(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """A Morse key at night. ``taps``: when the lever goes down; ``sparks``: when it arcs; ``fire``: a corner of paper tape burning; ``unplugged``: the battery lead lying loose."""
    col = _collection(scene, "telegraph")
    _sky(scene, "void", [], fps)
    desk, d = _material("desk")
    co = d.new("ShaderNodeTexCoord").outputs["Object"]
    x, y, z = d.xyz(co)
    grain = d.noise(d.vec(d.m("MULTIPLY", x, 1.2), d.m("MULTIPLY", y, 22.0), z), 1.0, 7.0, 0.6)
    bsdf = d.new("ShaderNodeBsdfPrincipled")
    d.link(d.mix(grain, (0.13, 0.06, 0.025), (0.3, 0.15, 0.07)), bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.42
    d.output(bsdf.outputs[0])
    _box_at(desk, (5.0, 4.0, 0.2), (0.0, 0.0, -0.1), col)
    brass = _solid("brass", (0.8, 0.56, 0.24), rough=0.26, metal=1.0)
    steel = _solid("contact", (0.6, 0.6, 0.62), rough=0.2, metal=1.0)
    black = _solid("knob", (0.015, 0.015, 0.02), rough=0.3)
    _box_at(_solid("base", (0.06, 0.04, 0.03), rough=0.4), (1.3, 0.56, 0.05), (0.0, 0.0, 0.025), col)
    for at in ((0.32, 0.0), (-0.42, 0.0)):
        _cylinder("post", 0.05, 0.16, (at[0], at[1], 0.13), brass, col, seg=20)
    pivot = _empty("lever_pivot", col, (0.1, 0.0, 0.24))
    pivot.rotation_mode = "XYZ"
    arm = _box_at(brass, (1.05, 0.08, 0.035), (-0.18, 0.0, 0.0), col)
    arm.parent = pivot
    cap = _cylinder("knob", 0.13, 0.06, (-0.62, 0.0, 0.09), black, col, seg=32)
    cap.parent = pivot
    stem = _cylinder("stem", 0.025, 0.1, (-0.62, 0.0, 0.03), brass, col, seg=12)
    stem.parent = pivot
    upper = _cylinder("upper_contact", 0.024, 0.03, (-0.42, 0.0, -0.031), steel, col, seg=12)
    upper.parent = pivot
    _cylinder("lower_contact", 0.03, 0.03, (-0.42, 0.0, 0.19), steel, col, seg=12)
    taps = [float(v) for v in spec.get("taps", [])]
    keys = [(0.0, 0.0)]
    for when in taps:
        keys += [(when - 0.02, 0.0), (when, 1.0), (when + 0.09, 1.0), (when + 0.13, 0.0)]
    for t, down in keys:
        pivot.rotation_euler = (0.0, math.radians(-3.4 * down), 0.0)
        pivot.keyframe_insert("rotation_euler", frame=max(1, 1 + t * fps))
    sparks = [float(v) for v in spec.get("sparks", [])]
    flicker = sorted({round(when + k * 0.05, 3) for when in sparks for k in range(5)})
    contact = Vector((-0.42, 0.0, 0.21))
    if flicker:
        _arcing(col, contact + Vector((0.0, 0.0, 0.0)), contact + Vector((0.0, 0.0, 0.04)), flicker, fps, 3, 0.012)
        ember, _ = _glow("spark_fly", (1.0, 0.72, 0.3), 42.0)
        rng = np.random.default_rng(5)
        for k, when in enumerate(sparks):
            for j in range(26):
                dot = _sphere(f"fly_{k}_{j}", 0.005, tuple(contact), ember, col, seg=6)
                _pop_before(dot, when, fps)
                dot.scale = (1, 1, 1)
                dot.keyframe_insert("scale", frame=1 + when * fps)
                heading = np.array([rng.normal(0.0, 1.0), rng.normal(0.0, 1.0) - 0.5, rng.uniform(0.3, 1.6)])
                speed = float(rng.uniform(0.7, 2.0))
                steps = 8
                dur = float(rng.uniform(0.3, 0.7))
                for s in range(steps + 1):
                    u = s / steps * dur
                    p = np.array(contact) + heading * speed * u + np.array([0.0, 0.0, -3.0 * u * u])
                    dot.location = (float(p[0]), float(p[1]), max(0.0, float(p[2])))
                    dot.keyframe_insert("location", frame=1 + (when + u) * fps)
                dot.scale = (0.0001, 0.0001, 0.0001)
                dot.keyframe_insert("scale", frame=2 + (when + dur) * fps)
    wire = _solid("wire", (0.05, 0.03, 0.02), rough=0.6)
    def cable(points: Sequence[Sequence[float]], name: str) -> None:
        pts = [Vector(p) for p in points]
        verts, faces = [], []
        for i, p in enumerate(pts):
            verts += [tuple(p + Vector((-0.012, -0.012, 0.0))), tuple(p + Vector((0.012, 0.012, 0.0))), tuple(p + Vector((0.0, 0.0, 0.016)))]
            if i:
                k = 3 * i
                faces += [(k - 3, k - 2, k + 1, k), (k - 2, k - 1, k + 2, k + 1), (k - 1, k - 3, k, k + 2)]
        _mesh(name, verts, faces, wire, col, smooth=True)
    cable([(0.32, 0.0, 0.2), (0.55, 0.16, 0.24), (0.9, 0.34, 0.12), (1.3, 0.5, 0.02)], "wire_a")
    jar_mat, j = _material("jar", dither=True)
    j.output(j.shader_mix(j.m("ADD", j.rim(1.6), 0.08), j.clear(), j.emit((0.72, 0.86, 0.92), 0.55)))
    _cylinder("jar", 0.32, 0.7, (1.6, 0.8, 0.35), jar_mat, col, seg=32)
    acid, _ = _glow("acid", (0.08, 0.26, 0.22), 0.5)
    _cylinder("acid", 0.28, 0.45, (1.6, 0.8, 0.26), acid, col, seg=32)
    _cylinder("zinc", 0.09, 0.82, (1.6, 0.8, 0.46), _solid("zinc", (0.42, 0.44, 0.46), rough=0.55, metal=1.0), col, seg=16)
    if spec.get("unplugged"):
        cable([(1.6, 0.8, 0.88), (1.25, 0.7, 0.62), (0.98, 0.38, 0.06), (0.74, 0.26, 0.012), (0.58, 0.32, 0.012)], "lead_loose")
    else:
        cable([(1.6, 0.8, 0.88), (1.4, 0.68, 0.6), (1.3, 0.5, 0.12)], "lead")
    if spec.get("fire"):
        paper = _solid("tape", (0.3, 0.26, 0.18), rough=0.8)
        _box_at(paper, (1.8, 0.1, 0.004), (-1.2, -0.5, 0.004), col)
        base = float(spec.get("fire_at", 0.0))
        camera = spec.get("camera") or [{}]
        _flames(col, [(-0.82 - i * 0.055 + 0.02 * math.sin(i * 2.7), -0.5 + 0.03 * math.cos(i * 4.1), 0.006) for i in range(10)], 0.085, base, fps, frames, face=camera[0].get("pos", (-1.6, -1.55, 0.55)))
        firelight = _light(col, "POINT", (-1.05, -0.62, 0.2), (0.0, 0.0, 0.0), 1.0, (1.0, 0.42, 0.12))
        for k in range(1, frames + 2, 2):
            t2 = (k - 1) / fps
            firelight.data.energy = 15.0 * min(1.0, max(0.0, t2 - base) / 0.3) * (0.8 + 0.2 * math.sin(t2 * 17.0) * math.sin(t2 * 7.3))
            firelight.data.keyframe_insert("energy", frame=k)
        spark, _ = _glow("fire_ember", (1.0, 0.45, 0.1), 16.0)
        _drift(col, "fire_embers", spark, (-1.05, -0.5, 0.45), (0.3, 0.15, 0.4), 90, 0.0035, (0.04, 0.0, 0.55), fps, frames / fps, 8)
    amount = float(spec.get("light", 420.0))
    _light(col, "SPOT", (-1.6, -1.6, 2.1), (-0.1, 0.0, 0.1), amount, (1.0, 0.72, 0.42), size=52.0)
    _light(col, "AREA", (2.2, 1.6, 1.2), (0.0, 0.0, 0.1), amount * 0.28, (0.45, 0.65, 1.0), size=1.6)
    return {"motion_blur": True, "clip": (0.02, 60.0)}


# ── down into the rock ────────────────────────────────────────────────────────────────────────────────────────────────


def _rock(g: _G, co: Any, heat_from: float) -> Any:
    """Rock in strata by depth (z is negative going down, in hectometres), warped so the layers wander, and cracked."""
    x, _y, z = g.xyz(co)
    warp = g.m("MULTIPLY", g.m("SUBTRACT", g.noise(g.vec(g.m("DIVIDE", x, 28.0), 0.0, g.m("DIVIDE", z, 40.0)), 1.0, 6.0, 0.6), 0.5), 7.0)
    depth = g.m("ADD", z, warp)
    level = g.remap(depth, 0.0, -125.0)
    tone = g.ramp(level, [(0.0, (0.36, 0.31, 0.27)), (0.08, (0.45, 0.38, 0.3)), (0.22, (0.3, 0.25, 0.25)), (0.4, (0.42, 0.28, 0.2)), (0.56, (0.2, 0.2, 0.24)), (0.74, (0.3, 0.17, 0.17)), (1.0, (0.16, 0.08, 0.08))])
    band = g.noise(g.vec(g.m("DIVIDE", x, 60.0), 0.0, g.m("DIVIDE", depth, 2.1)), 1.0, 5.0, 0.6)
    speck = g.noise(co, 6.0, 7.0, 0.65)
    colour = g.mix(g.remap(band, 0.3, 0.72), g.mix(g.remap(speck, 0.35, 0.68), tone, (0.5, 0.43, 0.36)), (0.09, 0.075, 0.075))
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.put(bsdf.inputs["Base Color"], colour)
    bsdf.inputs["Roughness"].default_value = 0.88
    g.link(g.bump(g.m("ADD", band, g.m("MULTIPLY", speck, 0.35)), 1.0, 0.6), bsdf.inputs["Normal"])
    hot = g.remap(depth, heat_from, heat_from - 26.0, smooth=True)
    return g.shader_mix(g.m("MULTIPLY", hot, g.remap(band, 0.3, 0.72, 0.62, 0.12)), bsdf.outputs[0], g.emit(g.ramp(g.remap(speck, 0.34, 0.7), [(0.0, (0.4, 0.03, 0.0)), (1.0, (1.0, 0.32, 0.04))]), g.m("MULTIPLY", hot, 2.0)))


def _build_strata(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """A cut through the crust, in hectometres, the surface at z 0. ``drill``: ``[[seconds, depth], ...]``. ``labels``: depths named on the wall. ``compare``: Everest and the ocean trench beside the hole."""
    col = _collection(scene, "strata")
    _sky(scene, str(spec.get("sky", "arctic")), [], fps, sun_dir=(0.2, -0.85, 0.5))
    half = float(spec.get("half", 90.0))
    deep = float(spec.get("floor", -165.0))
    mat, g = _material("rock_wall")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    g.output(_rock(g, co, float(spec.get("heat_from", -86.0))))
    _mesh("rock_wall", [(-half, 0, deep), (half, 0, deep), (half, 0, 0), (-half, 0, 0)], [(0, 1, 2, 3)], mat, col)
    snow = _solid("tundra", (0.72, 0.74, 0.8), rough=0.7)
    _box_at(snow, (half * 2, 40.0, 1.2), (0.0, 19.0, 0.4), col)
    hole_w = float(spec.get("hole", 0.5))
    bore_depth = float(spec.get("bore", -122.6))
    shaft, s = _material("shaft")
    bsdf = s.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.01, 0.009, 0.009, 1.0)
    s.output(bsdf.outputs[0])
    _mesh("shaft", [(-hole_w, -0.03, bore_depth), (hole_w, -0.03, bore_depth), (hole_w, -0.03, 0.2), (-hole_w, -0.03, 0.2)], [(0, 1, 2, 3)], shaft, col)
    steel = _solid("drill_steel", (0.5, 0.52, 0.56), rough=0.3, metal=1.0)
    if spec.get("drill"):
        times, depths = [float(a) for a, _ in spec["drill"]], [float(b) for _, b in spec["drill"]]
        rig = _empty("drill", col, (0.0, -0.05, depths[0]))
        pipe = _cylinder("pipe", hole_w * 0.42, 260.0, (0.0, 0.0, 130.0), steel, col, seg=12)
        pipe.parent = rig
        bit, b = _material("bit")
        p = b.new("ShaderNodeTexCoord").outputs["Object"]
        _x, _yy, zz = b.xyz(p)
        red = b.remap(zz, float(spec.get("bit_glow_from", 1.0)), 0.0, smooth=True)
        bb = b.new("ShaderNodeBsdfPrincipled")
        bb.inputs["Base Color"].default_value = (0.32, 0.3, 0.3, 1.0)
        bb.inputs["Metallic"].default_value = 1.0
        bb.inputs["Roughness"].default_value = 0.34
        hot_bit = b.value(float(spec.get("bit_heat", 0.0)))
        b.output(b.shader_mix(b.m("MULTIPLY", red, hot_bit), bb.outputs[0], b.emit((1.0, 0.26, 0.04), 7.0)))
        head = _cylinder("bit", hole_w * 0.86, 1.2, (0.0, 0.0, 0.6), bit, col, seg=18, top=hole_w * 0.5)
        head.parent = rig
        for f in range(1, frames + 2):
            rig.location = (0.0, -0.05, float(np.interp((f - 1) / fps, times, depths)))
            rig.keyframe_insert("location", frame=f)
    label_mat, _ = _glow("depth_label", (1.0, 0.96, 0.86), 3.0)
    tick_mat, _ = _glow("depth_tick", (1.0, 0.8, 0.5), 2.0)
    for lab in spec.get("labels", []):
        z = float(lab["z"])
        size = float(lab.get("size", 2.4))
        written = _text(f"label_{z}", str(lab["text"]), (float(lab.get("x", 2.5)), -0.1, z - size * 0.32), size, label_mat, col, rot=(math.radians(90), 0, 0), align=str(lab.get("align", "LEFT")), font="Anton-Regular.ttf")
        if lab.get("show_at") is not None:  # a camera that moves carries a label through the captions: bring it in once it has passed them
            _pop(written, float(lab["show_at"]), fps)
        if lab.get("line", True):
            w = float(lab.get("width", 2.0))
            _box_at(tick_mat, (w, 0.05, 0.1), (hole_w + w / 2 + 0.2, -0.08, z), col)
    if spec.get("missing"):  # where a layer should have been
        z = float(spec["missing"]["z"])
        dash, _ = _glow("missing_layer", (0.45, 0.8, 1.0), 4.0)
        for i in range(int(half // 4)):
            _box_at(dash, (2.4, 0.05, 0.26), (-half + 2.0 + i * 8.0, -0.08, z), col)
    if spec.get("water"):
        drop, _ = _glow("water_glint", (0.03, 0.42, 1.0), 3.2)
        rng = np.random.default_rng(3)
        z0, z1 = sorted(spec["water"])
        for i in range(int(spec.get("drops", 260))):
            ob = _sphere(f"drop_{i}", float(rng.uniform(0.05, 0.17)), (float(rng.uniform(-22, 22)), -0.12, float(rng.uniform(z0, z1))), drop, col, seg=8)
            speed = float(rng.uniform(0.7, 2.8))
            start = Vector(ob.location)
            ob.keyframe_insert("location", frame=1)
            ob.location = start + Vector((0.0, 0.0, -speed * frames / fps))
            ob.keyframe_insert("location", frame=1 + frames)
    if spec.get("bubbles"):
        gas, _ = _glow("hydrogen", (0.75, 0.92, 1.0), 9.0)
        rng = np.random.default_rng(9)
        z0, z1 = sorted(spec["bubbles"])
        for i in range(int(spec.get("bubble_count", 90))):
            ob = _sphere(f"gas_{i}", float(rng.uniform(0.05, 0.14)), (float(rng.uniform(-hole_w, hole_w)) * 0.8, -0.12, float(rng.uniform(z0, z1))), gas, col, seg=10)
            speed = float(rng.uniform(1.4, 4.5))
            start = Vector(ob.location)
            ob.keyframe_insert("location", frame=1)
            ob.location = start + Vector((float(rng.uniform(-0.1, 0.1)), 0.0, speed * frames / fps))
            ob.keyframe_insert("location", frame=1 + frames)
    if spec.get("fossils"):
        shell = _solid("fossil", (0.62, 0.56, 0.42), rough=0.7)
        edge, _ = _glow("fossil_edge", (0.95, 0.85, 0.6), 1.3)
        rng = np.random.default_rng(12)
        for i, (fx, fz, size) in enumerate(spec["fossils"]):  # a coiled plankton shell, each chamber a little bigger than the last
            chamber = 0.05 * size
            angle = float(rng.uniform(0, 6.3))
            for k in range(13):
                turn = angle + k * 0.72
                r = size * 0.1 * (1.0 + k * 0.28)
                ball = _sphere(f"foram_{i}_{k}", chamber * (1.0 + k * 0.17), (fx + r * math.cos(turn), -0.13, fz + r * math.sin(turn)), shell, col, seg=20)
                rim = _sphere(f"foram_rim_{i}_{k}", chamber * (1.0 + k * 0.17) * 0.32, (fx + r * math.cos(turn), -0.13 - chamber * (1.0 + k * 0.17) * 0.8, fz + r * math.sin(turn)), edge, col, seg=10)
                rim.parent = ball
    if spec.get("compare"):
        c = spec["compare"]
        mountain = _solid("everest", (0.55, 0.6, 0.72), rough=0.85)
        xm, h = float(c.get("everest_x", -25.0)), 88.5
        _mesh("everest", [(xm - 18.0, -0.2, -h), (xm + 18.0, -0.2, -h), (xm, -0.2, 0.0)], [(0, 2, 1)], mountain, col) if c.get("inverted", False) else _mesh("everest", [(xm - 18.0, -0.2, 0.0), (xm + 18.0, -0.2, 0.0), (xm, -0.2, -h)], [(0, 1, 2)], mountain, col)
        water, _ = _glow("trench", (0.04, 0.4, 0.75), 1.6)
        xw = float(c.get("trench_x", 25.0))
        _mesh("trench", [(xw - 8.0, -0.2, -109.2), (xw + 8.0, -0.2, -109.2), (xw + 16.0, -0.2, 0.0), (xw - 16.0, -0.2, 0.0)], [(0, 1, 2, 3)], water, col)
    if spec.get("moho"):
        z = float(spec["moho"])
        magma, m2 = _material("mantle")
        co3 = m2.new("ShaderNodeTexCoord").outputs["Object"]
        m2.output(m2.emit(m2.ramp(m2.remap(m2.noise(co3, 0.08, 7.0, 0.62), 0.3, 0.72), [(0.0, (0.25, 0.015, 0.0)), (0.55, (0.8, 0.09, 0.0)), (1.0, (1.0, 0.36, 0.02))]), 1.5))
        _box_at(magma, (half * 2, 0.02, 400.0), (0.0, -0.02, z - 200.0), col)
    _light(col, "AREA", (0.0, -60.0, float(spec.get("light_z", -40.0))), (0.0, 0.0, float(spec.get("light_z", -40.0))), float(spec.get("light", 9000.0)), (1.0, 0.9, 0.78), size=120.0)
    return {"motion_blur": True, "clip": (0.2, 3000.0)}


def _build_capsite(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """The top of the hole, in metres: a rusty plate bolted to concrete, ruins behind, snow blowing. ``derrick`` raises the drilling tower instead, in its working days."""
    col = _collection(scene, "capsite")
    sky = _sky(scene, str(spec.get("sky", "arctic")), [], fps)
    rng = np.random.default_rng(int(spec.get("seed", 2)))
    x, y = np.meshgrid(np.linspace(-90, 90, 220), np.linspace(-40, 260, 220), indexing="xy")
    z = 0.18 * _fbm(x / 8.0, y / 8.0, rng, 4) + np.clip((y - 60.0) / 240.0, 0.0, 1.0) * (10.0 + 8.0 * np.sin(x / 26.0))
    ground, g = _material("tundra")
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    patches = g.remap(g.noise(co, 0.42, 7.0, 0.62), 0.44, 0.58, smooth=True)
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.put(bsdf.inputs["Base Color"], g.mix(patches, (0.09, 0.08, 0.07), (0.72, 0.74, 0.8)))
    bsdf.inputs["Roughness"].default_value = 0.85
    g.link(g.bump(g.noise(co, 3.0, 7.0, 0.6), 0.7, 0.05), bsdf.inputs["Normal"])
    g.output(_hazed(g.tree, g.new, g.link, bsdf.outputs[0], sky["horizon"], 260.0))
    _grid("tundra", x, y, z, ground, col)
    made = {"motion_blur": True, "clip": (0.05, 2000.0)}
    concrete = _solid("concrete", (0.34, 0.34, 0.33), rough=0.9)
    if spec.get("derrick"):
        steel = _solid("derrick", (0.1, 0.11, 0.14), rough=0.5, metal=0.6)
        height, foot = 68.0, 13.0
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        levels = 12
        def beam(a: Vector, b: Vector, r: float, name: str) -> None:
            mid = (a + b) / 2
            ob = _cylinder(name, r, (b - a).length, tuple(mid), steel, col, seg=6)
            ob.rotation_mode = "QUATERNION"
            ob.rotation_quaternion = (b - a).normalized().to_track_quat("Z", "Y")
        def at(i: int, level: float) -> Vector:
            s = foot * (1.0 - 0.8 * level)
            return Vector((corners[i][0] * s, 40.0 + corners[i][1] * s, height * level))
        for i in range(4):
            beam(at(i, 0.0), at(i, 1.0), 0.35, f"leg_{i}")
            for k in range(levels):
                a0, a1 = k / levels, (k + 1) / levels
                j = (i + 1) % 4
                beam(at(i, a1), at(j, a1), 0.14, f"ring_{i}_{k}")
                beam(at(i, a0), at(j, a1), 0.1, f"brace_{i}_{k}")
        _box_at(concrete, (48.0, 42.0, 6.0), (0.0, 72.0, 3.0), col)
        lamp, _ = _glow("rig_lamp", (1.0, 0.86, 0.6), 34.0)
        for i in range(14):
            lv = rng.uniform(0.1, 0.95)
            _sphere(f"lamp_{i}", 0.42, tuple(at(int(rng.integers(0, 4)), float(lv))), lamp, col, seg=8)
    else:
        rust, r = _material("rust")
        co2 = r.new("ShaderNodeTexCoord").outputs["Object"]
        pits = r.noise(co2, 70.0, 8.0, 0.68)
        rb = r.new("ShaderNodeBsdfPrincipled")
        r.put(rb.inputs["Base Color"], r.ramp(pits, [(0.3, (0.02, 0.015, 0.012)), (0.5, (0.14, 0.055, 0.02)), (0.68, (0.3, 0.11, 0.035)), (1.0, (0.1, 0.07, 0.05))]))
        rb.inputs["Roughness"].default_value = 0.8
        r.link(r.bump(pits, 1.0, 0.004), rb.inputs["Normal"])
        r.output(rb.outputs[0])
        if spec.get("lamp"):  # dusk skies leave the plate in the dark
            _light(col, "SPOT", (-2.2, -3.0, 3.4), (0.0, 0.0, 0.3), float(spec["lamp"]), (1.0, 0.8, 0.58), size=34.0)
        _cylinder("pad", 1.5, 0.3, (0.0, 0.0, 0.12), concrete, col, seg=48)
        _cylinder("cap", 0.56, 0.12, (0.0, 0.0, 0.32), rust, col, seg=64)
        _cylinder("collar", 0.68, 0.06, (0.0, 0.0, 0.27), rust, col, seg=64)
        for i in range(16):
            a = 2 * math.pi * i / 16
            _cylinder(f"bolt_{i}", 0.026, 0.03, (0.5 * math.cos(a), 0.5 * math.sin(a), 0.395), rust, col, seg=6)
        _cylinder("weld", 0.28, 0.02, (0.0, 0.0, 0.385), rust, col, seg=40)
        for _ in range(9):  # the ruins of the site
            xx, yy = float(rng.uniform(-32, 34)), float(rng.uniform(26, 90))
            _box_at(concrete, (float(rng.uniform(4, 14)), float(rng.uniform(4, 12)), float(rng.uniform(1.5, 9))), (xx, yy, 2.0), col)
        for i in range(3):
            _cylinder(f"pipe_{i}", 0.05, float(rng.uniform(1, 3)), (float(rng.uniform(-3.5, 3.5)), float(rng.uniform(1.5, 5)), 0.06), rust, col, seg=8, rot=(0.0, math.radians(90), float(rng.uniform(0, 3))))
    flake, _ = _glow("snow", (0.9, 0.93, 1.0), 1.0)
    _drift(col, "snow", flake, (0.0, 4.0, 2.0), (16, 14, 6), int(spec.get("snow", 2400)), float(spec.get("flake", 0.02)), (6.0, 0.0, -1.1), fps, frames / fps, 6)
    return made


# ── bronze clockwork ──────────────────────────────────────────────────────────────────────────────────────────────────


def _bronze(name: str, patina: float, crust_colour: Rgb = (0.11, 0.34, 0.27)) -> bpy.types.Material:
    mat, g = _material(name)
    co = g.new("ShaderNodeTexCoord").outputs["Object"]
    wear = g.noise(co, 28.0, 7.0, 0.62)
    crust = g.remap(g.m("ADD", g.noise(co, 6.0, 6.0, 0.6), g.m("MULTIPLY", g.m("SUBTRACT", wear, 0.5), 0.5)), 0.68 - patina * 0.4, 0.78 - patina * 0.4, smooth=True)
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    g.put(bsdf.inputs["Base Color"], g.mix(crust, (0.82, 0.5, 0.2), crust_colour))
    g.put(bsdf.inputs["Metallic"], g.remap(crust, 0.0, 1.0, 1.0, 0.0))
    g.put(bsdf.inputs["Roughness"], g.remap(crust, 0.0, 1.0, 0.26, 0.9))
    g.link(g.bump(g.m("ADD", wear, g.m("MULTIPLY", crust, 1.4)), 0.9, 0.004), bsdf.inputs["Normal"])
    g.output(bsdf.outputs[0])
    return mat


def _xray(name: str) -> bpy.types.Material:
    mat, g = _material(name, dither=True)
    g.output(g.shader_mix(g.m("ADD", g.m("MULTIPLY", g.rim(1.2), 0.9), 0.06), g.clear(), g.emit((0.4, 0.92, 1.0), 3.0)))
    return mat


def _gear_mesh(name: str, teeth: int, module: float, thick: float, mat: bpy.types.Material, col: bpy.types.Collection, spokes: int) -> tuple[bpy.types.Object, float]:
    """A wheel with the triangular teeth of the real mechanism. Returns it with its pitch radius."""
    pitch = teeth * module / 2
    tip, root = pitch + module * 0.95, pitch - module * 1.05
    inner = max(pitch - module * 7.0, pitch * 0.7)
    outline, ring = [], []
    for k in range(teeth):
        step = 2 * math.pi / teeth
        centre = 2 * math.pi * k / teeth
        for frac, rad in ((-0.5, root), (-0.33, root), (-0.05, tip), (0.05, tip), (0.33, root)):
            a = centre + frac * step
            outline.append((rad * math.cos(a), rad * math.sin(a)))
            ring.append((inner * math.cos(a), inner * math.sin(a)))
    n = len(outline)
    h = thick / 2
    verts = [(x, y, h) for x, y in outline] + [(x, y, h) for x, y in ring] + [(x, y, -h) for x, y in outline] + [(x, y, -h) for x, y in ring]
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))                                # front
        faces.append((2 * n + j, 2 * n + i, 3 * n + i, 3 * n + j))        # back
        faces.append((2 * n + i, 2 * n + j, j, i))                        # teeth
        faces.append((n + i, n + j, 3 * n + j, 3 * n + i))                # inside
    wheel = _mesh(name, verts, faces, mat, col)
    hub = _cylinder(f"{name}_hub", max(pitch * 0.12, module * 3.0), thick * 1.5, (0.0, 0.0, 0.0), mat, col, seg=24)
    hub.parent = wheel
    for s in range(spokes):
        a = 2 * math.pi * s / spokes + 0.4
        r = (inner + pitch * 0.1) / 2
        b = _box_at(mat, (inner * 1.0, pitch * 0.1, thick * 0.9), (r * math.cos(a), r * math.sin(a), 0.0), col)
        b.rotation_euler = (0.0, 0.0, a)
        b.parent = wheel
    return wheel, pitch


def _build_gears(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """A train of meshing wheels. ``train``: ``[{"teeth": 223}, {"teeth": 48, "dir": 40, "z": 0.1}, ...]``, each meshing with the one before. ``look``: bronze, corroded or xray.
    ``explode``: spreads the layers apart. ``dial`` adds a front plate with Sun and Moon pointers."""
    col = _collection(scene, "gears")
    look = str(spec.get("look", "bronze"))
    _sky(scene, "void" if look == "xray" else "studio", [], fps)
    if look != "xray":
        cloth = _solid("cloth", (0.012, 0.012, 0.016), rough=0.9)
        cloth.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.0
        _box_at(cloth, (16.0, 16.0, 0.05), (0.0, 0.0, float(spec.get("table", -0.34))), col)
    mat = _xray("xray_gear") if look == "xray" else _bronze("bronze", 0.72 if look == "corroded" else float(spec.get("patina", 0.12)))
    module, thick = float(spec.get("module", 0.0116)), float(spec.get("thick", 0.09))
    speed = math.radians(float(spec.get("turn", 26.0)))  # of the first wheel, degrees a second
    train = spec.get("train") or [{"teeth": 223}]
    placed: list[dict[str, Any]] = []
    for i, w in enumerate(train):
        teeth = int(w["teeth"])
        ob, pitch = _gear_mesh(f"gear_{i}", teeth, module, thick, mat, col, int(w.get("spokes", 4 if teeth > 60 else 0)))
        if not placed:
            x, y, z, omega, theta = 0.0, 0.0, float(w.get("z", 0.0)), speed, 0.0
        else:
            last = placed[int(w.get("on", i - 1))]
            direction = math.radians(float(w.get("dir", 30.0)))
            dist = last["pitch"] + pitch
            x, y, z = last["x"] + dist * math.cos(direction), last["y"] + dist * math.sin(direction), last["z"] + float(w.get("z", 0.0))
            omega = -last["omega"] * last["teeth"] / teeth
            step_a, step_b = 2 * math.pi / last["teeth"], 2 * math.pi / teeth
            pa = ((direction - last["theta"]) / step_a) % 1.0
            theta = direction + math.pi - step_b * (0.5 - pa)
        ob.location = (x, y, z)
        ob.rotation_mode = "XYZ"
        _rate(ob, "rotation_euler", 2, theta, omega, fps)
        placed.append({"x": x, "y": y, "z": z, "omega": omega, "theta": theta, "pitch": pitch, "teeth": teeth, "ob": ob})
    if spec.get("explode"):
        at, dur, gap = float(spec["explode"].get("at", 0.5)), float(spec["explode"].get("dur", 1.4)), float(spec["explode"].get("gap", 0.34))
        for i, p in enumerate(placed):
            ob = p["ob"]
            for f in range(1, frames + 2):
                t = (f - 1) / fps
                u = _smooth((t - at) / dur)
                ob.location = (p["x"], p["y"], p["z"] + (i - (len(placed) - 1) / 2) * gap * u)
                ob.keyframe_insert("location", frame=f)
    if spec.get("dial"):
        d = spec["dial"]
        z = float(d.get("z", 0.26))
        plate = _bronze("plate", float(d.get("patina", 0.3)))
        _cylinder("dial", 1.22, 0.03, (0.0, 0.0, z), plate, col, seg=96)
        tick, _ = _glow("dial_tick", (1.0, 0.82, 0.5), 2.6)
        for i in range(120):
            a = 2 * math.pi * i / 120
            b = _box_at(tick, (0.05 if i % 10 else 0.11, 0.008, 0.01), (1.09 * math.cos(a), 1.09 * math.sin(a), z + 0.02), col)
            b.rotation_euler = (0.0, 0.0, a)
        gold = _solid("gold", (1.0, 0.72, 0.28), rough=0.2, metal=1.0)
        hands = [("sun", 0.95, float(d.get("sun_rate", 28.0)), gold, 0.075), ("moon", 0.7, float(d.get("moon_rate", 375.0 / 2.0)), _solid("silver", (0.72, 0.74, 0.8), rough=0.3, metal=1.0), 0.06)]
        for name, length, rate, m, size in hands:
            root = _empty(f"{name}_hand", col, (0.0, 0.0, z + 0.04))
            root.rotation_mode = "XYZ"
            arm = _box_at(m, (length, 0.016, 0.012), (length / 2, 0.0, 0.0), col)
            arm.parent = root
            ball = _sphere(f"{name}_ball", size, (length, 0.0, 0.016), m, col, seg=24)
            ball.parent = root
            _rate(root, "rotation_euler", 2, 0.5, math.radians(rate), fps)
    if spec.get("crank"):
        rigid = _bronze("crank", 0.2)
        root = _empty("crank", col, (1.42, 0.0, 0.0))
        root.rotation_mode = "XYZ"
        _cylinder("crank_shaft", 0.04, 0.5, (0.0, 0.0, 0.0), rigid, col, seg=16, rot=(0.0, math.radians(90), 0.0)).parent = root
        _box_at(rigid, (0.04, 0.32, 0.06), (0.26, 0.15, 0.0), col).parent = root
        _cylinder("crank_knob", 0.05, 0.18, (0.32, 0.3, 0.0), rigid, col, seg=16, rot=(0.0, math.radians(90), 0.0)).parent = root
        _rate(root, "rotation_euler", 0, 0.0, math.radians(float(spec.get("crank_rate", 200.0))), fps)
    if look != "xray":
        mote, _ = _glow("mote", (1.0, 0.86, 0.6), 2.2)
        _drift(col, "motes", mote, (0.0, 0.0, 1.2), (2.4, 2.4, 1.2), int(spec.get("motes", 90)), 0.0028, (0.05, 0.0, 0.02), fps, frames / fps, 5)
    power = float(spec.get("light", 500.0))
    if look != "xray":
        _light(col, "SPOT", (-2.2, -1.6, 4.2), (0.1, 0.0, 0.0), power, (1.0, 0.76, 0.5), size=44.0)
        _light(col, "AREA", (2.6, 2.0, 1.6), (0.0, 0.0, 0.0), power * 0.5, (0.36, 0.66, 1.0), size=2.2)
    return {"motion_blur": True, "clip": (0.02, 60.0)}


def _lumpy(name: str, radius: float, at: Sequence[float], mat: bpy.types.Material, col: bpy.types.Collection, seed: int) -> bpy.types.Object:
    """A corroded lump: a sphere pushed in and out at several sizes."""
    rng = np.random.default_rng(seed)
    ob = _sphere(name, radius, at, mat, col, seg=96)
    co = np.empty(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get("co", co)
    p = co.reshape(-1, 3) / radius
    bump = np.zeros(len(p))
    amp, freq = 0.16, 2.2
    for _ in range(5):
        for _k in range(5):
            d = rng.normal(0.0, 1.0, 3)
            d = d / np.linalg.norm(d)
            bump += amp / 5 * np.sin(freq * (p @ d) + float(rng.uniform(0, 6.3)))
        amp *= 0.6
        freq *= 2.1
    ob.data.vertices.foreach_set("co", (p * (radius * (1.0 + bump))[:, None]).ravel())
    ob.data.update()
    return ob


def _build_seabed(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    """The sea floor, in metres: sand, amphorae, the ribs of a wreck, a bronze lump. Shafts of light come down through blue water. ``crack_at`` splits the lump and shows a gear."""
    col = _collection(scene, "seabed")
    sky = _sky(scene, "deep_blue", [], fps)
    haze = float(spec.get("haze", 26.0))
    rng = np.random.default_rng(int(spec.get("seed", 3)))
    x, y = np.meshgrid(np.linspace(-46, 46, 260), np.linspace(-22, 80, 260), indexing="xy")
    z = 0.32 * _fbm(x / 7.0, y / 7.0, rng, 4)
    sand, g = _material("sand")
    p = g.new("ShaderNodeNewGeometry").outputs["Position"]
    t = g.value()
    _clock(t, 0.4, fps)
    v = g.new("ShaderNodeTexVoronoi")
    v.feature = "DISTANCE_TO_EDGE"
    bend = g.m("MULTIPLY", g.noise(p, 0.5, 3.0, 0.5), 3.2)
    g.link(g.vec(g.m("ADD", g.xyz(p)[0], bend), g.m("ADD", g.xyz(p)[1], bend), t), v.inputs["Vector"])
    v.inputs["Scale"].default_value = 0.7
    caustic = g.remap(v.outputs["Distance"], 0.0, 0.07, 1.0, 0.0, smooth=True)
    bsdf = g.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.42, 0.42, 0.34, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.95
    ripple = g.noise(g.vec(g.xyz(p)[0], g.m("MULTIPLY", g.xyz(p)[1], 5.0), 0.0), 1.2, 4.0, 0.55)
    g.link(g.bump(ripple, 0.35, 0.08), bsdf.inputs["Normal"])
    lit = g.new("ShaderNodeAddShader")
    g.link(bsdf.outputs[0], lit.inputs[0])
    g.link(g.emit((0.3, 0.75, 0.85), g.m("MULTIPLY", caustic, 0.1)), lit.inputs[1])
    g.output(_hazed(g.tree, g.new, g.link, lit.outputs[0], sky["horizon"], haze))
    _grid("sand", x, y, z, sand, col)
    clay = _solid("amphora", (0.33, 0.17, 0.08), rough=0.92)
    def lathe(name: str, profile: Sequence[tuple[float, float]], at: Sequence[float], rot: Sequence[float], mat: bpy.types.Material) -> bpy.types.Object:
        seg = 28
        verts = [(r * math.cos(2 * math.pi * j / seg), r * math.sin(2 * math.pi * j / seg), h) for r, h in profile for j in range(seg)]
        n = len(profile)
        faces = [(i * seg + j, i * seg + (j + 1) % seg, (i + 1) * seg + (j + 1) % seg, (i + 1) * seg + j) for i in range(n - 1) for j in range(seg)]
        ob = _mesh(name, verts, faces, mat, col, smooth=True)
        ob.location, ob.rotation_euler = at, rot
        return ob
    jar = [(0.02, 0.0), (0.1, 0.05), (0.26, 0.3), (0.3, 0.6), (0.24, 0.95), (0.1, 1.15), (0.07, 1.42), (0.12, 1.5)]
    for i in range(int(spec.get("amphorae", 16))):
        lathe(f"amphora_{i}", jar, (float(rng.uniform(-6, 7)), float(rng.uniform(0, 14)), 0.16), (float(rng.uniform(1.0, 1.7)), float(rng.uniform(-0.4, 0.4)), float(rng.uniform(0, 6))), clay)
    wood = _solid("rib", (0.05, 0.04, 0.03), rough=0.95)
    for i in range(int(spec.get("ribs", 12))):
        yy = 7.0 + i * 1.3
        pts = 14
        for side in (-1, 1):
            verts = []
            for k in range(pts + 1):
                u = k / pts
                xx = side * (2.2 + 1.8 * math.sin(u * 1.45))
                zz = -0.2 + 3.6 * u
                verts += [(xx - 0.12, yy - 0.11, zz), (xx + 0.12, yy - 0.11, zz), (xx + 0.12, yy + 0.11, zz), (xx - 0.12, yy + 0.11, zz)]
            faces = [(4 * k + a, 4 * k + (a + 1) % 4, 4 * (k + 1) + (a + 1) % 4, 4 * (k + 1) + a) for k in range(pts) for a in range(4)]
            _mesh(f"rib_{i}_{side}", verts, faces, wood, col)
    beam, b = _material("light_shaft", blend=True)
    co = b.new("ShaderNodeTexCoord").outputs["Object"]
    zz = b.xyz(co)[2]
    b.output(b.shader_mix(b.m("MULTIPLY", 0.07, b.remap(zz, -1.0, 1.0, 0.1, 1.0)), b.clear(), b.emit((0.5, 0.85, 1.0), 1.0)))
    for i in range(int(spec.get("shafts", 9))):
        lean = float(rng.uniform(-0.14, 0.14))
        _cylinder(f"shaft_{i}", float(rng.uniform(0.4, 1.1)), 22.0, (float(rng.uniform(-8, 8)), float(rng.uniform(2, 20)), 11.0), beam, col, seg=10, rot=(lean, lean * 0.6, 0.0), top=float(rng.uniform(1.6, 3.2))).visible_shadow = False
    mote, _ = _glow("mote", (0.75, 0.95, 1.0), 1.4)
    _drift(col, "plankton", mote, (0.0, 2.0, 2.0), (9, 10, 4), int(spec.get("motes", 1600)), 0.0065, (0.1, 0.1, 0.05), fps, frames / fps, 8)
    if spec.get("lump"):
        where = tuple(spec["lump"]["at"])
        crust = _bronze("lump", 0.9, (0.1, 0.14, 0.08))
        rock = _lumpy("lump", 0.42, where, crust, col, 1)
        rock.scale = (1.2, 0.8, 0.7)
        if spec["lump"].get("crack_at") is not None:
            at = float(spec["lump"]["crack_at"])
            other = _lumpy("lump_b", 0.42, where, crust, col, 2)
            other.scale = (1.2, 0.8, 0.7)
            for ob, dx in ((rock, -1.0), (other, 1.0)):
                ob.keyframe_insert("location", frame=max(1, 1 + at * fps))
                ob.location = (where[0] + dx * 0.5, where[1], where[2])
                ob.rotation_euler = (0.0, dx * 0.5, 0.0)
                ob.keyframe_insert("location", frame=1 + (at + 0.9) * fps)
                ob.keyframe_insert("rotation_euler", frame=1 + (at + 0.9) * fps)
            wheel, _p = _gear_mesh("found_gear", 60, 0.01, 0.05, _bronze("gear", 0.5), col, 0)
            wheel.location, wheel.rotation_euler = where, (math.radians(70), 0.0, 0.0)
    return {"motion_blur": False, "clip": (0.03, 800.0)}


BUILDERS: dict[str, Any] = {"sea": _build_sea, "globe": _build_globe, "barograph": _build_barograph, "sun": _build_sun, "aurora": _build_aurora, "telegraph": _build_telegraph,
                            "strata": _build_strata, "capsite": _build_capsite, "gears": _build_gears, "seabed": _build_seabed}

__all__ = ["BUILDERS"]
