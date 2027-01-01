"""The Moon In The Pond (bpy): Pom breaks the moon, and a frog shows him how to mend it, which is by doing nothing.

One pond at night. The water itself is ``stillwater``: touch it and the moon in it breaks, leave it and the moon comes back. The
lengths come from the voices, so every move is written as a fraction of the shot.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import fluff, plip, stillwater
from forge_blender_runtime.fluff import Pose, hop, keys
from forge_blender_runtime.snowstory import _lawn, _prop, _woods, earth
from forge_blender_runtime.stillwater import night_sky, whole

POND = (2.12, 0.0)
WL = -0.045                      # the water stands this far under the grass Pom sits on
PAD, BANK = (0.43, -0.33), (0.05, -0.285)  # where Plip sits: on a leaf, and later beside him


def _q(x: Any, y: Any) -> Any:
    """1 at the edge of the pond, less inside it."""
    dx, dy = np.asarray(x, dtype=float) - POND[0], np.asarray(y, dtype=float) - POND[1]
    a = np.arctan2(dy, dx)
    return np.hypot(dx, dy) / (1.85 + 0.10 * np.sin(2 * a + 1.0) + 0.05 * np.sin(5 * a + 0.4) + 0.02 * np.sin(13 * a))


def bank(x: Any, y: Any) -> Any:
    q = _q(x, y)
    u = np.clip((1.055 - q) / 0.16, 0, 1)
    flat = 1 - 0.85 * np.clip((np.asarray(x, dtype=float) - 0.6) / 1.6, 0, 1)  # no hill between the pond and the sky on the far side
    return earth(x, y) * flat * np.clip((q - 1.0) / 0.4, 0, 1) - 0.34 * u * u * (3 - 2 * u)


def _mud() -> bpy.types.Material:
    """Wet and dark at the water's edge, moss further up."""
    mat = fluff._plain("mud", (0.03, 0.04, 0.02), 0.75)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    place, noise, ramp = (nt.nodes.new(f"ShaderNode{k}") for k in ("NewGeometry", "TexNoise", "ValToRGB"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 5.0, 6.0
    e = ramp.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = 0.36, (0.012, 0.013, 0.007, 1), 0.66, (0.022, 0.050, 0.014, 1)
    nt.links.new(place.outputs["Position"], noise.inputs["Vector"])
    nt.links.new(noise.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return mat


def _mist(col: bpy.types.Collection) -> None:
    """A breath of mist on the far bank, with the moon in it: it keeps the water and the wood apart."""
    mat = bpy.data.materials.new("mist")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    coord, soft, power, shine, clear, both, out = (nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexGradient", "Math", "Emission", "BsdfTransparent", "AddShader", "OutputMaterial"))
    soft.gradient_type, power.operation = "SPHERICAL", "MULTIPLY"
    power.inputs[1].default_value = 0.075
    shine.inputs["Color"].default_value = (0.34, 0.55, 1.0, 1)
    for a, b in ((coord.outputs["Object"], soft.inputs["Vector"]), (soft.outputs["Fac"], power.inputs[0]), (power.outputs[0], shine.inputs["Strength"]), (shine.outputs[0], both.inputs[0]), (clear.outputs[0], both.inputs[1]), (both.outputs[0], out.inputs["Surface"])):
        links.new(a, b)
    mat.surface_render_method = "BLENDED"
    for x, wide, high in ((3.75, 2.6, 0.34), (4.7, 4.2, 0.62), (6.4, 6.5, 1.1)):
        mesh = bpy.data.meshes.new("mist")
        mesh.from_pydata([(0, -1, -1), (0, 1, -1), (0, 1, 1), (0, -1, 1)], [], [(0, 1, 2, 3)])
        mesh.materials.append(mat)
        o = bpy.data.objects.new("mist", mesh)
        o.location, o.scale, o.visible_shadow, o.hide_probe_plane = (x, 0, 0.10 * high), (1, wide, high), False, True
        col.objects.link(o)


def _reeds(col: bpy.types.Collection, clumps: Sequence[tuple[float, float, float]], seed: int = 8) -> None:
    """Tall bent blades at the edge, and a bulrush or two in each clump."""
    rng = np.random.default_rng(seed)
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    stalk, head = fluff._plain("stalk", (0.10, 0.20, 0.035), 0.7), fluff._plain("bulrush", (0.16, 0.060, 0.018), 0.95)
    for x, y, tall in clumps:
        for _ in range(34):
            bx, by = x + rng.normal(0, 0.055), y + rng.normal(0, 0.055)
            way, bend, high, wide = rng.uniform(0, 2 * math.pi), rng.uniform(0.05, 0.42), tall * rng.uniform(0.55, 1.0), rng.uniform(0.0030, 0.0058)
            c, s = math.cos(way), math.sin(way)
            base = len(verts)
            z0 = float(bank(bx, by)) - 0.01
            for i in range(7):
                u = i / 6
                w = wide * (1 - u**2.2)
                px, py, pz = bx + c * bend * high * u**2.3, by + s * bend * high * u**2.3, z0 + high * u * (1 - 0.22 * bend * u)
                verts += [(px - s * w, py + c * w, pz), (px + s * w, py - c * w, pz)]
            faces += [(base + 2 * i, base + 2 * i + 1, base + 2 * i + 3, base + 2 * i + 2) for i in range(6)]
        for _ in range(2):
            bx, by, high = x + rng.normal(0, 0.05), y + rng.normal(0, 0.05), tall * rng.uniform(0.95, 1.2)
            z0 = float(bank(bx, by))
            fluff.ball(col, "stalk", 0.0032, stalk, None, (bx, by, z0 + high / 2), (1, 1, high / 2 / 0.0032), seg=10)
            fluff.ball(col, "bulrush", 0.0125, head, None, (bx, by, z0 + high), (1, 1, 3.4), seg=18)
    mesh = bpy.data.meshes.new("reeds")
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    mesh.materials.append(fluff._plain("reed", (0.085, 0.235, 0.050), 0.6))
    col.objects.link(bpy.data.objects.new("reeds", mesh))


def _leaf(col: bpy.types.Collection, at: Sequence[float], radius: float, turn: float, parent: Any = None) -> bpy.types.Object:
    """A lily leaf: round, with a notch, its rim a little raised."""
    n, rings = 48, 6
    verts: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
    for k in range(1, rings + 1):
        for i in range(n + 1):
            a = math.radians(14) + (2 * math.pi - math.radians(28)) * i / n
            r = radius * k / rings * (1 + 0.018 * math.sin(7 * a))
            verts.append((r * math.cos(a), r * math.sin(a), 0.07 * radius * (k / rings) ** 5 + 0.008 * radius * math.cos(a * 9) * k / rings))
    faces: list[tuple[int, ...]] = [(0, 1 + i, 2 + i) for i in range(n)]
    for k in range(rings - 1):
        a, b = 1 + k * (n + 1), 1 + (k + 1) * (n + 1)
        faces += [(a + i, b + i, b + i + 1, a + i + 1) for i in range(n)]
    mesh = bpy.data.meshes.new("leaf")
    mesh.from_pydata(verts, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    mesh.materials.append(fluff._plain("lily_leaf", (0.060, 0.260, 0.060), 0.38, 0.5))
    o = bpy.data.objects.new("leaf", mesh)
    o.location, o.rotation_euler = at, (0, 0, math.radians(turn))
    if parent is not None:
        o.parent = parent
    col.objects.link(o)
    return o


def _lily(col: bpy.types.Collection, at: Sequence[float], size: float) -> None:
    """A white water lily, pink at the heart."""
    white, pink, gold = fluff._plain("lily_white", (0.95, 0.90, 0.92), 0.5, emit=0.05), fluff._plain("lily_pink", (0.95, 0.52, 0.66), 0.5, emit=0.05), fluff._plain("lily_gold", (1.0, 0.62, 0.05), 0.6, emit=0.15)
    hub = cs._empty(col, "lily", at=Vector(at))
    for count, tilt, long, mat in ((9, 22, 1.0, white), (8, 46, 0.86, white), (6, 66, 0.66, pink)):
        for i in range(count):
            a = 2 * math.pi * (i + 0.5 * (tilt == 46)) / count
            petal = fluff.ball(col, "petal", size * 0.5, mat, hub, scale=(long, 0.34, 0.07), seg=18)
            petal.rotation_euler = (0, math.radians(-tilt), a)
            d = Vector((math.cos(a) * math.cos(math.radians(tilt)), math.sin(a) * math.cos(math.radians(tilt)), math.sin(math.radians(tilt))))
            petal.location = d * size * 0.5 * long
    fluff.ball(col, "lily_heart", size * 0.16, gold, hub, (0, 0, size * 0.2), seg=16)


def _pond(scene: bpy.types.Scene, col: bpy.types.Collection, rings: Sequence[tuple[float, float, float, float]] = (), light: str = "front", moon: bool = False, leaf: bool = True) -> dict[str, Any]:
    """The whole place. ``light``: ``front`` when we look at their faces, ``back`` from behind them. ``leaf``: Plip's own, by the bank."""
    night_sky(scene, 0.034, moon)
    if light == "front":
        cs.sun(col, 24, 36, 0.34, (0.56, 0.74, 1.0), 3.0)
        cs.area(col, (-1.1, 0.9, 1.0), (0, 0, 0.18), (0.5, 0.5), 6.0, (0.40, 0.62, 1.0))
        cs.area(col, (-0.9, -1.2, 0.9), (0, -0.1, 0.15), (0.4, 0.4), 3.4, (0.42, 0.64, 1.0))
    else:
        cs.sun(col, 6, 24, 0.95, (0.66, 0.80, 1.0), 2.5)
        cs.area(col, (1.3, 0.9, 0.9), (0, 0, 0.2), (0.6, 0.6), 7.0, (0.96, 0.90, 0.74))
        cs.area(col, (-1.6, -0.9, 1.4), (0, 0, 0.1), (1.2, 1.2), 2.0, (0.40, 0.58, 1.0))
        cs.area(col, (1.15, -1.0, 0.7), (0.05, -0.25, 0.1), (0.5, 0.5), 4.5, (0.90, 0.90, 0.80))
    cs.polar_ground(col, "bank", bank, _mud(), centre=(0.05, 0.0), near=0.012, far=22.0, rings=170, spokes=260)
    _lawn(col, 5, 84_000, height=bank, keep=lambda x, y: _q(x, y) > 1.022)
    surface = stillwater.water(col, POND, 2.3, WL, rings)
    stillwater.mirror(col, POND, 2.3, WL)
    rng = np.random.default_rng(12)
    spots, sizes = [], []
    for i in range(46):  # the wood on the far side stays low in the middle, where the moon is
        a = rng.uniform(-math.pi, math.pi)
        d = rng.uniform(3.0, 7.5) if i % 3 else rng.uniform(7.0, 11.0)
        x, y = POND[0] + d * math.cos(a), POND[1] + d * math.sin(a)
        ahead = abs(math.degrees(math.atan2(y, x + 1.4)))
        behind = abs(math.degrees(math.atan2(y, -x))) if x < 0 else 180.0
        if math.hypot(x, y) < 1.7 or (x < 0 and behind < 16 and math.hypot(x, y) < 3.4):
            continue
        spots.append((x, y, float(bank(x, y)) - 0.02))
        sizes.append(rng.uniform(0.7, 1.1) if x > 0 and ahead < 17 else rng.uniform(1.6, 3.8))
    for i in range(44):  # and a row of small ones along the far bank, in two depths
        a = math.radians(rng.uniform(-62, 62))
        d = rng.uniform(2.25, 2.9) if i % 2 else rng.uniform(3.0, 4.6)
        x, y = POND[0] + d * math.cos(a), POND[1] + d * math.sin(a)
        spots.append((x, y, float(bank(x, y)) - 0.02))
        sizes.append(rng.uniform(0.34, 0.62) if abs(math.degrees(a)) < 20 else rng.uniform(0.55, 1.15))
    _woods(col, spots, sizes, 0.0, 12)
    if light == "back":
        _mist(col)
    _prop(col, "rock_moss_set_01", (-0.62, 1.30), 200, 0.34, 0.0, z=-0.05, part=0)
    _prop(col, "rock_moss_set_02", (-0.70, -1.25), 20, 0.34, 0.0, z=-0.05, part=1)
    _prop(col, "dead_tree_trunk_02", (-1.35, 1.25), 72, 0.45, 0.0)
    clumps = []
    for deg, tall in ((138, 0.44), (150, 0.34), (-128, 0.44), (-122, 0.33), (112, 0.5), (-98, 0.52), (80, 0.5), (-80, 0.5), (50, 0.55), (-47, 0.55), (28, 0.45), (-24, 0.4)):
        a = math.radians(deg)
        rad = 1.86 + 0.10 * math.sin(2 * a + 1.0)
        clumps.append((POND[0] + rad * math.cos(a), POND[1] + rad * math.sin(a), tall))
    _reeds(col, clumps)
    for x, y, r, turn in ((0.95, 0.66, 0.11, 30), (1.16, 0.80, 0.085, 200), (0.74, 0.74, 0.07, 100), (1.30, -0.74, 0.12, 10), (1.52, -0.90, 0.09, 140), (1.06, -0.92, 0.08, 250), (2.3, 0.95, 0.13, 60), (2.6, -1.0, 0.13, 320)):
        _leaf(col, (x, y, WL + 0.003), r, turn)
    if leaf:
        _leaf(col, (*PAD, WL + 0.004), 0.125, 150)
    _lily(col, (1.00, 0.80, WL + 0.006), 0.075)
    _lily(col, (1.44, -0.80, WL + 0.006), 0.080)
    _lily(col, (2.42, 0.80, WL + 0.006), 0.085)
    return {"water": surface, "exposure": 1.05}


def _fireflies(col: bpy.types.Collection, frames: int, fps: float, count: int, box: Sequence[tuple[float, float]], seed: int = 2, come: float = -9.0, near: float = 1.0) -> None:
    """Small warm lights that wander and breathe. ``come``: the second the first one dares to appear."""
    rng = np.random.default_rng(seed)
    mat = cs.glow("firefly", (1.0, 0.72, 0.16), 26.0)
    for _ in range(count):
        home = np.array([rng.uniform(*b) for b in box])
        w, p, beat, phase = rng.uniform(0.25, 0.7, 3), rng.uniform(0, 7, 3), rng.uniform(1.6, 3.2), rng.uniform(0, 7)
        born = come + rng.uniform(0, 2.2)
        o = fluff.ball(col, "firefly", 0.0036 * near, mat, None, seg=10)
        o.visible_shadow = False
        for f in range(1, frames + 3, 3):
            t = (f - 1) / fps
            o.location = home + np.array([0.16, 0.16, 0.07]) * np.sin(w * t * 2 + p)
            lit = max(0.0, math.sin(2 * math.pi * t / beat + phase)) ** 0.7 * cs.smooth((t - born) / 0.8)
            o.scale = (max(0.001, lit),) * 3
            o.keyframe_insert("location", frame=f)
            o.keyframe_insert("scale", frame=f)


def _moonlight(col: bpy.types.Collection, frames: int, fps: float, spot: Sequence[float], aim: Sequence[float], power: float, good: Callable[[float], float]) -> None:
    """The light that comes up off the water: steady from a whole moon, in flakes from a broken one."""
    lamp = cs.area(col, (spot[0], spot[1], WL + 0.02), aim, (0.28, 0.28), power, (1.0, 0.86, 0.60))
    for f in range(1, frames + 1, 2):
        t = (f - 1) / fps
        g = good(t)
        lamp.data.energy = power * (g + (1 - g) * (0.42 + 0.30 * math.sin(13 * t) * math.sin(7.3 * t + 1)))
        lamp.data.keyframe_insert("energy", frame=f)


def _drops(col: bpy.types.Collection, fps: float, at: Sequence[float], when: float, count: int = 60, power: float = 1.0, seed: int = 4) -> None:
    """Water thrown up, and falling back in."""
    rng = np.random.default_rng(seed)
    a, out = rng.uniform(0, 2 * math.pi, count), rng.uniform(0.05, 0.55, count) * power
    mat = fluff._plain("drop", (0.55, 0.72, 0.95), 0.06, 1.0, emit=0.22)
    cs.thrown_dust(col, np.sort(rng.uniform(when, when + 0.07, count)), np.tile([[at[0], at[1], WL + 0.01]], (count, 1)) + rng.normal(0, 0.022, (count, 3)) * [1, 1, 0],
                   np.stack([out * np.cos(a), out * np.sin(a), rng.uniform(0.5, 1.55, count) * power], axis=1), rng.uniform(0.0022, 0.0062, count), mat, 4.4, fps, life=1.2, floor=WL, balls=True)


def _hat(col: bpy.types.Collection, pom: Any, when: float = -1.0, fps: float = 24.0) -> Any:
    """The lily leaf that ends up on his head. ``when``: the second it gets there; before the shot if negative."""
    hat = _leaf(col, (0.012, 0.0, fluff.R * 1.05 + 0.030), 0.105, 200, pom.body)
    hat.rotation_euler = (math.radians(9), math.radians(10), math.radians(200))
    if when >= 0:
        for f, k in ((1, 0.001), (max(2, int(when * fps)), 0.001), (max(3, int(when * fps) + 1), 1.0)):
            hat.scale = (k,) * 3
            hat.keyframe_insert("scale", frame=f)
    return hat


Rings = Sequence[tuple[float, float, float, float]]


def _quiet(col: bpy.types.Collection) -> None:
    """No lamp is seen in the water or in an eye as a white card: only the moon is."""
    for o in col.objects:
        if o.type == "LIGHT":
            o.data.specular_factor = 0.0


def _shoot(scene: bpy.types.Scene, st: dict[str, Any], frames: int, fps: float, cam: Callable[[float], dict[str, Any]], spot: Callable[[float], Sequence[float]], degrees: float,
           stir: Callable[[float], float] = lambda t: 0.005, shake: float = 0.0008, top: Sequence[float] = (0, 0, 1)) -> dict[str, Any]:
    _quiet(scene.collection.children["pondstory"])
    stillwater.run(st["water"], frames, fps, cam, spot, degrees, stir, top)
    cs.fly(scene, frames, fps, cam, shake)
    return st


def _breath(t: float) -> float:
    return math.sin(2 * math.pi * t / 3.0)


def _frog(t: float, **more: Any) -> plip.Pose:
    """Sitting quite still, which is what he is good at: only his throat moves."""
    return plip.Pose(**{"squash": 1 + 0.018 * _breath(t), "puff": 0.5 + 0.5 * math.sin(2 * math.pi * t / 1.5), "lid": 0.34, **more})


def _found(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The moon, lying in the water. Then three hops, and somebody has found it."""
    st = _pond(scene, col)
    pom = fluff.chick(col)
    hops = (0.95, 1.45, 1.95)
    turn = 0.72 * seconds

    def at(t: float) -> Pose:
        x, h, s = -0.96, 0.0, 1.0
        for k in hops:
            up, sq = hop(t, k, 0.30, 0.085)
            x += 0.32 * cs.smooth((t - k) / 0.30)
            h, s = h + up, s * sq
        seen = cs.smooth((t - turn) / 0.18) - cs.smooth((t - turn - 1.0) / 0.2)
        here = cs.smooth((t - 2.35) / 0.35)
        return Pose(x, 0, -0.012 + h, yaw=-4 - 8 * seen, lean=8 * here + 9 * here * (1 - seen), squash=s * (1 + 0.012 * math.sin(5 * t)), look=(1.6, -0.5, 0.40) if seen > 0.5 else (0.72, -0.12, WL), lift=0.5 + 0.5 * here, smile=0.5 * seen, brow=-0.35,
                    beak=0.10 + 0.25 * here * (1 - seen), wing_l=0.25 * here + 0.9 * (h > 0.01), wing_r=0.25 * here + 0.9 * (h > 0.01))

    pom.act(scene, frames, fps, at, blinks=(2.5, turn + 0.08, turn + 1.1))
    _moonlight(col, frames, fps, (0.62, -0.1), (0, 0, 0.18), 1.5, lambda t: 1.0)
    _fireflies(col, frames, fps, 16, ((-1.6, 0.4), (-0.9, 0.9), (0.12, 0.75)))

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - 0.3) / 2.5)
        return {"pos": cs.mix((1.16, -0.34, 0.34), (1.30, -0.38, 0.43), u), "aim": cs.mix((0.74, -0.20, -0.05), (0.17, -0.04, 0.045), u), "lens": 36, "focus": cs.mix((0.5, -0.1, 0.0), (0.10, -0.03, 0.15), u), "fstop": 5.6}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.80, -0.215), 5.4)


def _promise(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """From the water, looking up at a very small hero."""
    st = _pond(scene, col, leaf=False)
    pom = fluff.chick(col)
    words = fluff.SPEECH.get("pom") or []
    vow = words[3][0] if len(words) > 3 else 0.5 * seconds

    def at(t: float) -> Pose:
        up = keys(((vow - 0.12, 0), (vow + 0.16, 1)), t, snap=0.12)
        return Pose(0.0, 0, -0.012, yaw=-16 + 5 * up, lean=12 - 20 * up, roll=3 * math.sin(2.4 * t), squash=1 - 0.06 * keys(((vow - 0.2, 0), (vow - 0.06, 1), (vow + 0.1, 0)), t) + 0.05 * up, look=cs.mix((0.72, -0.35, WL), (1.2, -0.62, 0.42), up), lift=1.0, brow=keys(((vow, -0.6), (vow + 0.15, 0.45)), t),
                    smile=0.3 * up, beak=0.2, wing_r=0.25 + 1.25 * up + 0.05 * math.sin(9 * t) * up, wing_l=0.25 + 0.15 * up)

    pom.act(scene, frames, fps, at, blinks=(0.14 * seconds, vow - 0.1))
    _moonlight(col, frames, fps, (0.60, -0.16), (0, 0, 0.22), 1.9, lambda t: 1.0)
    _fireflies(col, frames, fps, 14, ((-1.6, -0.3), (-0.8, 0.8), (0.15, 0.8)), seed=5)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.02, -0.40, 0.085), (0.86, -0.33, 0.075), u), "aim": (0.0, 0.0, 0.195), "lens": 40, "focus": (0.12, -0.05, 0.2), "fstop": 3.2}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.60, -0.25), 5.0)


def _reach(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Sideways, holding his breath, one small wing goes out to the moon. And touches it."""
    touch = max(0.55 * seconds, seconds - 0.85)
    rings = ((0.345, 0.03, touch, 0.55), (0.345, 0.03, touch + 0.22, 0.35))
    st = _pond(scene, col, rings, leaf=False)
    pom = fluff.chick(col)

    def at(t: float) -> Pose:
        go = cs.smooth(t / (touch * 0.98))
        start = cs.smooth((t - touch - 0.10) / 0.14)  # and he starts back
        return Pose(0.035 - 0.03 * start, 0.03, -0.014, yaw=74, lean=4 - 6 * start, roll=-31 * go + 24 * start, squash=0.97 - 0.05 * go + 0.1 * start, look=cs.mix((0.5, 0.10, WL), (0.42, 0.25, 0.0), go), lift=0.3 + 0.7 * start, brow=-0.5 - 0.5 * start, smile=0.0, beak=0.05 + 0.6 * start,
                    wing_r=0.35 + 0.37 * go + 0.55 * start + 0.012 * math.sin(30 * t) * go * (1 - start), wing_l=0.2 + 0.15 * go + 0.9 * start)

    pom.act(scene, frames, fps, at, blinks=(0.25 * seconds,))
    _drops(col, fps, (0.345, 0.03), touch, 16, 0.55)
    _moonlight(col, frames, fps, (0.46, 0.06), (0.02, 0.02, 0.2), 1.9, lambda t: whole(rings, (0.46, 0.06), t))
    _fireflies(col, frames, fps, 10, ((-1.2, 0.0), (-1.0, -0.4), (0.15, 0.7)), seed=7)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.86, 0.92, 0.34), (0.74, 0.80, 0.29), u), "aim": cs.mix((0.12, 0.00, 0.09), (0.15, 0.00, 0.055), u), "lens": 33, "focus": (0.20, 0.08, 0.10), "fstop": 4.0}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.47, 0.20), 4.6)


def _over(u: float, far: float = 0.0) -> dict[str, Any]:
    """Over his head, down onto the moon: it breaks here, and comes back here."""
    return {"pos": cs.mix((-0.44, 0.02, 1.20), (-0.36, 0.02, 1.26), u), "aim": (0.52, 0.0, -0.04), "lens": 33, "focus": (0.55, 0.0, -0.02), "fstop": 5.6}


def _broken(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A hundred pieces."""
    rings = ((0.36, 0.0, -0.42, 0.55), (0.36, 0.0, -0.10, 0.75), (0.44, 0.10, 0.35, 0.50), (0.40, -0.16, 0.75, 0.45))
    st = _pond(scene, col, rings)
    pom = fluff.chick(col)
    pom.act(scene, frames, fps, lambda t: Pose(0.0, 0, -0.012, yaw=4 * math.sin(2 * t), lean=14 + 6 * cs.smooth(t / seconds), squash=1.0, look=(0.6, 0, WL), lift=1, wing_l=0.55 + 0.1 * math.sin(11 * t), wing_r=0.55 - 0.1 * math.sin(11 * t)))
    _moonlight(col, frames, fps, (0.62, 0.0), (0, 0, 0.2), 1.6, lambda t: whole(rings, (0.80, 0), t))

    def cam(t: float) -> dict[str, Any]:
        return _over(cs.sine_ease(t / seconds))

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.80, 0.0), 7.0, lambda t: keys(((0, 0.10), (0.5 * seconds, 0.22)), t))


def _sorry(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Close, in the broken light. He looks at it, and then at us."""
    rings = ((0.36, 0.0, -1.3, 0.6), (0.40, -0.1, -0.5, 0.5), (0.44, 0.1, 0.9, 0.4))
    st = _pond(scene, col, rings, leaf=False)
    pom = fluff.chick(col)
    turn = 0.46 * seconds

    def at(t: float) -> Pose:
        u = cs.smooth((t - turn) / 0.22)
        return Pose(0.0, 0, -0.016, yaw=-12 - 6 * u, lean=10 - 9 * u, roll=-5 * u, squash=0.93 - 0.05 * cs.smooth(t / seconds) + 0.008 * math.sin(4 * t), look=cs.mix((0.7, 0.0, WL), (0.9, -0.34, 0.22), u), lift=0.75, brow=-1.0, smile=0.0, lid=0.10 + 0.08 * u, beak=0.12, wing_l=0.14, wing_r=0.14)

    pom.act(scene, frames, fps, at, blinks=(turn - 0.05, 0.84 * seconds))
    _moonlight(col, frames, fps, (0.52, -0.10), (0, 0, 0.22), 2.2, lambda t: 0.25 * whole(rings, (0.5, 0), t))
    _fireflies(col, frames, fps, 8, ((-1.6, -0.5), (-0.7, 0.7), (0.15, 0.7)), seed=9)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.86, -0.30, 0.27), (0.70, -0.25, 0.245), u), "aim": cs.mix((0.02, 0, 0.165), (0.02, 0, 0.185), u), "lens": 42, "focus": (0.13, -0.05, 0.21), "fstop": 2.8}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.50, -0.05), 4.6, lambda t: 0.06)


def _muddle(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He pats it back together, faster and faster. Then there is a splash, and then there is a leaf on his head."""
    fall = 0.66 * seconds
    pats = [0.10, 0.19, 0.28, 0.36, 0.43, 0.49, 0.545, 0.595]
    rings = tuple((0.40, 0.14 * (-1) ** i, p * seconds, 0.42) for i, p in enumerate(pats[2:])) + ((0.38, 0.0, fall + 0.26, 1.15), (0.38, 0.0, fall + 0.62, 0.8), (0.36, 0.1, -0.6, 0.6))
    st = _pond(scene, col, rings, leaf=False)
    pom = fluff.chick(col)
    out = fall + 1.05  # up again

    def at(t: float) -> Pose:
        if t < fall:
            beat = 0.0
            side = 0.0
            for i, p in enumerate(pats):
                k = math.exp(-(((t - p * seconds) / 0.10) ** 2))
                beat += k
                side += k * (-1) ** i
            return Pose(0.045, 0, -0.012, yaw=17 * side, lean=25 + 17 * beat, roll=9 * side, squash=1 - 0.05 * beat, look=(0.45, 0.14 * side, WL), lift=0.7, brow=-0.7, beak=0.25, wing_l=0.95 - 0.5 * max(0.0, side), wing_r=0.95 + 0.5 * min(0.0, side))
        u = min(1.0, (t - fall) / 0.28)
        if t < out:
            return Pose(0.045 + 0.34 * u, 0, -0.012 + 0.30 * u * (1 - u) - 0.44 * u * u, lean=34 + 70 * u, squash=1.05, look=(0.9, 0, -0.3), lift=1.0, brow=-1, beak=0.8, wing_l=1.3, wing_r=1.3)
        v = keys(((out, 0), (out + 0.22, 1)), t, snap=0.10)
        return Pose(0.36, 0.0, -0.44 + 0.325 * v + 0.006 * math.sin(4.5 * t), yaw=14 + 6 * cs.smooth((t - out - 0.5) / 0.3), lean=-3, squash=1.0, look=(1.05, 0.48, 0.26), lift=0.85, brow=-0.55, lid=0.05, beak=0.06, wing_l=0.30, wing_r=0.30, feet=0.0)

    pom.act(scene, frames, fps, at, blinks=(0.15 * seconds, out + 0.55, out + 0.85))
    for i, p in enumerate(pats[1:]):
        _drops(col, fps, (0.40, -0.14 * (-1) ** i), p * seconds, 22 + 5 * i, 0.7 + 0.05 * i, seed=20 + i)
    _drops(col, fps, (0.38, 0), fall + 0.25, 190, 1.45, seed=40)
    _drops(col, fps, (0.36, 0), out + 0.05, 60, 0.8, seed=41)
    _hat(col, pom, out - 0.05, fps)
    _moonlight(col, frames, fps, (0.62, 0.1), (0.05, 0, 0.18), 2.2, lambda t: 0.0)
    _fireflies(col, frames, fps, 8, ((-1.6, -0.5), (-0.9, 0.5), (0.15, 0.7)), seed=11)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - fall) / 0.9)
        bump = 0.014 * math.exp(-7 * (t - fall - 0.26)) * math.sin(55 * (t - fall - 0.26)) if t > fall + 0.26 else 0.0
        return {"pos": cs.mix((1.12, 0.52, 0.40), (1.14, 0.50, 0.28), u), "aim": (0.20 + 0.15 * u, 0.02, 0.075 + 0.02 * u + bump), "lens": 36 + 3 * u, "focus": (0.22 + 0.10 * u, 0.06, 0.12), "fstop": 4.5}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.66, 0.27), 5.0, lambda t: 0.10)


def _plip(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Somebody has been sitting here the whole time."""
    rings = ((0.38, 0.0, -2.0, 0.8), (0.38, 0.0, -0.8, 0.5))
    st = _pond(scene, col, rings)
    pom, frog = fluff.chick(col), plip.plip(col)
    _hat(col, pom)
    words = fluff.SPEECH.get("plip") or [[0.35 * seconds, seconds]]
    say = words[0][0]

    def at(t: float) -> Pose:
        u = cs.smooth((t - say - 0.15) / 0.25)
        return Pose(0.0, 0.03, -0.012, yaw=-8 - 32 * u, lean=12 - 6 * u, squash=0.95 + 0.03 * u, look=cs.mix((0.6, 0.2, WL), (*PAD, 0.08), u), lift=0.3 + 0.7 * u, brow=-0.9 + 0.3 * u, beak=0.05, wing_l=0.15, wing_r=0.15)

    pom.act(scene, frames, fps, at, blinks=(say + 0.18,))
    frog.act(frames, fps, lambda t: _frog(t, x=PAD[0], y=PAD[1], z=WL + 0.006, yaw=-30 + 10 * cs.smooth((t - say + 0.3) / 0.5), look=cs.mix((1.0, -0.72, 0.16), (0.90, -0.60, 0.14), cs.smooth((t - say) / 0.4)), lid=keys(((0.0, 0.55), (say - 0.25, 0.55), (say, 0.28)), t)), blinks=(0.5 * say, seconds - 0.35))
    _moonlight(col, frames, fps, (0.72, -0.25), (0.3, -0.3, 0.1), 1.5, lambda t: 0.3 + 0.4 * cs.smooth(t / seconds))
    cs.area(col, (0.95, -0.95, 0.5), (*PAD, 0.07), (0.3, 0.3), 1.3, (0.75, 0.86, 1.0))
    _fireflies(col, frames, fps, 12, ((-1.3, 0.1), (-0.7, 0.9), (0.10, 0.6)), seed=13)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.00, -0.64, 0.085), (0.91, -0.59, 0.075), u), "aim": cs.mix((0.38, -0.275, 0.066), (0.37, -0.262, 0.071), u), "lens": 44, "focus": (0.47, -0.37, 0.08), "fstop": 4.0}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.62, -0.20), 4.5, lambda t: 0.05)


def _nothing(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Beak to nose. Nothing at all? Nothing at all."""
    st = _pond(scene, col, ((0.38, 0.1, -2.6, 0.6),))
    pom, frog = fluff.chick(col), plip.plip(col)
    _hat(col, pom)
    words = fluff.SPEECH.get("plip") or [[0.55 * seconds, seconds]]
    say = words[0][0]

    def at(t: float) -> Pose:
        u = cs.smooth((t - say - 0.5) / 0.35)
        return Pose(0.02, -0.04, -0.012, yaw=-44, lean=keys(((0, 6), (0.3, 20), (say, 18), (say + 0.9, 5)), t), roll=10 * keys(((0.05, 0), (0.4, 1), (say + 0.3, 1), (say + 0.8, 0)), t), squash=0.97 + 0.012 * math.sin(4 * t), look=(PAD[0] - 0.02, PAD[1] + 0.03, 0.10), lift=0.95 - 0.4 * u, brow=-0.6 + 0.4 * u, smile=0.35 * u, beak=0.05, wing_l=0.2, wing_r=0.2)

    pom.act(scene, frames, fps, at, blinks=(0.45 * seconds, say + 0.75))
    frog.act(frames, fps, lambda t: _frog(t, x=PAD[0], y=PAD[1], z=WL + 0.006, yaw=198, look=(0.02, -0.02, 0.24), lean=-7), blinks=(say + 0.95,))
    _moonlight(col, frames, fps, (0.60, 0.05), (0.1, -0.1, 0.16), 1.7, lambda t: 0.6)
    cs.area(col, (0.45, -1.2, 0.5), (0.3, -0.25, 0.08), (0.5, 0.5), 3.2, (0.80, 0.88, 1.0))
    _fireflies(col, frames, fps, 14, ((-0.9, 0.9), (0.3, 1.2), (0.10, 0.75)), seed=15)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.60, -1.38, 0.20), (0.55, -1.25, 0.18), u), "aim": (0.185, -0.16, 0.100), "lens": 37, "focus": (0.22, -0.24, 0.13), "fstop": 4.0}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.48, -0.70), 4.2, lambda t: 0.02)


def _night_on(col: bpy.types.Collection) -> None:
    """A little sky and a little moon on two backs: without it a frog seen from behind is a dark lump."""
    cs.area(col, (-1.25, 0.95, 0.95), (0.0, -0.05, 0.10), (0.5, 0.5), 6.5, (0.50, 0.68, 1.0))
    cs.area(col, (0.10, -1.05, 0.75), (0.0, -0.05, 0.12), (0.4, 0.4), 4.5, stillwater.MOON)


def _backs(scene: bpy.types.Scene, col: bpy.types.Collection, frames: int, fps: float, at: Callable[[float], Pose], frog: Callable[[float], plip.Pose]) -> tuple[Any, Any]:
    pom, little = fluff.chick(col), plip.plip(col)
    pom.act(scene, frames, fps, at)
    little.act(frames, fps, frog)
    _hat(col, pom)
    _night_on(col)
    return pom, little


def _still(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """From behind: two small backs, breathing together, and the whole night."""
    rings = ((0.55, 0.1, -2.2, 0.9), (0.55, 0.1, -1.2, 0.6))
    st = _pond(scene, col, rings, "back", leaf=False)
    fidget = 0.30 * seconds
    _backs(scene, col, frames, fps, lambda t: Pose(0.0, 0.05, -0.030, yaw=8 * math.exp(-(((t - fidget) / 0.22) ** 2)) * math.sin(20 * t) - 2, lean=3, roll=2 * _breath(t), squash=0.955 + 0.030 * _breath(t), look=(2, 0, 0.0), feet=0.8, wing_l=0.06, wing_r=0.06),
           lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=3, squash=1 + 0.035 * _breath(t)))
    _fireflies(col, frames, fps, 46, ((0.5, 3.6), (-1.2, 1.2), (0.05, 0.85)), seed=17, come=0.25 * seconds, near=2.0)
    _fireflies(col, frames, fps, 7, ((-0.3, 0.3), (-0.6, 0.5), (0.25, 0.60)), seed=18, come=0.45 * seconds)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-1.36, -0.16, 1.02), (-1.16, -0.14, 0.94), u), "aim": cs.mix((0.62, -0.06, 0.06), (0.62, -0.06, 0.04), u), "lens": 34, "focus": (0.0, -0.05, 0.2), "fstop": 5.6}

    return _shoot(scene, st, frames, fps, cam, lambda t: (1.72, 0.02), 4.3, lambda t: keys(((0, 0.16), (0.8 * seconds, 0.022)), t))


def _back(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The same place we saw it break. Nobody touches anything."""
    rings = ((0.40, 0.05, -1.3, 0.9), (0.62, -0.10, -0.9, 0.6), (0.5, 0.2, -0.5, 0.5))
    st = _pond(scene, col, rings, leaf=False)
    pom, frog = fluff.chick(col), plip.plip(col)
    _hat(col, pom)
    done = 0.66 * seconds
    pom.act(scene, frames, fps, lambda t: Pose(0.0, 0.05, -0.020, yaw=-4, lean=6 + 9 * cs.smooth((t - done) / 0.5), roll=1.5 * _breath(t), squash=0.96 + 0.02 * _breath(t), look=(0.6, 0, WL), lift=0.8))
    frog.act(frames, fps, lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=12))
    _night_on(col)
    _moonlight(col, frames, fps, (0.62, 0.0), (0, 0, 0.2), 1.9, lambda t: whole(rings, (0.80, 0), t))
    rng = np.random.default_rng(4)
    n = 70
    a = rng.uniform(0, 2 * math.pi, n)
    cs.thrown_dust(col, np.sort(rng.uniform(done, done + 0.7, n)), np.stack([0.80 + 0.20 * np.cos(a), 0.20 * np.sin(a), np.full(n, WL + 0.01)], axis=1), np.stack([0.03 * np.cos(a), 0.03 * np.sin(a), rng.uniform(0.04, 0.16, n)], axis=1),
                   rng.uniform(0.0010, 0.0026, n), cs.glow("glimmer", (1.0, 0.84, 0.52), 7.0), 0.02, fps, life=1.5, floor=-9.0, balls=True)
    _fireflies(col, frames, fps, 8, ((0.3, 1.1), (-0.4, 0.4), (0.10, 0.40)), seed=19)

    def cam(t: float) -> dict[str, Any]:
        return _over(1 - cs.sine_ease(t / seconds))

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.80, 0.0), 7.0, lambda t: keys(((0, 0.22), (done, 0.005)), t))


def _fixed(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """All of him is delighted. Plip moves his eyes."""
    st = _pond(scene, col, leaf=False)
    pom, frog = fluff.chick(col), plip.plip(col)
    hat = _hat(col, pom)
    words = fluff.SPEECH.get("pom") or [[0.2, seconds]]
    joy = max(0.16, words[0][0])

    def at(t: float) -> Pose:
        h1, s1 = hop(t, joy, 0.28, 0.07)
        h2, s2 = hop(t, joy + 0.52, 0.26, 0.05)
        up = keys(((joy - 0.1, 0), (joy + 0.12, 1)), t, snap=0.1)
        return Pose(0.0, 0.05, -0.012 + h1 + h2, yaw=-14, lean=4 - 9 * up, roll=5 * math.sin(7 * t) * up, squash=s1 * s2, look=cs.mix((0.6, -0.1, WL), (1.1, -0.5, 0.34), up), lift=1.0, smile=0.42 * up, brow=-0.1, beak=0.3, wing_l=0.15 + 1.1 * up + 0.12 * math.sin(17 * t) * up, wing_r=0.15 + 1.1 * up - 0.12 * math.sin(17 * t) * up)

    pom.act(scene, frames, fps, at, blinks=(0.9 * seconds,))
    for f in range(1, frames + 1, 2):
        t = (f - 1) / fps
        bounce = 0.030 * (hop(t, joy + 0.05, 0.30, 1.0)[0] + 0.7 * hop(t, joy + 0.57, 0.28, 1.0)[0])
        hat.location.z = fluff.R * 1.05 + 0.030 + bounce
        hat.keyframe_insert("location", frame=f)
    frog.act(frames, fps, lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=-18, look=cs.mix((1.0, -0.6, 0.15), (0.35, 0.10, 0.30), cs.smooth((t - joy - 0.35) / 0.25))), blinks=(0.82 * seconds,))
    _moonlight(col, frames, fps, (0.60, -0.14), (0, -0.05, 0.2), 2.4, lambda t: 1.0)
    _fireflies(col, frames, fps, 18, ((-1.6, -0.2), (-0.9, 0.8), (0.12, 0.8)), seed=21)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.20, -0.58, 0.24), (1.08, -0.53, 0.22), u), "aim": (0.02, -0.075, 0.155), "lens": 36, "focus": (0.10, -0.10, 0.17), "fstop": 4.0}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.63, -0.43), 4.2)


def _lookup(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Plip knows something. His eyes go up first."""
    st = _pond(scene, col, leaf=False)
    pom, frog = fluff.chick(col), plip.plip(col)
    _hat(col, pom)
    words = fluff.SPEECH.get("plip") or [[0.2, 0.9]]
    up = words[-1][0]

    def at(t: float) -> Pose:
        u = cs.smooth((t - up - 0.45) / 0.4)
        return Pose(0.0, 0.05, -0.014, yaw=-26 + 20 * u, lean=3 - 15 * u, squash=0.98, look=cs.mix((BANK[0] + 0.1, BANK[1], 0.14), (1.5, 0.1, 1.5), u), lift=0.7 + 0.3 * u, smile=0.5 * (1 - u), brow=-0.3, beak=0.05 + 0.45 * u, wing_l=0.15, wing_r=0.15)

    pom.act(scene, frames, fps, at, blinks=(0.2,))
    frog.act(frames, fps, lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=-22 + 8 * cs.smooth((t - up - 0.15) / 0.4), lean=-15 * cs.smooth((t - up - 0.15) / 0.4), look=cs.mix((0.9, -0.7, 0.18), (0.8, -0.35, 1.1), cs.smooth((t - up) / 0.22)), lid=keys(((up, 0.34), (up + 0.25, 0.05)), t)))
    _moonlight(col, frames, fps, (0.50, -0.30), (0.05, -0.25, 0.1), 1.9, lambda t: 1.0)
    _fireflies(col, frames, fps, 14, ((-1.4, -0.2), (-0.6, 0.9), (0.12, 0.7)), seed=23)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - up - 0.3) / max(0.4, seconds - up - 0.3))
        return {"pos": (0.86, -0.64, 0.155 - 0.03 * u), "aim": (0.040, -0.105, 0.135 + 0.070 * u), "lens": 34, "focus": (0.09, -0.30, 0.12), "fstop": 4.0}

    return _shoot(scene, st, frames, fps, cam, lambda t: (0.45, -0.50), 4.0)


def _two(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The view goes up from the moon in the water to the moon."""
    st = _pond(scene, col, (), "back", moon=True, leaf=False)
    words = fluff.SPEECH.get("pom") or [[0.4, seconds]]
    joy = words[-1][0]

    def at(t: float) -> Pose:
        h, s = hop(t, joy, 0.32, 0.10)
        h2, s2 = hop(t, joy + 0.60, 0.28, 0.06)
        up = keys(((joy - 0.1, 0), (joy + 0.12, 1)), t, snap=0.1)
        return Pose(0.0, 0.05, -0.020 + h + h2, yaw=-3, lean=-13 - 4 * up, roll=3 * math.sin(6 * t) * up, squash=s * s2, look=(6, 0, 2), feet=0.9, wing_l=0.10 + 1.25 * up + 0.10 * math.sin(16 * t) * up, wing_r=0.10 + 1.25 * up - 0.10 * math.sin(16 * t) * up)

    _backs(scene, col, frames, fps, at, lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=3, lean=-10))
    _fireflies(col, frames, fps, 50, ((0.5, 3.6), (-1.3, 1.3), (0.05, 0.9)), seed=17, near=2.0)
    _fireflies(col, frames, fps, 8, ((-0.3, 0.3), (-0.6, 0.5), (0.25, 0.60)), seed=18)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(t / max(0.5, 0.62 * seconds))
        return {"pos": cs.mix((-1.30, -0.15, 0.98), (-1.52, -0.17, 0.96), u), "aim": cs.mix((0.62, -0.06, -0.02), (0.60, -0.065, 0.66), u), "lens": 31 - 2.5 * u, "focus": (0.3, 0, 0.3), "fstop": 8.0}

    end = cam(seconds)["pos"]
    spot = (1.95, 0.02)
    d = (Vector((*spot, WL)) - Vector(end)).normalized()
    stillwater.hang(scene.world.node_tree, "sky", Vector((d.x, d.y, -d.z)), math.radians(4.3))  # the real one hangs exactly over its picture
    return _shoot(scene, st, frames, fps, cam, lambda t: spot, 4.3, lambda t: 0.010)


def _goodnight(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Side by side, and the moon in one piece. One of them is asleep before the sentence is over."""
    st = _pond(scene, col, leaf=False)
    pom, frog = fluff.chick(col), plip.plip(col)
    _hat(col, pom)
    drop = 0.52 * seconds

    def at(t: float) -> Pose:
        u = cs.smooth((t - drop) / 1.2)
        b = _breath(t)
        return Pose(0.0, 0.05, -0.030, yaw=-13, lean=5 + 8 * u, roll=-9 * u + 1.0 * b, squash=0.955 + 0.022 * b - 0.03 * u, look=(0.75, -0.2, WL), lid=keys(((0.20 * seconds, 0.12), (0.34 * seconds, 0.55), (0.40 * seconds, 0.35), (drop, 1.0)), t), smile=0.6, lift=0.2, brow=-0.25, feet=0.75, wing_l=0.05, wing_r=0.05)

    pom.act(scene, frames, fps, at, blinks=(0.10 * seconds,))
    frog.act(frames, fps, lambda t: _frog(t, x=BANK[0], y=BANK[1], z=-0.004, yaw=-16, squash=1 + 0.03 * _breath(t), look=cs.mix((0.9, -0.5, 0.05), (0.3, 0.0, 0.25), cs.smooth((t - drop - 0.7) / 0.5)), lid=keys(((drop + 1.9, 0.34), (drop + 2.7, 1.0)), t)), blinks=(0.3 * seconds,))
    _moonlight(col, frames, fps, (0.60, -0.14), (0, -0.05, 0.2), 1.9, lambda t: 1.0)
    _fireflies(col, frames, fps, 26, ((-1.7, 0.5), (-1.0, 0.9), (0.10, 0.9)), seed=25)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.22, -0.44, 0.40), (1.52, -0.54, 0.52), u), "aim": cs.mix((0.19, -0.09, 0.035), (0.24, -0.10, 0.02), u), "lens": 36, "focus": (0.10, -0.08, 0.14), "fstop": 5.6}

    return _shoot(scene, st, frames, fps, cam, lambda t: cs.mix((0.79, -0.30), (0.90, -0.33), cs.sine_ease(t / seconds)), 5.4, lambda t: 0.004)


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "found": _found, "promise": _promise, "reach": _reach, "broken": _broken, "sorry": _sorry, "muddle": _muddle, "plip": _plip, "nothing": _nothing, "still": _still, "back": _back,
    "fixed": _fixed, "lookup": _lookup, "two": _two, "goodnight": _goodnight,
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown pond story view {view!r}: {sorted(VIEWS)}")
    fluff.SPEECH.clear()
    fluff.SPEECH.update(spec.get("speech") or {})
    out = VIEWS[view](scene, cs.collection(scene, "pondstory"), frames / fps, fps, frames)
    scene.view_settings.view_transform, scene.view_settings.look = "Khronos PBR Neutral", "None"
    return {"samples": 20, "own_camera": True, "raytrace": True, "exposure": out["exposure"]}


BUILDERS = {"pondstory": _build}


def views() -> list[str]:
    return sorted(VIEWS)
