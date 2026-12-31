"""Bertha Benz's drive of August 1888 (bpy): named views for a documentary Short.

The Patent-Motorwagen leaves a coach house at dawn, crosses the country on gravel roads, and is mended on the way with what
its driver had on her. Bertha and her sons are seen from behind or against the light; the repairs are seen very close, with no hands.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import riders
from forge_blender_runtime.forest import load_species
from forge_blender_runtime.porscheworld import _box, _mat, _text, _tube

DAWN = ("kloofendal_misty_morning_puresky_4k.hdr", 0.75, (1.0, 0.93, 0.84))
DAY = ("kloofendal_48d_partly_cloudy_puresky_1k.hdr", 0.62, (0.98, 1.0, 1.05))
DUSK = ("belfast_sunset_puresky_4k.hdr", 0.55, (1.0, 0.84, 0.76))
WARM = (1.0, 0.66, 0.36)


def _hills(x: Any, y: Any) -> Any:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    d = np.abs(y)
    z = np.zeros(np.broadcast(x, y).shape)
    rng = np.random.default_rng(12)
    for wave, high in ((1500.0, 60.0), (700.0, 26.0), (320.0, 11.0), (140.0, 4.0), (60.0, 1.3), (21.0, 0.35), (7.0, 0.08)):
        a, p = rng.uniform(0.2, 1.3), rng.uniform(0, 7)
        z = z + high * (0.5 + 0.5 * np.sin((x * math.cos(a) + y * math.sin(a)) * 2 * math.pi / wave + p))
    ruts = -0.030 * (np.exp(-(((d - 0.64) / 0.11) ** 2)) + 0.6 * np.exp(-((d / 0.10) ** 2))) + 0.004 * np.sin(x * 5.1) * np.sin(y * 7.3)
    return z * np.clip((d - 3.0) / 170.0, 0, 1) ** 1.3 + 0.10 * np.clip((d - 1.9) / 0.7, 0, 1) + ruts


def _worn(mat: bpy.types.Material, half: float) -> bpy.types.Material:
    """A lane that grass has grown into: its edges are ragged and there is a strip of green down the middle, between the wheels."""
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    paved = out.inputs["Surface"].links[0].from_socket

    def step(op: str, a: Any, b: Any) -> Any:
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for socket, value in zip(node.inputs, (a, b), strict=False):
            if isinstance(value, float):
                socket.default_value = value
            else:
                links.new(value, socket)
        return node.outputs[0]

    def ramp(value: Any, low: float, high: float) -> Any:
        node = nodes.new("ShaderNodeMapRange")
        node.inputs["From Min"].default_value, node.inputs["From Max"].default_value = low, high
        links.new(value, node.inputs["Value"])
        return node.outputs["Result"]

    place, split, rough = nodes.new("ShaderNodeNewGeometry"), nodes.new("ShaderNodeSeparateXYZ"), nodes.new("ShaderNodeTexNoise")
    links.new(place.outputs["Position"], split.inputs[0])
    links.new(place.outputs["Position"], rough.inputs["Vector"])
    rough.inputs["Scale"].default_value, rough.inputs["Detail"].default_value, rough.inputs["Roughness"].default_value = 1.7, 8.0, 0.72
    off = step("MULTIPLY", step("SUBTRACT", rough.outputs[0], 0.5), 1.5)
    away = step("ABSOLUTE", split.outputs["Y"], 0.0)
    edge = ramp(step("ADD", away, off), half - 0.32, half - 0.20)
    middle = step("MULTIPLY", step("SUBTRACT", 1.0, ramp(step("ADD", away, off), 0.12, 0.26)), 0.85)
    blend, clear = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeBsdfTransparent")
    links.new(step("MAXIMUM", edge, middle), blend.inputs[0])
    links.new(paved, blend.inputs[1])
    links.new(clear.outputs[0], blend.inputs[2])
    links.new(blend.outputs[0], out.inputs["Surface"])
    return mat


def _country(scene: bpy.types.Scene, col: bpy.types.Collection, light: tuple[str, float, tuple[float, float, float]], sun: tuple[float, float, float, tuple[float, float, float]], reach: float, slope: float = 0.0,
             trees: int = 1100, grass: int = 3600, seed: int = 3) -> Callable[[Any, Any], Any]:
    """A gravel road along +X through meadows and trees, climbing at *slope*. Returns the height of the land."""
    cs.sky(scene, light[0], light[1], sun_at=sun[0], tint=light[2])
    cs.sun(col, *sun, 1.0)

    def land(x: Any, y: Any) -> Any:
        return _hills(x, y) + slope * np.asarray(x, dtype=float)

    green = cs.scanned("meadow", "leafy_grass", 3.0, tint=(0.62, 1.0, 0.40), bump=1.0, second=("dirt", 4.0, 0.1), patches=(0.35, (40.0, 220.0)))
    cs.polar_ground(col, "land", land, green, centre=(0.0, -1.0), near=0.05, far=3600.0, rings=300, spokes=480).visible_shadow = False  # or the hills hide a low sun
    gravel = _worn(cs.scanned("gravel", "gravel_road", 2.4, tint=(0.80, 0.92, 1.0), bump=1.2), 1.95)
    xs, ys = np.linspace(-reach - 160, reach + 160, 900), np.linspace(-1.95, 1.95, 27)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    gz = land(gx, gy) + 0.012
    n = len(ys)
    mesh = bpy.data.meshes.new("road")
    mesh.from_pydata(np.stack([gx, gy, gz], axis=-1).reshape(-1, 3).tolist(), [], [(i * n + j, (i + 1) * n + j, (i + 1) * n + j + 1, i * n + j + 1) for i in range(len(xs) - 1) for j in range(n - 1)])
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(gravel)
    col.objects.link(bpy.data.objects.new("road", mesh))
    rng = np.random.default_rng(seed)
    plants = [*load_species("tree_small_02", tint=(0.9, 1.0, 0.62)), *load_species("fir_tree_01", tint=(0.95, 1.0, 0.8))]
    for i in range(trees):
        row = i % 5 == 0  # an avenue beside the road, and woods beyond
        x = rng.uniform(-reach - 120, reach + 240)
        y = (rng.uniform(4.2, 5.6) if row else rng.uniform(16, 220)) * (1 if rng.random() < 0.5 else -1)
        plant = plants[int(rng.integers(len(plants) if not row else max(1, len(plants) // 2)))]
        o = bpy.data.objects.new("tree", plant.mesh)
        o.location, o.rotation_euler, o.scale = (x, y, float(land(x, y)) - 0.05), (0, 0, rng.uniform(0, 6.28)), (rng.uniform(4.5, 9.0) / plant.tall,) * 3
        col.objects.link(o)
    tufts = [m for a in ("grass_medium_01", "grass_medium_02") for m in cs.prop_mesh(a)]
    spots, sizes = [], []
    for _ in range(grass):
        x, y = rng.uniform(-reach - 14, reach + 14), (1.95 + 9 * rng.random() ** 1.9) * (1 if rng.random() < 0.5 else -1)
        spots.append((x, y, float(land(x, y))))
        sizes.append(rng.uniform(0.45, 1.15))
    cs.scatter(col, tufts, spots, sizes, seed=seed, tilt=0.15, sink=0.02)
    blooms = [m for a in ("dandelion_01", "celandine_01") for m in cs.prop_mesh(a)]
    spots = [(x, y, float(land(x, y))) for x, y in zip(rng.uniform(-reach - 8, reach + 8, 420), (2.0 + 4 * rng.random(420)) * rng.choice([-1, 1], 420), strict=True)]
    cs.scatter(col, blooms, spots, rng.uniform(1.0, 1.7, 420).tolist(), seed=seed + 1, tilt=0.1)
    return land


def _dust(col: bpy.types.Collection, path: Callable[[float], tuple[float, float]], land: Callable[[Any, Any], Any], seconds: float, fps: float, count: int = 2200) -> None:
    rng = np.random.default_rng(6)
    births = np.sort(rng.uniform(-0.4, seconds, count))
    at = np.array([path(float(t)) for t in births])
    x, y = at[:, 0] - 0.55 + rng.normal(0, 0.06, count), at[:, 1] + 0.64 * rng.choice([-1, 1], count) + rng.normal(0, 0.05, count)
    starts = np.stack([x, y, land(x, y) + 0.03], axis=1)
    speeds = np.stack([rng.normal(0.5, 0.35, count), rng.normal(0, 0.25, count), rng.uniform(0.05, 0.45, count)], axis=1)
    cs.thrown_dust(col, births, starts, speeds, 0.0025 + 0.006 * rng.random(count) ** 3, _mat("road_dust", (0.30, 0.22, 0.14), 0.98), 0.6, fps, drag=1.6, life=1.4)


ROADS: dict[str, dict[str, Any]] = {
    "road": {"light": DAY, "sun": (236.0, 38.0, 4.4, (1.0, 0.94, 0.82)), "speed": 4.2, "exposure": 0.15},
    "hill": {"light": DAY, "sun": (118.0, 32.0, 4.6, (1.0, 0.92, 0.78)), "speed": 1.15, "slope": 0.17, "exposure": 0.45},
    "away": {"light": DUSK, "sun": (8.0, 7.0, 4.2, (1.0, 0.60, 0.30)), "speed": 4.4, "exposure": 0.05},
    "high": {"light": DAY, "sun": (140.0, 30.0, 4.4, (1.0, 0.90, 0.74)), "speed": 4.4, "exposure": 0.1},
}


def _road_view(kind: str) -> Callable[..., dict[str, Any]]:
    def build(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
        k = ROADS[kind]
        speed, slope = float(k["speed"]), float(k.get("slope", 0.0))
        span = speed * seconds
        land = _country(scene, col, k["light"], k["sun"], span / 2 + 34, slope, grass=1200 if kind == "high" else 3000)
        car = cs.load_vehicle(col, "benz_motorwagen")

        def path(t: float) -> tuple[float, float]:
            return -span / 2 + speed * t, 0.05 * math.sin(1.3 * t)

        cs.drive(car, path, seconds, fps, land, shake=1.0)
        if kind == "hill":  # she steers, and the boys get out and push
            driver = riders.lady(col, car.body, (-0.20, 0.0, 1.30))
            boys = [riders.boy(col, car.root, (-1.90, side * 0.33, 0.0), i, push=True) for i, side in enumerate((-1, 1))]
            for b in boys:
                b.root.rotation_euler = (0, math.atan(slope), 0)
            riders.ride([driver], frames, fps, 0.7)
            riders.shove(boys, frames, fps, speed)
        else:
            riders.family(col, car, frames, fps)
        _dust(col, path, land, seconds, fps, 900 if kind == "hill" else 2200)

        def cam(t: float) -> dict[str, Any]:
            u = cs.sine_ease(t / seconds)
            x, y = path(t)
            z = float(land(x, 0.0))
            if kind == "road":  # we ride along in the grass at the side
                return {"pos": (x - 3.7 + 0.9 * u, -2.7 + 0.3 * u, z + 1.35), "aim": (x + 0.35, 0, z + 1.12), "lens": 33, "focus": (x - 0.2, -0.3, z + 1.2), "fstop": 2.8}
            if kind == "hill":  # from the roadside just behind them
                back = x - 4.6 + 0.35 * u
                return {"pos": (back, -2.5 + 0.2 * u, float(land(back, -2.5)) + 1.15), "aim": (x - 0.85, 0, z + 1.0), "lens": 33, "focus": (x - 1.8, -0.3, z + 1.0), "fstop": 3.2}
            if kind == "high":
                # up inside the avenue; from any higher the trees' flat pictures show
                return {"pos": (x - 6.5 - 3.5 * u, -1.6, z + 2.5 + 2.3 * u), "aim": (x + 4 + 8 * u, 0.4, z + 0.9), "lens": 32, "focus": (x, 0, z + 1.0), "fstop": 5.6}
            return {"pos": (x - 4.4 - 1.6 * u, -0.95 + 0.5 * u, z + 1.45 + 0.35 * u), "aim": (x + 1.0, 0.05, z + 1.35), "lens": 36, "focus": (x - 0.4, 0, z + 1.2), "fstop": 3.2}

        cs.fly(scene, frames, fps, cam, 0.010)
        scene.render.motion_blur_shutter = 0.4
        return {"motion_blur": True, "raytrace": False, "exposure": k["exposure"]}

    return build


# ── the coach house ──────────────────────────────────────


def _coach_house(scene: bpy.types.Scene, col: bpy.types.Collection, doors: Callable[[int], float] | None, frames: int, wide: float = 2.6) -> None:
    """A stone shed seen from inside, its two doors at x = +3. ``wide``: from the middle to each side wall."""
    w = wide
    stone, wood, beam = cs.scanned("stone", "castle_wall_slates", 2.2, tint=(0.80, 0.74, 0.66), upright=True), cs.scanned("planks", "brown_planks_03", 1.6, tint=(0.75, 0.62, 0.48), upright=True), _mat("beam", (0.10, 0.055, 0.028), 0.8)
    floor = cs.scanned("cobbles", "cobblestone_floor_08", 1.9, tint=(0.80, 0.76, 0.70), rough=(0.35, 0.95))
    _box(col, (-4.0, -w, -0.1), (3.2, w, 0.0), floor)
    for lo, hi in (((-4.0, -w - 0.2, 0), (3.2, -w, 3.4)), ((-4.0, w, 0), (3.2, w + 0.2, 3.4)), ((-4.2, -w - 0.2, 0), (-4.0, w + 0.2, 3.4)), ((3.0, -w, 0), (3.2, -1.25, 3.4)), ((3.0, 1.25, 0), (3.2, w, 3.4)), ((3.0, -1.25, 2.45), (3.2, 1.25, 3.4))):
        _box(col, lo, hi, stone)
    _box(col, (-4.0, -w - 0.2, 3.4), (3.2, w + 0.2, 3.5), wood)
    for x in (-3.0, -1.5, 0.0, 1.5):
        _box(col, (x - 0.09, -w, 3.12), (x + 0.09, w, 3.4), beam, 0.01)
    for side in (-1, 1):
        hinge = cs._empty(col, "door", at=Vector((3.1, side * 1.25, 0)))
        for i in range(5):
            y0 = -side * (0.02 + 0.246 * i)
            plank = _box(col, (-0.03, min(y0, y0 - side * 0.236), 0.04), (0.03, max(y0, y0 - side * 0.236), 2.42), wood, 0.004)
            plank.parent = hinge
        for z in (0.5, 1.9):
            bar = _box(col, (-0.07, min(0, -side * 1.22), z), (-0.03, max(0, -side * 1.22), z + 0.14), beam, 0.006)
            bar.parent = hinge
        for f in range(1, frames + 1):
            hinge.rotation_euler.z = math.radians(-side * (doors(f) if doors else 0.0))
            hinge.keyframe_insert("rotation_euler", frame=f)
    cs.put(col, cs.prop_mesh("wooden_ladder"), (-3.0, w - 0.25, 0), 0, 1.0)
    cs.put(col, cs.prop_mesh("wooden_crate_02"), (1.9, w - 0.6, 0), 25, 1.0)
    cs.put(col, cs.prop_mesh("wooden_bucket_01"), (2.2, 0.6 - w, 0), 25, 1.0)


def _dawn(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The doors swing open on a misty morning, and the car slips out."""
    cs.sky(scene, "belfast_sunset_puresky_4k.hdr", 0.75, sun_at=18.0, tint=(1.0, 0.86, 0.74))
    cs.sun(col, 18.0, 13.0, 9.0, (1.0, 0.74, 0.46), 1.5)
    _coach_house(scene, col, lambda f: 8 + 100 * cs.smooth(((f - 1) / fps) / (0.42 * seconds)), frames)
    green = cs.scanned("meadow", "leafy_grass", 3.0, tint=(0.62, 1.0, 0.40), second=("dirt", 4.0, 0.15))
    cs.polar_ground(col, "yard", lambda x, y: _hills(np.asarray(x) - 3, y) * 0.8 - 0.09, green, centre=(5, 0), near=0.06, far=2500.0, rings=220, spokes=360)
    rng = np.random.default_rng(5)
    plants = load_species("tree_small_02", tint=(0.8, 0.95, 0.62))
    for _ in range(60 if plants else 0):
        x, y = rng.uniform(16, 120), rng.uniform(-60, 60)
        if abs(y) < 3 + 0.05 * x:
            continue
        plant = plants[int(rng.integers(len(plants)))]
        o = bpy.data.objects.new("tree", plant.mesh)
        o.location, o.rotation_euler, o.scale = (x, y, float(_hills(x - 3, y)) * 0.8 - 0.1), (0, 0, rng.uniform(0, 6.28)), (rng.uniform(5, 9) / plant.tall,) * 3
        col.objects.link(o)
    car = cs.load_vehicle(col, "benz_motorwagen")
    cs.drive(car, lambda t: (-0.6 + 0.2 * t + 4.6 * max(0.0, t / seconds - 0.30) ** 1.6 * seconds / 2.2, 0.0), seconds, fps, None, shake=0.7)
    riders.family(col, car, frames, fps, 0.6)
    cs.area(col, (-1.2, -2.2, 2.6), (0, 0, 0.8), (1.0, 1.0), 26, (0.62, 0.74, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-3.5, -0.75, 0.75), (-2.7, -0.55, 0.95), u), "aim": (2.0, 0.05, 1.12), "lens": 27, "focus": (0.4 + 2.0 * u, 0, 0.9), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.006)
    return {"raytrace": True, "exposure": 0.35, "samples": 16}


def _car_view(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int, engine: bool = False, gear: bool = False) -> dict[str, Any]:
    """The car itself, in the lamplight: three wheels, a bench, and one big flywheel. ``gear``: down low, along the chain to the cog it drives."""
    cs.sky(scene, "brown_photostudio_02_1k.hdr", 0.10, tint=(0.8, 0.88, 1.1))
    _coach_house(scene, col, None, 1, wide=4.6)
    car = cs.load_vehicle(col, "benz_motorwagen")
    cs.place(car, 0, 0, 0.0)
    cs.area(col, (0.8, -2.3, 2.7), (0, 0, 0.6), (1.4, 0.8), 95, (1.0, 0.80, 0.56))
    cs.area(col, (-3.2, 1.9, 2.5), (-0.4, 0, 0.8), (0.8, 0.8), 80, (0.60, 0.76, 1.0))
    cs.area(col, (2.6, 1.6, 1.6), (0.4, 0, 0.6), (0.5, 1.2), 34, WARM)
    if gear:
        cs.area(col, (0.3, -1.7, 1.5), (-0.5, -0.35, 0.55), (0.5, 0.5), 46, (1.0, 0.84, 0.62))
        cs.area(col, (-1.5, -1.3, 0.5), (-0.5, -0.3, 0.6), (0.3, 0.8), 16, (0.66, 0.80, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        if gear:
            at, eye = cs.mix((-0.30, -0.36, 0.60), (-0.79, -0.42, 0.55), u), cs.mix((0.10, -1.22, 0.66), (-0.62, -1.36, 0.76), u)
            return {"pos": eye, "aim": at, "lens": 40, "focus": math.dist(eye, at), "fstop": 2.0}
        a = math.radians((-152 + 26 * u) if engine else (-62 - 30 * u))
        d, h = (2.15 - 0.25 * u, 1.05 - 0.10 * u) if engine else (3.05 - 0.2 * u, 0.95 + 0.25 * u)
        aim = (-0.62, 0.0, 0.62) if engine else (-0.05, 0, 0.74)
        return {"pos": (aim[0] + d * math.cos(a), aim[1] + d * math.sin(a), h), "aim": aim, "lens": 36 if engine else 31, "focus": d - 0.35, "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.003)
    return {"raytrace": True, "exposure": 0.45, "samples": 16}


# ── the repairs, very close ──────────────────────────────


def _bench(scene: bpy.types.Scene, col: bpy.types.Collection, warm: float = 1.0) -> None:
    """Sunlight on dark iron and old wood: the stage for something the size of a hand."""
    cs.sky(scene, DAY[0], 0.30, seen=0.12, tint=(1.0, 0.95, 0.88), sun_at=215.0)
    cs.sun(col, 215.0, 36.0, 3.4 * warm, (1.0, 0.86, 0.64), 1.5)
    planks = cs.scanned("side", "brown_planks_03", 0.55, tint=(0.52, 0.40, 0.28), bump=1.3, upright=True)
    back = _box(col, (-1.2, -0.02, -0.8), (1.2, 0.0, 0.8), planks)
    back.location.y = 0.16
    cs.area(col, (0.35, -0.5, 0.35), (0, 0, 0), (0.25, 0.25), 1.6, (0.75, 0.86, 1.0))


def _pour(col: bpy.types.Collection, at: tuple[float, float, float], speed: tuple[float, float, float], radius: float, start: float, fps: float, frames: int, gravity: float = 3.2) -> None:
    """Liquid leaving a pipe from ``start`` seconds on: one smooth stream that thins as it falls faster, with ripples running down it. A mesh for each
    frame, because grains thrown close together never stop looking like grains."""
    liquid = bpy.data.materials.new("liquid")
    liquid.use_nodes = True
    shader = liquid.node_tree.nodes["Principled BSDF"]
    for key, value in (("Base Color", (0.98, 0.86, 0.56, 1.0)), ("Roughness", 0.03), ("IOR", 1.38), ("Transmission Weight", 0.92), ("Coat Weight", 0.6), ("Coat Roughness", 0.02)):
        shader.inputs[key].default_value = value
    liquid.use_raytrace_refraction = True
    v0, sides = math.hypot(*speed), 20
    for f in range(1, frames + 1):
        age = (f - 1) / fps - start
        if age <= 0:
            continue
        rings = max(6, min(90, int(age * 130)))
        verts: list[tuple[float, float, float]] = []
        for i in range(rings):
            s = min(age, 0.62) * i / (rings - 1)
            vel = Vector((speed[0], speed[1], speed[2] - gravity * s))
            across = Vector((0.0, 1.0, 0.0))
            up = vel.normalized().cross(across)
            left = age - s  # when this bit of the stream left the pipe
            r = radius * math.sqrt(v0 / max(vel.length, v0)) * (1 + 0.10 * math.sin(41 * left) + 0.07 * math.sin(67 * left + 1.3)) * (0.25 + 0.75 * cs.smooth((age - s) / 0.05))
            mid = Vector(at) + Vector(speed) * s + Vector((0, 0.0016 * math.sin(23 * left), -gravity * s * s / 2 + 0.0012 * math.sin(31 * left)))
            verts += [tuple(mid + r * (math.cos(2 * math.pi * k / sides) * across + math.sin(2 * math.pi * k / sides) * up)) for k in range(sides)]
        faces: list[tuple[int, ...]] = [(i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k) for i in range(rings - 1) for k in range(sides)]
        faces += [tuple(range(sides))[::-1], tuple(range((rings - 1) * sides, rings * sides))]
        mesh = bpy.data.meshes.new("pour")
        mesh.from_pydata(verts, [], faces)
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.materials.append(liquid)
        obj = bpy.data.objects.new(f"pour_{f}", mesh)
        col.objects.link(obj)
        for g, hidden in ((max(0, f - 1), True), (f, False), (f + 1, True)):
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=g)


def _pin(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A hat pin goes into the end of the fuel pipe, turns, and comes out; and the fuel runs."""
    _bench(scene, col)
    copper, steel, pearl, brass = cs.paint("copper"), cs.paint("steel"), _mat("pearl", (0.86, 0.80, 0.72), 0.18, coat=1.0), cs.paint("brass")
    for a, b, r in (((-0.60, 0.05, 0.10), (-0.10, 0.02, 0.0), 0.009),):
        pts = [cs.mix(a, b, i / 24) for i in range(25)]
        pts = [(p[0], p[1], p[2] + 0.035 * math.sin(math.pi * i / 24) * -1) for i, p in enumerate(pts)]
        _tube(col, [*pts, (0.0, 0.0, 0.0)], r, copper)
    cs_nut = _tube(col, [(-0.055, 0.008, -0.002), (-0.028, 0.004, -0.001)], 0.0165, brass)
    cs_nut.data.bevel_resolution = 1
    hole = _tube(col, [(-0.004, 0, 0), (0.0006, 0, 0)], 0.0062, _mat("dark", (0.004, 0.003, 0.003), 0.9))
    hole.data.use_fill_caps = True
    pin = cs._empty(col, "pin")
    shaft = _tube(col, [(0.0, 0, 0), (0.012, 0, 0), (0.17, 0, 0)], 0.0011, steel)
    shaft.parent = pin
    head = cs._empty(col, "head", pin, Vector((0.176, 0, 0)))
    mesh = bpy.data.meshes.new("pearl")
    seg = 32
    verts = [(0.0095 * math.sin(math.pi * i / 16) * math.cos(2 * math.pi * k / seg), 0.0095 * math.sin(math.pi * i / 16) * math.sin(2 * math.pi * k / seg), 0.0095 * math.cos(math.pi * i / 16)) for i in range(17) for k in range(seg)]
    mesh.from_pydata(verts, [], [(i * seg + k, (i + 1) * seg + k, (i + 1) * seg + (k + 1) % seg, i * seg + (k + 1) % seg) for i in range(16) for k in range(seg)])
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(pearl)
    ball = bpy.data.objects.new("pearl", mesh)
    ball.parent = head
    col.objects.link(ball)
    out = 0.70 * seconds
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        deep = cs.smooth(t / (0.32 * seconds)) - 1.25 * cs.smooth((t - out) / (0.16 * seconds))
        jab = 0.010 * math.sin(16 * t) * (0.34 * seconds < t < 0.66 * seconds)
        pin.location = (0.085 - 0.125 * deep + jab, -0.001, 0.0)
        pin.rotation_euler = (math.radians(260 * t), math.radians(-4 + 2.5 * math.sin(9 * t)), 0)
        pin.keyframe_insert("location", frame=f)
        pin.keyframe_insert("rotation_euler", frame=f)
    _pour(col, (0.002, 0.0, -0.002), (0.26, 0.0, 0.0), 0.0052, out + 0.12 * seconds, fps, frames)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.20, -0.36, 0.11), (0.13, -0.29, 0.07), u), "aim": (0.025, 0, 0.0), "lens": 44, "focus": (0.02, -0.004, 0), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.0008)
    return {"raytrace": True, "exposure": 0.45, "samples": 16}


def _garter(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A bare wire, spitting; then a blue ribbon goes round and round it."""
    _bench(scene, col)
    cloth, copper = _mat("braid", (0.035, 0.022, 0.016), 0.9), cs.paint("copper")

    def line(x: float) -> tuple[float, float, float]:
        return (x, 0.0, 0.020 * math.sin(x * 9.0))

    for a, b in ((-0.6, -0.045), (0.045, 0.6)):
        _tube(col, [line(a + (b - a) * i / 30) for i in range(31)], 0.0072, cloth)
    rng = np.random.default_rng(2)
    for i in range(9):
        a = 2 * math.pi * i / 9
        _tube(col, [(x, 0.0034 * math.cos(a + 26 * x) * (1 + 0.5 * math.sin(math.pi * (x + 0.045) / 0.09) * rng.random()), line(x)[2] + 0.0034 * math.sin(a + 26 * x)) for x in np.linspace(-0.05, 0.05, 14).tolist()], 0.0011, copper)
    ribbon = _mat("ribbon", (0.05, 0.16, 0.42), 0.42)
    b = ribbon.node_tree.nodes["Principled BSDF"]
    b.inputs["Sheen Weight"].default_value = 0.8
    turns, steps = 7.5, 420
    half, pts = 0.0085, []
    for i in range(steps + 1):
        u = i / steps
        x, a = -0.062 + 0.124 * u, 2 * math.pi * turns * u
        r = 0.0092 + 0.0007 * math.sin(3.1 * a) + 0.0012 * u
        c = line(x)
        pts.append([(x + s * half, r * math.cos(a) * (1.0 if abs(s) < 1 else 0.985), c[2] + r * math.sin(a)) for s in (-1, -0.92, 0.92, 1)])
    start, end = 0.20 * seconds, 0.92 * seconds
    mesh = bpy.data.meshes.new("ribbon")
    mesh.from_pydata([p for row in pts for p in row], [], [(4 * i + k, 4 * i + k + 1, 4 * i + k + 5, 4 * i + k + 4) for i in range(steps) for k in range(3)])
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(ribbon)
    o = bpy.data.objects.new("ribbon", mesh)
    grow = o.modifiers.new("grow", "BUILD")
    grow.frame_start, grow.frame_duration = 1 + start * fps, (end - start) * fps
    thick = o.modifiers.new("thick", "SOLIDIFY")
    thick.thickness = 0.0007
    col.objects.link(o)
    lace = _mat("lace", (0.86, 0.82, 0.74), 0.8)
    trim = bpy.data.meshes.new("lace")
    trim.from_pydata([p for i, row in enumerate(pts) for p in (row[3], (row[3][0] + 0.0022 * (0.6 + 0.4 * math.cos(i * 1.3)), row[3][1] * 1.02, line(row[3][0])[2] + (row[3][2] - line(row[3][0])[2]) * 1.02))], [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(steps)])
    trim.materials.append(lace)
    t = bpy.data.objects.new("lace", trim)
    g2 = t.modifiers.new("grow", "BUILD")
    g2.frame_start, g2.frame_duration = grow.frame_start, grow.frame_duration
    col.objects.link(t)
    n = 260
    births = np.sort(np.concatenate([rng.normal(c * seconds, 0.02, n // 4) for c in (0.05, 0.10, 0.17, 0.24)]))
    starts = np.stack([rng.uniform(-0.02, 0.02, n), np.full(n, -0.004), rng.normal(0, 0.003, n)], axis=1)
    cs.thrown_dust(col, births, starts, rng.normal(0, 1, (n, 3)) * [0.42, 0.10, 0.42] + [0, 0.05, 0.25], 0.00016 + 0.00042 * rng.random(n) ** 2, cs.glow("spark", (1.0, 0.34, 0.05), 9.0), 5.0, fps, life=0.35, floor=-0.5, balls=True)

    def cam(tt: float) -> dict[str, Any]:
        u = cs.sine_ease(tt / seconds)
        return {"pos": cs.mix((-0.09, -0.30, 0.10), (0.05, -0.25, 0.06), u), "aim": (0.0, 0, 0.0), "lens": 46, "focus": (0.0, -0.01, 0), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.0008)
    return {"raytrace": True, "exposure": 0.45, "samples": 16}


def _brake(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A worn wooden brake block, and a strip of leather nailed over it, one brass tack at a time."""
    _bench(scene, col)
    wood, leather, iron, tack = cs.scanned("block", "brown_planks_03", 0.35, tint=(0.95, 0.72, 0.46), bump=1.2, upright=True), _mat("hide", (0.30, 0.115, 0.038), 0.55, coat=0.15), cs.paint("iron"), _mat("tack", (0.90, 0.60, 0.20), 0.35, coat=0.6)
    _box(col, (-0.13, 0.0, -0.030), (0.13, 0.085, 0.030), wood, 0.004)
    _box(col, (-0.022, 0.08, -0.022), (0.022, 0.15, 0.022), iron, 0.003)
    nt = leather.node_tree
    b = nt.nodes["Principled BSDF"]
    noise, bump = nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeBump")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 260.0, 6.0
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.5, 0.002
    nt.links.new(noise.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], b.inputs["Normal"])
    strip = _box(col, (-0.124, -0.0065, -0.027), (0.124, 0.0, 0.027), leather, 0.0022)
    down = 0.24 * seconds
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        k = cs.smooth(t / down)
        strip.location = (0.0, -0.075 * (1 - k), 0.05 * (1 - k))
        strip.rotation_euler = (math.radians(38 * (1 - k)), 0, math.radians(7 * (1 - k)))
        strip.keyframe_insert("location", frame=f)
        strip.keyframe_insert("rotation_euler", frame=f)
    spots = [(x, z) for x in (-0.105, -0.035, 0.035, 0.105) for z in (-0.017, 0.017)]
    order = [0, 1, 2, 3, 4, 5, 6, 7]
    for i, j in enumerate(order):
        x, z = spots[j]
        land = down + (0.93 * seconds - down) * (i + 0.6) / len(order)
        nail = _tube(col, [(x, 0.0, z), (x, -0.0014, z)], 0.0058, tack)
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            left = max(0.0, land - t)
            nail.location = (0, -0.0066 - min(0.14, 2.2 * left), 0)
            nail.hide_render = left > 0.09
            nail.keyframe_insert("location", frame=f)
            nail.keyframe_insert("hide_render", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        shock = sum(math.exp(-(t - (down + (0.93 * seconds - down) * (i + 0.6) / 8)) * 40) for i in range(8) if t >= down + (0.93 * seconds - down) * (i + 0.6) / 8)
        return {"pos": cs.mix((-0.24, -0.52, 0.24), (0.12, -0.46, 0.17), u), "aim": (0.0, 0, 0.0012 * min(1.0, shock)), "lens": 42, "focus": (0.0, -0.006, 0), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.0008)
    return {"raytrace": True, "exposure": 0.45, "samples": 16}


def _chemist(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """An old chemist's shelves by lamplight, and one bottle in front of all the others: LIGROIN."""
    cs.sky(scene, "brown_photostudio_02_1k.hdr", 0.06, tint=(1.0, 0.85, 0.7))
    wood, dark = cs.scanned("shop", "dark_wooden_planks", 1.4, tint=(0.80, 0.58, 0.42), upright=True), _mat("shelf", (0.12, 0.055, 0.028), 0.45, coat=0.4)
    _box(col, (-1.6, 0.36, -0.6), (1.6, 0.40, 1.9), wood)
    for z in (0.0, 0.36, 0.72, 1.08, 1.44):
        _box(col, (-1.6, 0.10, z - 0.025), (1.6, 0.38, z), dark, 0.004)
    counter = _box(col, (-1.6, -0.62, -0.42), (1.6, -0.10, -0.36), dark, 0.006)
    assert counter
    glass = {}
    for name, rgb in (("amber", (0.42, 0.15, 0.02)), ("green", (0.05, 0.22, 0.09)), ("blue", (0.03, 0.09, 0.34)), ("clear", (0.62, 0.68, 0.66)), ("white", (0.80, 0.78, 0.72))):
        glass[name] = _mat(f"glass_{name}", rgb, 0.08, coat=1.0)
    cork, paper, ink = _mat("cork", (0.46, 0.29, 0.15), 0.9), _mat("paper", (0.80, 0.72, 0.55), 0.85), _mat("ink", (0.035, 0.022, 0.016), 0.8)

    def bottle(at: Sequence[float], tall: float, wide: float, mat: bpy.types.Material, label: str = "") -> None:
        seg, prof = 40, ((0.0, 0.0), (0.92, 0.0), (1.0, 0.03), (1.0, 0.62), (0.86, 0.72), (0.40, 0.80), (0.36, 0.84), (0.36, 0.95), (0.46, 0.96), (0.46, 1.0), (0.0, 1.0))
        mesh = bpy.data.meshes.new("bottle")
        mesh.from_pydata([(wide * r * math.cos(2 * math.pi * k / seg), wide * r * math.sin(2 * math.pi * k / seg), tall * z) for r, z in prof for k in range(seg)], [],
                         [(i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k) for i in range(len(prof) - 1) for k in range(seg)])
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.materials.append(mat)
        o = bpy.data.objects.new("bottle", mesh)
        o.location = at
        col.objects.link(o)
        plug = _tube(col, [(at[0], at[1], at[2] + tall * 0.99), (at[0], at[1], at[2] + tall * 1.07)], wide * 0.34, cork)
        assert plug
        rows, arc = 2, 14
        lab = bpy.data.meshes.new("label")
        lab.from_pydata([(wide * 1.012 * math.sin(math.radians(-52 + 104 * k / arc)), -wide * 1.012 * math.cos(math.radians(-52 + 104 * k / arc)), tall * (0.16 + 0.36 * r)) for r in range(rows) for k in range(arc + 1)], [], [(k, k + 1, k + arc + 2, k + arc + 1) for k in range(arc)])
        lab.polygons.foreach_set("use_smooth", [True] * arc)
        lab.materials.append(paper)
        q = bpy.data.objects.new("label", lab)
        q.location = at
        col.objects.link(q)
        if label:
            words = _text(col, label, (at[0], at[1] - wide * 1.03, at[2] + tall * 0.345), wide * 0.42, ink)
            assert words

    rng = np.random.default_rng(8)
    for z in (0.0, 0.36, 0.72, 1.08):
        x = -1.5
        while x < 1.5:
            wide = float(rng.uniform(0.032, 0.062))
            bottle((x + wide, 0.20 + float(rng.uniform(-0.02, 0.05)), z), float(rng.uniform(0.17, 0.29)), wide, glass[str(rng.choice(["amber", "amber", "green", "blue", "clear", "white"]))])
            x += 2 * wide + float(rng.uniform(0.012, 0.05))
    bottle((0.0, -0.32, -0.36), 0.36, 0.088, glass["amber"], "LIGROIN")
    cs.put(col, cs.prop_mesh("vintage_oil_lamp"), (0.34, -0.26, -0.36), 20, 1.0)
    flame = bpy.data.lights.new("lamp", "POINT")
    flame.energy, flame.color, flame.shadow_soft_size = 9.0, (1.0, 0.60, 0.28), 0.03
    lamp = bpy.data.objects.new("lamp", flame)
    lamp.location = (0.30, -0.42, 0.02)
    col.objects.link(lamp)
    cs.area(col, (-0.9, -1.3, 0.9), (0, 0, 0.1), (0.6, 0.6), 16, (1.0, 0.78, 0.55))
    cs.area(col, (0.2, -0.3, 1.8), (0, 0.3, 0.5), (1.6, 0.3), 9, (1.0, 0.70, 0.42))
    for f in range(1, frames + 1):
        flame.energy = 9.0 * (1 + 0.07 * math.sin(f * 0.9) + 0.05 * math.sin(f * 2.3))
        flame.keyframe_insert("energy", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-0.42, -2.0, 0.42), (-0.10, -1.22, -0.08), u), "aim": cs.mix((0.05, 0.1, 0.30), (0.03, -0.3, -0.12), u), "lens": 34, "focus": (0.0, -0.36, -0.2), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.55, "samples": 16}


def _telegram(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A telegram on a desk by lamplight. Its words are not known, so only where it went is shown."""
    cs.sky(scene, "brown_photostudio_02_1k.hdr", 0.05, tint=(1.0, 0.85, 0.7))
    desk = cs.scanned("desk", "dark_wooden_planks", 0.9, tint=(0.75, 0.52, 0.36), rough=(0.25, 0.7), upright=True)
    _box(col, (-1.5, -0.02, -1.2), (1.5, 0.0, 1.2), desk)
    paper, ink, red = _mat("form", (0.80, 0.70, 0.50), 0.9), _mat("type", (0.03, 0.025, 0.035), 0.7), _mat("stamp", (0.42, 0.04, 0.03), 0.8)
    form = _box(col, (-0.19, -0.0215, -0.12), (0.19, -0.0205, 0.12), paper)
    assert form
    lay = -0.0222
    _text(col, "TELEGRAMM", (0, lay, 0.082), 0.040, ink)
    for z in (0.052, -0.060, -0.095):
        _tube(col, [(-0.17, lay, z), (0.17, lay, z)], 0.0006, ink)
    for i, (words, z, at) in enumerate((("Von:  PFORZHEIM", 0.028, 0.18), ("An:  CARL BENZ, MANNHEIM", -0.010, 0.42), ("August 1888", -0.080, 0.70))):
        line = _text(col, words, (-0.165, lay, z), 0.021, ink, align="LEFT")
        for f in range(1, frames + 1):  # typed, letter by letter
            t = (f - 1) / fps
            k = max(0, min(len(words), int((t - at * seconds * 0.8) * 28)))
            line.hide_render = k == 0
            line.data.body = words
            line.keyframe_insert("hide_render", frame=f)
        assert i >= 0
    ring = bpy.data.curves.new("ring", "CURVE")
    ring.dimensions, ring.bevel_depth = "3D", 0.0011
    s = ring.splines.new("POLY")
    s.points.add(47)
    for i, p in enumerate(s.points):
        a = 2 * math.pi * i / 48
        p.co = (0.125 + 0.030 * math.cos(a), lay, -0.077 + 0.030 * math.sin(a), 1)
    s.use_cyclic_u = True
    ring.materials.append(red)
    col.objects.link(bpy.data.objects.new("ring", ring))
    lamp = cs.area(col, (0.35, -0.55, 0.40), (0, 0, 0), (0.16, 0.16), 7.5, (1.0, 0.66, 0.34))
    lamp.name = "desk_lamp"
    cs.area(col, (-0.5, -0.5, -0.3), (0, 0, 0), (0.4, 0.4), 1.2, (0.5, 0.65, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-0.10, -0.92, -0.36), (0.02, -0.80, -0.18), u), "aim": (0.0, 0, 0.0), "lens": 34, "focus": 0.85, "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.0015)
    return {"raytrace": True, "exposure": 0.55, "samples": 16}


def _town(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Dusk in a small town: lit windows, wet cobbles, and the car rolling to a stop."""
    cs.sky(scene, "qwantani_moonrise_puresky_2k.hdr", 0.22, tint=(0.62, 0.74, 1.15))
    cobbles = cs.scanned("street", "cobblestone_floor_08", 2.3, tint=(0.66, 0.64, 0.66), rough=(0.12, 0.6), bump=1.2)
    _box(col, (-30, -4.2, -0.2), (60, 4.2, 0.0), cobbles)
    plaster = [cs.scanned(f"wall{i}", "plastered_wall", 2.6, tint=t, upright=True) for i, t in enumerate(((0.95, 0.84, 0.66), (0.86, 0.72, 0.60), (0.80, 0.82, 0.76)))]
    timber, tiles, pane, stone = _mat("timber", (0.075, 0.04, 0.022), 0.8), cs.scanned("tiles", "roof_slates_02", 2.0, tint=(0.62, 0.34, 0.24)), cs.glow("window", (1.0, 0.62, 0.26), 3.4), _mat("sill", (0.30, 0.27, 0.23), 0.9)
    rng = np.random.default_rng(4)
    dark = _mat("unlit", (0.02, 0.025, 0.035), 0.1, coat=1.0)

    def slab(name: str, corners: Sequence[Sequence[float]], mat: bpy.types.Material, thick: float = 0.0) -> None:
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(c) for c in corners], [], [tuple(range(len(corners)))])
        mesh.materials.append(mat)
        o = bpy.data.objects.new(name, mesh)
        if thick:
            m = o.modifiers.new("thick", "SOLIDIFY")
            m.thickness, m.offset = thick, 0.0
        col.objects.link(o)

    def beam(x0: float, z0: float, x1: float, z1: float, face: float, side: int, wide: float = 0.085) -> None:
        d = Vector((x1 - x0, 0, z1 - z0))
        n = Vector((-d.z, 0, d.x)).normalized() * wide
        out = Vector((0, -side * 0.05, 0))
        a0, a1 = Vector((x0, face, z0)), Vector((x1, face, z1))
        ring = [a0 + n, a1 + n, a1 - n, a0 - n]
        mesh = bpy.data.meshes.new("beam")
        mesh.from_pydata([tuple(q) for q in ring] + [tuple(q + out) for q in ring], [], [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
        mesh.materials.append(timber)
        col.objects.link(bpy.data.objects.new("beam", mesh))

    def window(x0: float, x1: float, z0: float, z1: float, face: float, side: int, lit: bool) -> None:
        m = (x0 + x1) / 2
        _box(col, (x0, min(face, face - side * 0.03), z0), (x1, max(face, face - side * 0.03), z1), pane if lit else dark)
        for lo, hi in (((m - 0.022, z0), (m + 0.022, z1)), ((x0, z0 + 0.62 * (z1 - z0) - 0.02), (x1, z0 + 0.62 * (z1 - z0) + 0.02)), ((x0 - 0.05, z1), (x1 + 0.05, z1 + 0.07)), ((x0 - 0.05, z0), (x0, z1)), ((x1, z0), (x1 + 0.05, z1))):
            _box(col, (lo[0], min(face, face - side * 0.055), lo[1]), (hi[0], max(face, face - side * 0.055), hi[1]), timber)
        _box(col, (x0 - 0.07, min(face, face - side * 0.13), z0 - 0.09), (x1 + 0.07, max(face, face - side * 0.13), z0), stone)

    for side in (-1, 1):  # timber-framed houses, their gables to the street
        x, i = -14.0, 0
        while x < 44:
            wide, tall, deep = float(rng.uniform(4.2, 5.8)), float(rng.uniform(4.7, 5.7)), 7.0
            y0 = side * (3.4 + float(rng.uniform(0.0, 0.45)))
            wall, face, top = plaster[(i + (side > 0)) % 3], y0 - side * 0.02, tall + 0.60 * wide
            _box(col, (x, min(y0, y0 + side * deep), 0), (x + wide, max(y0, y0 + side * deep), tall), wall)
            mid = x + wide / 2
            slab("gable", ((x, y0, tall), (x + wide, y0, tall), (mid, y0, top)), wall)
            for end in (x - 0.35, x + wide + 0.35):
                low = tall - 0.35 * (top - tall) / (wide / 2)
                eave, back = y0 - side * 0.42, y0 + side * deep
                slab("roof", ((end, eave, low), (mid, eave, top + 0.05), (mid, back, top + 0.05), (end, back, low)), tiles, 0.12)
                beam(end, low - 0.06, mid, top - 0.02, y0 - side * 0.36, side, 0.07)
            for z in (0.35, 2.55, tall - 0.05):
                _box(col, (x, min(face, face - side * 0.07), z - 0.09), (x + wide, max(face, face - side * 0.07), z + 0.09), timber, 0.008)
            for k in range(5):
                xx = x + wide * k / 4
                beam(xx, 0.35, xx, tall, face, side)
            beam(x + 0.05, 2.65, x + wide / 4, tall - 0.12, face, side, 0.06)
            beam(x + wide - 0.05, 2.65, x + wide * 0.75, tall - 0.12, face, side, 0.06)
            beam(mid, tall, mid, top - 0.2, face, side)
            half = wide * 0.26
            beam(mid - half, tall + 0.48 * (top - tall), mid + half, tall + 0.48 * (top - tall), face, side, 0.07)
            for k in range(4):
                a, b = x + wide * (k + 0.26) / 4, x + wide * (k + 0.74) / 4
                if k == (i + (side > 0)) % 4:
                    _box(col, (a - 0.12, min(face, face - side * 0.05), 0.05), (b + 0.12, max(face, face - side * 0.05), 2.15), timber)  # a door
                else:
                    window(a, b, 1.05, 2.15, face, side, bool(rng.random() < 0.55))
                if 0 < k < 3 or rng.random() < 0.6:
                    window(a, b, 3.15, 4.15, face, side, bool(rng.random() < 0.55))
            for s in (-1, 1):
                window(mid + s * wide * 0.105 - wide * 0.055, mid + s * wide * 0.105 + wide * 0.055, tall + 0.35, tall + 0.95, face, side, bool(rng.random() < 0.5))
            x += wide + float(rng.uniform(0.05, 0.5))
            i += 1
    # the street bends away under a church tower
    _box(col, (47, -6, 0), (53, 2, 12), plaster[2])
    for foot, next_foot in (((46.6, -6.4), (53.4, -6.4)), ((53.4, -6.4), (53.4, 2.4)), ((53.4, 2.4), (46.6, 2.4)), ((46.6, 2.4), (46.6, -6.4))):
        slab("spire", ((*foot, 12.0), (*next_foot, 12.0), (50, -2, 26)), tiles)
    _box(col, (46.9, -2.7, 8.2), (47.0, -1.3, 10.4), pane)
    lamps = cs.prop_mesh("street_lamp_01")
    for x, side in ((-3.0, -1), (4.5, 1), (12.0, -1)):
        cs.put(col, lamps, (x, side * 2.9, 0), 90, 1.0)
        data = bpy.data.lights.new("street", "POINT")
        data.energy, data.color, data.shadow_soft_size = 190.0, (1.0, 0.62, 0.30), 0.12
        o = bpy.data.objects.new("street", data)
        o.location = (x, side * 2.35, 3.1)
        col.objects.link(o)
    car = cs.load_vehicle(col, "benz_motorwagen")
    stop = 0.78 * seconds
    cs.drive(car, lambda t: (3.4 - 2.9 * (1 - min(1.0, t / stop)) ** 1.7 * stop, -0.25), seconds, fps, None, shake=0.6)
    riders.family(col, car, frames, fps, 0.7)
    cs.area(col, (0.6, -2.4, 2.6), (3.0, -0.2, 1.2), (0.8, 0.8), 30, (1.0, 0.72, 0.44))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-2.6, -1.9, 1.55), (-1.4, -1.6, 1.65), u), "aim": (4.4, 0.2, 1.75), "lens": 28, "focus": (2.6, -0.3, 1.3), "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.006)
    return {"raytrace": True, "exposure": 0.75, "samples": 14, "motion_blur": True}


def _name(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The top of the last hill. They cross it black against the sunset, and her name stands in the sky."""
    cs.sky(scene, DUSK[0], 0.50, sun_at=80.0, tint=DUSK[2])
    cs.sun(col, 80.0, 5.0, 3.0, (1.0, 0.58, 0.28), 1.0)

    def land(x: Any, y: Any) -> Any:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        away = np.maximum(0.0, np.abs(y - 0.2) - 1.7)
        return -0.055 * away**1.35 + 0.05 * np.sin(0.35 * x + 0.6) + 0.02 * np.sin(1.7 * x) * np.sin(1.3 * y)

    green = cs.scanned("meadow", "leafy_grass", 3.0, tint=(0.62, 1.0, 0.40), bump=1.0)
    cs.polar_ground(col, "land", land, green, centre=(0.0, -4.0), near=0.05, far=300.0, rings=220, spokes=360).visible_shadow = False
    tufts = [m for a in ("grass_medium_01", "grass_medium_02") for m in cs.prop_mesh(a)]
    rng = np.random.default_rng(9)
    spots = [(x, y, float(land(x, y))) for x, y in zip(rng.uniform(-7, 7, 1500), np.concatenate([rng.uniform(-7.0, -1.2, 900), rng.uniform(1.4, 4.0, 600)]), strict=True)]
    cs.scatter(col, tufts, spots, rng.uniform(0.35, 0.9, 1500).tolist(), seed=4, tilt=0.15, sink=0.02)
    trees = load_species("tree_small_02", tint=(0.9, 1.0, 0.62))
    for x, y, tall in ((4.6, 3.4, 5.4), (-5.6, 6.0, 6.0), (7.5, 8.0, 7.0)) if trees else ():
        o = bpy.data.objects.new("tree", trees[0].mesh)
        o.location, o.scale, o.rotation_euler = (x, y, float(land(x, y)) - 0.05), (tall / trees[0].tall,) * 3, (0, 0, x)
        col.objects.link(o)
    shine = cs.glow("name", (1.0, 0.70, 0.34), 5.0)
    for words, z in (("BERTHA", 6.0), ("BENZ", 4.0)):
        _text(col, words, (0, 1.2, z), 2.5, shine, deep=0.05, bevel=0.01)
    car = cs.load_vehicle(col, "benz_motorwagen")
    cs.drive(car, lambda t: (-2.3 + 3.6 * t / seconds, 0.2), seconds, fps, land, shake=0.8)
    riders.family(col, car, frames, fps)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-0.5, -9.4, 0.05), (0.2, -8.9, 0.15), u), "aim": (0.0, 0.2, 2.75), "lens": 33, "focus": (0, 0.2, 1.0), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.004)
    return {"raytrace": True, "exposure": 0.0, "samples": 16}


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "dawn": _dawn, "car": _car_view, "engine": lambda scene, col, seconds, fps, frames: _car_view(scene, col, seconds, fps, frames, engine=True),
    "gear": lambda scene, col, seconds, fps, frames: _car_view(scene, col, seconds, fps, frames, gear=True), "chemist": _chemist, "pin": _pin, "garter": _garter, "brake": _brake, "telegram": _telegram, "town": _town, "name": _name,
    **{k: _road_view(k) for k in ROADS},
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown Benz view {view!r}: {sorted(VIEWS)}")
    out = VIEWS[view](scene, cs.collection(scene, "benzworld"), frames / fps, fps, frames)
    return {"samples": 14, "own_camera": True, **out}


BUILDERS = {"benz": _build}


def views() -> list[str]:
    return sorted(VIEWS)
