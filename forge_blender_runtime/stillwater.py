"""Night water (bpy): a pond that mirrors the moon and the stars, and rings that run over it.

The rings are not painted. Every ring is a wave with a centre, a start and a speed; their slopes are added up at each point, the
line of sight is mirrored at that slope, and the moon is drawn where the mirrored line meets it. So the moon breaks into pieces
when something touches the water, and comes back together by itself as the rings die away.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

SPEED, LENGTH, FADE = 0.34, 0.085, 1.9  # a ring: metres a second, metres from crest to crest, seconds until it has sunk to a third
MOON = (1.0, 0.79, 0.44)


class Num:
    """A number inside a shader: ordinary sums on it make the nodes."""

    def __init__(self, nt: Any, socket: Any) -> None:
        self.nt, self.socket = nt, socket

    def _op(self, kind: str, *others: Any, clamp: bool = False) -> Num:
        node = self.nt.nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = kind, clamp
        for i, v in enumerate((self, *others)):
            if isinstance(v, Num):
                self.nt.links.new(v.socket, node.inputs[i])
            else:
                node.inputs[i].default_value = float(v)
        return Num(self.nt, node.outputs[0])

    def __add__(self, o: Any) -> Num:
        return self._op("ADD", o)

    def __sub__(self, o: Any) -> Num:
        return self._op("SUBTRACT", o)

    def __mul__(self, o: Any) -> Num:
        return self._op("MULTIPLY", o)

    def __truediv__(self, o: Any) -> Num:
        return self._op("DIVIDE", o)

    def do(self, kind: str, *others: Any) -> Num:
        return self._op(kind, *others)

    def step(self, low: float, high: float) -> Num:
        """0 at *low*, 1 at *high*, smooth between them. *low* may be the larger one."""
        u = ((self - low) / (high - low))._op("ADD", 0.0, clamp=True)
        return u * u * (u * -2.0 + 3.0)


def _xyz(nt: Any, socket: Any) -> tuple[Num, Num, Num]:
    node = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(socket, node.inputs[0])
    return Num(nt, node.outputs[0]), Num(nt, node.outputs[1]), Num(nt, node.outputs[2])


def _join(nt: Any, x: Any, y: Any, z: Any) -> Any:
    node = nt.nodes.new("ShaderNodeCombineXYZ")
    for i, v in enumerate((x, y, z)):
        if isinstance(v, Num):
            nt.links.new(v.socket, node.inputs[i])
        else:
            node.inputs[i].default_value = float(v)
    return node.outputs[0]


def _vec(nt: Any, kind: str, a: Any, b: Any = None, value: bool = False) -> Any:
    node = nt.nodes.new("ShaderNodeVectorMath")
    node.operation = kind
    nt.links.new(a, node.inputs[0])
    if b is not None:
        if isinstance(b, (tuple, list)):
            node.inputs[1].default_value = b
        else:
            nt.links.new(b, node.inputs[1])
    return node.outputs["Value"] if value else node.outputs[0]


def _value(nt: Any, name: str, v: float = 0.0) -> Any:
    node = nt.nodes.new("ShaderNodeValue")
    node.name = name
    node.outputs[0].default_value = v
    return node


def _noise(nt: Any, vector: Any, scale: float, detail: float = 3.0) -> Num:
    node = nt.nodes.new("ShaderNodeTexNoise")
    node.inputs["Scale"].default_value, node.inputs["Detail"].default_value = scale, detail
    nt.links.new(vector, node.inputs["Vector"])
    return Num(nt, node.outputs[0])


def _stars(nt: Any, way: Any) -> Num:
    """How bright the sky's stars are in a direction: two sizes of them, each with its own brightness."""
    total: Num | None = None
    for scale, size, power in ((34.0, 0.060, 1.5), (80.0, 0.085, 0.55)):
        cells = nt.nodes.new("ShaderNodeTexVoronoi")
        cells.inputs["Scale"].default_value = scale
        nt.links.new(way, cells.inputs["Vector"])
        tone = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(cells.outputs["Color"], tone.inputs[0])
        own = Num(nt, tone.outputs[0]).do("POWER", 3.0)
        star = Num(nt, cells.outputs["Distance"]).step(size, size * 0.25) * own * power
        total = star if total is None else total + star
    assert total is not None
    return total


def _moon(nt: Any, way: Any, tag: str) -> tuple[Num, Num]:
    """``(its face, its glow)`` in a direction. Where it stands and how large it looks are the nodes ``<tag>_m/_u/_v/_size``, which `hang` sets."""
    axes = []
    for k in "muv":
        node = nt.nodes.new("ShaderNodeCombineXYZ")
        node.name = f"{tag}_{k}"
        axes.append(node.outputs[0])
    size = Num(nt, _value(nt, f"{tag}_size", 0.09).outputs[0])
    along = Num(nt, _vec(nt, "DOT_PRODUCT", way, axes[0], True)).do("MINIMUM", 1.0)
    off = along.do("MAXIMUM", -1.0).do("ARCCOSINE") / size
    u, v = (Num(nt, _vec(nt, "DOT_PRODUCT", way, a, True)) / size for a in axes[1:])
    seas = _noise(nt, _join(nt, u * 1.0, v * 1.0, 4.7), 1.15, 2.5).step(0.50, 0.66) * 0.34  # the grey seas
    dish = _noise(nt, _join(nt, u * 1.0, v * 1.0, 1.3), 4.5, 1.0).step(0.60, 0.72) * 0.12
    face = off.step(1.03, 0.95) * ((seas + dish) * -1.0 + 1.0) * (off * off * -0.16 + 1.0)
    past = (off - 0.8).do("MAXIMUM", 0.0)
    glow = ((past * -1.1).do("EXPONENT") * 0.15 + (past * -0.30).do("EXPONENT") * 0.022) * off.step(0.90, 1.06)
    return face, glow


def _paint(nt: Any, amount: Num, rgb: Sequence[float]) -> Any:
    node = nt.nodes.new("ShaderNodeVectorMath")
    node.operation = "SCALE"
    node.inputs[0].default_value = tuple(rgb)
    nt.links.new(amount.socket, node.inputs["Scale"])
    return node.outputs[0]


def _sum(nt: Any, *parts: Any) -> Any:
    out = parts[0]
    for p in parts[1:]:
        out = _vec(nt, "ADD", out, p)
    return out


def night_sky(scene: bpy.types.Scene, ambient: float = 0.055, moon: bool = False, glow: float = 1.0) -> None:
    """A clear night that is never black: deep blue overhead, paler behind the trees, a band of small stars across it.
    ``glow``: how blue it is; a storybook night is 1, a real one is less."""
    world = bpy.data.worlds.new("night")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    way = _vec(nt, "NORMALIZE", nt.nodes.new("ShaderNodeTexCoord").outputs["Generated"])
    _x, _y, z = _xyz(nt, way)
    low = (z.do("ABSOLUTE") * -3.2).do("EXPONENT")
    across = Num(nt, _vec(nt, "DOT_PRODUCT", way, (0.50, 0.62, -0.60), True))
    river = (across * across * -22.0).do("EXPONENT") * _noise(nt, way, 5.0, 6.0).step(0.34, 0.74)
    stars = _stars(nt, way) * (river * 1.6 + 0.9) * z.step(0.02, 0.16)
    parts = [_paint(nt, low * glow, (0.014, 0.044, 0.105)), _paint(nt, (low * -1.0 + 1.0) * glow, (0.0030, 0.0075, 0.0300)), _paint(nt, river, (0.016, 0.026, 0.055)), _paint(nt, stars, (0.95, 0.98, 1.10))]
    if moon:
        face, halo = _moon(nt, way, "sky")
        parts += [_paint(nt, face * 0.68, MOON), _paint(nt, halo * 0.8, (0.70, 0.76, 0.85))]
    seen, lit, mix, ray, out = (nt.nodes.new(f"ShaderNode{k}") for k in ("Background", "Background", "MixShader", "LightPath", "OutputWorld"))
    nt.links.new(_sum(nt, *parts), seen.inputs["Color"])
    lit.inputs["Color"].default_value, lit.inputs["Strength"].default_value = (0.30, 0.52, 1.0, 1), ambient
    nt.links.new(ray.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(lit.outputs[0], mix.inputs[1])
    nt.links.new(seen.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])


def water(col: bpy.types.Collection, centre: tuple[float, float], reach: float, level: float, rings: Sequence[tuple[float, float, float, float]] = ()) -> bpy.types.Object:
    """The surface. ``rings``: ``(x, y, the second it starts, how strong)``; 0.35 is a wing tip, 1 is somebody falling in."""
    mat = bpy.data.materials.new("stillwater")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    where = nt.nodes.new("ShaderNodeNewGeometry")
    x, y, _z = _xyz(nt, where.outputs["Position"])
    now = Num(nt, _value(nt, "now").outputs[0])
    stir = Num(nt, _value(nt, "stir", 0.01).outputs[0])
    flow = _join(nt, x, y, now * 0.16)
    sx = ((_noise(nt, flow, 7.0, 1.5) - 0.5) + (_noise(nt, flow, 19.0, 1.0) - 0.5) * 0.7) * stir
    shifted = _vec(nt, "ADD", flow, (7.3, 2.9, 5.1))
    sy = ((_noise(nt, shifted, 7.0, 1.5) - 0.5) + (_noise(nt, shifted, 19.0, 1.0) - 0.5) * 0.7) * stir
    for cx, cy, born, strong in rings:
        dx, dy = x - cx, y - cy
        r = (dx * dx + dy * dy + 1e-5).do("SQRT")
        age = (now - born).do("MAXIMUM", 0.0)
        behind = r - age * SPEED
        train = (behind + LENGTH * 1.3) / (LENGTH * 2.1)  # three or four crests run together
        slope = (behind * (2 * math.pi / LENGTH)).do("COSINE") * (train * train * -1.0).do("EXPONENT") * (age * (-1.0 / FADE)).do("EXPONENT") * age.step(0.0, 0.10) / (r * 1.3 + 0.75) * (0.30 * strong)
        sx, sy = sx + slope * dx / r, sy + slope * dy / r
    normal = _vec(nt, "NORMALIZE", _join(nt, sx * -1.0, sy * -1.0, 1.0))
    eye = where.outputs["Incoming"]
    facing = Num(nt, _vec(nt, "DOT_PRODUCT", eye, normal, True))
    grow = nt.nodes.new("ShaderNodeVectorMath")
    grow.operation = "SCALE"
    nt.links.new(normal, grow.inputs[0])
    nt.links.new((facing * 2.0).socket, grow.inputs["Scale"])
    way = _vec(nt, "SUBTRACT", grow.outputs[0], eye)
    _a, _b, up = _xyz(nt, way)
    face, glow = _moon(nt, way, "pond")
    sky = _sum(nt, _paint(nt, face * 0.64, MOON), _paint(nt, glow * 0.75, (0.66, 0.72, 0.80)), _paint(nt, _stars(nt, way) * up.step(0.16, 0.34) * 0.75, (0.9, 0.95, 1.1)),
               _paint(nt, up.step(0.05, 0.5), (0.0008, 0.0035, 0.0120)))
    nt.links.new(sky, b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    b.inputs["Base Color"].default_value, b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = (0.30, 0.42, 0.60, 1), 1.0, 0.02
    nt.links.new(normal, b.inputs["Normal"])
    n = 96
    ring = [(centre[0] + reach * math.cos(2 * math.pi * k / n), centre[1] + reach * math.sin(2 * math.pi * k / n), level) for k in range(n)]
    mesh = bpy.data.meshes.new("stillwater")
    mesh.from_pydata(ring, [], [tuple(range(n))])
    mesh.materials.append(mat)
    o = bpy.data.objects.new("stillwater", mesh)
    o.visible_shadow = False
    col.objects.link(o)
    return o


def mirror(col: bpy.types.Collection, centre: tuple[float, float], reach: float, level: float) -> bpy.types.Object:
    """A true mirror image of what stands at the water, which Eevee bends by the rings."""
    data = bpy.data.lightprobes.new("mirror", "PLANE")
    o = bpy.data.objects.new("mirror", data)
    o.location, o.scale = (*centre, level + 0.001), (reach, reach, 1)
    col.objects.link(o)
    return o


def _axes(way: Vector, top: Vector) -> tuple[Vector, Vector, Vector]:
    u = way.cross(top).normalized()
    return way, u, u.cross(way).normalized()


def hang(nt: Any, tag: str, way: Vector, size: float, frame: int | None = None, top: Sequence[float] = (0, 0, 1)) -> None:
    """Put a moon in a direction, *size* radians from its middle to its edge; with *frame*, as a key."""
    for k, v in zip("muv", _axes(way.normalized(), Vector(top)), strict=True):
        node = nt.nodes[f"{tag}_{k}"]
        for i in range(3):
            node.inputs[i].default_value = v[i]
            if frame is not None:
                node.inputs[i].keyframe_insert("default_value", frame=frame)
    out = nt.nodes[f"{tag}_size"].outputs[0]
    out.default_value = size
    if frame is not None:
        out.keyframe_insert("default_value", frame=frame)


def run(surface: bpy.types.Object, frames: int, fps: float, cam: Callable[[float], dict[str, Any]], spot: Callable[[float], Sequence[float]], degrees: float,
        stir: Callable[[float], float], top: Sequence[float] = (0, 0, 1)) -> None:
    """Write every frame: the clock, how restless the water is, and the moon so that its mirror image lies at ``spot(t)`` for this camera."""
    nt = surface.data.materials[0].node_tree
    level = surface.data.vertices[0].co.z
    now, rest = nt.nodes["now"].outputs[0], nt.nodes["stir"].outputs[0]
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        now.default_value, rest.default_value = t, float(stir(t))
        now.keyframe_insert("default_value", frame=f)
        rest.keyframe_insert("default_value", frame=f)
        p = spot(t)
        d = (Vector((p[0], p[1], level)) - Vector(cam(t)["pos"])).normalized()
        hang(nt, "pond", Vector((d.x, d.y, -d.z)), math.radians(degrees), f, top)


def whole(rings: Sequence[tuple[float, float, float, float]], spot: Sequence[float], t: float) -> float:
    """How unbroken the moon is at *t*, 0 to 1: what its light on somebody's face follows."""
    shake = 0.0
    for cx, cy, born, strong in rings:
        age = t - born
        if age > 0:
            far = math.hypot(spot[0] - cx, spot[1] - cy)
            shake += strong * math.exp(-age / FADE) * float(np.clip((age * SPEED - far + 0.15) / 0.15, 0, 1))
    return math.exp(-3.0 * shake)


__all__ = ["MOON", "hang", "mirror", "night_sky", "run", "water", "whole"]
