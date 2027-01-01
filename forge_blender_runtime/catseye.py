"""The cat's eye (bpy): a hill road near Halifax, a Ford Model T called Doris, a cat on a fence, and the stud that came of it.

One road does for every outdoor view. It runs along +X and then bends to the left; a driver who does not see the bend goes
straight on, at the fence, and behind the fence there is nothing. The cat sits exactly there.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import fluff
from forge_blender_runtime.fluff import keys
from forge_blender_runtime.plip import _melted
from forge_blender_runtime.porscheworld import _box, _mat, _tube
from forge_blender_runtime.stillwater import night_sky

LANE, EDGE, FENCE = -1.35, 3.0, 3.75     # where he drives, half the road, how far out the fence stands
POST = 1.8                               # metres from one fence post to the next
WARM = (1.0, 0.80, 0.50)
CUES: dict[str, float] = {}                # when the narrator says a word this shot waits for, in the shot's seconds


def bend(x: Any) -> Any:
    """Where the middle of the road is."""
    return 0.0125 * np.clip(np.asarray(x, dtype=float) - 15.0, 0, 70) ** 2


def _side(x: Any, y: Any) -> Any:
    """Metres from the middle of the road, more to the left; measured square to the road, not across the map."""
    x = np.asarray(x, dtype=float)
    slope = 0.025 * np.clip(x - 15.0, 0, 70)
    return (np.asarray(y, dtype=float) - bend(x)) / np.sqrt(1 + slope**2)


def land(x: Any, y: Any) -> Any:
    """Moor on the left, rising; on the right the edge, and then a long way down."""
    s = _side(x, y)
    bumps = 0.05 * np.sin(1.7 * np.asarray(x) + 0.6 * np.asarray(y)) + 0.07 * np.sin(0.71 * np.asarray(y) - 0.43 * np.asarray(x) + 1)
    up = np.clip(s - 4.2, 0, 40)
    down = np.clip(-s - 4.3, 0, 60)
    return -0.02 + np.clip(np.abs(s) - 3.1, 0, 1) * (0.06 + bumps * np.clip(np.abs(s) - 3.1, 0, 1)) + 0.16 * up + 0.004 * up**2 - 4.2 * np.minimum(down, 9.0) - 0.4 * np.maximum(down - 9.0, 0)


def _strip(col: bpy.types.Collection, name: str, left: float, right: float, z: float, mat: bpy.types.Material, x0: float, x1: float, step: float = 0.5) -> bpy.types.Object:
    """A ribbon that follows the road, from *left* to *right* metres off its middle."""
    xs = np.arange(x0, x1 + step, step)
    slope = 0.025 * np.clip(xs - 15.0, 0, 70)
    nx, ny = -slope / np.sqrt(1 + slope**2), 1 / np.sqrt(1 + slope**2)
    verts: list[tuple[float, float, float]] = []
    for s in (right, left):
        verts += list(zip((xs + nx * s).tolist(), (bend(xs) + ny * s).tolist(), [z] * len(xs), strict=True))
    n = len(xs)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)])
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    col.objects.link(o)
    return o


def _along(x: float, s: float) -> tuple[float, float, float]:
    """A spot beside the road: ``(x, y, heading in degrees)``."""
    k = 0.025 * max(0.0, min(70.0, x - 15.0))
    r = math.sqrt(1 + k * k)
    return x - k / r * s, float(bend(x)) + s / r, math.degrees(math.atan(k))


def _perch(x0: float = -14.0) -> tuple[float, float]:
    """The gatepost straight ahead of him: that is where the cat sits."""
    spots = [_along(x0 + POST * k, -FENCE)[:2] for k in range(40)]
    return min((p for p in spots if p[0] > 16), key=lambda p: abs(p[1] - LANE))


def _fog(col: bpy.types.Collection, density: float, lo: Sequence[float], hi: Sequence[float]) -> None:
    mat = bpy.data.materials.new("fog")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    vol, out = nt.nodes.new("ShaderNodeVolumeScatter"), nt.nodes.new("ShaderNodeOutputMaterial")
    place, noise, ramp = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeMapRange")
    vol.inputs["Color"].default_value, vol.inputs["Anisotropy"].default_value = (0.86, 0.92, 1.0, 1), 0.35
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 0.22, 2.0
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.30, 0.70
    ramp.inputs["To Min"].default_value, ramp.inputs["To Max"].default_value = 0.45 * density, 1.5 * density
    for a, b in ((place.outputs["Position"], noise.inputs["Vector"]), (noise.outputs[0], ramp.inputs["Value"]), (ramp.outputs[0], vol.inputs["Density"]), (vol.outputs[0], out.inputs["Volume"])):
        nt.links.new(a, b)
    o = _box(col, lo, hi, mat)
    o.name = "fog"
    o.visible_shadow = False


def _moor(scene: bpy.types.Scene, col: bpy.types.Collection, *, rails: bool = True, fog: float = 0.0, ambient: float = 0.030, x0: float = -14.0, x1: float = 62.0, grass: int = 900) -> dict[str, Any]:
    night_sky(scene, ambient, glow=0.42)
    cs.sun(col, 120, 38, 0.10 if fog else 0.22, (0.55, 0.72, 1.0), 2.0)
    turf = cs.scanned("turf", "leafy_grass", 2.4, tint=(0.55, 0.62, 0.42))
    moor = cs.polar_ground(col, "moor", land, turf, centre=(16.0, 0.0), near=0.06, far=130.0, rings=190, spokes=300)
    moor.data.materials.append(cs.scanned("crag", "rock_face_03", 5.0, tint=(0.62, 0.62, 0.66), upright=True))
    flat = np.empty(len(moor.data.polygons) * 3)
    moor.data.polygons.foreach_get("center", flat)
    mid = flat.reshape(-1, 3)
    moor.data.polygons.foreach_set("material_index", (_side(mid[:, 0], mid[:, 1]) < -4.55).astype(np.int32))
    setts = cs.scanned("setts", "cobblestone_floor_08", 2.2, tint=(0.52, 0.54, 0.60), rough=(0.22, 0.75))
    _strip(col, "road", EDGE, -EDGE, 0.0, setts, x0, x1)
    kerb = _mat("kerb", (0.20, 0.20, 0.21), 0.8)
    for s in (EDGE, -EDGE - 0.16):
        _strip(col, "kerb", s + 0.16, s, 0.035, kerb, x0, x1)
    if rails:
        steel = _mat("rail", (0.72, 0.74, 0.78), 0.16, 1.0)
        b = steel.node_tree.nodes["Principled BSDF"]
        b.inputs["Emission Color"].default_value = (1.0, 0.86, 0.62, 1)
        b.inputs["Emission Strength"].default_value = 0.10
        groove = _mat("groove", (0.01, 0.01, 0.012), 0.9)
        for s in (0.7175, -0.7175):
            _strip(col, "groove", s + 0.062, s - 0.062, 0.002, groove, x0, x1)
            _strip(col, "rail", s + 0.036, s - 0.036, 0.006, steel, x0, x1)
    stone = cs.scanned("drystone", "castle_wall_slates", 1.5, tint=(0.60, 0.60, 0.62), upright=True)
    wood = cs.scanned("rail_wood", "brown_planks_03", 1.1, tint=(0.62, 0.58, 0.54), upright=True)
    x = x0
    while x < x1:
        px, py, way = _along(x, FENCE + 0.5)
        o = _box(col, (0.0, -0.20, -0.2), (1.24, 0.20, 1.02 + 0.05 * math.sin(3.1 * x)), stone, 0.03)
        o.location, o.rotation_euler = (px, py, 0), (0, 0, math.radians(way))
        x += 1.2
    x = x0
    while x < x1:
        px, py, way = _along(x, -FENCE)
        nx, ny, _ = _along(x + POST, -FENCE)
        here = math.hypot(px - _perch(x0)[0], py - _perch(x0)[1]) < 0.01
        o = _box(col, (-0.17, -0.17, -0.5), (0.17, 0.17, 1.10), stone, 0.03) if here else _box(col, (-0.05, -0.05, -0.5), (0.05, 0.05, 1.10), wood, 0.012)
        o.location, o.rotation_euler = (px, py, 0), (0, 0, math.radians(way))
        for z in (0.50, 0.95):
            r = _box(col, (0, -0.02, -0.055), (math.hypot(nx - px, ny - py) + 0.03, 0.02, 0.055), wood, 0.008)
            r.location, r.rotation_euler = (px, py, z), (0, 0, math.atan2(ny - py, nx - px))
        x += POST
    tufts = [m for a in ("grass_medium_01", "grass_medium_02") for m in cs.prop_mesh(a)]
    rng = np.random.default_rng(3)
    spots: list[tuple[float, float, float]] = []
    sizes: list[float] = []
    while len(spots) < grass:
        gx, s = rng.uniform(x0, 44), rng.uniform(-4.5, 9.0)
        if abs(s) < 3.25:
            continue
        px, py, _ = _along(gx, s)
        spots.append((px, py, float(land(px, py)) - 0.01))
        sizes.append(rng.uniform(0.35, 0.9))
    cs.scatter(col, tufts, spots, sizes, seed=4, tilt=0.2, sink=0.02)
    out: dict[str, Any] = {"exposure": 1.0, "samples": 16}
    if fog:
        _fog(col, fog, (x0, -34, -16), (x1, 20, 11))
        out["volumes"] = {"start": 0.2, "end": 60.0, "tile": 8}
    return out


# ── Doris ────────────────────────────────────────────────


def _grounded(col: bpy.types.Collection, car: cs.Vehicle, dark: float = 0.9) -> None:
    """The dark under a car and where each tyre meets the road. A sky lights from everywhere, and without it a car floats."""
    mat = bpy.data.materials.new("under_car")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    coord, soft, power, info, sep, scale, black, clear, both, out = (nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexGradient", "MapRange", "ObjectInfo", "SeparateColor", "Math", "BsdfDiffuse", "BsdfTransparent", "MixShader", "OutputMaterial"))
    soft.gradient_type, power.interpolation_type, scale.operation = "SPHERICAL", "SMOOTHSTEP", "MULTIPLY"
    power.inputs["From Max"].default_value = 0.50
    black.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1)
    for a, b in ((coord.outputs["Object"], soft.inputs["Vector"]), (soft.outputs["Fac"], power.inputs[0]), (power.outputs[0], scale.inputs[0]), (info.outputs["Color"], sep.inputs[0]), (sep.outputs[0], scale.inputs[1]),
                 (scale.outputs[0], both.inputs[0]), (clear.outputs[0], both.inputs[1]), (black.outputs[0], both.inputs[2]), (both.outputs[0], out.inputs["Surface"])):
        links.new(a, b)
    mat.surface_render_method = "BLENDED"
    mid = (car.lo + car.hi) / 2
    spots = [((mid.x, mid.y, 0.010), (0.66 * car.length, 1.05, 1), 0.92 * dark)] + [((w.at.x, w.at.y, 0.012 + 0.001 * i), (0.36, 0.17, 1), dark) for i, w in enumerate(car.wheels)]
    for at, size, how in spots:
        mesh = bpy.data.meshes.new("under_car")
        mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
        mesh.materials.append(mat)
        o = bpy.data.objects.new("under_car", mesh)
        o.parent, o.location, o.scale, o.color, o.visible_shadow = car.root, at, size, (how, 0, 0, 1), False
        col.objects.link(o)


def _doris(col: bpy.types.Collection, lamps: float = 1.0, slug: str = "ford_model_t") -> tuple[cs.Vehicle, list[Any]]:
    """The Ford with its lamps lit. Returns the car and its two lights."""
    car = cs.load_vehicle(col, slug)
    pane = bpy.data.materials.get("paint_glass")
    if pane:
        pane.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.07
    lens = cs.glow("lens", (1.0, 0.84, 0.56), 9.0 * max(0.05, lamps))
    beams = []
    for y in (0.428, -0.404):
        disc = fluff.ball(col, "lens", 0.075, lens, car.body, (1.445, y, 0.905), (0.22, 1, 1), seg=24)
        disc.visible_shadow = False
        data = bpy.data.lights.new("beam", "SPOT")
        data.energy, data.color, data.spot_size, data.spot_blend, data.shadow_soft_size = 2600.0 * lamps, WARM, math.radians(58), 0.75, 0.06
        beam = bpy.data.objects.new("beam", data)
        beam.parent = car.body
        beam.location, beam.rotation_euler = (1.56, y, 0.905), Vector((1, 0.0, -0.075)).to_track_quat("-Z", "Y").to_euler()
        col.objects.link(beam)
        beams.append(beam)
    if slug == "ford_model_t":  # an oil lamp at the back
        fluff.ball(col, "tail", 0.030, cs.glow("tail", (1.0, 0.05, 0.02), 7.0 * max(0.2, lamps)), car.body, (car.lo.x - 0.01, 0.42, 0.86), (0.4, 1, 1), seg=16)
    return car, beams


def _round_tyre(col: bpy.types.Collection, wheel: cs.Wheel, around: int = 240) -> None:
    """A wheel made for a street view shows its corners close up: its rubber is turned again, round, with a tread."""
    old = [o for o in wheel.holder.children if o.type == "MESH" and any(m and "rubber" in m.name for m in o.data.materials)]
    if not old:
        return
    at = np.array([v.co[:] for o in old for v in o.data.vertices])
    far = np.hypot(at[:, 0], at[:, 2])
    top, inner = wheel.radius, max(float(far.min()), wheel.radius * 0.74)
    lo, hi = np.percentile(at[:, 1], [2, 98])
    mid, half = (lo + hi) / 2, (hi - lo) / 2
    ring = [(-0.72, 0.0), (-1.0, 0.35), (-0.98, 0.70), (-0.80, 0.93), (-0.52, 1.0), (-0.46, 1.0), (-0.44, 0.955), (-0.34, 0.955), (-0.32, 1.0), (-0.06, 1.0), (-0.04, 0.955)]
    ring = ring + [(-y, r) for y, r in reversed(ring)]
    verts, faces, n = [], [], len(ring)
    for i in range(around):
        a = 2 * math.pi * i / around
        for y, r in ring:
            notch = 0.0022 if (i // 3) % 2 and r > 0.9 and 0.5 < abs(y) < 0.9 else 0.0
            d = inner + (top - inner) * r - notch
            verts.append((d * math.cos(a), mid + half * y, d * math.sin(a)))
    for i in range(around):
        j = (i + 1) % around
        faces += [(i * n + k, i * n + (k + 1) % n, j * n + (k + 1) % n, j * n + k) for k in range(n)]
    mesh = bpy.data.meshes.new("tyre")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(_mat("tyre", (0.060, 0.058, 0.056), 0.62))
    tyre = bpy.data.objects.new("tyre", mesh)
    tyre.parent = wheel.holder
    col.objects.link(tyre)
    within = [o for o in wheel.holder.children if o.type == "MESH" and o not in old and o is not tyre]
    reach = float(np.percentile(np.hypot(*np.array([(v.co.x, v.co.z) for o in within for v in o.data.vertices]).T), 97)) if within else inner * 0.9
    edge = [(-0.62, inner + 0.006), (-0.62, reach), (-0.5, reach - 0.014), (0.5, reach - 0.014), (0.62, reach), (0.62, inner + 0.006)]  # the wooden rim the spokes end in
    verts, n = [(r * math.cos(2 * math.pi * i / around), mid + half * y, r * math.sin(2 * math.pi * i / around)) for i in range(around) for y, r in edge], len(edge)
    faces = [(i * n + k, i * n + k + 1, (i + 1) % around * n + k + 1, (i + 1) % around * n + k) for i in range(around) for k in range(n - 1)]
    mesh = bpy.data.meshes.new("rim")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(next((m for o in within for m in o.data.materials if m and "wood" in m.name), None) or _mat("rim", (0.20, 0.09, 0.03), 0.5))
    rim = bpy.data.objects.new("rim", mesh)
    rim.parent = wheel.holder
    col.objects.link(rim)
    for o in old:
        o.hide_render = True


# ── the cat ──────────────────────────────────────────────


class Cat:
    """A tabby sitting up. Its eyes give back the light that falls on them."""

    def __init__(self, col: bpy.types.Collection, strands: int = 42000) -> None:
        self.root = cs._empty(col, "cat_root")
        self.head = cs._empty(col, "cat_head", self.root, Vector((0.060, 0, 0.262)))
        under = fluff._plain("cat_skin", (0.055, 0.046, 0.040), 0.9)
        lumps: list[tuple[Sequence[float], Sequence[float]]] = [((-0.030, 0, 0.095), (0.088, 0.078, 0.092)), ((0.018, 0, 0.150), (0.062, 0.056, 0.090)), ((0.046, 0, 0.215), (0.040, 0.040, 0.055))]
        for h in (1, -1):
            lumps += [((-0.012, h * 0.062, 0.048), (0.066, 0.030, 0.050)), ((0.056, h * 0.026, 0.075), (0.0175, 0.0175, 0.085)), ((0.072, h * 0.027, 0.010), (0.026, 0.018, 0.012)), ((0.044, h * 0.066, 0.010), (0.034, 0.018, 0.012))]
        body = _melted(col, "cat_body", lumps, under, self.root)
        skull = _melted(col, "cat_skull", [((0.0, 0, 0.012), (0.050, 0.055, 0.046)), ((0.034, 0, -0.006), (0.024, 0.030, 0.021)), ((0.012, 0.030, -0.002), (0.030, 0.022, 0.026)), ((0.012, -0.030, -0.002), (0.030, 0.022, 0.026)),
                                                ((-0.004, 0.034, 0.052), (0.011, 0.018, 0.026)), ((-0.004, -0.034, 0.052), (0.011, 0.018, 0.026)), ((-0.003, 0.040, 0.075), (0.006, 0.0085, 0.014)), ((-0.003, -0.040, 0.075), (0.006, 0.0085, 0.014))], under, self.head)
        tail = [(-0.10, 0.02, 0.03), (-0.125, 0.03, -0.04), (-0.13, 0.03, -0.13), (-0.115, 0.03, -0.20), (-0.085, 0.03, -0.235), (-0.055, 0.03, -0.225)]
        curve = _tube(col, [tuple(Vector(tail[i]).lerp(Vector(tail[i + 1]), u / 5)) for i in range(5) for u in range(5)] + [tail[-1]], 0.0135, under)
        bpy.context.view_layer.update()
        mesh = bpy.data.meshes.new_from_object(curve.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        brush = bpy.data.objects.new("cat_tail", mesh)
        brush.parent = self.root
        col.objects.link(brush)
        bpy.data.objects.remove(curve)
        for o, count, long, head in ((body, strands, 0.017, False), (skull, int(strands * 0.55), 0.0095, True), (brush, int(strands * 0.35), 0.014, False)):
            self._coat(col, o, count, long, head)
        shine = self._shine()
        self.eyes, self.lids = [], []
        lid_skin, crease = fluff._plain("cat_lid", (0.20, 0.155, 0.118), 0.95), fluff._plain("cat_crease", (0.010, 0.008, 0.007), 0.9)
        for h in (1, -1):
            dark = fluff.ball(col, "cat_socket", 0.0135, fluff._plain("cat_socket", (0.004, 0.004, 0.004), 0.3, 1.0), self.head, (0.0355, h * 0.0225, 0.0185), (0.75, 1.0, 0.92), seg=24)
            eye = fluff.ball(col, "cat_eye", 0.0122, shine, self.head, (0.0385, h * 0.0225, 0.0185), (0.72, 1.0, 0.92), seg=36)
            eye.rotation_euler = (0, 0, math.radians(h * 11))
            eye.color = (0.0, 0, 0, 1)
            self.eyes += [eye]
            lid = fluff.ball(col, "cat_lid", 0.0148, lid_skin, self.head, (0.0385, h * 0.0225, 0.0185), (0.74, 1.0, 0.94), seg=32)
            seam = _tube(col, [(0.0148 * math.cos(a) * 0.93, 0.0148 * math.sin(a) * 0.93, -0.0052 - 0.0030 * math.cos(a)) for a in np.linspace(-1.15, 1.15, 13)], 0.00060, crease)
            seam.parent = lid
            rng = np.random.default_rng(31 + h)
            out = rng.normal(0, 1, (2600, 3))
            out[:, 0] = np.abs(out[:, 0])
            out /= np.linalg.norm(out, axis=1, keepdims=True)
            out = out[np.abs(out[:, 2] + 0.55) > 0.07]  # the line where the lids meet stays bare
            n = len(out)
            down = np.column_stack([np.zeros(n), 0.25 * np.sign(h) * np.ones(n), np.where(out[:, 2] > -0.55, -1.0, 0.6)])
            fuzz = fluff._strands("cat_lid_coat", col, out * 0.0146 * [0.97, 1, 1], out, down, 0.0042 * (0.7 + 0.5 * rng.random(n)), np.tile([[0.34, 0.27, 0.205]], (n, 1)) * (0.75 + 0.4 * rng.random((n, 1))), fluff._down(), 0.00045, 33 + h, lag=False)
            fuzz.parent = lid
            self.lids += [lid]
            dark.visible_shadow = False
        fluff.ball(col, "cat_nose", 0.0052, fluff._plain("cat_nose", (0.30, 0.10, 0.09), 0.5), self.head, (0.0575, 0, 0.0035), (0.7, 1.2, 0.8), seg=16)
        hair = fluff._plain("whisker", (0.75, 0.75, 0.75), 0.6, emit=0.05)
        for h in (1, -1):
            for k in range(4):
                w = _tube(col, [(0.050, h * 0.012, -0.004 - 0.003 * k), (0.052, h * 0.045, -0.002 + 0.006 * (1.5 - k)), (0.040, h * 0.082, -0.008 + 0.012 * (1.5 - k))], 0.00035, hair)
                w.parent = self.head

    @staticmethod
    def _coat(col: bpy.types.Collection, skin: bpy.types.Object, count: int, long: float, head: bool) -> None:
        rng = np.random.default_rng(5 + head)
        mesh = skin.data
        mesh.calc_loop_triangles()
        tri = np.array([t.vertices[:] for t in mesh.loop_triangles])
        co = np.array([v.co[:] for v in mesh.vertices])
        no = np.array([v.normal[:] for v in mesh.vertices])
        a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
        size = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        pick = rng.choice(len(tri), count, p=size / size.sum())
        u = rng.random((count, 2))
        u[u.sum(1) > 1] = 1 - u[u.sum(1) > 1]
        w = np.column_stack([1 - u.sum(1), u])[:, :, None]
        at, up = (co[tri[pick]] * w).sum(1), (no[tri[pick]] * w).sum(1)
        up /= np.maximum(1e-6, np.linalg.norm(up, axis=1, keepdims=True))
        length = long * (0.7 + 0.5 * rng.random(count))
        if head:
            eye = np.minimum(np.linalg.norm(at - [0.040, 0.0225, 0.0185], axis=1), np.linalg.norm(at - [0.040, -0.0225, 0.0185], axis=1))
            length *= np.clip((eye - 0.011) / 0.010, 0, 1) * np.clip((np.linalg.norm(at - [0.057, 0, 0.003], axis=1) - 0.005) / 0.016, 0.15, 1)
            comb = np.column_stack([-0.9 * np.ones(count), 0.5 * np.sign(at[:, 1]), 0.1 * np.ones(count)])
            stripe = np.sin(at[:, 1] * 330) * (at[:, 2] > 0.022)
        else:
            comb = np.tile([-0.25, 0.0, -0.9], (count, 1))
            stripe = np.sin(at[:, 2] * 210 + 2.0 * np.sin(at[:, 0] * 40)) * (at[:, 0] < 0.055)
        grey, dark, pale = np.array([0.30, 0.235, 0.175]), np.array([0.060, 0.045, 0.036]), np.array([0.62, 0.55, 0.47])
        k = np.clip(stripe * 1.6 + 0.2, 0, 1)[:, None]
        tone = grey * (1 - k) + dark * k
        chest = (np.clip((at[:, 0] - 0.040) / 0.02, 0, 1) * (np.abs(at[:, 1]) < 0.028) * (at[:, 2] > 0.10) if not head else np.clip((-at[:, 2] + 0.006) / 0.01, 0, 1) * (at[:, 0] > 0.02))[:, None]
        tone = tone * (1 - chest) + pale * chest
        keep = length > 0.0015
        o = fluff._strands("cat_coat", col, at[keep], up[keep], comb[keep], length[keep], tone[keep], fluff._down(), 0.00055, 9 + head, lag=False)
        o.parent = skin.parent

    @staticmethod
    def _shine() -> bpy.types.Material:
        """Green-gold, brightest in the middle, with a slit in it. How bright is the object's own colour (red)."""
        mat = bpy.data.materials.new("cat_shine")
        mat.use_nodes = True
        nt = mat.node_tree
        b = nt.nodes["Principled BSDF"]
        tc, xyz, info, sep = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "SeparateXYZ", "ObjectInfo", "SeparateColor"))
        nt.links.new(tc.outputs["Object"], xyz.inputs[0])
        nt.links.new(info.outputs["Color"], sep.inputs[0])

        def math_(kind: str, a: Any, bb: Any = 0.0, c: Any = 0.0, clamp: bool = False) -> Any:
            n = nt.nodes.new("ShaderNodeMath")
            n.operation, n.use_clamp = kind, clamp
            for i, v in enumerate((a, bb, c)):
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    nt.links.new(v, n.inputs[i])
            return n.outputs[0]

        y, z = math_("DIVIDE", xyz.outputs[1], 0.0122), math_("DIVIDE", xyz.outputs[2], 0.0122)
        slit = math_("ADD", math_("POWER", math_("DIVIDE", y, 0.20), 2.0), math_("POWER", math_("DIVIDE", z, 0.78), 2.0))
        r2 = math_("ADD", math_("POWER", y, 2.0), math_("POWER", z, 2.0))
        ring = math_("MULTIPLY", math_("SUBTRACT", slit, 0.75, clamp=True), math_("SUBTRACT", 1.25, r2, clamp=True))
        nt.links.new(math_("MULTIPLY", math_("ADD", math_("MULTIPLY", ring, 2.2), 0.25), sep.outputs[0]), b.inputs["Emission Strength"])
        b.inputs["Emission Color"].default_value = (0.62, 1.0, 0.22, 1)
        b.inputs["Base Color"].default_value = (0.10, 0.12, 0.02, 1)
        b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value = 0.1, 1.0
        return mat

    def act(self, frames: int, fps: float, at: Callable[[float], dict[str, float]], blinks: Sequence[float] = ()) -> None:
        """``at(t)``: ``turn`` and ``nod`` of its head in degrees, ``shine`` of its eyes."""
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            k = at(t)
            self.head.rotation_euler = (math.radians(k.get("tilt", 0.0)), math.radians(k.get("nod", 0.0)), math.radians(k.get("turn", 0.0)))
            self.head.keyframe_insert("rotation_euler", frame=f)
            shut = max([0.0, *(1 - abs(t - b) / 0.15 for b in blinks if abs(t - b) < 0.15)])
            down = min(1.0, 1.6 * shut)
            for eye, lid, h in zip(self.eyes, self.lids, (1, -1), strict=True):
                eye.color = (k.get("shine", 0.0), 0, 0, 1)
                eye.keyframe_insert("color", frame=f)
                lid.location = (0.0385 - 0.020 * (1 - down), h * 0.0225, 0.0185 + 0.019 * (1 - down))  # it waits under the brow
                lid.keyframe_insert("location", frame=f)


def _still(p: Vector) -> Callable[[float], Vector]:
    return lambda t: p


def _flare(col: bpy.types.Collection, frames: int, fps: float, spots: Sequence[Callable[[float], Vector]], cam: Callable[[float], dict[str, Any]], amount: Callable[[float], float], size: float, rgb: Sequence[float] = (0.62, 1.0, 0.25), steady: bool = False) -> None:
    """A soft bloom round a small bright thing, always turned to the camera and added to what is behind it. ``steady``: *size* is for
    each metre of distance, so a far light is a light and two near ones do not run together."""
    mat = bpy.data.materials.new("flare")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    coord, soft, power, info, sep, scale, shine, clear, both, out = (nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexGradient", "Math", "ObjectInfo", "SeparateColor", "Math", "Emission", "BsdfTransparent", "AddShader", "OutputMaterial"))
    soft.gradient_type, power.operation, scale.operation = "SPHERICAL", "POWER", "MULTIPLY"
    power.inputs[1].default_value = 2.6
    shine.inputs["Color"].default_value = (*rgb, 1)
    for a, b in ((coord.outputs["Object"], soft.inputs["Vector"]), (soft.outputs["Fac"], power.inputs[0]), (info.outputs["Color"], sep.inputs[0]), (power.outputs[0], scale.inputs[0]), (sep.outputs[0], scale.inputs[1]), (scale.outputs[0], shine.inputs["Strength"]),
                 (shine.outputs[0], both.inputs[0]), (clear.outputs[0], both.inputs[1]), (both.outputs[0], out.inputs["Surface"])):
        links.new(a, b)
    mat.surface_render_method = "BLENDED"
    for where in spots:
        mesh = bpy.data.meshes.new("flare")
        mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
        mesh.materials.append(mat)
        o = bpy.data.objects.new("flare", mesh)
        o.visible_shadow, o.scale = False, (size,) * 3
        col.objects.link(o)
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            p = where(t)
            toward = Vector(cam(t)["pos"]) - p
            o.location, o.rotation_euler, o.color = p + toward * 0.7 if steady else p + toward.normalized() * 0.05, toward.to_track_quat("Z", "Y").to_euler(), (amount(t), 0, 0, 1)
            o.scale = (size * (0.3 * toward.length if steady else 1.0),) * 3  # nearer and smaller looks the same, and the ground cannot cut it
            for path in ("location", "rotation_euler", "color", "scale"):
                o.keyframe_insert(path, frame=f)


# ── the stud ─────────────────────────────────────────────

BEAD = 0.0092
HIGH = 0.030   # how far the rubber stands above the iron


def _bead_material() -> bpy.types.Material:
    """Glass with a mirror behind it: it gives light back the way it came. Object colour: red how bright, green how muddy."""
    mat = bpy.data.materials.get("bead")
    if mat:
        return mat
    mat = bpy.data.materials.new("bead")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, norm, dot, ramp, info, sep, mul, mud, left, tint = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "VectorMath", "VectorMath", "ValToRGB", "ObjectInfo", "SeparateColor", "Math", "Mix", "Math", "RGB"))
    norm.operation, dot.operation, mul.operation, left.operation = "NORMALIZE", "DOT_PRODUCT", "MULTIPLY", "SUBTRACT"
    dot.inputs[1].default_value = (1, 0, 0)
    left.inputs[0].default_value = 1.0
    e = ramp.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = 0.30, (0.01, 0.008, 0.004, 1), 1.0, (1.0, 0.96, 0.84, 1)
    e.new(0.62).color = (0.35, 0.20, 0.05, 1)
    e.new(0.80).color = (1.0, 0.78, 0.36, 1)
    bright = nt.nodes.new("ShaderNodeMath")
    bright.operation = "MULTIPLY"
    mud.data_type = "RGBA"
    mud.inputs[6].default_value, mud.inputs[7].default_value = (0.55, 0.58, 0.60, 1), (0.085, 0.055, 0.030, 1)
    tint.outputs[0].default_value = (1, 1, 1, 1)
    for a, c in ((tc.outputs["Object"], norm.inputs[0]), (norm.outputs[0], dot.inputs[0]), (dot.outputs["Value"], ramp.inputs[0]), (info.outputs["Color"], sep.inputs[0]), (ramp.outputs[0], b.inputs["Emission Color"]), (sep.outputs[1], left.inputs[1]),
                 (sep.outputs[0], bright.inputs[0]), (left.outputs[0], bright.inputs[1]), (bright.outputs[0], b.inputs["Emission Strength"]), (sep.outputs[1], mud.inputs[0]), (mud.outputs[2], b.inputs["Base Color"])):
        nt.links.new(a, c)
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value, b.inputs["Coat Weight"].default_value = 0.7, 0.08, 1.0
    return mat


def _cast(o: bpy.types.Object) -> bpy.types.Object:
    """Rounded like something poured into a mould: a bevel of three flat strips shows when a thing of 10 cm fills the picture."""
    bevel = o.modifiers["bevel"]
    bevel.segments, bevel.harden_normals = 8, True
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    return o


class Stud:
    """An iron shoe, a rubber cushion in it, and four glass beads that look both ways along the road."""

    def __init__(self, col: bpy.types.Collection, at: Sequence[float] = (0, 0, 0), turn: float = 0.0) -> None:
        self.root = cs._empty(col, "stud", at=Vector(at))
        self.root.rotation_euler = (0, 0, math.radians(turn))
        iron, rubber = _mat("cast_iron", (0.075, 0.070, 0.066), 0.52, 0.85), _mat("stud_rubber", (0.70, 0.69, 0.66), 0.62)
        self.shoe = cs._empty(col, "shoe", self.root)
        shapes = [((-0.125, -0.080, -0.02), (0.125, 0.080, 0.006), 0.006), ((-0.115, 0.050, 0.0), (0.115, 0.074, 0.019), 0.008), ((-0.115, -0.074, 0.0), (0.115, -0.050, 0.019), 0.008)]
        for lo, hi, soft in shapes:
            _cast(_box(col, lo, hi, iron, soft)).parent = self.shoe
        for x in (-0.108, 0.108):
            for y in (-0.062, 0.062):
                fluff.ball(col, "bolt", 0.0065, iron, self.shoe, (x, y, 0.017 if abs(x) < 0.1 else 0.0065), (1, 1, 0.5), seg=14)
        self.pad = cs._empty(col, "pad", self.root)
        cushion = _cast(_box(col, (-0.052, -0.046, -0.004), (0.052, 0.046, HIGH), rubber, 0.011))
        cushion.parent = self.pad
        for x in (-0.030, 0.0, 0.030):  # the ridges on its back
            _cast(_box(col, (x - 0.006, -0.034, HIGH - 0.003), (x + 0.006, 0.034, HIGH + 0.0035), rubber, 0.003)).parent = self.pad
        self.beads: list[Any] = []
        for way in (1, -1):
            for y in (0.0225, -0.0225):
                fluff.ball(col, "socket", BEAD * 1.45, rubber, self.pad, (way * 0.0490, y, 0.0165), (0.55, 1, 1), seg=24)
                bead = fluff.ball(col, "bead", BEAD, _bead_material(), self.pad, (way * 0.0535, y, 0.0165), seg=28)
                bead.rotation_euler = (0, math.radians(-6), 0 if way > 0 else math.pi)
                bead.color = (1.5, 0, 0, 1)
                self.beads.append(bead)

    def press(self, frame: int, down: float) -> None:
        """*down* 0 to 1: the cushion sinks into the shoe, and the beads go past the rubber lip."""
        self.pad.scale = (1 + 0.07 * down, 1 + 0.07 * down, 1 - 0.78 * down)
        self.pad.keyframe_insert("scale", frame=frame)

    def light(self, frame: int | None, bright: float, mud: float = 0.0) -> None:
        for bead in self.beads:
            bead.color = (bright, mud, 0, 1)
            if frame is not None:
                bead.keyframe_insert("color", frame=frame)


def _stud_mesh(col: bpy.types.Collection) -> tuple[bpy.types.Mesh, bpy.types.Mesh]:
    """The whole stud as one mesh and its beads as another, to lay out by the thousand."""
    stud = Stud(col)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    groups: dict[bool, tuple[list[Any], list[Any], list[int], list[Any]]] = {True: ([], [], [], []), False: ([], [], [], [])}
    for o in [o for o in stud.root.children_recursive if o.type == "MESH"]:
        verts, faces, slots, mats = groups[o.name.startswith("bead")]
        mesh = o.evaluated_get(deps).to_mesh()
        base, mat = len(verts), o.data.materials[0]
        if mat not in mats:
            mats.append(mat)
        verts += [(o.matrix_world @ v.co)[:] for v in mesh.vertices]
        faces += [tuple(base + i for i in p.vertices) for p in mesh.polygons]
        slots += [mats.index(mat)] * len(mesh.polygons)
    made = []
    for name, (verts, faces, slots, mats) in (("studs", groups[False]), ("beads", groups[True])):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        for m in mats:
            mesh.materials.append(m)
        mesh.polygons.foreach_set("material_index", slots)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        made.append(mesh)
    for o in [*stud.root.children_recursive, stud.root]:
        bpy.data.objects.remove(o)
    return made[0], made[1]


def _eyeshine(rgb: Sequence[float] = (1.0, 0.84, 0.48)) -> bpy.types.Material:
    """For beads by the thousand: each object's own colour says how bright."""
    mat = bpy.data.materials.new("eyeshine")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    info, sep = nt.nodes.new("ShaderNodeObjectInfo"), nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(info.outputs["Color"], sep.inputs[0])
    nt.links.new(sep.outputs[0], b.inputs["Emission Strength"])
    b.inputs["Emission Color"].default_value = (*rgb, 1)
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (0.3, 0.3, 0.3, 1), 0.1
    return mat


# ── on the road ──────────────────────────────────────────


def _driver(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int, start: float, speed: float, wake: float, brake: float | None) -> dict[str, Any]:
    """Over Doris's bonnet, as he sees it. ``wake``: when the eyes light up. ``brake``: when he sees what they are."""
    st = _moor(scene, col, rails=False, fog=0.050, grass=500)
    car, _ = _doris(col, 0.42)
    cat, perch, big = Cat(col, 9000), _perch(), 2.3  # larger than life: two eyes have to be two lights at this distance
    cat.root.location, cat.root.rotation_euler, cat.root.scale = (*perch, 1.10), (0, 0, math.pi), (big,) * 3

    def gone(t: float) -> float:
        if brake is None or t < brake:
            return speed * t
        u = min(1.0, (t - brake) / 1.1)
        return speed * brake + speed * 1.1 * (u - u * u / 2)

    cs.drive(car, lambda t: (start + gone(t), LANE + 0.03 * math.sin(2.1 * t)), seconds, fps, None, shake=0.9)
    dive = lambda t: 0.0 if brake is None or t < brake else math.exp(-2.2 * (t - brake)) * math.sin(min(1.6, 5 * (t - brake)))  # noqa: E731

    def shine(t: float) -> float:
        return 7.0 * cs.smooth((t - wake) / 0.22) * (1 + 0.08 * math.sin(31 * t))

    cat.act(frames, fps, lambda t: {"shine": shine(t)})

    def cam(t: float) -> dict[str, Any]:
        x, y = start + gone(t), LANE
        jolt = 0.004 * math.sin(23 * t) * math.sin(3.1 * t)
        d = dive(t)
        return {"pos": (x + 0.66 + 0.05 * d, y + 0.05, 1.62 + jolt - 0.05 * d), "aim": (x + 6.0, y + 0.02 - 0.03 * t, 1.34 + jolt * 2 - 0.30 * d), "lens": 41, "focus": 8.0, "fstop": 8.0, "roll": 0.5 * math.sin(1.9 * t)}

    spots = [lambda t, h=h: Vector((perch[0] - 0.105 * big, perch[1] + h * 0.0225 * big, 1.10 + 0.2805 * big)) for h in (1, -1)]
    _flare(col, frames, fps, spots, cam, lambda t: 0.15 * shine(t), 0.0068, steady=True)
    cs.fly(scene, frames, fps, cam, 0.002)
    return {**st, "exposure": 1.1}


def _hook(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    return _driver(scene, col, seconds, fps, frames, 9.0, 3.4, CUES.get("cat", 0.3 * seconds) - 0.10, None)


def _lights(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    return _driver(scene, col, seconds, fps, frames, 15.2, 4.0, CUES.get("two", 0.14 * seconds) - 0.05, CUES.get("back", 0.50 * seconds))


def _eyes(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The first thing anybody sees: two eyes."""
    return _blink(scene, col, seconds, fps, frames, True)


def _blink(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int, only_eyes: bool = False) -> dict[str, Any]:
    """Its face in the dark, close. It blinks, once. ``only_eyes``: closer still, and nearly no light but theirs."""
    night_sky(scene, 0.02, glow=0.42)
    cat = Cat(col)
    cat.act(frames, fps, lambda t: {"shine": 1.15, "turn": -4 + 2 * t, "tilt": 5 * cs.smooth(t / seconds)}, blinks=() if only_eyes else (0.52 * seconds,))
    dim = 0.22 if only_eyes else 1.0
    cs.area(col, (0.5, -0.5, 0.75), (0.07, 0, 0.27), (0.25, 0.25), 1.2 * dim, WARM)
    cs.area(col, (-0.5, 0.45, 0.6), (0.04, 0, 0.3), (0.3, 0.3), 3.6 * dim, (0.45, 0.66, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        if only_eyes:
            return {"pos": cs.mix((0.372, -0.012, 0.284), (0.335, -0.008, 0.283), u), "aim": (0.07, 0.0, 0.281), "lens": 50, "focus": (0.108, 0, 0.28), "fstop": 4.0}
        return {"pos": cs.mix((0.44, -0.050, 0.285), (0.375, -0.035, 0.283), u), "aim": (0.07, 0.0, 0.283), "lens": 50, "focus": (0.102, 0, 0.28), "fstop": 4.0}

    eyes = [lambda t, h=h: Vector((0.105, h * 0.0225, 0.2805)) for h in (1, -1)]
    _flare(col, frames, fps, eyes, cam, (lambda t: 0.035) if only_eyes else lambda t: 0.07 * (1 - min(1.0, max(0.0, 1.5 * (1 - abs(t - 0.52 * seconds) / 0.15)))), 0.060)
    cs.fly(scene, frames, fps, cam, 0.0006)
    return {"exposure": 0.9, "samples": 20}


def _sign(col: bpy.types.Collection, at: Sequence[float], turn: float) -> None:
    """A 1930s road-works board on two legs."""
    from forge_blender_runtime.porscheworld import _text
    hub = cs._empty(col, "sign", at=Vector(at))
    hub.rotation_euler = (0, 0, math.radians(turn))
    board, leg, ink = _mat("board", (0.62, 0.045, 0.030), 0.6), _mat("leg", (0.20, 0.15, 0.10), 0.8), _mat("sign_white", (0.85, 0.83, 0.76), 0.6)
    for o in (_box(col, (-0.42, -0.015, 0.50), (0.42, 0.015, 0.86), board, 0.008), _box(col, (-0.38, -0.02, 0.0), (-0.33, 0.02, 0.9), leg, 0.005), _box(col, (0.33, -0.02, 0.0), (0.38, 0.02, 0.9), leg, 0.005), _text(col, "ROAD UP", (0, -0.018, 0.68), 0.20, ink, 0.001)):
        o.parent = hub


def _doris_view(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The last light of the day: a road half mended, two lanterns, and Doris."""
    st = _moor(scene, col, rails=True, x0=-16, x1=40, grass=1100)
    cs.sky(scene, "evening_road_01_puresky_4k.hdr", 0.15, sun_at=-38, tint=(0.80, 0.78, 1.10))
    cs.sun(col, -38, 10, 2.1, (1.0, 0.52, 0.26), 3.0)
    car, beams = _doris(col, 0.5)
    for b in beams:
        b.data.energy *= 0.5
    cs.place(car, 0.0, 0.55, -9.0, None, 1)
    _grounded(col, car)
    _sign(col, (2.75, -1.95, 0.0), 66)
    lamp = cs.prop_mesh("Lantern_01")
    for x, y in ((3.15, -2.45), (2.55, -0.35)):
        cs.put(col, lamp, (x, y, 0.0), 30, 1.15)
        cs.area(col, (x, y, 0.42), (x, y, 0), (0.1, 0.1), 2.5, (1.0, 0.20, 0.06))
        fluff.ball(col, "flame", 0.030, cs.glow("lantern", (1.0, 0.16, 0.05), 14.0), None, (x, y, 0.17), (1, 1, 1.5), seg=18)
    stone = _mat("loose_sett", (0.20, 0.20, 0.215), 0.75)
    rng = np.random.default_rng(6)
    for k in range(34):  # the setts he has lifted
        o = _box(col, (-0.07, -0.05, -0.045), (0.07, 0.05, 0.045), stone, 0.012)
        layer = 0 if k < 20 else 1 if k < 30 else 2
        o.location, o.rotation_euler = (2.55 + rng.normal(0, 0.24 - 0.07 * layer), -1.05 + rng.normal(0, 0.20 - 0.06 * layer), 0.045 + 0.088 * layer), (rng.normal(0, 0.12), rng.normal(0, 0.12), rng.uniform(0, 3.1))
    cs.put(col, cs.prop_mesh("wooden_bucket_01"), (2.0, -1.75, 0.0), 10, 1.0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(t / (0.72 * seconds)) + 0.06 * max(0.0, t - 0.5 * seconds)
        return {"pos": cs.mix((4.75, -3.05, 0.50), (4.15, -2.55, 1.25), u), "aim": cs.mix((1.7, -1.0, 0.68), (0.25, 0.42, 0.90), u), "lens": 30, "focus": cs.mix((2.75, -1.95, 0.6), (1.2, 0.2, 0.9), cs.smooth(t / (0.5 * seconds))), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.003)
    return {**st, "exposure": 0.85}


def _rails(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Two bright lines in the dark, and he follows them round the bend."""
    st = _moor(scene, col, rails=True, x0=-16, x1=80, grass=700, ambient=0.022)
    car, _ = _doris(col, 1.0)
    speed = 5.2

    def road(t: float) -> tuple[float, float]:
        x, y, _w = _along(4.0 + speed * t, 0.0)
        return x, y

    cs.drive(car, road, seconds, fps, None, shake=0.5)
    _grounded(col, car, 0.7)
    for at, power, rgb in (((-4.2, 2.2, 3.6), 75.0, (0.50, 0.68, 1.0)), ((-3.2, -2.6, 1.6), 24.0, WARM)):  # a little sky on her back
        cs.area(col, at, (-0.8, 0, 1.0), (1.2, 1.2), power, rgb).parent = car.root
    steel = bpy.data.materials["rail"].node_tree.nodes["Principled BSDF"]
    steel.inputs["Emission Strength"].default_value = 0.80
    cs.sun(col, 28, 24, 0.55, (0.52, 0.70, 1.0), 2.0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        bx, by, _w = _along(4.0 + speed * t - 6.0 + 0.8 * u, 0.85)
        ax, ay, _w = _along(4.0 + speed * t + 8.0, 0.1)
        return {"pos": (bx, by, 3.5 + 0.7 * u), "aim": (ax, ay, 0.15), "lens": 27, "focus": 9.0, "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.006)
    return {**st, "exposure": 1.25}


def _foggy(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """From out over the drop: a very small car, and how little there is between it and us."""
    st = _moor(scene, col, rails=False, fog=0.034, grass=500, ambient=0.05)
    car, _ = _doris(col, 1.5)
    cs.drive(car, lambda t: (2.0 + 3.4 * t, LANE), seconds, fps, None, shake=0.6)
    cs.sun(col, -75, 42, 0.9, (0.50, 0.68, 1.0), 4.0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((11.6, -10.5, 1.9), (18.8, -12.5, 1.1), u), "aim": cs.mix((6.2, -3.2, -0.6), (14.3, -3.4, -2.2), u), "lens": 29, "focus": 12.0, "fstop": 8.0}

    cs.fly(scene, frames, fps, cam, 0.01)
    return {**st, "exposure": 1.35}


def _cat_view(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int, brink: bool = False) -> dict[str, Any]:
    """The cat, in his headlamps. ``brink``: from behind it, out in the air, where he had been going."""
    st = _moor(scene, col, rails=False, fog=0.030, grass=500, ambient=0.045)
    car, _ = _doris(col, 1.1)
    perch = _perch()
    cs.place(car, perch[0] - 3.1, LANE, 0.0, None, 1)
    _grounded(col, car, 0.7)
    cat = Cat(col)
    cat.root.location, cat.root.rotation_euler, cat.root.scale = (*perch, 1.10), (0, 0, math.radians(184)), (1.25,) * 3
    cat.act(frames, fps, lambda t: {"shine": 2.3, "turn": (-10 + 8 * math.sin(0.9 * t)) if not brink else 12 * math.sin(0.8 * t), "nod": 2 * math.sin(1.3 * t)}, blinks=(0.55 * seconds,))
    cs.sun(col, -50, 46, 0.8, (0.50, 0.68, 1.0), 4.0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        px, py = perch
        if brink:
            return {"pos": cs.mix((px + 1.9, py - 1.15, 2.05), (px + 4.4, py - 3.1, 2.75), u), "aim": cs.mix((px - 1.0, py + 0.1, 0.95), (px - 0.6, py - 0.1, 0.10), u), "lens": 30, "focus": (px - 0.5, py, 1.1), "fstop": 6.3}
        return {"pos": cs.mix((px - 1.25, py - 0.62, 1.50), (px - 0.98, py - 0.50, 1.50), u), "aim": (px, py, 1.345), "lens": 40, "focus": (px - 0.1, py, 1.42), "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.003)
    return {**st, "exposure": 1.1}


def _brink(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    return _cat_view(scene, col, seconds, fps, frames, True)


# ── the stud, close ──────────────────────────────────────


def _bench(scene: bpy.types.Scene, col: bpy.types.Collection, wet: bool = True) -> None:
    """A piece of road, close enough to count the stones, at night with a car's light along it."""
    night_sky(scene, 0.03, glow=0.42)
    setts = cs.scanned("tar", "asphalt_02", 0.9, tint=(0.42, 0.44, 0.50), rough=(0.12, 0.55) if wet else (0.35, 0.9))
    cs.polar_ground(col, "tar", lambda x, y: np.zeros(np.broadcast(x, y).shape), setts, near=0.02, far=60.0, rings=60, spokes=90)


def _stud_view(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Two lights in the dark that are not a cat. Then what holds them: rubber, and iron."""
    _bench(scene, col)
    stud = Stud(col)
    rubber, iron = CUES.get("rubber", 0.60 * seconds), CUES.get("iron", 0.80 * seconds)  # each part lands on its own word
    pieces = [o for o in stud.pad.children if not o.name.startswith("bead")]
    hub = cs._empty(col, "lift", stud.pad)
    for o in pieces:
        o.parent = hub
    for bead in stud.beads[2:]:  # the pair that looks the other way comes with the rubber: alone in the dark they were two grey discs
        for when, size in ((1, 0.001), (int((rubber - 0.10) * fps), 0.001), (int((rubber - 0.10) * fps) + 1, 1.0)):
            bead.scale = (size,) * 3
            bead.keyframe_insert("scale", frame=max(1, when))
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        hub.location.z = -0.16 * (1 - keys(((rubber - 0.20, 0), (rubber + 0.14, 1)), t, snap=0.05))
        stud.shoe.location.z = 0.30 * (1 - cs.smooth((t - iron + 0.16) / 0.26) ** 1.6)
        stud.shoe.scale = (1.0 if t > iron - 0.16 else 0.001,) * 3
        stud.root.location.z = 0.055 * (1 - cs.smooth((t - iron + 0.1) / 0.3)) - 0.004 * math.exp(-10 * max(0.0, t - iron - 0.1)) * (t > iron + 0.1)
        hub.keyframe_insert("location", frame=f)
        stud.shoe.keyframe_insert("location", frame=f)
        stud.shoe.keyframe_insert("scale", frame=f)
        stud.root.keyframe_insert("location", frame=f)
        stud.light(f, 2.6 * cs.smooth((t - 0.10) / 0.35) * (1 + 0.06 * math.sin(9 * t)))
    glow = cs.area(col, (0.55, -0.42, 0.40), (0, 0, 0.02), (0.3, 0.3), 0.0, WARM)
    cool = cs.area(col, (-0.5, 0.45, 0.35), (0, 0, 0.02), (0.3, 0.3), 0.0, (0.45, 0.66, 1.0))
    for f, warm, sky in ((1, 0.0, 0.16), (int((rubber - 0.5) * fps), 0.06, 0.26), (int((rubber + 0.1) * fps), 1.0, 1.0)):  # the wet road is there from the start
        for lamp, power in ((glow, 2.6 * warm), (cool, 3.4 * sky)):
            lamp.data.energy = power
            lamp.data.keyframe_insert("energy", frame=max(1, f))

    pool = cs.area(col, (0.095, 0.0, 0.075), (0.17, 0.0, 0.0), (0.03, 0.07), 0.0, (1.0, 0.72, 0.34))  # what the two lights throw on the road before them
    for f, power in ((1, 0.0), (int(0.10 * fps) + 1, 0.0), (int(0.50 * fps), 0.055)):
        pool.data.energy = power
        pool.data.keyframe_insert("energy", frame=max(1, f))

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(t / seconds)
        return {"pos": cs.mix((0.40, -0.015, 0.060), (0.34, -0.205, 0.165), u), "aim": cs.mix((0.05, 0.0, 0.060), (0.0, 0.0, 0.020), u), "lens": 42, "focus": cs.mix((0.055, 0, 0.06), (0.045, -0.015, 0.02), u), "fstop": 5.6}

    spots = [lambda t, h=h: Vector((0.062, h * 0.0225, 0.0165 + 0.055 * (1 - cs.smooth((t - iron + 0.1) / 0.3)))) for h in (1, -1)]
    _flare(col, frames, fps, spots, cam, lambda t: 0.30 * cs.smooth((t - 0.10) / 0.35), 0.042, (1.0, 0.72, 0.34))
    cs.fly(scene, frames, fps, cam, 0.0003)
    return {"exposure": 0.95, "samples": 20}


def _spray(col: bpy.types.Collection, fps: float, at: Vector, when: float, count: int, way: float, power: float, seed: int, drop: float = 0.0016) -> None:
    rng = np.random.default_rng(seed)
    speeds = np.stack([way * rng.uniform(0.1, 1.0, count) * power, rng.normal(0, 0.32, count) * power, rng.uniform(0.15, 1.0, count) * power], axis=1)
    cs.thrown_dust(col, np.sort(rng.uniform(when, when + 0.10, count)), np.tile([[*at]], (count, 1)) + rng.normal(0, 0.014, (count, 3)) * [1, 1.6, 0.3], speeds, drop * (0.5 + rng.random(count)), fluff._plain("spray", (0.60, 0.68, 0.76), 0.08, 1.0, emit=0.10), 5.5, fps, life=0.9, floor=0.0, balls=True)


def _roll(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Doris goes over it, twice: once with each wheel. The mud is wiped off between them."""
    _bench(scene, col)
    stud = Stud(col)
    car, _ = _doris(col, 0.25)
    for wheel in car.wheels:
        _round_tyre(col, wheel)
    speed = 1.25
    front = max(w.at.x for w in car.wheels)
    side = min(w.at.y for w in car.wheels)
    hit = CUES.get("sink", 0.36 * seconds)
    radius = car.wheels[0].radius
    base = front - min(w.at.x for w in car.wheels)

    def where(t: float) -> float:  # he slows for it, and the back wheel comes soon after
        return -front + speed * (t - hit) + 0.62 * cs.smooth((t - hit - 0.35) / 1.0) * (base - speed * 1.0) / 0.62 * 0.62

    cs.drive(car, lambda t: (where(t), -side), seconds, fps, None, shake=0.25)
    clean = 0.0
    hits: list[float] = []
    low = [1.0, 1.0]
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        down = 0.0
        for k, hub in enumerate((front, front - base)):
            dx = abs(where(t) + hub)
            if dx < low[k]:
                low[k] = dx
                if dx < 0.02 and len(hits) <= k:
                    hits.append(t)
            if dx < radius:
                tyre = radius - math.sqrt(radius**2 - dx**2)
                down = max(down, min(1.0, max(0.0, (HIGH + 0.0035 - tyre) / (HIGH * 0.80))))
        stud.press(f, down)
        if down > 0.9:
            clean = min(1.0, clean + 0.16)
        stud.light(f, 2.8 * (1 - 0.9 * down), 0.96 * (1 - clean))
    for k, t in enumerate(hits):
        _spray(col, fps, Vector((-0.06, 0, 0.012)), t - 0.10, 90, -1, 1.0, 50 + k)
        _spray(col, fps, Vector((0.06, 0, 0.012)), t - 0.02, 70, 1, 0.9, 60 + k)
    cs.area(col, (-0.75, -0.62, 0.50), (0, 0, 0.10), (0.3, 0.3), 8.0, WARM)
    cs.area(col, (0.6, -0.7, 0.45), (0, 0, 0.05), (0.4, 0.4), 9.0, (0.50, 0.70, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(t / seconds)
        return {"pos": cs.mix((-0.40, -0.335, 0.150), (-0.315, -0.235, 0.115), u), "aim": cs.mix((0.0, 0.01, 0.055), (-0.015, 0.0, 0.026), u), "lens": 38, "focus": (-0.045, -0.02, 0.02), "fstop": 7.0}

    cs.fly(scene, frames, fps, cam, 0.0006)
    scene.render.motion_blur_shutter = 0.35
    return {"exposure": 0.95, "samples": 20, "motion_blur": True}


def _rain(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Rain on the glass, close."""
    _bench(scene, col)
    stud = Stud(col)
    stud.light(None, 2.9)
    rng = np.random.default_rng(8)
    n = int(1700 * seconds)
    births = np.sort(rng.uniform(-0.4, seconds, n))
    starts = np.stack([rng.uniform(-0.45, 0.35, n), rng.uniform(-0.30, 0.45, n), np.full(n, 0.55)], axis=1)
    cs.thrown_dust(col, births, starts, np.tile([[-0.12, 0.05, -2.6]], (n, 1)) + rng.normal(0, 0.05, (n, 3)), 0.0015 * (0.6 + rng.random(n)), fluff._plain("rain", (0.62, 0.72, 0.85), 0.05, 1.0, emit=2.2), 3.0, fps, life=0.5, floor=0.0, balls=True)
    for k in range(int(26 * seconds)):  # where one lands, it jumps
        x, y = rng.uniform(-0.12, 0.13), rng.uniform(-0.09, 0.09)
        top = HIGH if abs(x) < 0.05 and abs(y) < 0.045 else 0.018 if abs(y) > 0.05 and abs(x) < 0.11 else 0.004
        _spray(col, fps, Vector((x, y, top)), k / 26, 7, float(rng.choice([-1, 1])), 0.42, 100 + k, 0.0009)
    for _ in range(130):  # and some stays
        x, y = rng.uniform(-0.050, 0.050), rng.uniform(-0.044, 0.044)
        fluff.ball(col, "wet", rng.uniform(0.0008, 0.0024), fluff._plain("wet", (0.75, 0.80, 0.86), 0.03, 1.0), None, (x, y, HIGH + 0.0004), (1, 1, 0.55), seg=10)
    cs.area(col, (0.70, -0.50, 0.42), (0, 0, 0.02), (0.25, 0.25), 3.6, WARM)
    cs.area(col, (-0.55, 0.55, 0.40), (0, 0, 0.02), (0.4, 0.4), 6.0, (0.50, 0.70, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.300, -0.115, 0.092), (0.265, -0.085, 0.078), u), "aim": (0.012, 0.0, 0.020), "lens": 42, "focus": (0.058, -0.012, 0.018), "fstop": 6.3}

    spots = [lambda t, h=h: Vector((0.062, h * 0.0225, 0.0165)) for h in (1, -1)]
    _flare(col, frames, fps, spots, cam, lambda t: 0.26 + 0.05 * math.sin(17 * t), 0.036, (1.0, 0.72, 0.34))
    cs.fly(scene, frames, fps, cam, 0.0003)
    scene.render.motion_blur_shutter = 0.6
    return {"exposure": 0.95, "samples": 20, "motion_blur": True}


# ── what became of it ────────────────────────────────────


def _row(col: bpy.types.Collection, spots: Sequence[tuple[float, float, float, float]]) -> list[Any]:
    """Studs by the dozen; returns the beads' objects, whose colour is their light."""
    body, beads = _stud_mesh(col)
    beads.materials.clear()
    beads.materials.append(_eyeshine())
    out = []
    for x, y, z, turn in spots:
        for mesh in (body, beads):
            o = bpy.data.objects.new(mesh.name, mesh)
            o.location, o.rotation_euler = (x, y, z), (0, 0, math.radians(turn))
            col.objects.link(o)
        o.color = (0, 0, 0, 1)
        out.append(o)
    return out


def _blackout(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A street with every window dark. A car feels its way along with two slits for lamps, and the road looks back at it."""
    night_sky(scene, 0.050, glow=0.42)
    tar = cs.scanned("tar", "asphalt_02", 2.4, tint=(0.45, 0.47, 0.52), rough=(0.15, 0.6))
    _box(col, (-60, -60, -0.2), (90, 60, 0.0), tar)
    brick, slate, dark = cs.scanned("brick", "whitewashed_brick", 2.2, tint=(0.34, 0.22, 0.18), upright=True), _mat("slates", (0.035, 0.038, 0.048), 0.5), _mat("blind", (0.006, 0.006, 0.008), 0.25)
    stone, white = _mat("sill", (0.20, 0.19, 0.18), 0.8), _mat("kerb_white", (0.80, 0.80, 0.78), 0.7)
    rng = np.random.default_rng(5)
    for side in (1, -1):
        _box(col, (-40, min(side * 3.6, side * 5.2), 0), (70, max(side * 3.6, side * 5.2), 0.12), stone)
        for k in range(46):
            if k % 2 == 0:
                _box(col, (-36 + 2 * k, side * 3.6 - 0.07, 0.0), (-35 + 2 * k, side * 3.6 + 0.07, 0.135), white, 0.01)
        for k in range(18):
            x, tall = -34 + 5.0 * k, 5.4 + 0.0 * rng.random()
            y0, y1 = sorted((side * 5.2, side * 12.0))
            _box(col, (x, y0, 0), (x + 5.0, y1, tall), brick)
            v = [(x - 0.1, side * 5.0, tall), (x + 5.1, side * 5.0, tall), (x + 5.1, side * 8.6, tall + 2.2), (x - 0.1, side * 8.6, tall + 2.2)]
            mesh = bpy.data.meshes.new("roof")
            mesh.from_pydata(v, [], [(0, 1, 2, 3)])
            mesh.materials.append(slate)
            col.objects.link(bpy.data.objects.new("roof", mesh))
            _box(col, (x + 4.55, side * 8.6 - 0.4, tall + 1.4), (x + 5.25, side * 8.6 + 0.4, tall + 3.3), brick)
            f = side * 5.2
            for wx, wz, ww, wh in ((0.7, 0.95, 1.2, 1.5), (0.7, 3.2, 1.2, 1.35), (3.2, 3.2, 1.1, 1.35), (3.3, 0.12, 0.95, 2.1)):
                _box(col, (x + wx, f - 0.03, wz), (x + wx + ww, f + 0.03, wz + wh), dark)
                _box(col, (x + wx - 0.08, f - 0.09, wz - 0.12), (x + wx + ww + 0.08, f + 0.09, wz), stone)
    car = cs.load_vehicle(col, "ford_model_t_saloon")
    x1 = car.hi.x
    mask, slit, white_edge = _mat("mask", (0.012, 0.012, 0.014), 0.7), cs.glow("slit", (1.0, 0.86, 0.60), 26.0), white
    for y in (0.335, -0.345):
        z = 0.84
        fluff.ball(col, "mask", 0.135, mask, car.body, (x1 - 0.005, y, z), (0.16, 1, 1), seg=28)
        o = _box(col, (x1 + 0.016, y - 0.07, z - 0.010), (x1 + 0.024, y + 0.07, z + 0.010), slit)
        o.parent = car.body
        data = bpy.data.lights.new("slit", "SPOT")
        data.energy, data.color, data.spot_size, data.spot_blend = 260.0, WARM, math.radians(64), 0.9
        b = bpy.data.objects.new("slit", data)
        b.parent, b.location, b.rotation_euler = car.body, (x1 + 0.05, y, z), Vector((1, 0, -0.28)).to_track_quat("-Z", "Y").to_euler()
        col.objects.link(b)
    _box(col, (x1 - 0.02, -0.74, 0.47), (x1 + 0.03, 0.74, 0.56), white_edge, 0.015).parent = car.body  # bumpers were painted white
    speed = 2.7
    cs.drive(car, lambda t: (-3.5 + speed * t, -1.45), seconds, fps, None, shake=0.3)
    _grounded(col, car, 0.7)
    spots = [(-20 + 3.0 * k, 0.0, 0.004, 0.0) for k in range(20)]
    beads = _row(col, spots)
    for f in range(1, frames + 1, 2):
        t = (f - 1) / fps
        nose = -3.5 + speed * t + x1
        for o in beads:
            ahead = o.location.x - nose
            o.color = (9.0 * math.exp(-max(0.0, ahead) / 9.0) if ahead > -0.6 else 0.05, 0, 0, 1)
            o.keyframe_insert("color", frame=f)
    beam = bpy.data.materials.new("searchlight")
    beam.use_nodes = True
    nt = beam.node_tree
    nt.nodes.clear()
    tc, sep, fall, edge, mul, shine, clear, both, out = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "SeparateXYZ", "MapRange", "LayerWeight", "Math", "Emission", "BsdfTransparent", "AddShader", "OutputMaterial"))
    edge.inputs[0].default_value = 0.35
    fall.inputs["From Max"].default_value, fall.inputs["To Min"].default_value, fall.inputs["To Max"].default_value = 90.0, 0.17, 0.0
    flip = nt.nodes.new("ShaderNodeMath")
    flip.operation, flip.inputs[0].default_value, mul.operation = "SUBTRACT", 1.0, "MULTIPLY"
    shine.inputs["Color"].default_value = (0.66, 0.80, 1.0, 1)
    for a, b2 in ((tc.outputs["Object"], sep.inputs[0]), (sep.outputs[2], fall.inputs["Value"]), (edge.outputs["Facing"], flip.inputs[1]), (fall.outputs[0], mul.inputs[0]), (flip.outputs[0], mul.inputs[1]), (mul.outputs[0], shine.inputs["Strength"]),
                  (shine.outputs[0], both.inputs[0]), (clear.outputs[0], both.inputs[1]), (both.outputs[0], out.inputs["Surface"])):
        nt.links.new(a, b2)
    beam.surface_render_method = "BLENDED"
    for x, y, a0, a1, lean in ((-46, 14, -14, 12, -12), (-54, -12, 10, -16, -9), (-62, 3, 4, 20, -14)):
        v = []
        for i in range(25):
            a = 2 * math.pi * i / 24
            v += [(0.5 * math.cos(a), 0.5 * math.sin(a), 0.0), (4.6 * math.cos(a), 4.6 * math.sin(a), 90.0)]
        fc = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(24)]
        mesh = bpy.data.meshes.new("searchlight")
        mesh.from_pydata(v, [], fc)
        mesh.polygons.foreach_set("use_smooth", [True] * len(fc))
        mesh.materials.append(beam)
        o = bpy.data.objects.new("searchlight", mesh)
        o.location, o.visible_shadow = (x, y, -2), False
        col.objects.link(o)
        for f, a in ((1, a0), (frames, a1)):
            o.rotation_euler = (math.radians(a), math.radians(lean), 0)
            o.keyframe_insert("rotation_euler", frame=f)
    cs.sun(col, 32, 34, 1.5, (0.46, 0.64, 1.0), 2.0)
    cs.sun(col, 168, 22, 0.9, (0.55, 0.72, 1.0), 2.0)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((13.2, 0.75, 0.42), (12.4, 0.62, 0.50), u), "aim": cs.mix((0.0, -0.45, 2.25), (1.0, -0.55, 1.75), u), "lens": 32, "focus": cs.mix((3.0, -0.8, 0.5), (8.0, -0.8, 0.5), u), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.003)
    return {"exposure": 1.15, "samples": 16}


def _orders(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Forty thousand a week: a floor of them that never ends, and they wake in a wave."""
    night_sky(scene, 0.05, glow=0.42)
    _box(col, (-30, -30, -0.1), (40, 30, -0.021), _mat("works_floor", (0.05, 0.045, 0.042), 0.45))
    spots = [(-0.6 + 0.33 * i, (j - 15) * 0.215, 0.0, 180.0) for i in range(46) for j in range(31)]
    beads = _row(col, spots)
    wake = 0.0
    for o in beads:
        d = math.hypot(o.location.x + 0.6, 0.8 * o.location.y)
        on = CUES.get("forty", 0.06 * seconds) + d / 9.5
        for f, k in ((1, 0.0), (max(2, int(on * fps)), 0.0), (max(3, int((on + 0.10) * fps)), 6.5), (max(5, int((on + 0.45) * fps)), 2.6)):
            o.color = (k, 0, 0, 1)
            o.keyframe_insert("color", frame=f)
        wake = max(wake, on)
    cs.area(col, (1.5, -3.0, 2.6), (2.0, 0, 0), (2.0, 2.0), 60.0, (1.0, 0.72, 0.44))
    cs.area(col, (5.0, 4.0, 3.0), (3.0, 0, 0), (2.0, 2.0), 80.0, (0.44, 0.64, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((-1.15, 0.06, 0.36), (-0.35, 0.10, 0.62), u), "aim": cs.mix((0.55, 0.0, 0.0), (1.9, 0.0, 0.0), u), "lens": 30, "focus": cs.mix((-0.2, 0, 0), (0.9, 0, 0), u), "fstop": 5.6}

    cs.fly(scene, frames, fps, cam, 0.002)
    return {"exposure": 0.95, "samples": 16}


def _hill(x: Any) -> Any:
    x = np.asarray(x, dtype=float)
    return 7.0 * np.exp(-(((x - 120) / 52) ** 2)) - 3.0 * np.exp(-(((x - 46) / 24) ** 2))


def _sway(x: Any) -> Any:
    x = np.asarray(x, dtype=float)
    return 7.0 * np.sin(x / 34.0) * np.clip(x / 60, 0, 1)


def _world(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A road at night, now. The line of eyes runs over the hill and goes on as stars."""
    night_sky(scene, 0.040, glow=0.42)
    tar = cs.scanned("tar", "asphalt_02", 3.0, tint=(0.50, 0.52, 0.56), rough=(0.2, 0.7))
    turf = cs.scanned("turf", "leafy_grass", 3.0, tint=(0.42, 0.50, 0.34))

    def ground(x: Any, y: Any) -> Any:
        off = np.abs(np.asarray(y) - _sway(x))
        return _hill(x) - 0.03 + 0.10 * np.clip(off - 4.2, 0, 60) * (0.5 + 0.5 * np.sin(np.asarray(x) / 19 + np.asarray(y) / 23)) - 0.25 * np.exp(-(((off - 5.2) / 0.8) ** 2))

    cs.polar_ground(col, "fields", ground, turf, centre=(0, 0), near=0.2, far=420.0, rings=190, spokes=260)
    xs = np.concatenate([np.arange(-12, 60, 0.6), np.arange(60, 210, 1.5)])
    ys, zs = _sway(xs), _hill(xs)
    paint = _mat("line", (0.80, 0.80, 0.76), 0.6)
    for lo, hi, z, mat in ((-3.7, 3.7, 0.0, tar), (-3.55, -3.43, 0.006, paint), (3.43, 3.55, 0.006, paint)):
        n = len(xs)
        v = [(float(x), float(y) + lo, float(h) + z) for x, y, h in zip(xs, ys, zs, strict=True)] + [(float(x), float(y) + hi, float(h) + z) for x, y, h in zip(xs, ys, zs, strict=True)]
        mesh = bpy.data.meshes.new("road")
        mesh.from_pydata(v, [], [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)])
        mesh.materials.append(mat)
        col.objects.link(bpy.data.objects.new("road", mesh))
    at = [4.5 * k for k in range(44)]
    beads = _row(col, [(x, float(_sway(x)), float(_hill(x)) + 0.004, math.degrees(math.atan(float(_sway(x + 0.5) - _sway(x - 0.5))))) for x in at])
    speed = 15.0
    data = bpy.data.lights.new("beam", "SPOT")
    data.energy, data.color, data.spot_size, data.spot_blend = 2600.0, (1.0, 0.92, 0.76), math.radians(84), 1.0
    lamp = bpy.data.objects.new("beam", data)
    col.objects.link(lamp)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        x = -4.0 + speed * t
        y, h = float(_sway(x)), float(_hill(x))
        ahead = x + 24
        return {"pos": (x, y - 0.75 + 0.35 * u, h + 0.62 + 1.5 * u), "aim": (ahead, float(_sway(ahead)) * 0.95, float(_hill(ahead)) + 0.5 + 0.9 * u), "lens": 31, "focus": 14.0, "fstop": 8.0}

    for f in range(1, frames + 1):
        t = (f - 1) / fps
        k = cam(t)
        lamp.location = Vector(k["pos"]) + Vector((0.5, 0, -0.2))
        x = k["pos"][0]
        lamp.rotation_euler = Vector((20, float(_sway(x + 20)) - k["pos"][1], float(_hill(x + 20)) - k["pos"][2])).to_track_quat("-Z", "Y").to_euler()
        lamp.keyframe_insert("location", frame=f)
        lamp.keyframe_insert("rotation_euler", frame=f)
        if f % 2:
            for o in beads:
                far = o.location.x - x
                o.color = (min(30.0, 3.0 + 0.16 * max(0.0, far) ** 1.25) * (far > 0) * float(np.clip((150 - far) / 60, 0.25, 1)), 0, 0, 1)
                o.keyframe_insert("color", frame=f)
                big = 1.0 + max(0.0, far) * 0.055  # a far one is a point of light, not smaller than a pixel
                o.scale = (big,) * 3
                o.keyframe_insert("scale", frame=f)
    def seen(t: float, p: Vector) -> bool:  # or is there a hill in the way
        eye = Vector(cam(t)["pos"])
        return all(eye.lerp(p, u).z > float(_hill(eye.lerp(p, u).x)) - 0.02 for u in np.linspace(0.05, 0.97, 24))

    def lit(o: Any) -> Callable[[float], float]:
        return lambda t: 0.85 * float(np.clip((o.location.x - cam(t)["pos"][0] - 1.0) / 5.0, 0, 1)) * seen(t, o.location + Vector((0, 0, 0.03)))

    for o in beads:  # and the glow round each one
        _flare(col, frames, fps, [_still(Vector((o.location.x - 0.06, o.location.y, o.location.z + 0.03)))], cam, lit(o), 0.0105, (1.0, 0.80, 0.42), steady=True)

    def ahead_of_us(side: float) -> Callable[[float], Vector]:
        def lamp_at(t: float) -> Vector:
            x = 46.0 + 19.0 * t
            return Vector((x, float(_sway(x)) - 1.9 + side, float(_hill(x)) + 0.75))

        return lamp_at

    _flare(col, frames, fps, [ahead_of_us(k) for k in (-0.62, 0.62)], cam, lambda t: 1.7 * seen(t, ahead_of_us(0.0)(t)), 0.013, (1.0, 0.05, 0.03), steady=True)  # somebody going home
    fill = cs.area(col, (0, 0, 0), (1, 0, -1), (3.0, 1.0), 16.0, (1.0, 0.93, 0.80))
    for f in range(1, frames + 1, 4):
        x = cam((f - 1) / fps)["pos"][0]
        fill.location = (x + 1.0, float(_sway(x)), float(_hill(x)) + 2.2)
        fill.rotation_euler = Vector((0.45, 0, -1)).to_track_quat("-Z", "Y").to_euler()
        fill.keyframe_insert("location", frame=f)
    cs.fly(scene, frames, fps, cam, 0.004)
    return {"exposure": 1.05, "samples": 16}


def _name(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """One in front, one behind: four lights. Two of them blink."""
    _bench(scene, col)
    stud = Stud(col, (0.30, 0.070, 0.0))
    far = [(-2.2 - 2.4 * k, 0.10, 0.0, 0.0) for k in range(9)]
    for o in _row(col, far):
        o.color = (5.0, 0, 0, 1)
    cat = Cat(col)
    cat.root.location, cat.root.rotation_euler = (-0.38, -0.085, 0.0), (0, 0, math.radians(6))
    pull = 0.30 * seconds
    see, wink = CUES.get("but", 0.56 * seconds), CUES.get("eyes", 0.74 * seconds)
    cat.act(frames, fps, lambda t: {"shine": 2.6, "turn": 2 + 5 * math.sin(0.8 * t), "tilt": 7 * cs.smooth((t - see) / 0.5)}, blinks=(see, wink + 0.34))
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        stud.light(f, 2.6 + 0.1 * math.sin(8 * t))
        stud.press(f, min(1.0, 1.4 * max(0.0, 1 - abs(t - wink) / 0.16)))
    cs.area(col, (1.2, -0.7, 0.6), (-0.3, 0, 0.15), (0.3, 0.3), 7.0, WARM)
    cs.area(col, (-1.3, 0.7, 0.9), (-0.3, -0.05, 0.2), (0.5, 0.5), 13.0, (0.45, 0.66, 1.0))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.92, 0.000, 0.085), (0.84, 0.000, 0.105), u), "aim": cs.mix((-0.1, 0.0, 0.110), (-0.1, 0.0, 0.130), u), "lens": 38, "focus": cs.mix((0.36, 0.07, 0.02), (-0.28, -0.08, 0.25), cs.smooth((t - pull) / 0.7)), "fstop": 5.0}

    spots = [lambda t, h=h: Vector((0.362, 0.070 + h * 0.0225, 0.0165)) for h in (1, -1)]
    _flare(col, frames, fps, spots, cam, lambda t: 0.22 * (1 - min(1.0, 1.4 * max(0.0, 1 - abs(t - wink) / 0.16))), 0.040, (1.0, 0.72, 0.34))
    cs.fly(scene, frames, fps, cam, 0.0006)
    return {"exposure": 0.95, "samples": 20}


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "eyes": _eyes, "hook": _hook, "blink": _blink, "doris": _doris_view, "rails": _rails, "fog": _foggy, "lights": _lights, "cat": _cat_view, "brink": _brink, "stud": _stud_view, "roll": _roll, "rain": _rain,
    "blackout": _blackout, "orders": _orders, "world": _world, "name": _name,
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown cat's-eye view {view!r}: {sorted(VIEWS)}")
    fluff.SPEECH.clear()
    fluff.SPEECH.update(spec.get("speech") or {})
    CUES.clear()
    CUES.update(spec.get("cues") or {})
    out = VIEWS[view](scene, cs.collection(scene, "catseye"), frames / fps, fps, frames)
    return {"samples": 16, "own_camera": True, "raytrace": False, **{k: v for k, v in out.items() if k in ("exposure", "samples", "motion_blur", "volumes", "raytrace")}}


BUILDERS = {"catseye": _build}


def views() -> list[str]:
    return sorted(VIEWS)

