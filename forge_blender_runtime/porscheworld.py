"""The line that saved the Porsche 911 (bpy): named views for a documentary Short.

A dark garage, an engineer's office with a production chart on the wall, a marker pen that draws, an x-ray of where the
engine sits, and an evening road. Nobody is on screen: the pen draws by itself and nobody is seen at the wheel.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix, Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime.forest import load_species

RED: cs.Rgb = (0.42, 0.012, 0.008)
SILVER = (0.42, 0.44, 0.46)
CREAM = (0.72, 0.66, 0.5)

# the chart: a sheet on the wall (the wall is the plane y = 0, seen from -y), years along the top
SHEET = {"x0": -0.95, "x1": 0.95, "z0": 1.02, "z1": 2.12}
FIRST_YEAR, YEARS = 1979, 9
ROWS = (("924", 1.83, (0.02, 0.09, 0.30)), ("928", 1.61, (0.30, 0.02, 0.015)), ("911", 1.34, (0.008, 0.008, 0.01)))
LINE_Z = 1.34
LINE_X = -0.62 + (1982 - FIRST_YEAR) * (0.95 + 0.62) / YEARS  # the end of 1981


def _mat(name: str, rgb: Sequence[float], rough: float = 0.6, metal: float = 0.0, coat: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value, b.inputs["Coat Weight"].default_value = rough, metal, coat
    return mat


def _box(col: bpy.types.Collection, lo: Sequence[float], hi: Sequence[float], mat: bpy.types.Material, bevel: float = 0.0) -> bpy.types.Object:
    v = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh = bpy.data.meshes.new("box")
    mesh.from_pydata(v, [], f)
    mesh.materials.append(mat)
    o = bpy.data.objects.new("box", mesh)
    if bevel:
        m = o.modifiers.new("bevel", "BEVEL")
        m.width, m.segments = bevel, 3
    col.objects.link(o)
    return o


def _tube(col: bpy.types.Collection, points: Sequence[Sequence[float]], radius: float, mat: bpy.types.Material, flat: float = 1.0) -> bpy.types.Object:
    data = bpy.data.curves.new("tube", "CURVE")
    data.dimensions, data.bevel_depth, data.bevel_resolution, data.use_fill_caps = "3D", radius, 5, True
    s = data.splines.new("POLY")
    s.points.add(len(points) - 1)
    for p, q in zip(s.points, points, strict=True):
        p.co = (q[0], q[1] / flat, q[2], 1.0)
    data.materials.append(mat)
    o = bpy.data.objects.new("tube", data)
    o.scale = (1.0, flat, 1.0)
    col.objects.link(o)
    return o


def _text(col: bpy.types.Collection, words: str, at: Sequence[float], size: float, mat: bpy.types.Material, deep: float = 0.0, align: str = "CENTER", bevel: float = 0.0) -> bpy.types.Object:
    data = bpy.data.curves.new(words, "FONT")
    data.body, data.size, data.extrude, data.bevel_depth, data.align_x, data.align_y = words, size, deep, bevel, align, "CENTER"
    data.font = bpy.data.fonts.load(str(cs.library() / "fonts" / "Anton-Regular.ttf"), check_existing=True)
    data.materials.append(mat)
    o = bpy.data.objects.new(words, data)
    o.location, o.rotation_euler = at, (math.pi / 2, 0, 0)
    col.objects.link(o)
    return o


def _keep(o: Any, path: str, frame: int) -> None:
    o.keyframe_insert(path, frame=frame)


# ── the pen and its line ─────────────────────────────────


def _pen(col: bpy.types.Collection) -> bpy.types.Object:
    """A fat felt marker, its nib at the origin, leaning back from the wall and along the line."""
    root = cs._empty(col, "pen")
    lean = cs._empty(col, "lean", root)
    lean.rotation_euler = (math.radians(-6), math.radians(32), math.radians(18))
    body, cap, nib = _mat("pen_body", (0.012, 0.012, 0.014), 0.28, coat=0.6), _mat("pen_band", (0.62, 0.6, 0.56), 0.4), _mat("felt", (0.01, 0.01, 0.012), 0.95)

    def turned(profile: Sequence[tuple[float, float]], mat: bpy.types.Material) -> None:
        seg = 48
        verts = [(r * math.cos(2 * math.pi * k / seg), y, r * math.sin(2 * math.pi * k / seg)) for y, r in profile for k in range(seg)]
        faces = [(i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k) for i in range(len(profile) - 1) for k in range(seg)]
        mesh = bpy.data.meshes.new("turned")
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(mat)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        o = bpy.data.objects.new("turned", mesh)
        o.parent = lean
        col.objects.link(o)

    turned([(0.0, 0.0001), (-0.001, 0.0038), (-0.012, 0.0045), (-0.013, 0.0045)], nib)
    turned([(-0.011, 0.0048), (-0.020, 0.0075), (-0.030, 0.0092)], cap)
    turned([(-0.030, 0.0094), (-0.034, 0.0108), (-0.060, 0.0112), (-0.128, 0.0112), (-0.131, 0.0100), (-0.131, 0.0001)], body)
    turned([(-0.072, 0.01125), (-0.074, 0.01135), (-0.112, 0.01135), (-0.114, 0.01125)], cap)
    return root


def _wobble(x: float) -> float:
    """A hand never draws quite straight."""
    return 0.0022 * math.sin(x * 9.0) + 0.0012 * math.sin(x * 23.0 + 1.0)


def _ink(col: bpy.types.Collection, x0: float, x1: float, half: float = 0.0062, y: float = -0.0045, grow: Callable[[int], float] | None = None, frames: int = 0) -> bpy.types.Object:
    """The marker's line from x0 to x1. ``grow(frame)`` gives how much of it is drawn, 0 to 1."""
    n = 220
    mat = _mat("ink", (0.004, 0.004, 0.005), 1.0)
    mat.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.0
    o = _tube(col, [(x0 + (x1 - x0) * i / n, y, LINE_Z + _wobble(x0 + (x1 - x0) * i / n)) for i in range(n + 1)], half, mat, flat=0.05)
    o.data.bevel_factor_mapping_end = "SPLINE"
    if grow:
        for f in range(1, frames + 1):
            o.data.bevel_factor_end = max(0.0001, min(1.0, grow(f)))
            o.data.keyframe_insert("bevel_factor_end", frame=f)
    return o


# ── the office ───────────────────────────────────────────


def _wall(col: bpy.types.Collection, wide: float = 7.0) -> None:
    mat = cs.scanned("wall", "plastered_wall", 2.2, tint=(0.92, 0.84, 0.70), bump=0.7, upright=True)
    mesh = bpy.data.meshes.new("wall")
    mesh.from_pydata([(-wide, 0, 0), (wide, 0, 0), (wide, 6.5, 0), (-wide, 6.5, 0)], [], [(0, 1, 2, 3)])
    mesh.materials.append(mat)
    o = bpy.data.objects.new("wall", mesh)
    o.rotation_euler = (math.pi / 2, 0, 0)  # drawn flat so the scan lies on it, then stood up
    col.objects.link(o)


def _year_x(year: float) -> float:
    return -0.62 + (year - FIRST_YEAR) * (SHEET["x1"] - 0.02 + 0.62) / YEARS


def _chart(col: bpy.types.Collection) -> None:
    paper, ink, faint = _mat("paper", (0.88, 0.85, 0.77), 0.85), _mat("print", (0.03, 0.03, 0.035), 0.7), _mat("rule", (0.45, 0.47, 0.47), 0.8)
    s = SHEET
    _box(col, (s["x0"], -0.0022, s["z0"]), (s["x1"], -0.0006, s["z1"]), paper)
    for x, z in ((s["x0"] + 0.03, s["z1"] - 0.03), (s["x1"] - 0.03, s["z1"] - 0.03), (s["x0"] + 0.03, s["z0"] + 0.03), (s["x1"] - 0.03, s["z0"] + 0.03)):
        pin = _tube(col, [(x, -0.012, z), (x, -0.002, z)], 0.008, _mat("pin", (0.55, 0.38, 0.12), 0.25, 1.0))
        pin.name = "pin"
    _text(col, "PRODUCTION", (0.0, -0.0026, s["z1"] - 0.085), 0.085, ink)
    for i in range(YEARS + 1):
        x = _year_x(FIRST_YEAR + i)
        if i < YEARS:
            _text(col, str(FIRST_YEAR + i), ((x + _year_x(FIRST_YEAR + i + 1)) / 2, -0.0026, 1.965), 0.052, ink)
        if x < s["x1"]:
            _box(col, (x - 0.0008, -0.0026, 1.09), (x + 0.0008, -0.0022, 1.935), faint)
    for z in (1.935, 1.72, 1.475, 1.20, 1.09):
        _box(col, (s["x0"] + 0.06, -0.0026, z - 0.0008), (s["x1"] - 0.0, -0.0022, z + 0.0008), faint)
    for name, z, rgb in ROWS:
        _text(col, name, (-0.77, -0.0028, z), 0.13, _mat(f"row{name}", rgb, 0.7))
        if name == "911":
            _box(col, (_year_x(1979), -0.0030, z - 0.0062), (LINE_X, -0.0026, z + 0.0062), _mat("ink_printed", (0.012, 0.012, 0.014), 0.7))
            _box(col, (LINE_X - 0.0035, -0.0031, z - 0.032), (LINE_X + 0.0035, -0.0026, z + 0.032), _mat("ink_printed", (0.012, 0.012, 0.014), 0.7))
        else:
            _box(col, (_year_x(1979), -0.0030, z - 0.020), (s["x1"] - 0.004, -0.0026, z + 0.020), _mat(f"row{name}", rgb, 0.7))


def _office(scene: bpy.types.Scene, col: bpy.types.Collection, furniture: bool = True, lamp: float = 1.0) -> None:
    cs.black_sky(scene, 0.10, seen=0.02)
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.55, 0.68, 1.0, 1)
    _wall(col)
    _chart(col)
    cs.area(col, (-2.6, -2.8, 2.9), (0.2, 0, 1.4), (0.9, 1.4), 210 * lamp, (1.0, 0.82, 0.60))
    cs.area(col, (3.6, -3.4, 2.4), (0.3, 0, 1.4), (1.2, 1.8), 95 * lamp, (0.62, 0.76, 1.0))
    if not furniture:
        return
    floor = cs.scanned("floor", "herringbone_parquet", 1.6, tint=(0.62, 0.50, 0.42), rough=(0.18, 0.7))
    cs.polar_ground(col, "floor", lambda x, y: np.zeros_like(np.asarray(x, dtype=float)), floor, far=9.0, rings=24, spokes=48)
    desk = cs.prop_mesh("metal_office_desk")
    lo, hi = cs._bounds(desk)
    top = hi.z - lo.z
    cs.put(col, desk, (0.15, -1.15, 0.0), turn=0)
    cs.put(col, cs.prop_mesh("desk_lamp_arm_01"), (0.92, -1.0, top), turn=35)
    cs.put(col, cs.prop_mesh("binder_notebook"), (0.45, -1.22, top), turn=12)
    cs.put(col, cs.prop_mesh("mid_century_lounge_chair"), (1.95, -1.35, 0.0), turn=205)
    pen = _pen(col)
    pen.location, pen.rotation_euler = (0.10, -1.33, top + 0.012), (0, 0, math.radians(72))
    pen.children[0].rotation_euler = (0, 0, 0)


# ── views on paper ───────────────────────────────────────


def _marker(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The hook: a fat black line crossing paper, close enough to see the felt."""
    _office(scene, col, furniture=False)
    x0, x1 = LINE_X - 0.02, LINE_X + 0.36
    pen = _pen(col)

    def done(f: int) -> float:
        return 0.10 + 0.90 * ((f - 1) / max(1, frames - 1)) ** 0.92

    _ink(col, x0, x1, grow=done, frames=frames)
    for f in range(1, frames + 1):
        x = x0 + (x1 - x0) * done(f)
        pen.location = (x, -0.005, LINE_Z + _wobble(x))
        _keep(pen, "location", f)

    def cam(t: float) -> dict[str, Any]:
        f = int(t * fps) + 1
        x = x0 + (x1 - x0) * done(f)
        return {"pos": (x - 0.135 + 0.02 * t, -0.235, LINE_Z - 0.030), "aim": (x - 0.012, -0.004, LINE_Z + 0.022), "lens": 40, "focus": (x, -0.006, LINE_Z), "fstop": 3.2, "roll": -5}

    cs.fly(scene, frames, fps, cam, 0.0006)
    return {"raytrace": True, "exposure": 0.55}


def _office_view(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    _office(scene, col)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-0.62, -4.6, 1.42), (-0.22, -3.1, 1.52), u), "aim": (0.05, 0, 1.36), "lens": 27, "focus": cs.mix((4.6, 0, 0), (3.1, 0, 0), u)[0], "fstop": 4.0}

    cs.fly(scene, frames, fps, cam, 0.006)
    return {"raytrace": True, "exposure": 0.75}


def _rows(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Along the lines of the other two cars, on and on into the years to come."""
    _office(scene, col, furniture=False)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        x = -0.66 + 1.18 * u
        return {"pos": (x - 0.24, -0.62, 1.60), "aim": (x + 0.05, 0, 1.745), "lens": 32, "focus": (x + 0.02, 0, 1.72), "fstop": 2.8, "roll": -4}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.6}


def _stops(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """And the 911's line, which ends."""
    _office(scene, col, furniture=False)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(min(1.0, t / (0.72 * seconds)))
        x = cs.mix((-0.66, 0, 0), (LINE_X + 0.03, 0, 0), u)[0]
        d = 0.66 - 0.16 * t / seconds
        return {"pos": (x - 0.10, -d, LINE_Z + 0.06), "aim": (x, 0, LINE_Z + 0.02), "lens": 32, "focus": (x, 0, LINE_Z), "fstop": 2.8, "roll": -3 + 3 * u}

    cs.fly(scene, frames, fps, cam, 0.0015)
    return {"raytrace": True, "exposure": 0.6}


def _nib(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The pen comes in and touches the paper exactly where the line stopped."""
    _office(scene, col, furniture=False)
    pen = _pen(col)
    touch = 0.80 * seconds
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        k = 1 - cs.smooth(min(1.0, t / touch))
        pen.location = (LINE_X - 0.05 * k, -0.005 - 0.115 * k, LINE_Z - 0.045 * k)
        _keep(pen, "location", f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        return {"pos": (LINE_X - 0.17 + 0.03 * u, -0.27 + 0.03 * u, LINE_Z - 0.02), "aim": (LINE_X - 0.01, -0.02, LINE_Z + 0.012), "lens": 40, "focus": (LINE_X, -0.012, LINE_Z), "fstop": 2.8, "roll": -5}

    cs.fly(scene, frames, fps, cam, 0.0006)
    return {"raytrace": True, "exposure": 0.55}


def _draw(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """On through the years, off the edge of the paper, and along the wall."""
    _office(scene, col, furniture=False)
    x0, x1 = LINE_X, 2.55
    pen = _pen(col)

    def done(f: int) -> float:
        u = (f - 1) / max(1, frames - 1)
        return 0.02 + 0.98 * u**1.25

    _ink(col, x0, x1, grow=done, frames=frames)
    for f in range(1, frames + 1):
        x = x0 + (x1 - x0) * done(f)
        pen.location = (x, -0.005 + (0.0022 if x > SHEET["x1"] else 0.0), LINE_Z + _wobble(x))
        _keep(pen, "location", f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        x = x0 + (x1 - x0) * done(int(t * fps) + 1)
        k = cs.smooth(max(0.0, (u - 0.62) / 0.38))
        return {"pos": (x - 0.30 - 0.20 * k, -0.62 - 0.5 * k, LINE_Z + 0.03), "aim": (x - 0.09 - 0.42 * k, 0, LINE_Z + 0.015 - 0.015 * k), "lens": 30, "focus": (x - 0.05, 0, LINE_Z), "fstop": 3.5, "roll": -4 - 86 * k}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.6}


# ── the garage ───────────────────────────────────────────


def _garage(scene: bpy.types.Scene, col: bpy.types.Collection, colour: cs.Rgb | None = RED, slug: str = "porsche_930") -> cs.Vehicle:
    cs.black_sky(scene, 0.006, seen=0.0)
    floor = cs.scanned("floor", "asphalt_04", 2.4, tint=(0.012, 0.012, 0.014), rough=(0.10, 0.34), bump=0.15)
    floor.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0.10
    cs.polar_ground(col, "floor", lambda x, y: np.zeros_like(np.asarray(x, dtype=float)), floor, far=40.0, rings=40, spokes=64)
    car = cs.load_vehicle(col, slug, colour)
    cs.place(car, 0, 0, 0)
    return car


def _hero(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Light slides along the car in the dark."""
    _garage(scene, col)
    strip = cs.area(col, (-3.4, 0.25, 2.5), (-3.4, 0.25, 0), (0.55, 3.4), 760, (1.0, 0.95, 0.88))
    side = cs.area(col, (2.4, -4.2, 1.3), (0.4, 0, 0.6), (2.6, 0.35), 150, (0.72, 0.84, 1.0))
    cs.area(col, (-4.0, 3.6, 1.6), (0, 0, 0.6), (0.4, 2.6), 260, (1.0, 0.62, 0.36))
    for f in range(1, frames + 1):
        u = (f - 1) / max(1, frames - 1)
        strip.location.x = -3.0 + 4.4 * cs.smooth(u)
        _keep(strip, "location", f)
        side.data.energy = 150 * (0.35 + 0.65 * cs.smooth(u * 1.4))
        side.data.keyframe_insert("energy", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        a = math.radians(-40 + 13 * u)
        d = 6.5 - 0.5 * u
        return {"pos": (d * math.cos(a), d * math.sin(a), 0.60 + 0.05 * u), "aim": (0.62, 0, 0.66), "lens": 33, "focus": d - 1.2, "fstop": 4.0}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.5, "samples": 16}


def _dies(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The garage lights go out, one after another."""
    _garage(scene, col)
    lamps = [cs.area(col, (x, 0.2, 3.0), (x, 0, 0), (0.35, 2.4), 260, (1.0, 0.93, 0.82)) for x in (3.0, 1.0, -1.0, -3.0)]
    glow = cs.area(col, (-4.4, 0.0, 0.8), (0, 0, 0.6), (0.5, 3.0), 46, (0.45, 0.62, 1.0))
    glow.name = "last"
    for k, lamp in enumerate(lamps):
        off = (0.22 + 0.19 * k) * seconds
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            v = 1.0 if t < off else (0.45 if 0.05 < t - off < 0.09 else 0.0)
            lamp.data.energy = 260 * v
            lamp.data.keyframe_insert("energy", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-5.0, -2.5, 0.80), (-5.7, -2.9, 1.0), u), "aim": (0.0, 0.05, 0.62), "lens": 34, "focus": 4.2, "fstop": 4.0}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.45, "samples": 16}


def _digits(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Chrome numbers on dark paint: 901, and the nought turns over into a one."""
    cs.sky(scene, "photo_studio_loft_hall_2k.hdr", 0.55, turn=30, seen=0.0)
    back = _mat("lid", (0.10, 0.006, 0.005), 0.25, coat=1.0)
    _box(col, (-4, 0.03, -3), (4, 0.10, 3), back)
    chrome = _mat("chrome", (0.86, 0.87, 0.9), 0.05, 1.0)
    first = _text(col, "9", (-0.36, 0.0, 0), 0.72, chrome, 0.028, bevel=0.012)
    last = _text(col, "1", (0.30, 0.0, 0), 0.72, chrome, 0.028, bevel=0.012)
    first.name, last.name = "nine", "one"
    hub = cs._empty(col, "hub", at=Vector((0.0, 0.0, 0.0)))
    nought, one = _text(col, "0", (0, 0, 0), 0.72, chrome, 0.028, bevel=0.012), _text(col, "1", (0, 0, 0), 0.72, chrome, 0.028, bevel=0.012)
    for o, turn in ((nought, 0.0), (one, math.pi)):
        o.parent = hub
        o.rotation_euler = (math.pi / 2, 0, turn)
    go, take = 0.42 * seconds, 0.42
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        u = max(0.0, min(1.0, (t - go) / take))
        over = 1 + 0.10 * math.sin(min(1.0, max(0.0, (t - go - take) / 0.35)) * math.pi * 2) * (1 - min(1.0, max(0.0, (t - go - take) / 0.35)))
        hub.rotation_euler = (0, 0, math.pi * (cs.smooth(u) * over if u >= 1 else cs.smooth(u)))
        _keep(hub, "rotation_euler", f)
        nought.hide_render, one.hide_render = u > 0.5, u <= 0.5
        _keep(nought, "hide_render", f)
        _keep(one, "hide_render", f)
        hub.location.y = -0.14 * math.sin(math.pi * u)
        _keep(hub, "location", f)
    cs.area(col, (-1.6, -2.0, 1.8), (0, 0, 0), (0.3, 2.2), 120, (1.0, 0.9, 0.78))
    cs.area(col, (1.9, -1.6, -0.6), (0, 0, 0), (0.25, 1.8), 60, (0.6, 0.78, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        return {"pos": (-0.50 + 0.62 * u, -1.95 + 0.10 * u, -0.10 + 0.08 * u), "aim": (0.0, 0, 0.0), "lens": 36, "focus": (0, -0.03, 0), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"raytrace": True, "exposure": 0.35, "samples": 16}


def _ghost(rgb: Sequence[float], strength: float) -> bpy.types.Material:
    """A thing seen as an x-ray: only its edges shine."""
    mat = bpy.data.materials.new("ghost")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    edge, power, clear, shine, mix, out = (nt.nodes.new(f"ShaderNode{k}") for k in ("LayerWeight", "Math", "BsdfTransparent", "Emission", "MixShader", "OutputMaterial"))
    edge.inputs["Blend"].default_value = 0.32
    power.operation = "MULTIPLY"
    power.inputs[1].default_value = 0.34
    shine.inputs["Color"].default_value, shine.inputs["Strength"].default_value = (*rgb, 1.0), strength
    nt.links.new(edge.outputs["Facing"], power.inputs[0])
    nt.links.new(power.outputs[0], mix.inputs[0])
    nt.links.new(clear.outputs[0], mix.inputs[1])
    nt.links.new(shine.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    mat.surface_render_method = "BLENDED"
    return mat


def _flat_six(col: bpy.types.Collection, at: Vector) -> bpy.types.Object:
    """An air-cooled flat six: three finned barrels each side, and the big fan at the back."""
    root = cs._empty(col, "engine", at=at)
    hot = cs.glow("hot", (1.0, 0.20, 0.035), 2.6)
    deep = cs.glow("deep", (1.0, 0.09, 0.012), 1.2)

    def add(verts: list[Any], faces: list[Any], mat: bpy.types.Material) -> None:
        mesh = bpy.data.meshes.new("part")
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(mat)
        o = bpy.data.objects.new("part", mesh)
        o.parent = root
        col.objects.link(o)

    def ring(axis: str, c: Vector, r: float, half: float, mat: bpy.types.Material, seg: int = 28) -> None:
        v = []
        for s in (-half, half):
            for k in range(seg):
                a = 2 * math.pi * k / seg
                v.append((c.x + s, c.y + r * math.cos(a), c.z + r * math.sin(a)) if axis == "x" else (c.x + r * math.cos(a), c.y + s, c.z + r * math.sin(a)))
        f = [(k, (k + 1) % seg, seg + (k + 1) % seg, seg + k) for k in range(seg)] + [tuple(range(seg)), tuple(range(seg, 2 * seg))]
        add(v, f, mat)

    ring("x", Vector((0, 0, 0)), 0.115, 0.27, deep)
    for i in (-1, 0, 1):
        for side in (-1, 1):
            for k in range(7):
                ring("y", Vector((0.165 * i, side * (0.15 + 0.035 * k), 0.0)), 0.074 if k < 6 else 0.062, 0.010, hot)
    ring("x", Vector((-0.34, 0, 0.12)), 0.150, 0.025, hot)
    for k in range(11):
        a = 2 * math.pi * k / 11
        c, s = math.cos(a), math.sin(a)
        add([(-0.375, 0.02 * c, 0.12 + 0.02 * s), (-0.375, 0.13 * math.cos(a - 0.2), 0.12 + 0.13 * math.sin(a - 0.2)), (-0.395, 0.13 * math.cos(a + 0.14), 0.12 + 0.13 * math.sin(a + 0.14))], [(0, 1, 2)], deep)
    return root


def _xray(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    cs.black_sky(scene, 0.0, seen=0.0)
    car = cs.load_vehicle(col, "porsche_930")
    cs.place(car, 0, 0, 0)
    shell = _ghost((0.16, 0.55, 1.0), 2.1)
    for o in car.parts:
        for slot in o.material_slots:
            slot.material = shell
    rear = min(w.at.x for w in car.wheels)
    engine = _flat_six(col, Vector((rear - 0.40, 0, 0.44)))
    axle = _tube(col, [(rear, -0.78, 0.315), (rear, 0.78, 0.315)], 0.018, cs.glow("axle", (0.55, 0.85, 1.0), 2.2))
    axle.name = "axle"
    base = [c for c in engine.children]
    pulse = bpy.data.materials["hot"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        pulse.default_value = 2.6 * cs.smooth((t - 0.12 * seconds) / (0.25 * seconds)) * (1.0 + 0.25 * math.sin(t * 9.0))
        pulse.keyframe_insert("default_value", frame=f)
    assert base

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        a = math.radians(-96 - 34 * cs.sine_ease(u))
        d = 7.4 - 1.5 * cs.sine_ease(u)
        aim = cs.mix((0.0, 0, 0.62), (rear + 0.42, 0, 0.58), cs.smooth(u * 1.2))
        return {"pos": (aim[0] + d * math.cos(a), d * math.sin(a), 1.15), "aim": aim, "lens": 36}

    cs.fly(scene, frames, fps, cam, 0.0)
    return {"raytrace": False, "exposure": 0.2, "samples": 16}


# ── the road ─────────────────────────────────────────────


def _hills(x: Any, y: Any) -> Any:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    d = np.abs(y)
    z = np.zeros(np.broadcast(x, y).shape)
    rng = np.random.default_rng(9)
    for wave, high in ((1900.0, 70.0), (900.0, 34.0), (430.0, 15.0), (190.0, 5.0), (83.0, 1.6), (31.0, 0.45), (11.0, 0.12)):
        a, p = rng.uniform(0.2, 1.3), rng.uniform(0, 7)
        z = z + high * (0.5 + 0.5 * np.sin((x * math.cos(a) + y * math.sin(a)) * 2 * math.pi / wave + p))
    near = np.clip((d - 7.0) / 260.0, 0, 1) ** 1.35
    return z * near - 0.10 * np.clip((d - 3.6) / 1.2, 0, 1) - 0.03


def _road(scene: bpy.types.Scene, col: bpy.types.Collection, centre: float, reach: float, sky: tuple[str, float, tuple[float, float, float]], sun: tuple[float, float, float, tuple[float, float, float]], seed: int = 4,
          grass: int = 2600, dry: float = 1.0, woods: tuple[int, float, float] = (620, 15.0, 300.0)) -> None:
    """A straight road along +X. ``dry``: from a green meadow (0) to late summer (1). ``woods``: how many trees, and between which distances from the road."""
    hdri, strength, tint = sky
    cs.sky(scene, hdri, strength, sun_at=sun[0], tint=tint)
    cs.sun(col, sun[0], sun[1], sun[2], sun[3], 1.2)
    land = cs.scanned("land", "leafy_grass", 3.2, tint=(0.60 + 0.45 * dry, 1.0 - 0.08 * dry, 0.40 + 0.15 * dry), bump=1.0, second=("dirt", 5.0, 0.08 + 0.35 * dry), patches=(0.35, (60.0, 300.0)))
    cs.polar_ground(col, "land", _hills, land, centre=(centre, -2.0), near=0.06, far=4200.0, rings=300, spokes=480).visible_shadow = False  # or the hills hide a low sun
    x0, x1 = centre - 1300, centre + 1300
    tar = cs.scanned("tar", "asphalt_02", 3.0, tint=(0.62, 0.62, 0.66), bump=0.8, rough=(0.35, 0.9))
    white = _mat("line", (0.78, 0.77, 0.72), 0.6)

    def strip(ya: float, yb: float, z: float, mat: bpy.types.Material, a: float = x0, b: float = x1, cuts: int = 1) -> None:
        mesh = bpy.data.meshes.new("strip")
        mesh.from_pydata([(a + (b - a) * i / cuts, y, z) for i in range(cuts + 1) for y in (ya, yb)], [], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(cuts)])
        mesh.materials.append(mat)
        o = bpy.data.objects.new("strip", mesh)
        col.objects.link(o)

    strip(-3.7, 3.7, 0.0, tar)
    for y in (-3.35, 3.35):
        strip(y - 0.06, y + 0.06, 0.004, white)
    mesh = bpy.data.meshes.new("dashes")
    n = 210
    xs = [centre - n * 6 + 12 * i for i in range(n)]
    mesh.from_pydata([p for x in xs for p in ((x, -0.06, 0.004), (x + 4, -0.06, 0.004), (x + 4, 0.06, 0.004), (x, 0.06, 0.004))], [], [(4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 3) for i in range(n)])
    mesh.materials.append(white)
    col.objects.link(bpy.data.objects.new("dashes", mesh))
    post = _box(col, (-0.05, -0.05, 0.0), (0.05, 0.05, 0.92), white)
    band = _box(col, (-0.053, -0.053, 0.68), (0.053, 0.053, 0.84), _mat("band", (0.02, 0.02, 0.02), 0.6))
    for i in range(-22, 23):
        for y in (-4.6, 4.6):
            for src in (post, band):
                o = bpy.data.objects.new("post", src.data)
                o.location = (centre + 25 * i, y, float(_hills(centre + 25 * i, y)))
                col.objects.link(o)
    for src in (post, band):
        src.hide_render = True
    plants = [*load_species("fir_tree_01", tint=(1.0, 1.0, 0.85)), *load_species("tree_small_02", tint=(1.0, 0.95, 0.7))]  # pictures of scanned trees: a few triangles each
    rng = np.random.default_rng(seed + 50)
    made = 0
    while made < woods[0]:
        x, y = centre + rng.uniform(-reach - 420, reach + 420), rng.uniform(woods[1], woods[2]) * (1 if rng.random() < 0.5 else -1)
        if math.sin(x * 0.021 + 1.7 * math.sin(y * 0.013)) + math.sin(y * 0.03 + x * 0.008) < (0.35 if woods[1] > 10 else -0.5):
            continue  # they stand in groups, with meadow between
        plant = plants[int(rng.integers(len(plants)))]
        o = bpy.data.objects.new("tree", plant.mesh)
        o.location = (x, y, float(_hills(x, y)) - 0.1)
        o.rotation_euler = (0, 0, rng.uniform(0, 2 * math.pi))
        o.scale = (rng.uniform(6.0, 13.0) / plant.tall,) * 3
        col.objects.link(o)
        made += 1
    if grass:
        tufts = [m for a in ("grass_medium_01", "grass_medium_02") for m in cs.prop_mesh(a)]
        for mat in {s.material for t in tufts for s in t.material_slots if s.material}:
            b = next((k for k in mat.node_tree.nodes if k.type == "BSDF_PRINCIPLED"), None)
            if b and b.inputs["Base Color"].is_linked:
                link = b.inputs["Base Color"].links[0]
                m = mat.node_tree.nodes.new("ShaderNodeMix")
                m.data_type, m.blend_type = "RGBA", "MULTIPLY"
                m.inputs[0].default_value = 1.0
                m.inputs[7].default_value = (0.9 + 0.6 * dry, 1.0 + 0.1 * dry, 0.6 - 0.18 * dry, 1)
                src_sock = link.from_socket
                mat.node_tree.links.new(src_sock, m.inputs[6])
                mat.node_tree.links.new(m.outputs[2], b.inputs["Base Color"])
        rng = np.random.default_rng(seed)
        spots, sizes = [], []
        for _ in range(grass):
            y = (4.3 + 15 * rng.random() ** 1.8) * (1 if rng.random() < 0.5 else -1)
            x = centre + rng.uniform(-reach, reach)
            spots.append((x, y, float(_hills(x, y))))
            sizes.append(rng.uniform(0.7, 1.7))
        cs.scatter(col, tufts, spots, sizes, seed=seed, tilt=0.12, sink=0.02)


SUNSET, MORNING = ("belfast_sunset_puresky_4k.hdr", 0.60, (1.0, 0.86, 0.78)), ("qwantani_dawn_puresky_4k.hdr", 0.7, (0.86, 0.95, 1.08))
WARM, GOLD = (1.0, 0.56, 0.27), (1.0, 0.80, 0.56)
LIGHT = {  # sky; the sun's azimuth, height, strength and colour. The road runs along +X
    "early": (MORNING, (240.0, 34.0, 5.6, (1.0, 0.90, 0.74))), "aerial": (SUNSET, (20.0, 11.0, 6.0, WARM)), "low": (SUNSET, (246.0, 11.0, 4.6, WARM)),
    "chase": (SUNSET, (9.0, 6.0, 5.0, WARM)), "front": (SUNSET, (214.0, 10.0, 4.6, WARM)),
}


def _lamps(col: bpy.types.Collection, car: cs.Vehicle, power: float = 1.0) -> None:
    """Headlights: two small bright discs that stay with the car."""
    mat = cs.glow("headlamp", (1.0, 0.86, 0.62), 14.0 * power)
    x = car.hi.x
    for y in (-0.60, 0.60):
        o = _tube(col, [(x - 0.285, y, 0.665), (x - 0.275, y, 0.668)], 0.062, mat)
        o.parent = car.body


def _on_road(kind: str) -> Callable[..., dict[str, Any]]:
    def build(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
        early = kind == "early"
        speed = {"early": 21.0, "aerial": 27.0}.get(kind, 31.0)
        span = speed * seconds
        sky, sun = LIGHT[kind]
        _road(scene, col, 0.0, span / 2 + 70, sky, sun, grass=0 if kind == "aerial" else 2800, dry={"early": 0.0, "aerial": 0.0}.get(kind, 0.45), woods=(2600, 7.5, 150.0) if kind == "aerial" else (900, 13.0, 300.0))
        car = cs.load_vehicle(col, "porsche_911_early" if early else "porsche_930", None if early else RED)

        def path(t: float) -> tuple[float, float]:
            return (-span / 2 + speed * t, -1.75 + 0.10 * math.sin(t * 1.1))

        cs.drive(car, path, seconds, fps, None, shake=0.35)

        def cam(t: float) -> dict[str, Any]:
            u = t / seconds
            x, y = path(t)
            if kind == "low":  # beside the front wheel, just above the tar
                return {"pos": (x + 2.75 - 0.5 * u, y - 1.75, 0.34), "aim": (x + 0.55, y - 0.3, 0.55), "lens": 26, "focus": (x + 1.1, y - 0.8, 0.4), "fstop": 4.0}
            if kind == "chase":  # behind it, into the sunset
                return {"pos": (x - 6.4 - 0.8 * u, y - 0.9 + 0.7 * u, 1.05), "aim": (x + 1.0, y, 0.82), "lens": 34, "focus": (x - 2.0, y, 0.7), "fstop": 4.0}
            if kind == "front":  # it comes at us
                return {"pos": (x + 7.6 - 1.2 * u, y - 2.1 + 0.9 * u, 0.72), "aim": (x + 0.4, y, 0.66), "lens": 42, "focus": (x + 1.9, y, 0.6), "fstop": 3.2}
            if kind == "early":
                return {"pos": (x + 5.6 - 1.6 * u, y - 5.6, 1.15), "aim": (x + 0.1, y, 0.62), "lens": 40, "focus": (x, y - 0.6, 0.6), "fstop": 3.5}
            k = cs.smooth(u)  # aerial: the road is the line. Straight down first, then up to the horizon
            return {"pos": (x - 6 - 26 * k, -1.2 - 3.0 * k, 44 - 22 * k), "aim": (x + 1.0 + 30 * k, -0.6 + 0.4 * k, 0), "lens": 34, "focus": 40.0, "fstop": 8.0}

        cs.fly(scene, frames, fps, cam, 0.01 if kind != "aerial" else 0.0)
        scene.render.motion_blur_shutter = 0.4
        return {"motion_blur": True, "raytrace": False, "exposure": {"chase": -0.25, "early": 0.50, "aerial": 0.30, "low": 0.35}.get(kind, 0.0)}

    return build


def _million(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Row after row of them, to the horizon."""
    cs.sky(scene, "qwantani_sunset_puresky_4k.hdr", 0.8, sun_at=24, tint=(1.0, 0.88, 0.78))
    cs.sun(col, 24, 12, 4.5, (1.0, 0.64, 0.36), 1.0)
    lot = cs.scanned("lot", "asphalt_04", 5.0, tint=(0.75, 0.74, 0.74), bump=0.7, rough=(0.3, 0.85), patches=(0.25, (40.0,)))
    cs.polar_ground(col, "lot", lambda x, y: np.zeros_like(np.asarray(x, dtype=float)), lot, far=2500.0, rings=120, spokes=200)
    car = cs.load_vehicle(col, "porsche_911_early")
    cs.place(car, 0, 0, 0)
    bpy.context.view_layer.update()
    base = bpy.data.materials["Porsche911"]
    shades = [None, (0.55, 0.03, 0.02), (0.75, 0.75, 0.73), (0.05, 0.16, 0.42), (0.80, 0.50, 0.04), (0.03, 0.03, 0.035), (0.62, 0.22, 0.03), (0.40, 0.42, 0.45)]
    looks = []
    for k, rgb in enumerate(shades):
        if rgb is None:
            looks.append(base)
            continue
        m = base.copy()
        m.name = f"coat{k}"
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        if b.inputs["Base Color"].is_linked:  # only the painted panels change: they are the green in the model's picture
            nt = m.node_tree
            src = b.inputs["Base Color"].links[0].from_socket
            hsv, reach, mix = nt.nodes.new("ShaderNodeSeparateColor"), nt.nodes.new("ShaderNodeMapRange"), nt.nodes.new("ShaderNodeMix")
            hsv.mode = "HSV"
            reach.inputs["From Min"].default_value, reach.inputs["From Max"].default_value = 0.25, 0.45
            mix.data_type = "RGBA"
            mix.inputs[7].default_value = (*rgb, 1)
            nt.links.new(src, hsv.inputs[0])
            nt.links.new(hsv.outputs[1], reach.inputs["Value"])
            nt.links.new(reach.outputs[0], mix.inputs[0])
            nt.links.new(src, mix.inputs[6])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        looks.append(m)
    kits = []
    for look in looks:
        made = bpy.data.collections.new("fleet")
        for o in car.parts:
            c = bpy.data.objects.new(o.name, o.data.copy() if look is not base else o.data)
            for i, slot in enumerate(c.data.materials):
                if slot is base or (slot and slot.name == base.name):
                    c.data.materials[i] = look
            c.matrix_world = o.matrix_world.copy()
            made.objects.link(c)
        kits.append(made)
    for o in car.parts:
        o.hide_render = True
    rng = np.random.default_rng(12)
    for i in range(-3, 34):
        for j in range(-13, 14):
            e = bpy.data.objects.new("car", None)
            e.instance_type, e.instance_collection = "COLLECTION", kits[int(rng.integers(len(kits)))]
            e.location = (i * 5.6, j * 2.7, 0)
            col.objects.link(e)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-9.5, -1.35, 1.0), (-26.0, -1.35, 15.5), u), "aim": cs.mix((0.0, -1.35, 0.8), (46.0, -1.35, 0.0), u), "lens": 32, "focus": 14.0, "fstop": 8.0}

    cs.fly(scene, frames, fps, cam)
    return {"raytrace": False, "exposure": 0.0}


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "marker": _marker, "office": _office_view, "rows": _rows, "stops": _stops, "nib": _nib, "draw": _draw, "hero": _hero, "dies": _dies, "digits": _digits, "xray": _xray,
    "early": _on_road("early"), "aerial": _on_road("aerial"), "low": _on_road("low"), "chase": _on_road("chase"), "front": _on_road("front"), "million": _million,
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown Porsche view {view!r}: {sorted(VIEWS)}")
    col = cs.collection(scene, "porsche")
    out = VIEWS[view](scene, col, frames / fps, fps, frames)
    scene.view_settings.look = "AgX - Medium High Contrast"
    return {"samples": 12, "own_camera": True, **out}


BUILDERS = {"porsche": _build}


def views() -> list[str]:
    return sorted(VIEWS)


__all__ = ["BUILDERS", "Matrix", "views"]
