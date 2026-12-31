"""The Moon, for the story of the cars that were left there (bpy): named views for documentary Shorts.

The ground is made here (craters, hills, scanned regolith, scattered stones); ``flyover`` uses NASA's own terrain model of
the Apollo 17 valley. One hard sun, a black sky with no stars (a daylight exposure shows none) and no haze: distance does
not fade things on the Moon. Dust flies in clean arcs, because there is no air to hold it up.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from forge_blender_runtime import carstage as cs

G_MOON = 1.62
SUN = {"azimuth": 205.0, "height": 21.0}


# ── the ground ───────────────────────────────────────────


def _craters(seed: int, reach: float, count: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    r = 0.35 * (1 - rng.random(count)) ** (-1 / 1.7)
    r = np.clip(r, 0.35, 16.0)
    a, d = rng.uniform(0, 2 * math.pi, count), reach * np.sqrt(rng.random(count))
    return np.stack([d * np.cos(a), d * np.sin(a), r], axis=1)


CRATERS = _craters(17, 260.0, 900)


HILLS = ((18, 2300, 520, 760), (52, 3000, 760, 900), (96, 2500, 380, 800), (140, 3200, 640, 900), (188, 2700, 460, 800), (236, 3000, 700, 950), (290, 2500, 420, 700), (335, 3100, 620, 820))
FAR_CRATERS = _craters(23, 3600.0, 260) * np.array([1.0, 1.0, 22.0])


def _clear_of(path_y: float = 0.0) -> np.ndarray:
    """No big hole under the strip the rover drives on."""
    c = CRATERS
    return c[~((np.abs(c[:, 1] - path_y) < c[:, 2] * 1.5 + 1.4) & (c[:, 2] > 0.55))]


def height(x: Any, y: Any) -> Any:
    """The surface, in metres: works on one point or on whole arrays."""
    x, y = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    shape = x.shape
    x, y = x.ravel(), y.ravel()
    d = np.hypot(x, y)
    far = np.clip((d - 420) / 700, 0, 1)
    z = np.zeros(len(x))
    rng = np.random.default_rng(4)
    for wave in (47.0, 29.0, 17.0, 11.0, 6.1, 3.7, 2.1, 1.2, 0.7, 0.41):
        for _ in range(3):
            a, p = rng.uniform(0, math.pi), rng.uniform(0, 7)
            z += 0.0105 * wave**0.86 * np.sin((x * math.cos(a) + y * math.sin(a)) * 2 * math.pi / wave + p)
    holes = _clear_of()
    if len(x) < 64:  # a few points (wheels, stones): every crater at once
        q = np.hypot(x[:, None] - holes[:, 0], y[:, None] - holes[:, 1]) / holes[:, 2]
        z += np.where(q < 2.6, np.where(q < 1, 0.17 * holes[:, 2] * (q * q - 1), 0.0) + 0.05 * holes[:, 2] * np.exp(-(((q - 1.05) / 0.3) ** 2)), 0.0).sum(axis=1)
    else:
        for cx, cy, r in holes:
            near = np.flatnonzero((np.abs(x - cx) < 2.6 * r) & (np.abs(y - cy) < 2.6 * r))
            if len(near):
                q = np.hypot(x[near] - cx, y[near] - cy) / r
                z[near] += np.where(q < 2.6, np.where(q < 1, 0.17 * r * (q * q - 1), 0.0) + 0.05 * r * np.exp(-(((q - 1.05) / 0.3) ** 2)), 0.0)
    if far.any():
        for az, dist, high, wide in HILLS:
            a = math.radians(az)
            q = ((x - dist * math.cos(a)) ** 2 + (y - dist * math.sin(a)) ** 2) / wide**2
            z += high * np.exp(-q * 1.25) * far
        for wave in (1300.0, 820.0, 510.0, 330.0, 210.0, 130.0, 84.0, 52.0):  # old, worn mountains: lumpy, never jagged
            for _ in range(3):
                a, p, k = rng.uniform(0, math.pi), rng.uniform(0, 7), rng.uniform(0.2, 0.7)
                u, v = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)
                z += 0.034 * wave**0.97 * far * np.sin(u * 2 * math.pi / wave + p + 1.4 * np.sin(v * k * 2 * math.pi / wave + 2 * p))
        for cx, cy, r in FAR_CRATERS:
            near = np.flatnonzero((np.abs(x - cx) < 2.2 * r) & (np.abs(y - cy) < 2.2 * r))
            if len(near):
                q = np.hypot(x[near] - cx, y[near] - cy) / r
                z[near] += far[near] * (np.where(q < 1, 0.19 * r * (q * q - 1), 0.0) + 0.05 * r * np.exp(-(((q - 1.05) / 0.28) ** 2)))
    return z.reshape(shape) if shape else float(z[0])


def at(x: float, y: float) -> float:
    return float(height(x, y))


def _ground(col: bpy.types.Collection, centre: tuple[float, float] = (0.0, 0.0), near: float = 0.05) -> None:
    mat = cs.scanned("regolith", "moon_02", 2.2, tint=(0.60, 0.635, 0.69), bump=1.4, second=("moon_dusted_03", 5.5, 0.55), patches=(0.34, (75.0, 420.0)))
    cs.polar_ground(col, "regolith", height, mat, centre=centre, near=near, far=5200.0, rings=420, spokes=640)


def _stones(col: bpy.types.Collection, centre: tuple[float, float], count: int = 420, reach: float = 42.0, clear: float = 1.5, seed: int = 8, biggest: float = 5.0) -> None:
    rocks = [cs.prop_mesh(f"moon_rock_0{i}")[0] for i in (1, 2, 3, 5, 7)]
    mat = cs.scanned("rock", "moon_01", 0.6, tint=(0.5, 0.49, 0.48), bump=0.8)
    for r in rocks:
        r.data.materials.clear()
        r.data.materials.append(mat)
    rng = np.random.default_rng(seed)
    spots: list[tuple[float, float, float]] = []
    sizes: list[float] = []
    while len(spots) < count:
        d, a = reach * rng.random() ** 1.3, rng.uniform(0, 2 * math.pi)
        x, y = centre[0] + d * math.cos(a), centre[1] + d * math.sin(a)
        if abs(y) < clear:
            continue
        k = float(np.clip(0.16 * (1 - rng.random()) ** (-1 / 1.6), 0.16, biggest))
        spots.append((x, y, at(x, y)))
        sizes.append(k)
    cs.scatter(col, rocks, spots, sizes, seed=seed, tilt=0.8, sink=0.03)


def _light(scene: bpy.types.Scene, col: bpy.types.Collection, azimuth: float = SUN["azimuth"], high: float = SUN["height"], energy: float = 11.0, fill: float = 0.012) -> None:
    cs.black_sky(scene, fill)
    cs.sun(col, azimuth, high, energy, (1.0, 0.965, 0.92), 0.53)


def _earth(col: bpy.types.Collection, toward: Vector, size_deg: float = 2.6, distance: float = 4000.0, sun_azimuth: float = SUN["azimuth"]) -> bpy.types.Object:
    """The Earth, a little larger than it really looks (2 degrees), lit from the same side as everything else."""
    r = distance * math.tan(math.radians(size_deg / 2))
    mesh = bpy.data.meshes.new("earth")
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=r, calc_uvs=True)
    bm.to_mesh(mesh)
    bm.free()
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    folder = cs.library() / "textures" / "earth"
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".png", ".jpeg", ".tif"))
    day = next((p for p in files if "day" in p.name.lower() or "land" in p.name.lower() or "blue" in p.name.lower()), files[0])
    cloud = next((p for p in files if "cloud" in p.name.lower()), None)
    mat = bpy.data.materials.new("earth")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(day), check_existing=True)
    colour = tex.outputs[0]
    if cloud:
        c, m = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeMix")
        c.image = bpy.data.images.load(str(cloud), check_existing=True)
        m.data_type = "RGBA"
        m.inputs[7].default_value = (0.95, 0.97, 1.0, 1)
        nt.links.new(c.outputs[0], m.inputs[0])
        nt.links.new(colour, m.inputs[6])
        colour = m.outputs[2]
    else:  # weather systems from stretched noise
        tc, mp, n1, r1, m = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "Mapping", "TexNoise", "ValToRGB", "Mix"))
        mp.inputs["Scale"].default_value = (1.0 / r, 1.0 / r, 2.1 / r)
        n1.inputs["Scale"].default_value, n1.inputs["Detail"].default_value, n1.inputs["Distortion"].default_value = 2.1, 9.0, 1.1
        r1.color_ramp.elements[0].position, r1.color_ramp.elements[1].position = 0.44, 0.63
        m.data_type = "RGBA"
        m.inputs[7].default_value = (0.86, 0.9, 0.96, 1)
        nt.links.new(tc.outputs["Object"], mp.inputs[0])
        nt.links.new(mp.outputs[0], n1.inputs["Vector"])
        nt.links.new(n1.outputs[0], r1.inputs[0])
        nt.links.new(r1.outputs[0], m.inputs[0])
        nt.links.new(colour, m.inputs[6])
        colour = m.outputs[2]
    lit, dot, ramp = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeVectorMath"), nt.nodes.new("ShaderNodeMapRange")
    a = math.radians(sun_azimuth)
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (math.cos(a) * 0.93, math.sin(a) * 0.93, 0.36)
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = -0.08, 0.5
    ramp.inputs["To Max"].default_value = 2.0
    nt.links.new(lit.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], ramp.inputs["Value"])
    nt.links.new(colour, b.inputs["Emission Color"])
    nt.links.new(ramp.outputs[0], b.inputs["Emission Strength"])
    b.inputs["Base Color"].default_value = (0, 0, 0, 1)
    b.inputs["Specular IOR Level"].default_value = 0.0
    mesh.materials.append(mat)
    o = bpy.data.objects.new("earth", mesh)
    o.location = toward.normalized() * distance
    o.rotation_euler = (math.radians(23), 0, math.radians(150))
    col.objects.link(o)
    return o


# ── the rover ────────────────────────────────────────────


def _wire_tyre(radius: float, width: float) -> bpy.types.Mesh:
    """The real tyre's idea: a hoop woven from steel wire, with V-shaped titanium treads riveted over half of it."""
    def spot(theta: float, v: float, lift: float = 0.0) -> tuple[float, float, float]:
        r = radius - 0.052 * abs(v) ** 3.2 + lift
        return (r * math.sin(theta), v * width / 2, r * math.cos(theta))

    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    mats: list[int] = []
    wires, steps, thick = 132, 11, 0.0011
    for way in (1, -1):
        for i in range(wires):
            t0 = 2 * math.pi * i / wires
            base = len(verts)
            for k in range(steps):
                v = -1 + 2 * k / (steps - 1)
                th = t0 + way * v * 0.30
                weave = 0.0011 * (1 if (i + k) % 2 else -1) * way
                p = Vector(spot(th, v, weave))
                q = Vector(spot(th + way * 0.06, v + 0.2, weave))
                along = (q - p).normalized()
                out = Vector((p.x, 0, p.z)).normalized()
                side = along.cross(out).normalized()
                for off in (side * thick, out * thick, -side * thick, -out * thick):
                    verts.append(tuple(p + off))
            for k in range(steps - 1):
                for e in range(4):
                    a, b = base + k * 4 + e, base + k * 4 + (e + 1) % 4
                    faces.append((a, b, b + 4, a + 4))
                    mats.append(0)
    treads = 58
    for i in range(treads):
        t0 = 2 * math.pi * i / treads
        for half in (1, -1):
            base = len(verts)
            for k in range(6):
                v = half * (0.015 + 0.8 * k / 5)
                th = t0 + abs(v) * 0.115
                for lift in (0.0016, 0.0042):
                    for edge in (-0.017, 0.017):
                        verts.append(spot(th + edge, v, lift))
            for k in range(5):
                a = base + k * 4
                faces += [(a + 2, a + 3, a + 7, a + 6), (a, a + 2, a + 6, a + 4), (a + 1, a + 5, a + 7, a + 3)]
                mats += [1, 1, 1]
    mesh = bpy.data.meshes.new("wire_tyre")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(cs.paint("zinc_wire"))
    mesh.materials.append(cs.paint("titanium"))
    mesh.polygons.foreach_set("material_index", mats)
    mesh.update()
    return mesh


def rover(col: bpy.types.Collection) -> cs.Vehicle:
    import re

    car = cs.load_vehicle(col, "lunar_rover")
    gone = re.compile(car.config["tyre_parts"])
    tyre = _wire_tyre(0.338, 0.158)
    for o in list(car.parts):
        if gone.search(o.name.split(".")[0]):
            car.parts.remove(o)
            bpy.data.objects.remove(o, do_unlink=True)
    for w in car.wheels:
        o = bpy.data.objects.new("tyre", tyre)
        o.parent = w.holder
        col.objects.link(o)
    return car


def _tracks(col: bpy.types.Collection, path: Callable[[float], tuple[float, float]], t0: float, t1: float, half: float = 0.8, width: float = 0.17) -> None:
    """The herringbone print the treads leave, pressed along both sides of the way it came."""
    mat = cs.scanned("print", "moon_02", 0.9, tint=(0.40, 0.42, 0.46), bump=1.0)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    uv, sep = nt.nodes.new("ShaderNodeUVMap"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs[0], sep.inputs[0])

    def m(op: str, a: Any, c: Any = None) -> Any:
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for s, v in zip(n.inputs, (a, c), strict=False):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                s.default_value = v
            else:
                nt.links.new(v, s)
        return n.outputs[0]

    vee = m("SINE", m("MULTIPLY", m("SUBTRACT", sep.outputs[0], m("MULTIPLY", m("ABSOLUTE", m("SUBTRACT", sep.outputs[1], 0.5)), 0.11)), 2 * math.pi / 0.05))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.9
    bump.inputs["Distance"].default_value = 0.012
    nt.links.new(vee, bump.inputs["Height"])
    old = b.inputs["Normal"].links[0].from_socket
    nt.links.new(old, bump.inputs["Normal"])
    nt.links.new(bump.outputs[0], b.inputs["Normal"])
    n = max(2, int((t1 - t0) * 60))
    for side in (half, -half):
        verts, faces, uvs, run, last = [], [], [], 0.0, None
        for i in range(n + 1):
            t = t0 + (t1 - t0) * i / n
            x, y = path(t)
            x1, y1 = path(t + 0.02)
            d = math.hypot(x1 - x, y1 - y) or 1.0
            nx, ny = -(y1 - y) / d, (x1 - x) / d
            if last is not None:
                run += math.hypot(x - last[0], y - last[1])
            last = (x, y)
            for e, q in enumerate((-1.0, 1.0)):
                px, py = x + nx * (side + q * width / 2), y + ny * (side + q * width / 2)
                verts.append((px, py, at(px, py) + 0.006))
                uvs.append((run, float(e)))
            if i:
                k = 2 * i
                faces.append((k - 2, k - 1, k + 1, k))
        mesh = bpy.data.meshes.new("track")
        mesh.from_pydata(verts, [], faces)
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
        mesh.materials.append(mat)
        o = bpy.data.objects.new("track", mesh)
        col.objects.link(o)


def _rooster(col: bpy.types.Collection, car: cs.Vehicle, way: list[tuple[float, float, float, float]], fps: float, per_frame: int = 260, seed: int = 2, power: float = 1.0, grain: float = 1.0, lift: float = 0.5) -> None:
    """Dust off all four wheels: each grain leaves the tread and flies a parabola."""
    rng = np.random.default_rng(seed)
    births, starts, speeds, radii = [], [], [], []
    for f in range(len(way)):
        x, y, yaw, run = way[f]
        v = (way[min(f + 1, len(way) - 1)][3] - way[max(f - 1, 0)][3]) * fps / max(1, min(f + 1, len(way) - 1) - max(f - 1, 0))
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        n = int(per_frame * min(1.6, v / 3.0))
        for w in car.wheels:
            k = n // 4
            if not k:
                continue
            u = rng.random((k, 6))
            back = -(0.10 + 0.55 * u[:, 0] ** 2) * v * power
            up = (0.05 + 0.62 * u[:, 1] ** 2.4) * v * lift * power
            side = (u[:, 2] - 0.5) * 0.22 * v
            ox, oy = w.at.x - w.radius * 0.55 + (u[:, 3] - 0.5) * 0.12, w.at.y + (u[:, 4] - 0.5) * 0.16
            wx, wy = x + ox * c - oy * s, y + ox * s + oy * c
            births.append(np.full(k, f / fps) + u[:, 5] / fps)
            starts.append(np.stack([wx, wy, height(wx, wy) + 0.03 + 0.1 * u[:, 0]], axis=1))
            fwd = v + back
            speeds.append(np.stack([fwd * c - side * s, fwd * s + side * c, up], axis=1))
            radii.append(grain * (0.0012 + 0.0042 * rng.random(k) ** 3))
    mat = bpy.data.materials.new("grain")
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.55, 0.545, 0.54, 1)
    b.inputs["Roughness"].default_value = 1.0
    cs.thrown_dust(col, np.concatenate(births), np.concatenate(starts), np.concatenate(speeds), np.concatenate(radii), mat, G_MOON, fps, life=6.0)


# ── views ────────────────────────────────────────────────


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown Moon view {view!r}: {sorted(VIEWS)}")
    seconds = frames / fps
    col = cs.collection(scene, "moon")
    out = VIEWS[view](scene, col, seconds, fps, frames)
    scene.view_settings.look = "AgX - Medium High Contrast"
    return {"raytrace": False, "samples": 12, "exposure": 0.75, "own_camera": True, **out}


def _still_rover(col: bpy.types.Collection, yaw: float = 0.0, x: float = 0.0, y: float = 0.0) -> cs.Vehicle:
    car = rover(col)
    cs.place(car, x, y, yaw, at)
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    _tracks(col, lambda t: (x + (t - 14.0) * c, y + (t - 14.0) * s), 0.0, 13.2)
    return car


def _parked(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    _light(scene, col, azimuth=238, high=17)
    _ground(col)
    _stones(col, (0, 0))
    _still_rover(col, yaw=28)
    z = at(0, 0)
    _earth(col, Vector((0.94, 0.34, 0.40)), size_deg=4.2, sun_azimuth=238)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        pos = cs.mix((-7.4, -3.4, z + 0.55), (-5.6, -2.9, z + 0.72), u)
        return {"pos": pos, "aim": (0.3, 0.25, z + 1.42), "lens": 33 + 3 * u, "focus": (0.0, 0.0, z + 0.7), "fstop": 6.0}

    cs.fly(scene, frames, fps, cam, 0.004)
    return {}


def _assemble(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Every part flies in from where an engineer's exploded drawing would put it."""
    cs.black_sky(scene, 0.05, seen=0.0)
    cs.area(col, (3.5, 4, 4.5), (0, 0, 0.6), (3.0, 1.2), 900, (1.0, 0.93, 0.84))
    cs.area(col, (-4, -3, 3.0), (0, 0, 0.6), (0.6, 4.0), 700, (0.62, 0.78, 1.0))
    cs.area(col, (0, -5, 0.8), (0, 0, 0.6), (5.0, 0.4), 260, (1.0, 1.0, 1.0))
    floor = bpy.data.materials.new("floor")
    floor.use_nodes = True
    b = floor.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.012, 0.013, 0.016, 1)
    b.inputs["Roughness"].default_value = 0.22
    cs.polar_ground(col, "floor", lambda x, y: np.zeros_like(np.asarray(x, dtype=float)), floor, far=60.0, rings=30, spokes=64)
    car = rover(col)
    rng = np.random.default_rng(6)
    centre = Vector((0, 0, 0.45))
    movers: list[tuple[Any, Vector, Vector, float]] = []
    for o in car.parts:
        if o.parent is not car.body:
            continue
        lo, hi = cs._bounds([o])
        mid = (lo + hi) / 2
        away = mid - centre
        push = Vector((away.x * 0.9, away.y * 0.7, max(0.1, away.z) * 2.3 + 0.5 + 0.7 * rng.random()))
        movers.append((o, o.location.copy(), push, rng.random()))
    for w in car.wheels:
        movers.append((w.pivot, w.pivot.location.copy(), Vector((w.at.x * 0.62, w.at.y * 1.25, 0.0)), 0.15 * rng.random()))
    land = 0.86 * seconds
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        for o, home, push, late in movers:
            u = max(0.0, min(1.0, (t - 0.10 - late * 0.34 * land) / (0.62 * land)))
            k = (1 - u) ** 3
            o.location = home + push * k
            o.keyframe_insert("location", frame=f)
        for w in car.wheels:
            w.holder.rotation_euler = (0, -2.6 * (1 - min(1.0, t / land)) ** 2, 0)
            w.holder.keyframe_insert("rotation_euler", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        a = math.radians(-58 + 34 * u)
        d = 8.6 - 1.5 * cs.smooth(u)
        return {"pos": (d * math.cos(a), d * math.sin(a), 2.1 - 0.5 * u), "aim": (0.0, 0, 0.95 - 0.1 * u), "lens": 36, "focus": (0.0, 0.0, 0.5), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam)
    return {"raytrace": True, "exposure": 0.35}


def _lander(col: bpy.types.Collection, x: float, y: float, turn: float) -> list[Any]:
    lm = cs.load_vehicle(col, "apollo_lm")
    lo, _ = cs._bounds(lm.parts)
    for o in lm.parts:
        o.data.transform(Matrix.Translation((0, 0, -lo.z)))
        for slot in o.material_slots:
            b = next((n for n in slot.material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if slot.material else None
            if b is None:
                continue
            r, g, bl = b.inputs["Base Color"].default_value[:3]
            if r > 1.35 * bl and r > 0.3 and not b.inputs["Base Color"].is_linked:
                slot.material = cs.foil("gold_foil", 9.0)
    lm.root.location = (x, y, at(x, y) - 0.05)
    lm.root.rotation_euler = (0, 0, math.radians(turn))
    return lm.parts


def _beside_lander(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    _light(scene, col, azimuth=222, high=24)
    _ground(col)
    _stones(col, (0, 0), biggest=3.0)
    _still_rover(col, yaw=-24)
    _lander(col, 6.4, 3.9, 40)
    z = at(0, 0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-5.4, -4.2, z + 0.7), (-5.0, -3.2, z + 1.5), u), "aim": cs.mix((2.6, 1.5, z + 2.1), (2.6, 1.5, z + 1.9), u), "lens": 25, "focus": 6.5, "fstop": 8.0}

    cs.fly(scene, frames, fps, cam, 0.004)
    return {}


def _wheel(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Close beside the front wheel as it rolls: the weave, the treads, the print they leave."""
    _light(scene, col, azimuth=300, high=30, energy=10.0, fill=0.02)
    speed = 0.62
    span = speed * seconds
    car = rover(col)

    def path(t: float) -> tuple[float, float]:
        return (-span / 2 + speed * t, 0.0)

    _ground(col, centre=(1.1, -0.8), near=0.02)
    _stones(col, (0, 0), count=300, reach=12, clear=1.05, biggest=1.2)
    way = cs.drive(car, path, seconds, fps, at, shake=0.12)
    _tracks(col, lambda t: (-span / 2 - 6 + speed * t, 0.0), 0.0, 6 / speed)
    _rooster(col, car, [(x, y, yw, r * 2.2) for x, y, yw, r in way], fps, per_frame=420, power=0.35)
    hub = car.wheels[1].at

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        x, _ = path(t)
        hx, hy = x + hub.x, hub.y
        z = at(hx, hy)
        return {"pos": (hx + 0.50 - 0.28 * u, hy - 0.98 + 0.05 * u, z + 0.24 + 0.06 * u), "aim": (hx - 0.03, hy, z + 0.31), "lens": 38, "focus": (hx + 0.05, hy - 0.08, z + 0.33), "fstop": 4.0}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"motion_blur": False}


def _driving(kind: str) -> Callable[..., dict[str, Any]]:
    def build(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
        speed = 4.9  # 11 miles an hour
        span = speed * seconds
        _light(scene, col, azimuth=232 if kind != "ride" else 148, high=19)
        _ground(col, centre=(0, 0))
        _stones(col, (0, 0), count=700, reach=60, clear=1.9, biggest=3.2)
        car = rover(col)

        def path(t: float) -> tuple[float, float]:
            return (-span / 2 + speed * t, 0.35 * math.sin(t * 0.8))

        way = cs.drive(car, path, seconds, fps, at, shake=1.3)
        _tracks(col, lambda t: path(t - 3.0), 0.0, 3.0 + seconds)
        if kind != "ride":
            _rooster(col, car, way, fps, per_frame=2600, grain=1.25 if kind == "side" else 0.9, lift=0.36)
        else:
            _earth(col, Vector((0.94, 0.12, 0.32)), size_deg=3.4, sun_azimuth=148)

        def clear(px: float, py: float, wish: float, above: float) -> float:
            """The height asked for, unless the ground beside the car is higher: a camera under it films black."""
            least = max(at(px + dx, py + dy) for dx in (-0.8, 0.0, 0.8) for dy in (-0.4, 0.4)) + above
            return 0.5 * (wish + least + math.sqrt((wish - least) ** 2 + 0.004))

        def cam(t: float) -> dict[str, Any]:
            u = t / seconds
            x, y = path(t)
            z = at(x, y)
            if kind == "ride":  # where the driver sits, looking over the nose at the hills
                yaw = math.atan2(path(t + 0.05)[1] - path(t - 0.05)[1], speed * 0.1)
                lift = car_lift(t)
                pos = (x - 1.05, y - 0.02, z + 1.18 + lift)
                return {"pos": pos, "aim": (pos[0] + 6, pos[1] + 6 * math.tan(yaw * 0.6) + 0.15, pos[2] - 0.72 + lift), "lens": 21, "focus": 3.2, "fstop": 8.0}
            if kind == "low":  # skimming the ground just ahead of the front wheel
                return {"pos": (x + 2.9 - 0.7 * u, y - 1.75, clear(x + 2.9 - 0.7 * u, y - 1.75, z + 0.28, 0.20)), "aim": (x + 0.3, y - 0.15, z + 0.52), "lens": 27, "focus": (x + 1.1, y - 0.8, z + 0.35), "fstop": 5.6}
            return {"pos": (x - 5.2, y - 3.6, clear(x - 5.2, y - 3.6, z + 0.85, 0.55)), "aim": (x + 0.2, y, z + 0.75), "lens": 32, "focus": (x, y, z + 0.6), "fstop": 6.0}

        def car_lift(t: float) -> float:
            f = max(0, min(frames - 1, int(t * fps)))
            return 0.014 * math.sin(f * 0.9) + 0.01 * math.sin(f * 0.37 + 1)

        cs.fly(scene, frames, fps, cam, 0.012)
        scene.render.motion_blur_shutter = 0.22
        return {"motion_blur": True}

    return build


def _leaving(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The last rover's camera tips up to follow the crew's ship into the black."""
    _light(scene, col, azimuth=214, high=22)
    _ground(col)
    _stones(col, (0, 0), biggest=2.5)
    _still_rover(col, yaw=20)
    z = at(0, 0)
    parts = _lander(col, 19.0, 9.5, 20)
    top = cs._empty(col, "ascent")
    up = [o for o in parts if cs._bounds([o])[0].z > 3.15]  # the cabin and everything on it: the legs and the gold base stay behind
    for o in up:
        holder = o.parent
        o.parent = top
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.matrix_local = holder.matrix_world @ o.matrix_local if holder else o.matrix_local
    bpy.context.view_layer.update()
    root = bpy.data.objects["apollo_lm_root"]
    m = Matrix.Translation(root.location) @ Matrix.Rotation(root.rotation_euler.z, 4, "Z")
    for o in up:
        o.matrix_local = m
    start = 0.12 * seconds
    for f in range(1, frames + 1):
        t = max(0.0, (f - 1) / fps - start)
        top.location = (0.0, 0.0, 0.5 * 3.4 * t * t)
        top.keyframe_insert("location", frame=f)
    rng = np.random.default_rng(3)
    n = 2600
    a, sp = rng.uniform(0, 2 * math.pi, n), rng.uniform(3, 13, n)
    at0 = Vector((19.0, 9.5, at(19.0, 9.5) + 3.4))
    cs.thrown_dust(col, start + 0.75 * rng.random(n) ** 1.5, np.tile(np.array(at0), (n, 1)) + rng.normal(0, 0.5, (n, 3)) * [1, 1, 0.25],
                   np.stack([sp * np.cos(a), sp * np.sin(a), rng.uniform(-0.5, 5.0, n)], axis=1), 0.006 + 0.022 * rng.random(n) ** 3, cs.foil("gold_foil", 40.0), G_MOON, fps, life=9.0)

    def cam(t: float) -> dict[str, Any]:
        climb = 0.5 * 3.4 * max(0.0, t - start) ** 2
        follow = min(climb * 0.52, 12.0)
        return {"pos": (-3.9, -2.35, z + 1.25), "aim": (15.0, 7.6, z + 3.4 + follow), "lens": 34, "focus": 9.0, "fstop": 8.0}

    cs.fly(scene, frames, fps, cam, 0.006)
    return {"motion_blur": False}


def _alone(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Pulling away until the rover is a speck under the Earth."""
    _light(scene, col, azimuth=262, high=24)
    _ground(col, near=0.09)
    _stones(col, (-6, -4), count=700, reach=60, clear=1.2, biggest=6.0)
    _still_rover(col, yaw=35)
    z = at(0, 0)
    _earth(col, Vector((0.90, 0.40, 0.46)), size_deg=3.6, sun_azimuth=262)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        k = 0.35 * u + 0.65 * u**1.7
        return {"pos": cs.mix((-3.5, -1.9, z + 0.95), (-24.0, -12.0, z + 5.2), k), "aim": cs.mix((0.3, 0.1, z + 0.85), (9.0, 4.4, z + 4.4), k), "lens": 30, "focus": 9.0, "fstop": 11.0}

    cs.fly(scene, frames, fps, cam, 0.003)
    return {}


def _flyover(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Over the real valley: NASA's terrain model of the Apollo 17 landing site."""
    cs.black_sky(scene, 0.006)
    cs.sun(col, 200, 26, 9.0, (1.0, 0.965, 0.92), 0.53)
    before = set(bpy.data.objects)
    bpy.ops.wm.stl_import(filepath=str(cs.library() / "textures/moon_terrain/ap17.stl"))
    land = next(o for o in bpy.data.objects if o not in before)
    lo, hi = cs._bounds([land])
    land.data.transform(Matrix.Translation(-(lo + hi) / 2))
    for c in list(land.users_collection):
        c.objects.unlink(land)
    col.objects.link(land)
    land.data.polygons.foreach_set("use_smooth", [True] * len(land.data.polygons))
    mat = cs.scanned("valley", "moon_dusted_03", 26.0, tint=(0.60, 0.635, 0.69), bump=0.5, second=("moon_02", 61.0, 0.5), patches=(0.35, (30.0, 90.0)))
    land.data.materials.clear()
    land.data.materials.append(mat)
    top = hi.z - (lo.z + hi.z) / 2

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        return {"pos": (-96 + 58 * u, -78 + 34 * u, top + 21 - 7 * u), "aim": (6 + 30 * u, 8 + 16 * u, -4), "lens": 30, "roll": -4 + 5 * u}

    cs.fly(scene, frames, fps, cam)
    return {}


def _weave(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """So close to the tyre that you look through the wire."""
    _light(scene, col, azimuth=318, high=34, energy=9.0, fill=0.03)
    _ground(col, centre=(0.0, 0.0), near=0.02)
    _stones(col, (0, 0), count=160, reach=12, clear=1.2, biggest=1.0)
    car = _still_rover(col)
    w = car.wheels[1]
    z = at(0, 0)
    hub = Vector((w.at.x, w.at.y, z + w.radius))
    for f in range(1, frames + 1):
        w.holder.rotation_euler = (0, 0.16 * (f - 1) / frames, 0)
        w.holder.keyframe_insert("rotation_euler", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        aim = (hub.x + 0.27 - 0.03 * u, hub.y - 0.03, hub.z + 0.06 - 0.10 * u)
        return {"pos": (hub.x + 0.66 - 0.05 * u, hub.y - 0.30 - 0.10 * u, hub.z + 0.15 - 0.06 * u), "aim": aim, "lens": 50, "focus": aim, "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.0008)
    return {}


def _fender(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The end of a fender breaks off and falls, as slowly as things fall there."""
    _light(scene, col, azimuth=292, high=30, energy=10.0, fill=0.02)
    _ground(col, centre=(-1.1, -0.8), near=0.02)
    _stones(col, (-1, -1), count=260, reach=14, clear=1.1, biggest=1.4)
    car = _still_rover(col)
    w = car.wheels[3]
    z = at(0, 0)
    hub = Vector((w.at.x, w.at.y, z + w.radius))
    guard = min((o for o in car.parts if o.name.split(".")[0] in ("Object_356", "Object_387", "Object_412", "Object_443")),
                key=lambda o: sum((a - b) ** 2 for a, b in zip((cs._bounds([o])[0] + cs._bounds([o])[1]) / 2, w.at, strict=True)))
    lo, hi = cs._bounds([guard])
    piece = guard.data.copy()
    cut = lo.x + 0.30 * (hi.x - lo.x)
    for mesh, keep_low in ((guard.data, False), (piece, True)):
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], plane_co=(cut, 0, 0), plane_no=(1, 0, 0.35), clear_outer=keep_low, clear_inner=not keep_low)
        bm.to_mesh(mesh)
        bm.free()
    chip = bpy.data.objects.new("fender_piece", piece)
    mid = (cs._bounds([chip])[0] + cs._bounds([chip])[1]) / 2
    piece.transform(Matrix.Translation(-mid))
    chip.rotation_mode = "XYZ"
    col.objects.link(chip)
    base = car.root.matrix_world.copy()
    bpy.context.view_layer.update()
    base = car.root.matrix_world @ mid
    go = 0.30 * seconds
    for f in range(1, frames + 1):
        t = max(0.0, (f - 1) / fps - go)
        p = base + Vector((-0.10 * t, -0.24 * t, 0.42 * t - 0.5 * G_MOON * t * t))
        p.z = max(p.z, at(p.x, p.y) + 0.05)
        chip.location, chip.rotation_euler = p, (0.9 * t, -1.9 * t, 0.7 * t)
        chip.keyframe_insert("location", frame=f)
        chip.keyframe_insert("rotation_euler", frame=f)
    hammer = cs.prop_mesh("cross_pein_hammer")
    head = cs.put(col, hammer, (0, 0, 0), scale=1.0, grounded=False)
    span = max(cs._bounds(hammer)[1] - cs._bounds(hammer)[0])
    head.scale = (0.40 / span,) * 3
    for f in range(1, frames + 1):
        t = (f - 1) / fps - go
        u = min(0.0, t)
        after = max(0.0, t)
        head.location = base + Vector((-0.12 + 0.05 * after, -0.10 + 1.0 * u - 0.30 * after, 0.10 + 0.55 * abs(u) - 0.5 * G_MOON * after * after + 0.45 * after))
        head.rotation_euler = (math.radians(70) + 1.4 * u + 1.0 * after, 0.3, 0.6 + 1.2 * after)
        head.keyframe_insert("location", frame=f)
        head.keyframe_insert("rotation_euler", frame=f)
    rng = np.random.default_rng(5)
    n = 900
    cs.thrown_dust(col, np.full(n, go), np.tile(np.array(base), (n, 1)) + rng.normal(0, 0.06, (n, 3)), rng.normal(0, 0.32, (n, 3)) + [0, -0.2, 0.35], 0.0008 + 0.002 * rng.random(n) ** 3,
                   cs.paint("blanket", (0.5, 0.5, 0.5)), G_MOON, fps, life=6.0)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        return {"pos": (hub.x - 1.25 + 0.10 * u, hub.y - 1.15, hub.z + 0.42), "aim": (hub.x - 0.18, hub.y - 0.05, hub.z + 0.10 - 0.12 * u), "lens": 34, "focus": tuple(base), "fstop": 4.0}

    cs.fly(scene, frames, fps, cam, 0.004)
    return {}


def _eye(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The rover's own television camera, wrapped in gold foil, with the lander waiting behind it."""
    _light(scene, col, azimuth=214, high=24)
    _ground(col)
    _stones(col, (0, 0), biggest=2.5)
    car = _still_rover(col, yaw=20)
    _lander(col, 16.0, 7.0, 20)
    bpy.context.view_layer.update()
    tv = [o for o in car.parts if o.name.split(".")[0] in ("Object_325", "Object_327")]
    lo, hi = cs._bounds(tv)
    mid = car.root.matrix_world @ ((lo + hi) / 2)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        side = Vector((-0.86, -0.62, 0.0))
        pos = mid + side * (1.35 - 0.25 * u) + Vector((0.10 * u, -0.10 * u, 0.02 + 0.05 * u))
        return {"pos": tuple(pos), "aim": tuple(mid + Vector((0.4, 0.18, 0.05))), "lens": 42, "focus": tuple(mid), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {}


def _prints(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Tracks nobody will ever smooth over, leading away to the rover that made them."""
    _light(scene, col, azimuth=300, high=20, energy=11.0)
    _ground(col, centre=(-7.0, -0.8), near=0.02)
    _stones(col, (-4, 0), count=420, reach=26, clear=1.3, biggest=2.2)
    _still_rover(col)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        x = -7.6 + 1.5 * u
        z = at(x, -0.8)
        return {"pos": (x, -0.62, z + 0.23 + 0.10 * u), "aim": (0.5, -0.1, at(0, 0) + 0.45), "lens": 30, "focus": 1.1 + 4.5 * cs.smooth(u * 1.15), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {}


def _home(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """From the Earth down to the rover, ending on the very frame ``parked`` opens with: the film runs round again without a seam."""
    _light(scene, col, azimuth=238, high=17)
    _ground(col)
    _stones(col, (0, 0))
    _still_rover(col, yaw=28)
    z = at(0, 0)
    toward = Vector((0.94, 0.34, 0.40))
    _earth(col, toward, size_deg=4.2, sun_azimuth=238)
    end = Vector((-7.4, -3.4, z + 0.55))
    look_end = (Vector((0.3, 0.25, z + 1.42)) - end).normalized()

    def cam(t: float) -> dict[str, Any]:
        u = min(1.0, t / (seconds - 1 / fps))
        k = u * u * (3 - 2 * u)
        look = (toward.normalized() * (1 - k) + look_end * k).normalized()
        pos = end + Vector((0.5, 0.2, 0.35)) * (1 - k)
        return {"pos": tuple(pos), "aim": tuple(pos + look * 8), "lens": 70 - 37 * k, "focus": 7.9 + 40 * (1 - k) ** 3, "fstop": 6.0}

    cs.fly(scene, frames, fps, cam, 0.0)
    return {}


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "parked": _parked, "assemble": _assemble, "beside_lander": _beside_lander, "wheel": _wheel, "drive": _driving("side"), "drive_low": _driving("low"),
    "ride": _driving("ride"), "leaving": _leaving, "alone": _alone, "flyover": _flyover,
    "weave": _weave, "fender": _fender, "eye": _eye, "prints": _prints, "home": _home,
}
BUILDERS = {"moon": _build}


def views() -> list[str]:
    return sorted(VIEWS)
