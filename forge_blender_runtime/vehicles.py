"""Vehicle shots (bpy): a procedurally modelled car, a mountain road with terrain and trees, tyre smoke, skid marks,
lights and cameras, all placed from ``vehicle_motion``'s plan.

Nothing is downloaded and nothing carries a brand: the car is built from side-profile prisms and primitives (like the
characters), so it is free to use commercially, identical on every run and recoloured from the spec.

Car frame: +X forward, +Y left, Z up, origin on the ground midway between the axles.
"""

from __future__ import annotations

import math
import random

import bmesh
import bpy

from forge_blender_runtime import styles
from forge_blender_runtime import vehicle_motion as vm
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.build import PartMesh, new_collection, trs
from forge_blender_runtime.camera import SENSOR_MM
from forge_blender_runtime.colors import adjust, hex_to_linear
from forge_blender_runtime.environments import KEY, SUN, _world

# side profiles (x, z) of the lower body and of the glass cabin, per body type
BODIES = {
    "hatchback": {
        "width": 1.66,
        "lower": [(-2.05, 0.26), (-2.10, 0.60), (-1.98, 0.90), (-0.4, 0.93), (1.0, 0.92), (1.80, 0.78), (2.08, 0.60),
                  (2.10, 0.36), (1.95, 0.25)],
        "cabin": [(-1.78, 0.90), (-1.30, 1.32), (-0.30, 1.40), (0.55, 1.38), (1.05, 0.93)],
        "roof": (-1.28, 0.54, 1.40), "pillar_x": -0.32,
    },
    "coupe": {
        "width": 1.76,
        "lower": [(-2.15, 0.28), (-2.18, 0.58), (-1.95, 0.82), (-0.9, 0.88), (0.5, 0.90), (1.7, 0.66), (2.2, 0.50),
                  (2.22, 0.32), (2.0, 0.24)],
        "cabin": [(-1.55, 0.86), (-0.85, 1.20), (-0.10, 1.27), (0.45, 1.23), (0.98, 0.90)],
        "roof": (-0.85, 0.42, 1.27), "pillar_x": -0.15,
    },
    "sedan": {
        "width": 1.78,
        "lower": [(-2.2, 0.28), (-2.22, 0.62), (-2.05, 0.92), (-0.9, 0.95), (1.0, 0.95), (1.9, 0.82), (2.2, 0.62),
                  (2.22, 0.34), (2.0, 0.25)],
        "cabin": [(-1.45, 0.93), (-1.05, 1.38), (0.1, 1.43), (0.65, 1.39), (1.15, 0.96)],
        "roof": (-1.02, 0.62, 1.43), "pillar_x": -0.3,
    },
    "suv": {
        "width": 1.9,
        "lower": [(-2.1, 0.35), (-2.14, 0.70), (-2.05, 1.05), (1.1, 1.08), (1.9, 0.98), (2.15, 0.75), (2.16, 0.45),
                  (1.95, 0.32)],
        "cabin": [(-2.0, 1.05), (-1.95, 1.62), (0.3, 1.68), (0.85, 1.60), (1.2, 1.10)],
        "roof": (-1.95, 0.8, 1.68), "pillar_x": -0.5,
    },
}
SUN_BOOST = {"morning": 3.2, "day": 2.4, "evening": 4.0, "night": 14.0}
EXPOSURE = {"morning": 0.1, "day": -0.25, "evening": 0.55, "night": 0.9}
TOD_LIGHTS = {"morning": 0.0, "day": 0.0, "evening": 0.45, "night": 1.0}   # headlight strength


def _with_arches(lower: list[tuple[float, float]], r: float = 0.40, zc: float = 0.31) -> list[tuple[float, float]]:
    """The lower-body profile with a wheel arch notched over each axle (the profile runs rear -> front along the top,
    then returns along the bottom: front arch first, rear arch last)."""
    out = list(lower)
    floor = min(z for _, z in lower)
    for xa in (vm.WHEELBASE / 2, -vm.WHEELBASE / 2):
        out.append((xa + r, floor))
        out += [(xa + r * math.cos(math.radians(a)), zc + r * math.sin(math.radians(a))) for a in range(0, 181, 30)]
        out.append((xa - r, floor))
    return out


def _prism(pm: PartMesh, pts, half_w: float, mat, bevel: float = 0.0, y: float = 0.0, segments: int = 2) -> None:
    """Extrude a side profile (x, z) across the car's width (centred on *y*)."""
    before = set(pm.bm.verts)
    left = [pm.bm.verts.new((x, y + half_w, z)) for x, z in pts]
    right = [pm.bm.verts.new((x, y - half_w, z)) for x, z in pts]
    n = len(pts)
    faces = [pm.bm.faces.new(left), pm.bm.faces.new(right[::-1])]
    faces += [pm.bm.faces.new((left[i], left[(i + 1) % n], right[(i + 1) % n], right[i])) for i in range(n)]
    bmesh.ops.recalc_face_normals(pm.bm, faces=faces)
    if bevel > 0:
        verts = left + right
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(pm.bm, geom=verts + edges, offset=bevel, segments=segments, profile=0.5, affect="EDGES",
                        clamp_overlap=True)
    pm._finish(before, mat, None, bevel > 0)


def _shrink(poly: list[tuple[float, float]], d: float) -> list[tuple[float, float]]:
    """Move every vertex of a side profile *d* metres towards its centre (window openings inside the pillars)."""
    cx = sum(x for x, _ in poly) / len(poly)
    cz = sum(z for _, z in poly) / len(poly)
    out = []
    for x, z in poly:
        dx, dz = cx - x, cz - z
        n = math.hypot(dx, dz) or 1.0
        out.append((x + dx / n * d, z + dz / n * d))
    return out


def _slab(a: tuple[float, float], b: tuple[float, float], centre: tuple[float, float], trim: float = 0.07,
          t: float = 0.014) -> list[tuple[float, float]]:
    """A thin slab lying on the sloped edge a-b of the cabin (windscreen / rear window), pushed outwards."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dz) or 1.0
    ux, uz = dx / ln, dz / ln
    a2, b2 = (a[0] + ux * trim, a[1] + uz * trim), (b[0] - ux * trim, b[1] - uz * trim)
    nx, nz = uz, -ux
    mx, mz = (a2[0] + b2[0]) / 2 - centre[0], (a2[1] + b2[1]) / 2 - centre[1]
    if nx * mx + nz * mz < 0:
        nx, nz = -nx, -nz
    return [a2, b2, (b2[0] + nx * t, b2[1] + nz * t), (a2[0] + nx * t, a2[1] + nz * t)]


class CarRig:
    def __init__(self, root, front, rear, wheels, body) -> None:
        self.root, self.front, self.rear, self.wheels, self.body = root, front, rear, wheels, body


def _glow(style: str, color: str, strength: float) -> bpy.types.Material:
    mat = styles.material(style, "emit", color)
    return mat


def build_car(col: bpy.types.Collection, style: str, spec: dict, lit: float) -> CarRig:
    """The car: body + glass + trim as one mesh, four wheels (front ones on steering pivots), lights."""
    kind = BODIES.get(spec.get("body", "hatchback"), BODIES["hatchback"])
    color = spec.get("color", "#F2F2F0")
    stripe = spec.get("stripe") or ""
    m = lambda k, c: styles.material(style, k, c)  # noqa: E731
    paint, dark = m("glossy", color), m("plastic", "#17181B")
    glass = m("glossy", "#18232E")
    trim = m("plastic", "#2A2B2F")
    head = styles.material(style, "emit", "#FFF4DA" if lit > 0.05 else "#E9E4D4")
    tail = styles.material(style, "emit", "#FF2A1A")
    steel = m("metal", "#C9CDD3")
    half_w = kind["width"] / 2
    pm = PartMesh()
    # generous rounded shoulders: a profile pushed sideways with sharp edges is what read as "low-poly"
    _prism(pm, _with_arches(kind["lower"]), half_w, paint, bevel=0.1, segments=5)
    pm.box((max(p[0] for p in kind["lower"]) - min(p[0] for p in kind["lower"]) - 0.5, kind["width"] - 0.62, 0.42),
           trs((0, 0, 0.42)), dark, bevel=0.03)   # chassis between the arches, so the notches do not show daylight
    cab, cw = kind["cabin"], half_w - 0.10
    _prism(pm, cab, cw, paint, bevel=0.07, segments=4)                        # roof, pillars: the whole greenhouse is paint
    centre = (sum(x for x, _ in cab) / len(cab), sum(z for _, z in cab) / len(cab))
    for side in (1, -1):                                                      # side windows, inset from the pillars
        _prism(pm, _shrink(cab, 0.075), 0.006, glass, y=side * (cw + 0.002))
        pm.box((0.09, 0.012, kind["roof"][2] - 0.97), trs((kind["pillar_x"], side * (cw + 0.006),
                                                           (kind["roof"][2] + 0.97) / 2)), paint)   # B pillar
    _prism(pm, _slab(cab[-1], cab[-2], centre), cw - 0.07, glass)             # windscreen
    _prism(pm, _slab(cab[0], cab[1], centre), cw - 0.07, glass)               # rear window
    lo = kind["lower"]
    front_x, rear_x = max(p[0] for p in lo), min(p[0] for p in lo)
    for side in (1, -1):
        pm.box((0.05, 0.38, 0.13), trs((front_x - 0.02, side * (half_w - 0.34), 0.62)), head, bevel=0.015)
        pm.box((0.05, 0.42, 0.14), trs((rear_x + 0.02, side * (half_w - 0.34), 0.74)), tail, bevel=0.015)
        pm.box((0.12, 0.16, 0.10), trs((0.62, side * (half_w + 0.07), 1.0)), paint, bevel=0.02)   # mirror
        pm.box((1.2, 0.012, 0.012), trs((-0.2, side * (half_w + 0.004), 0.72)), dark)             # door line
    pm.box((0.06, kind["width"] * 0.55, 0.10), trs((front_x - 0.02, 0, 0.50)), dark, bevel=0.01)  # grille
    pm.box((0.30, kind["width"] + 0.02, 0.22), trs((front_x - 0.12, 0, 0.36)), trim, bevel=0.05)   # bumpers
    pm.box((0.28, kind["width"] + 0.02, 0.22), trs((rear_x + 0.12, 0, 0.38)), trim, bevel=0.05)
    pm.cylinder(0.04, 0.04, 0.22, trs((rear_x + 0.02, half_w - 0.35, 0.28), rot=(0, 90, 0)), steel, seg=12)  # exhaust
    plate = m("plastic", "#E8E8E0")
    pm.box((0.012, 0.36, 0.11), trs((front_x + 0.0, 0, 0.30)), plate)                              # blank number plates (no text)
    pm.box((0.012, 0.36, 0.11), trs((rear_x - 0.0, 0, 0.42)), plate)
    for side in (1, -1):
        pm.box((2.1, 0.05, 0.11), trs((0, side * (half_w + 0.012), 0.33)), dark, bevel=0.015)       # side skirts
        for ax in (vm.WHEELBASE / 2, -vm.WHEELBASE / 2):                                            # arch trim rings
            outer = [(ax + 0.46 * math.cos(math.radians(a)), 0.31 + 0.46 * math.sin(math.radians(a))) for a in range(0, 181, 15)]
            inner = [(ax + 0.40 * math.cos(math.radians(a)), 0.31 + 0.40 * math.sin(math.radians(a))) for a in range(180, -1, -15)]
            _prism(pm, outer + inner, 0.014, dark, y=side * (half_w + 0.004))
    for hx in (0.3, 0.55):                                                                         # bonnet vents
        pm.box((0.16, kind["width"] * 0.34, 0.012), trs((front_x - 0.9 + hx, 0, kind["lower"][-4][1] + 0.01)), dark)
    if stripe:
        sm = m("plastic", stripe)
        for side in (1, -1):
            pm.box((front_x - rear_x - 0.5, 0.012, 0.10), trs(((front_x + rear_x) / 2, side * (half_w + 0.006), 0.80)),
                   sm)
    if spec.get("spoiler", False):
        sp = m("plastic", adjust(color, light=0.5))
        pm.box((0.34, kind["width"] - 0.1, 0.035), trs((rear_x + 0.35, 0, kind["lower"][2][1] + 0.16), rot=(0, -6, 0)), sp,
               bevel=0.012)
        for side in (1, -1):
            pm.box((0.05, 0.04, 0.16), trs((rear_x + 0.45, side * (half_w - 0.35), kind["lower"][2][1] + 0.08)), sp)
    body = pm.to_object("car_body", col)
    wn = body.modifiers.new("weighted_normals", "WEIGHTED_NORMAL")  # flat panels shade flat, bevels catch the light
    wn.keep_sharp = True
    wn.mode = "FACE_AREA"
    root = bpy.data.objects.new("car_root", None)
    root.rotation_mode = "ZYX"
    col.objects.link(root)
    body.parent = root
    tyre, rim = m("rubber", "#121214"), m("metal", "#B9BEC6")
    wheels, pivots = {}, {}
    for name, (wx, wy) in {"fl": (vm.WHEELBASE / 2, half_w - 0.17), "fr": (vm.WHEELBASE / 2, -(half_w - 0.17)),
                           "rl": (-vm.WHEELBASE / 2, half_w - 0.17), "rr": (-vm.WHEELBASE / 2, -(half_w - 0.17))}.items():
        wp = PartMesh()
        wp.cylinder(vm.WHEEL_RADIUS - 0.035, vm.WHEEL_RADIUS - 0.035, 0.22, trs(rot=(90, 0, 0)), tyre, seg=40)
        for side in (1, -1):  # rounded tyre shoulders: a torus each side instead of a sharp cylinder rim
            wp.torus(vm.WHEEL_RADIUS - 0.045, 0.045, trs((0, side * 0.075, 0), rot=(90, 0, 0)), tyre, seg=40, ring=10)
        wp.cylinder(vm.WHEEL_RADIUS * 0.66, vm.WHEEL_RADIUS * 0.66, 0.235, trs(rot=(90, 0, 0)), rim, seg=20)
        for k in range(5):  # spokes: a dark star on the rim face
            a = k * 72
            wp.box((0.045, 0.012, vm.WHEEL_RADIUS * 1.15), trs((0, (0.12 if wy > 0 else -0.12), 0), rot=(0, a, 0)), dark)
        wheel = wp.to_object(f"wheel_{name}", col)
        wheel.rotation_mode = "XYZ"
        if name[0] == "f":
            pivot = bpy.data.objects.new(f"steer_{name}", None)
            col.objects.link(pivot)
            pivot.parent = root
            pivot.location = (wx, wy, vm.WHEEL_RADIUS)
            wheel.parent = pivot
            pivots[name] = pivot
        else:
            wheel.parent = root
            wheel.location = (wx, wy, vm.WHEEL_RADIUS)
        wheels[name] = wheel
    # headlights (spots) and tail glow follow the body
    for side in (1, -1):
        data = bpy.data.lights.new("headlight", "SPOT")
        data.energy = 2600 * lit + 1.0
        data.spot_size = math.radians(58)
        data.spot_blend = 0.7
        data.shadow_soft_size = 0.08
        data.color = hex_to_linear("#FFF1D6")[:3]
        lamp = bpy.data.objects.new("headlight", data)
        col.objects.link(lamp)
        lamp.parent = root
        lamp.location = (front_x - 0.05, side * (half_w - 0.34), 0.66)
        lamp.rotation_euler = (0, math.radians(-84), 0)
    glow = bpy.data.lights.new("tail_glow", "POINT")
    glow.energy = 18 + 40 * lit
    glow.color = hex_to_linear("#FF2A1A")[:3]
    lamp = bpy.data.objects.new("tail_glow", glow)
    col.objects.link(lamp)
    lamp.parent = root
    lamp.location = (rear_x - 0.4, 0, 0.7)
    return CarRig(root, pivots, {}, wheels, body)


def bake_car(rig: CarRig, frames: list[vm.CarFrame], baker: Baker, start_frame: int = 1) -> None:
    chassis = getattr(rig, "chassis", None)
    for i, f in enumerate(frames):
        fr = start_frame + i
        baker.vector(rig.root, "location", fr, (f.pos[0], f.pos[1], f.pos[2]))
        if chassis is not None and f.physical:  # the wheels stay on the road plane; the body rolls and dives over them
            baker.vector(rig.root, "rotation_euler", fr, (f.ground_roll, f.ground_pitch, f.yaw))
            baker.vector(chassis, "rotation_euler", fr, (f.body_roll, f.body_pitch, 0.0))
        else:
            baker.vector(rig.root, "rotation_euler", fr, (f.roll, f.pitch, f.yaw))
        for name in ("fl", "fr"):
            baker.add(rig.front[name], "rotation_euler", 2, fr, f.steer)
        for name, wheel in rig.wheels.items():
            baker.add(wheel, "rotation_euler", 1, fr, -(f.front_spin if name[0] == "f" else f.rear_spin))


# ── road, terrain, trees ───────────────────────────────


def _ribbon(pm: PartMesh, road: vm.Road, d0: float, d1: float, dz: float, mat, step: int = 2, s0: float = 0.0,
            s1: float | None = None) -> None:
    """A strip along the road between lateral offsets d0..d1 (left positive), *dz* above the road surface."""
    before = set(pm.bm.verts)
    s1 = road.length - 1 if s1 is None else s1
    rows = []
    n = int((s1 - s0) / (vm.ROAD_STEP * step))
    for i in range(n + 1):
        x, y, z, h, _ = road.at(s0 + i * vm.ROAD_STEP * step)
        nx, ny = -math.sin(h), math.cos(h)
        rows.append((pm.bm.verts.new((x + nx * d0, y + ny * d0, z + dz)),
                     pm.bm.verts.new((x + nx * d1, y + ny * d1, z + dz))))
    faces = [pm.bm.faces.new((a0, b0, b1, a1)) for (a0, b0), (a1, b1) in zip(rows, rows[1:], strict=False)]
    bmesh.ops.recalc_face_normals(pm.bm, faces=faces)
    pm._finish(before, mat, None, False)
    for f in faces:  # up-facing
        if f.normal.z < 0:
            f.normal_flip()


def terrain_height(road: vm.Road, buckets: dict, x: float, y: float, seed: float) -> tuple[float, float]:
    """(height, distance to the road) of the hillside at (x, y)."""
    cx, cy = int(x // 24), int(y // 24)
    best, bz = 1e9, 0.0
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            for (px, py, pz) in buckets.get((cx + dx, cy + dy), ()):
                d = (px - x) ** 2 + (py - y) ** 2
                if d < best:
                    best, bz = d, pz
    d = math.sqrt(best) if best < 1e8 else 120.0
    drop = 2.0 if d <= 8.5 else 2.0 + 0.5 * (d - 8.5) + 0.0035 * (d - 8.5) ** 2
    hills = (math.sin(x * 0.045 + seed) * math.cos(y * 0.038 + seed * 1.7) * 4.5 +
             math.sin(x * 0.11 + y * 0.09 + seed * 0.3) * 1.6) * min(1.0, max(0.0, (d - 9.0) / 40.0))
    return bz - drop + hills, d


def _buckets(road: vm.Road, stride: int = 4) -> dict:
    out: dict = {}
    for i in range(0, len(road.x), stride):
        out.setdefault((int(road.x[i] // 24), int(road.y[i] // 24)), []).append((road.x[i], road.y[i], road.z[i]))
    return out


def build_mountain_road(col: bpy.types.Collection, style: str, plan: vm.VehiclePlan, tod: str, seed: int,
                        rails: tuple[int, ...] = (1, -1), pines: int = 420) -> dict:
    road = plan.road
    m = lambda k, c: styles.material(style, k, c)  # noqa: E731
    dim = {"night": 0.45, "evening": 0.85}.get(tod, 1.0)
    rng = random.Random(f"scenery:{seed}")
    asphalt = m("stone", adjust("#3E4046", light=dim))
    gravel = m("stone", adjust("#8B8478", light=dim))
    white, yellow = m("plastic", adjust("#ECECE6", light=dim)), m("plastic", adjust("#E8B820", light=dim))
    pm = PartMesh()
    half = road.width / 2
    _ribbon(pm, road, -half, half, 0.0, asphalt, step=1)
    _ribbon(pm, road, half, half + 1.6, -0.02, gravel)
    _ribbon(pm, road, -half - 1.6, -half, -0.02, gravel)
    _ribbon(pm, road, half - 0.42, half - 0.27, 0.012, white, step=1)
    _ribbon(pm, road, -half + 0.27, -half + 0.42, 0.012, white, step=1)
    for k in range(int(road.length / 9)):  # dashed centre line, 3 m dashes every 9 m
        s0 = k * 9.0 + 1.0
        if s0 + 3.0 < road.length:
            _ribbon(pm, road, -0.07, 0.07, 0.012, yellow, step=1, s0=s0, s1=s0 + 3.0)
    pm.to_object("road", col)

    # guard rail on both outer edges, with posts
    rail, post = m("metal", adjust("#B5B9BF", light=dim)), m("metal", adjust("#6C6F75", light=dim))
    rp = PartMesh()
    for side in rails:
        off = side * (half + 1.7)
        step = 8
        pts = [road.at(s) for s in (i * vm.ROAD_STEP * step for i in range(int(road.length / (vm.ROAD_STEP * step)) - 1))]
        for (x, y, z, h, _), (x2, y2, z2, h2, _) in zip(pts, pts[1:], strict=False):
            nx, ny, nx2, ny2 = -math.sin(h), math.cos(h), -math.sin(h2), math.cos(h2)
            a = (x + nx * off, y + ny * off, z + 0.62)
            b = (x2 + nx2 * off, y2 + ny2 * off, z2 + 0.62)
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
            ln = math.dist(a, b)
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            rp.box((ln + 0.05, 0.05, 0.3), trs(mid, rot=(0, 0, ang)), rail)
            rp.cylinder(0.035, 0.035, 0.75, trs((a[0], a[1], z + 0.375)), post, seg=6)
    rp.to_object("guard_rail", col)

    # hillside: a height field around the road, coloured by distance (dirt near the road, grass beyond)
    buckets = _buckets(road)
    xs, ys = min(road.x) - 140, min(road.y) - 140
    xe, ye = max(road.x) + 140, max(road.y) + 140
    cell = 7.0
    nx_, ny_ = int((xe - xs) / cell), int((ye - ys) / cell)
    tp = PartMesh()
    grass = m("foliage", adjust("#4E8A44", light=dim * 0.95))
    dirt = m("stone", adjust("#7B6A52", light=dim))
    rock = m("stone", adjust("#7D7F85", light=dim))
    seed_f = (seed % 97) * 0.37
    grid: list[list] = []
    heights: dict = {}
    for j in range(ny_ + 1):
        row = []
        for i in range(nx_ + 1):
            x, y = xs + i * cell, ys + j * cell
            h, d = terrain_height(road, buckets, x, y, seed_f)
            heights[(i, j)] = (h, d)
            row.append(tp.bm.verts.new((x, y, h)))
        grid.append(row)
    for j in range(ny_):
        for i in range(nx_):
            h, d = heights[(i, j)]
            quad = tp.bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            quad.material_index = tp._slot(dirt if d < 14 else (rock if (i * 7 + j * 3) % 11 == 0 and d > 30 else grass))
            quad.smooth = True
    bmesh.ops.recalc_face_normals(tp.bm, faces=list(tp.bm.faces))
    for f in tp.bm.faces:
        if f.normal.z < 0:
            f.normal_flip()
    tp.to_object("hillside", col)

    # pines on the slopes, away from the carriageway
    trunk = m("wood", adjust("#5A4128", light=dim))
    needles = [m("foliage", adjust(c, light=dim)) for c in ("#2F6B3A", "#3B7A41", "#285C34")]
    treep = PartMesh()
    count = 0
    for _ in range(2600):
        if count >= pines:
            break
        x, y = rng.uniform(xs + 10, xe - 10), rng.uniform(ys + 10, ye - 10)
        h, d = terrain_height(road, buckets, x, y, seed_f)
        if d < 11.5 or d > 95 or rng.random() > 0.55:
            continue
        s = rng.uniform(0.8, 1.7)
        mat = needles[rng.randrange(3)]
        treep.cylinder(0.14 * s, 0.2 * s, 1.2 * s, trs((x, y, h + 0.6 * s)), trunk, seg=6)
        for r, z0, ht in ((1.5, 0.9, 1.7), (1.15, 1.9, 1.5), (0.8, 2.8, 1.3)):
            treep.cylinder(r * s, 0.0, ht * s, trs((x, y, h + (z0 + ht / 2) * s)), mat, seg=8, smooth=False)
        count += 1
    treep.to_object("pines", col)

    # distant mountains ring (hazier with distance)
    cx, cy = (xs + xe) / 2, (ys + ye) / 2
    mp = PartMesh()
    zmin = min(road.z)
    for k in range(34):
        ang = k / 34 * math.tau + rng.uniform(-0.08, 0.08)
        dist_ = rng.uniform(900, 1500)
        hgt = rng.uniform(70, 190)
        wid = rng.uniform(170, 300)
        haze = (dist_ - 900) / 600
        base = {"night": "#2A3A62", "evening": "#B58FA8", "morning": "#8CA3C4"}.get(tod, "#6F93C0")
        col_m = m("plastic", adjust(base, light=dim * (0.9 + 0.1 * haze), sat=1.0 - 0.35 * haze))
        mp.cylinder(wid, wid * 0.04, hgt, trs((cx + math.cos(ang) * dist_, cy + math.sin(ang) * dist_, zmin - 70 + hgt / 2),
                                              rot=(0, 0, rng.uniform(0, 60))), col_m, seg=7, smooth=False)
    mp.to_object("mountains", col)
    return {"trees": count, "hill_cells": nx_ * ny_}


# ── smoke, skid marks ──────────────────────────────────


def _noise_image() -> bpy.types.Image:
    """A small tiling picture of soft noise (no numpy in the shader, no noise nodes evaluated per layer of smoke)."""
    size = 128
    rng = random.Random("smoke-noise")
    img = bpy.data.images.new("smoke_noise", size, size, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    layers = []
    for cycles, weight in ((3, 0.5), (6, 0.27), (12, 0.15), (24, 0.08)):
        grid = [[rng.random() for _ in range(cycles)] for _ in range(cycles)]
        layers.append((cycles, weight, grid))
    pixels = [0.0] * (size * size * 4)

    def smooth(u: float) -> float:
        return u * u * (3 - 2 * u)

    for y in range(size):
        for x in range(size):
            v = 0.0
            for cycles, weight, grid in layers:
                fx, fy = x / size * cycles, y / size * cycles
                ix, iy = int(fx), int(fy)
                ux, uy = smooth(fx - ix), smooth(fy - iy)
                a = grid[iy % cycles][ix % cycles]
                b = grid[iy % cycles][(ix + 1) % cycles]
                c = grid[(iy + 1) % cycles][ix % cycles]
                d = grid[(iy + 1) % cycles][(ix + 1) % cycles]
                v += weight * (a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy)
            i = (y * size + x) * 4
            pixels[i:i + 4] = (v, v, v, 1.0)
    img.pixels.foreach_set(pixels)
    img.pack()
    return img


def build_smoke(col: bpy.types.Collection, style: str, plan: vm.VehiclePlan, fps: int, baker: Baker, tod: str) -> int:
    puffs = plan.puffs
    if not puffs:
        return 0
    mat = bpy.data.materials.new("tyre_smoke")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    info = nt.nodes.new("ShaderNodeObjectInfo")
    shade = {"night": 0.24, "evening": 0.8}.get(tod, 0.95)
    # a puff fades to nothing towards its edge: smoke has no outline, and a sphere with one reads as a glass plate
    facing = nt.nodes.new("ShaderNodeLayerWeight")
    facing.inputs["Blend"].default_value = 0.5
    centre = nt.nodes.new("ShaderNodeMath")
    centre.operation = "SUBTRACT"
    centre.inputs[0].default_value = 1.0
    nt.links.new(facing.outputs["Facing"], centre.inputs[1])
    soft = nt.nodes.new("ShaderNodeMath")
    soft.operation = "POWER"
    soft.inputs[1].default_value = 2.6
    nt.links.new(centre.outputs[0], soft.inputs[0])
    both = nt.nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    nt.links.new(info.outputs["Alpha"], both.inputs[0])
    nt.links.new(soft.outputs[0], both.inputs[1])
    # torn up by noise, different in every puff: a smooth ball of smoke reads as a balloon. A small picture of noise: this runs for every layer of smoke on every pixel
    coord = nt.nodes.new("ShaderNodeTexCoord")
    shift = nt.nodes.new("ShaderNodeVectorMath")
    shift.operation = "ADD"
    nt.links.new(coord.outputs["Object"], shift.inputs[0])
    nt.links.new(info.outputs["Random"], shift.inputs[1])
    tear = nt.nodes.new("ShaderNodeTexImage")
    tear.image = _noise_image()
    nt.links.new(shift.outputs["Vector"], tear.inputs["Vector"])
    wisps = nt.nodes.new("ShaderNodeMapRange")
    wisps.inputs["From Min"].default_value, wisps.inputs["From Max"].default_value = 0.3, 0.7
    nt.links.new(tear.outputs["Color"], wisps.inputs["Value"])
    torn = nt.nodes.new("ShaderNodeMath")
    torn.operation = "MULTIPLY"
    nt.links.new(both.outputs[0], torn.inputs[0])
    nt.links.new(wisps.outputs["Result"], torn.inputs[1])
    # it thins out as it nears the lens: a camera inside a cloud sees haze, not a wall
    view = nt.nodes.new("ShaderNodeCameraData")
    near = nt.nodes.new("ShaderNodeMapRange")
    near.inputs["From Min"].default_value, near.inputs["From Max"].default_value = 1.2, 6.0
    nt.links.new(view.outputs["View Distance"], near.inputs["Value"])
    faded = nt.nodes.new("ShaderNodeMath")
    faded.operation = "MULTIPLY"
    nt.links.new(torn.outputs[0], faded.inputs[0])
    nt.links.new(near.outputs["Result"], faded.inputs[1])
    # lit, but with none of a full surface's cost
    matte = nt.nodes.new("ShaderNodeBsdfDiffuse")
    matte.inputs["Color"].default_value = (shade, shade, shade * 1.02, 1.0)
    clear = nt.nodes.new("ShaderNodeBsdfTransparent")
    mixed = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(faded.outputs[0], mixed.inputs[0])
    nt.links.new(clear.outputs[0], mixed.inputs[1])
    nt.links.new(matte.outputs[0], mixed.inputs[2])
    nt.links.new(mixed.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    nt.nodes.remove(bsdf)
    for attr, value in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND"), ("use_backface_culling", False)):
        if hasattr(mat, attr):
            try:
                setattr(mat, attr, value)
            except (TypeError, AttributeError):
                pass
    mesh = bpy.data.meshes.new("puff")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.5)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    for v in mesh.polygons:
        v.use_smooth = True
    for i, p in enumerate(puffs):
        obj = bpy.data.objects.new(f"puff_{i}", mesh)
        col.objects.link(obj)
        f0 = 1 + plan.film_time(p.start) * fps                 # a puff lives in car time; slow motion stretches it
        f1 = 1 + plan.film_time(p.start + p.life) * fps
        fm = 1 + plan.film_time(p.start + 0.35 * p.life) * fps
        end = tuple(o + v * p.life * 0.8 for o, v in zip(p.origin, p.velocity, strict=True))
        mid = tuple(o + v * p.life * 0.35 for o, v in zip(p.origin, p.velocity, strict=True))
        baker.vector(obj, "scale", f0 - 1, (0.0, 0.0, 0.0))
        for f, size, alpha, pos in ((f0, p.size0, p.alpha, p.origin), (fm, (p.size0 + p.size1) / 2,
                                                                       p.alpha * 0.8, mid), (f1, p.size1, 0.0, end)):
            baker.vector(obj, "scale", f, (size, size, size * 0.8))
            baker.vector(obj, "location", f, pos)
            baker.add(obj, "color", 3, f, alpha)
        baker.add(obj, "color", 3, f0 - 1, 0.0)
        baker.vector(obj, "location", f0 - 1, p.origin)
        baker.vector(obj, "scale", f1 + 1, (0.0, 0.0, 0.0))
        baker.vector(obj, "location", f1 + 1, end)
        baker.add(obj, "color", 3, f1 + 1, 0.0)
        obj.color = (1, 1, 1, 0)
        # a puff that is not on screen costs nothing: with hundreds of them, most of a frame's time is spent drawing what is not there
        for frame, hidden in ((1, True), (f0 - 1, False), (f1 + 1, True)):
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=frame)
    return len(puffs)


def build_skid_marks(col: bpy.types.Collection, style: str, marks: list, fps: int, tod: str) -> int:
    if not marks:
        return 0
    mat = styles.material(style, "rubber", adjust("#16161A", light={"night": 0.8}.get(tod, 1.0)))
    chunk = 4
    count = 0
    for k in range(0, len(marks), chunk):
        pm = PartMesh()
        group = marks[k:k + chunk]
        for _, a_l, b_l, a_r, b_r in group:
            for a, b in ((a_l, b_l), (a_r, b_r)):
                dx, dy = b[0] - a[0], b[1] - a[1]
                ln = math.hypot(dx, dy) or 1e-6
                nx, ny = -dy / ln * 0.12, dx / ln * 0.12
                before = set(pm.bm.verts)
                vs = [pm.bm.verts.new((a[0] + nx, a[1] + ny, a[2])), pm.bm.verts.new((a[0] - nx, a[1] - ny, a[2])),
                      pm.bm.verts.new((b[0] - nx, b[1] - ny, b[2])), pm.bm.verts.new((b[0] + nx, b[1] + ny, b[2]))]
                f = pm.bm.faces.new(vs)
                f.normal_update()
                if f.normal.z < 0:
                    f.normal_flip()
                pm._finish(before, mat, None, False)
        obj = pm.to_object(f"skid_{k}", col)
        reveal = 1 + group[0][0]
        obj.hide_render = True
        obj.keyframe_insert("hide_render", frame=1)
        obj.hide_render = False
        obj.keyframe_insert("hide_render", frame=reveal)
        count += 1
    return count


# ── lights and cameras ────────────────────────────────


def build_lights(col: bpy.types.Collection, scene: bpy.types.Scene, frames: list[vm.CarFrame], baker: Baker, tod: str,
                 style: str) -> None:
    strength, elevation, color = SUN[tod]
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy = strength * SUN_BOOST[tod]
    sun.color = hex_to_linear(color)[:3]
    sun.angle = math.radians(2.0)
    obj = bpy.data.objects.new("sun", sun)
    obj.rotation_euler = (math.radians(90 - elevation), 0.0, math.radians(-55))
    col.objects.link(obj)
    # a soft key and a rim light that travel with the car, so it is lit the same wherever the road turns
    rig = bpy.data.objects.new("light_rig", None)
    col.objects.link(rig)
    kc, kp = KEY[tod]
    for name, loc, power, size, c in (("car_key", (-5.0, 7.0, 6.0), kp * 6.0, 6.0, kc),
                                      ("car_rim", (6.0, -6.0, 3.5), kp * 2.0, 3.0, "#BFD4FF" if tod != "evening" else "#FFC48A")):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power
        data.size = size
        data.color = hex_to_linear(c)[:3]
        lamp = bpy.data.objects.new(name, data)
        col.objects.link(lamp)
        lamp.parent = rig
        lamp.location = loc
        track = lamp.constraints.new("TRACK_TO")
        track.target = rig
        track.track_axis = "TRACK_NEGATIVE_Z"
        track.up_axis = "UP_Y"
    for i, f in enumerate(frames):
        baker.vector(rig, "location", 1 + i, (f.pos[0], f.pos[1], f.pos[2] + 0.6))


def build_cameras(col: bpy.types.Collection, scene: bpy.types.Scene, plan: vm.VehiclePlan, fps: int, baker: Baker,
                  style: str, focus_car: bpy.types.Object) -> list[str]:
    """One camera per cut (so motion blur never smears across a cut), switched with timeline markers."""
    runs, start = [], 0
    for i in range(1, len(plan.rigs) + 1):
        if i == len(plan.rigs) or plan.rigs[i] != plan.rigs[start]:
            runs.append((start, i - 1))
            start = i
    names = []
    for k, (a, b) in enumerate(runs):
        data = bpy.data.cameras.new(f"cam_{k}")
        data.lens = plan.cameras[a].lens
        data.sensor_width = SENSOR_MM
        data.clip_start, data.clip_end = 0.1, 4000.0
        cam = bpy.data.objects.new(f"cam_{k}", data)
        target = bpy.data.objects.new(f"cam_{k}_target", None)
        col.objects.link(cam)
        col.objects.link(target)
        track = cam.constraints.new("TRACK_TO")
        track.target = target
        track.track_axis = "TRACK_NEGATIVE_Z"
        track.up_axis = "UP_Y"
        if style == "pixar_like":
            data.dof.use_dof = True
            data.dof.focus_object = focus_car
            data.dof.aperture_fstop = 5.6 if plan.rigs[a] != "roadside" else 4.0
        for i in range(a, b + 1):
            key = plan.cameras[i]
            baker.vector(cam, "location", 1 + i, key.pos)
            baker.vector(target, "location", 1 + i, key.target)
        marker = scene.timeline_markers.new(f"cut_{k}", frame=1 + a)
        marker.camera = cam
        names.append(plan.rigs[a])
        if k == 0:
            scene.camera = cam
    return names


GRADE = {   # (lift, gamma, gain) tints per time of day: a teal-and-orange film grade, stronger at dusk and night
    "morning": ((1.0, 1.0, 1.03), (1.0, 1.0, 1.0), (1.04, 1.0, 0.95)),
    "day": ((0.99, 1.0, 1.02), (1.0, 1.0, 1.0), (1.03, 1.0, 0.97)),
    "evening": ((0.92, 0.96, 1.05), (1.0, 0.98, 0.97), (1.08, 0.98, 0.90)),
    "night": ((0.97, 0.99, 1.05), (1.0, 1.0, 1.0), (1.06, 1.0, 1.04)),
}
BLOOM = {"morning": (1.0, 0.5), "day": (1.2, 0.35), "evening": (0.75, 0.45), "night": (0.85, 0.6)}  # (threshold, strength)


def build_compositor(scene: bpy.types.Scene, tod: str, quality: str, *, grade_values: tuple | None = None, streaks: bool = False) -> bool:
    """Film look in the compositor: bloom on lights and bright smoke, a colour grade, a touch of lens dispersion.
    Best effort: a Blender build without this node API simply renders without it (returns False)."""
    try:
        ng = bpy.data.node_groups.new("film_look", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        glare = ng.nodes.new("CompositorNodeGlare")
        glare.inputs["Type"].default_value = "Bloom"
        glare.inputs["Threshold"].default_value, glare.inputs["Strength"].default_value = BLOOM[tod]
        glare.inputs["Smoothness"].default_value = 0.6
        glare.inputs["Size"].default_value = 0.7
        grade = ng.nodes.new("CompositorNodeColorBalance")
        grade.inputs["Type"].default_value = "Lift/Gamma/Gain"
        lift, gamma, gain = grade_values or GRADE[tod]
        for name, rgb in (("Lift", lift), ("Gamma", gamma), ("Gain", gain)):
            sock = [i for i in grade.inputs if i.name == name and i.type == "RGBA"][0]
            sock.default_value = (*rgb, 1.0)
        lens = ng.nodes.new("CompositorNodeLensdist")
        lens.inputs["Distortion"].default_value = 0.012
        lens.inputs["Fit"].default_value = True
        lens.inputs["Dispersion"].default_value = 0.014 if quality != "preview" else 0.0
        out = ng.nodes.new("NodeGroupOutput")
        ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
        into_grade = glare.outputs["Image"]
        if streaks:  # the long horizontal flare a headlight throws across a film lens
            flare = ng.nodes.new("CompositorNodeGlare")
            flare.inputs["Type"].default_value = "Streaks"
            flare.inputs["Threshold"].default_value = 8.0
            flare.inputs["Strength"].default_value = 0.16
            flare.inputs["Streaks"].default_value = 2
            flare.inputs["Streaks Angle"].default_value = 0.0
            flare.inputs["Iterations"].default_value = 4
            flare.inputs["Fade"].default_value = 0.86
            ng.links.new(glare.outputs["Image"], flare.inputs["Image"])
            into_grade = flare.outputs["Image"]
        ng.links.new(into_grade, grade.inputs["Image"])
        ng.links.new(grade.outputs["Image"], lens.inputs["Image"])
        ng.links.new(lens.outputs["Image"], out.inputs["Image"])
        scene.compositing_node_group = ng
        return True
    except Exception:
        return False


AMBIENT = {"morning": 2.0, "day": 1.5, "evening": 2.2, "night": 4.5}   # x the interior-tuned sky-light strength


def _lift_ambient(scene: bpy.types.Scene, factor: float) -> None:
    """The shared world lights interiors; an open road under a big sky needs more of it."""
    nt = scene.world.node_tree
    for link in nt.links:
        if link.to_node.type == "MIX_SHADER" and link.to_socket == link.to_node.inputs[1]:
            node = link.from_node
            node.inputs["Strength"].default_value *= factor


def render_settings(scene: bpy.types.Scene, quality: str, tod: str = "day") -> None:
    scene.view_settings.exposure = EXPOSURE[tod]
    scene.render.use_motion_blur = quality != "preview"
    if hasattr(scene.render, "motion_blur_shutter"):
        scene.render.motion_blur_shutter = 0.5
    if hasattr(scene.eevee, "motion_blur_max"):
        scene.eevee.motion_blur_max = 48


def build_vehicle_scene(scene: bpy.types.Scene, spec: dict, style: str, hdri: str | None, fps: int, quality: str) -> tuple[
        vm.VehiclePlan, dict]:
    if spec.get("duel"):
        from forge_blender_runtime.duel_scene import build_duel_scene

        return build_duel_scene(scene, spec, style, hdri, fps, quality)
    tod = spec.get("time_of_day", "evening")
    plan = vm.plan_shot(vm.DriftSpec(duration=spec["duration_s"], fps=fps, mode=spec.get("mode", "drift"),
                                     speed=spec.get("speed"), drift_angle_deg=spec.get("drift_angle_deg", 34.0),
                                     corners=spec.get("corners", 2), hairpin=spec.get("hairpin", False),
                                     seed=spec.get("seed", 0), slowmo=spec.get("slowmo", True), physics=spec.get("physics", False)),
                        camera=spec.get("camera", "cinematic"))
    set_col, car_col, fx_col, cam_col = (new_collection(n) for n in ("scenery", "car", "effects", "cameras"))
    _world(scene, tod, hdri, False, style)
    _lift_ambient(scene, AMBIENT[tod])
    lit = TOD_LIGHTS[tod]
    location = spec.get("location") or "mountain"
    if location == "mountain":
        info = build_mountain_road(set_col, style, plan, tod, spec.get("seed", 0))
    elif location == "touge":
        from forge_blender_runtime import touge

        info = build_mountain_road(set_col, style, plan, tod, spec.get("seed", 0), rails=(-1,), pines=0)
        info.update(touge.dress(set_col, plan, tod, spec.get("seed", 0)))
    else:
        from forge_blender_runtime.locations import build_location

        info = build_location(set_col, style, plan, tod, spec.get("seed", 0), location)
    baker = Baker()
    if spec.get("car_model_path"):
        from forge_blender_runtime.carimport import build_imported_car

        car = build_imported_car(car_col, spec, lit, CarRig)
    else:
        car = build_car(car_col, style, spec, lit)
    bake_car(car, plan.frames, baker)
    info["puffs"] = build_smoke(fx_col, style, plan, fps, baker, tod)
    info["skid_marks"] = build_skid_marks(fx_col, style, plan.marks, fps, tod)
    build_lights(fx_col, scene, plan.frames, baker, tod, style)
    if location == "touge" and tod == "night":
        from forge_blender_runtime import touge

        touge.dusk(scene)  # after the lights exist: it cools the sky and keeps the light on the leaves neutral
    info["cameras"] = build_cameras(cam_col, scene, plan, fps, baker, style, car.root)
    baker.write()
    frames = len(plan.frames)
    scene.frame_start, scene.frame_end = 1, frames
    render_settings(scene, quality, tod)
    info["film_look"] = build_compositor(scene, tod, quality)
    info["frames"] = frames
    return plan, info
