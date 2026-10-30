"""Where a vehicle shot happens (bpy): the road's world, beyond the mountain pass of ``vehicles.build_mountain_road``.

Every location is the same planned road (``vehicle_motion``) dressed differently, described by data (``LOOKS``): the
ground's palette and relief, what grows or stands beside the road, and what fills the horizon. Adding a location is
adding a look, not a new scene builder.

* ``city``   — a downtown street at road level: sidewalks, towers with window grids, neon signs, street lamps.
* ``desert`` — sand and red rock, cacti and boulders, flat-topped mesas on the horizon.
* ``snow``   — a winter pass: white slopes, snow-capped pines, white peaks.
* ``coast``  — a ridge road above the sea: the low ground floods, palms on the verge.
"""

from __future__ import annotations

import math
import random

import bmesh
import bpy

from forge_blender_runtime import styles
from forge_blender_runtime import vehicle_motion as vm
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import adjust
from forge_blender_runtime.environments import _brick_windows, _point

LOCATIONS = ("mountain", "city", "desert", "snow", "coast")

LOOKS = {
    #           asphalt    verge      near ground  far ground  rock       relief  verge drop  horizon
    # The ground always stays below the asphalt (a ground mesh above the road buried the wheels: the car looked as if
    # it sank into the road); a city verge is a raised sidewalk instead (``curb``).
    "city": dict(asphalt="#3A3C42", verge="#9A968F", near="#55575C", far="#4A4C52", rock="#5E6066", relief=0.0,
                 drop=0.3, horizon="#5C6680", rail=False, curb=0.15),
    "desert": dict(asphalt="#4A4642", verge="#C9A06A", near="#C69A62", far="#D9B27C", rock="#A8623E", relief=0.55,
                   drop=0.6, horizon="#D08A5C", rail=False),
    "snow": dict(asphalt="#34373D", verge="#D5DDE6", near="#E4EAF1", far="#F2F5F9", rock="#7E8692", relief=1.0,
                 drop=2.0, horizon="#C9D6E8", rail=True),
    "coast": dict(asphalt="#3E4046", verge="#CDB894", near="#8A9A5B", far="#6E8E4E", rock="#9C8E7E", relief=1.25,
                  drop=2.0, horizon="#7FA0BE", rail=True),
}
NEON = ("#FF3D8B", "#22D3EE", "#A855F7", "#FFB020", "#34F5A0")


def _height(road: vm.Road, buckets: dict, x: float, y: float, seed: float, look: dict) -> tuple[float, float]:
    """(height, distance to the road) of the ground at (x, y) for a look (the mountain formula, scaled)."""
    cx, cy = int(x // 24), int(y // 24)
    best, bz = 1e9, 0.0
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            for (px, py, pz) in buckets.get((cx + dx, cy + dy), ()):
                d = (px - x) ** 2 + (py - y) ** 2
                if d < best:
                    best, bz = d, pz
    d = math.sqrt(best) if best < 1e8 else 120.0
    rel = look["relief"]
    drop = look["drop"] if d <= 8.5 else look["drop"] + rel * (0.5 * (d - 8.5) + 0.0035 * (d - 8.5) ** 2)
    hills = (math.sin(x * 0.045 + seed) * math.cos(y * 0.038 + seed * 1.7) * 4.5 +
             math.sin(x * 0.11 + y * 0.09 + seed * 0.3) * 1.6) * min(1.0, max(0.0, (d - 9.0) / 40.0)) * rel
    return bz - drop + hills, d


def _road(col, m, road: vm.Road, look: dict, dim: float) -> None:
    from forge_blender_runtime.vehicles import _ribbon

    pm = PartMesh()
    half = road.width / 2
    asphalt = m("stone", adjust(look["asphalt"], light=dim))
    verge = m("stone", adjust(look["verge"], light=dim))
    white, yellow = m("plastic", adjust("#ECECE6", light=dim)), m("plastic", adjust("#E8B820", light=dim))
    _ribbon(pm, road, -half, half, 0.0, asphalt, step=1)
    lift = look.get("curb", -0.02)  # a city verge is a raised sidewalk
    _ribbon(pm, road, half, half + 3.4, lift, verge)
    _ribbon(pm, road, -half - 3.4, -half, lift, verge)
    if lift > 0:  # the kerb faces, so the raised sidewalk does not float
        for d in (half, half + 3.4, -half, -half - 3.4):
            _wall(pm, road, d, lift, -look["drop"], verge)
    _ribbon(pm, road, half - 0.42, half - 0.27, 0.012, white, step=1)
    _ribbon(pm, road, -half + 0.27, -half + 0.42, 0.012, white, step=1)
    for k in range(int(road.length / 9)):
        s0 = k * 9.0 + 1.0
        if s0 + 3.0 < road.length:
            _ribbon(pm, road, -0.07, 0.07, 0.012, yellow, step=1, s0=s0, s1=s0 + 3.0)
    pm.to_object("road", col)


def _wall(pm: PartMesh, road: vm.Road, d: float, top: float, bottom: float, mat, step: int = 2) -> None:
    """A vertical strip along the road at lateral offset *d*, from *top* down to *bottom* (relative to the road)."""
    before = set(pm.bm.verts)
    rows = []
    for i in range(int((road.length - 1) / (vm.ROAD_STEP * step)) + 1):
        x, y, z, h, _ = road.at(i * vm.ROAD_STEP * step)
        px, py = x - math.sin(h) * d, y + math.cos(h) * d
        rows.append((pm.bm.verts.new((px, py, z + top)), pm.bm.verts.new((px, py, z + bottom))))
    for (a0, b0), (a1, b1) in zip(rows, rows[1:], strict=False):
        pm.bm.faces.new((a0, b0, b1, a1))
    pm._finish(before, mat, None, False)


def _ground(col, m, road: vm.Road, buckets: dict, look: dict, seed_f: float, dim: float) -> tuple:
    xs, ys = min(road.x) - 140, min(road.y) - 140
    xe, ye = max(road.x) + 140, max(road.y) + 140
    cell = 7.0
    nx_, ny_ = int((xe - xs) / cell), int((ye - ys) / cell)
    tp = PartMesh()
    near, far, rock = (m("stone" if k != "far" else "foliage", adjust(look[k], light=dim)) for k in ("near", "far", "rock"))
    grid, heights = [], {}
    for j in range(ny_ + 1):
        row = []
        for i in range(nx_ + 1):
            x, y = xs + i * cell, ys + j * cell
            h, d = _height(road, buckets, x, y, seed_f, look)
            heights[(i, j)] = (h, d)
            row.append(tp.bm.verts.new((x, y, h)))
        grid.append(row)
    for j in range(ny_):
        for i in range(nx_):
            _h, d = heights[(i, j)]
            quad = tp.bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            quad.material_index = tp._slot(near if d < 16 else (rock if (i * 7 + j * 3) % 9 == 0 and d > 28 else far))
            quad.smooth = True
    bmesh.ops.recalc_face_normals(tp.bm, faces=list(tp.bm.faces))
    for f in tp.bm.faces:
        if f.normal.z < 0:
            f.normal_flip()
    tp.to_object("ground", col)
    return xs, ys, xe, ye


def _scatter(rng, road, buckets, look, seed_f, box, near_d, far_d, count, keep=0.55):
    xs, ys, xe, ye = box
    out = []
    for _ in range(count * 6):
        if len(out) >= count:
            break
        x, y = rng.uniform(xs + 10, xe - 10), rng.uniform(ys + 10, ye - 10)
        h, d = _height(road, buckets, x, y, seed_f, look)
        if d < near_d or d > far_d or rng.random() > keep:
            continue
        out.append((x, y, h, d))
    return out


def _horizon(col, m, road: vm.Road, box, rng, look: dict, dim: float, kind: str) -> None:
    xs, ys, xe, ye = box
    cx, cy = (xs + xe) / 2, (ys + ye) / 2
    zmin = min(road.z)
    mp = PartMesh()
    for k in range(30):
        ang = k / 30 * math.tau + rng.uniform(-0.08, 0.08)
        dist_ = rng.uniform(900, 1500)
        haze = (dist_ - 900) / 600
        mat = m("plastic", adjust(look["horizon"], light=dim * (0.9 + 0.1 * haze), sat=1.0 - 0.35 * haze))
        x, y = cx + math.cos(ang) * dist_, cy + math.sin(ang) * dist_
        if kind == "mesa":  # flat tops, steep sides
            w, h = rng.uniform(80, 170), rng.uniform(110, 230)  # buttes: taller than wide, they read as rock
            mp.cylinder(w, w * 0.82, h, trs((x, y, zmin - 40 + h / 2), rot=(0, 0, rng.uniform(0, 60))), mat, seg=6,
                        smooth=False)
        elif kind == "skyline":
            w, h = rng.uniform(40, 90), rng.uniform(80, 260)
            mp.box((w, w, h), trs((x, y, zmin - 10 + h / 2), rot=(0, 0, rng.uniform(0, 90))), mat)
        else:  # peaks
            w, h = rng.uniform(170, 300), rng.uniform(80, 210)
            mp.cylinder(w, w * 0.04, h, trs((x, y, zmin - 70 + h / 2), rot=(0, 0, rng.uniform(0, 60))), mat, seg=7,
                        smooth=False)
            if kind == "snowpeaks":
                cap = m("plastic", adjust("#F4F7FB", light=dim * (0.95 + 0.05 * haze)))
                # the top 36 % of the cone, a touch wider so it covers the rock (radius at 64 % height = 0.39 w)
                mp.cylinder(w * 0.39, w * 0.045, h * 0.36, trs((x, y, zmin - 70 + h * 0.82 + 0.5)), cap, seg=7,
                            smooth=False)
    mp.to_object("horizon", col)


def _pines(col, m, spots, rng, dim: float, snow: bool) -> int:
    trunk = m("wood", adjust("#5A4128", light=dim))
    needles = [m("foliage", adjust(c, light=dim)) for c in ("#2F6B3A", "#3B7A41", "#285C34")]
    white = m("plastic", adjust("#F2F6FA", light=dim))
    for b in range(0, len(spots), 60):
        tp = PartMesh()
        for x, y, h, _d in spots[b:b + 60]:
            s = rng.uniform(0.8, 1.7)
            tp.cylinder(0.14 * s, 0.2 * s, 1.2 * s, trs((x, y, h + 0.6 * s)), trunk, seg=6)
            for r, z0, ht in ((1.5, 0.9, 1.7), (1.15, 1.9, 1.5), (0.8, 2.8, 1.3)):
                tp.cylinder(r * s, 0.0, ht * s, trs((x, y, h + (z0 + ht / 2) * s)), needles[rng.randrange(3)], seg=8,
                            smooth=False)
                if snow:  # a white cap on each tier
                    tp.cylinder(r * s * 0.62, 0.0, ht * s * 0.55, trs((x, y, h + (z0 + ht * 0.72) * s + 0.04)), white,
                                seg=8, smooth=False)
        tp.to_object("trees", col)
    return len(spots)


def _limb(pm: PartMesh, p0, p1, r: float, mat) -> None:
    """A low-poly rounded limb (8-sided): hundreds of these stay cheap, unlike PartMesh.capsule's smooth spheres."""
    from forge_blender_runtime.build import align_z

    mtx, length = align_z(p0, p1)
    pm.cylinder(r, r, length, mtx, mat, seg=8)
    pm.sphere(r, trs(p1), mat, seg=8, rings=4)


# PartMesh tracks new vertices per primitive in O(mesh size): scatter in batches so a few hundred plants stay linear.
BATCH = 30


def _cacti(col, m, spots, rng, dim: float) -> int:
    green = m("foliage", adjust("#4F7A3A", light=dim))
    stone = m("stone", adjust("#9A6A4A", light=dim))
    for b in range(0, len(spots), BATCH):
        cp = PartMesh()
        for i, (x, y, h, _d) in enumerate(spots[b:b + BATCH], start=b):
            if i % 3 == 0:  # boulders between the cacti
                r = rng.uniform(0.8, 2.4)
                cp.sphere(r, trs((x, y, h + r * 0.3), scale=(1.0, rng.uniform(0.7, 1.2), rng.uniform(0.5, 0.8))),
                          stone, seg=7, rings=5, smooth=False)
                continue
            s = rng.uniform(0.8, 1.6)
            _limb(cp, (x, y, h), (x, y, h + 3.2 * s), 0.28 * s, green)
            for side in (1, -1):
                if rng.random() < 0.75:
                    zb = h + rng.uniform(1.2, 2.0) * s
                    ox = side * 0.75 * s
                    _limb(cp, (x, y, zb), (x + ox, y, zb), 0.2 * s, green)
                    _limb(cp, (x + ox, y, zb), (x + ox, y, zb + rng.uniform(0.7, 1.3) * s), 0.2 * s, green)
        cp.to_object("cacti", col)
    return len(spots)


def _palms(col, m, spots, rng, dim: float) -> int:
    trunk = m("wood", adjust("#8A6A48", light=dim))
    leaf = m("foliage", adjust("#3E8A3A", light=dim))
    for b in range(0, len(spots), BATCH):
        pp = PartMesh()
        for x, y, h, _d in spots[b:b + BATCH]:
            s = rng.uniform(0.9, 1.4)
            lean = rng.uniform(-0.8, 0.8)
            top = (x + lean, y + lean * 0.4, h + 6.5 * s)
            _limb(pp, (x, y, h), top, 0.2 * s, trunk)
            for k in range(7):
                a = k / 7 * math.tau + rng.uniform(-0.2, 0.2)
                pp.box((3.0 * s, 0.55 * s, 0.05), trs((top[0] + math.cos(a) * 1.3 * s, top[1] + math.sin(a) * 1.3 * s,
                                                        top[2] - 0.35 * s), rot=(0, 18, math.degrees(a))), leaf)
        pp.to_object("palms", col)
    return len(spots)


def _sea(col, road: vm.Road, box, dim: float) -> None:
    xs, ys, xe, ye = box
    mat = bpy.data.materials.new("sea")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    from forge_blender_runtime.colors import hex_to_linear

    bsdf.inputs["Base Color"].default_value = hex_to_linear(adjust("#1F6E95", light=dim))
    bsdf.inputs["Roughness"].default_value = 0.08
    mat.diffuse_color = hex_to_linear("#1F6E95")
    pm = PartMesh()
    level = min(road.z) - 3.5  # floods everything from ~12 m beyond the verge: the road runs along a ridge
    pm.box((xe - xs + 4000, ye - ys + 4000, 0.2), trs(((xs + xe) / 2, (ys + ye) / 2, level)), mat)
    pm.to_object("sea", col)


def _city(col, m, road: vm.Road, rng, tod: str, dim: float, style: str) -> dict:
    """Towers along both kerbs, neon on the facades facing the street, lamps every 22 m."""
    lit = tod in ("evening", "night")
    half = road.width / 2
    walls = ("#8C7B6B", "#6F7C8C", "#9B8B7A", "#5D6878", "#A39181", "#707A70")
    towers = signs = lamps = 0
    s = 4.0
    while s < road.length - 4:
        x, y, z, h, _ = road.at(s)
        nx, ny = -math.sin(h), math.cos(h)
        for side in (1, -1):
            w = rng.uniform(9, 16)
            d = rng.uniform(10, 16)
            ht = rng.uniform(14, 48)
            off = side * (half + 3.4 + 1.5 + d / 2)
            cxb, cyb = x + nx * off, y + ny * off
            mat = _brick_windows(style, walls[rng.randrange(len(walls))], lit)
            tp = PartMesh()
            tp.box((w, d, ht), trs((cxb, cyb, z - 0.2 + ht / 2), rot=(0, 0, math.degrees(h))), mat)
            tp.to_object("tower", col)
            towers += 1
            if rng.random() < 0.7:  # a neon sign on the facade facing the road
                face = side * (half + 3.4 + 1.5 - 0.15)
                sx, sy = x + nx * face, y + ny * face
                neon = m("emit", NEON[rng.randrange(len(NEON))])
                sp = PartMesh()
                vertical = rng.random() < 0.5
                size = (0.5, 0.25, rng.uniform(3, 6)) if vertical else (rng.uniform(3, 6), 0.25, 0.8)
                sp.box(size, trs((sx, sy, z + rng.uniform(4.5, 9)), rot=(0, 0, math.degrees(h))), neon)
                sp.to_object("neon", col)
                signs += 1
        s += rng.uniform(13, 19)
    pole = m("metal", adjust("#4A4D52", light=dim))
    head = m("emit", "#FFD9A0") if lit else m("plastic", "#E8E4D8")
    lp = PartMesh()
    s = 6.0
    while s < road.length - 2:
        x, y, z, h, _ = road.at(s)
        nx, ny = -math.sin(h), math.cos(h)
        for side in (1, -1):
            off = side * (half + 0.9)
            px, py = x + nx * off, y + ny * off
            lp.cylinder(0.08, 0.1, 6.0, trs((px, py, z + 3.0)), pole, seg=8)
            lp.box((0.9, 0.3, 0.12), trs((px - nx * side * 0.4, py - ny * side * 0.4, z + 6.0),
                                         rot=(0, 0, math.degrees(h))), head)
            if lit and lamps < 14:  # real light from the first lamps the camera sees, emissive heads beyond
                _point(f"lamp_{lamps}", (px - nx * side * 0.4, py - ny * side * 0.4, z + 5.6), "#FFD9A0", 900, col)
            lamps += 1
        s += 22.0
    lp.to_object("street_lamps", col)
    return {"towers": towers, "neon": signs, "lamps": lamps}


def build_location(col: bpy.types.Collection, style: str, plan: vm.VehiclePlan, tod: str, seed: int,
                   location: str) -> dict:
    from forge_blender_runtime.vehicles import _buckets

    look = LOOKS[location]
    road = plan.road
    m = lambda k, c: styles.material(style, k, c)  # noqa: E731
    dim = {"night": 0.45, "evening": 0.85}.get(tod, 1.0)
    rng = random.Random(f"{location}:{seed}")
    seed_f = (seed % 97) * 0.37
    buckets = _buckets(road)
    _road(col, m, road, look, dim)
    box = _ground(col, m, road, buckets, look, seed_f, dim)
    info: dict = {"location": location}
    if location == "city":
        info.update(_city(col, m, road, rng, tod, dim, style))
        _horizon(col, m, road, box, rng, look, dim, "skyline")
    elif location == "desert":
        info["cacti"] = _cacti(col, m, _scatter(rng, road, buckets, look, seed_f, box, 9.0, 90.0, 260), rng, dim)
        _horizon(col, m, road, box, rng, look, dim, "mesa")
    elif location == "snow":
        info["trees"] = _pines(col, m, _scatter(rng, road, buckets, look, seed_f, box, 11.5, 95.0, 420), rng, dim, True)
        _horizon(col, m, road, box, rng, look, dim, "snowpeaks")
    elif location == "coast":
        _sea(col, road, box, dim)
        spots = [p for p in _scatter(rng, road, buckets, look, seed_f, box, 9.5, 40.0, 160)
                 if p[2] > min(road.z) - 3.0]  # above the waterline
        info["palms"] = _palms(col, m, spots, rng, dim)
        _horizon(col, m, road, box, rng, look, dim, "peaks")
    if look["rail"]:
        _rail(col, m, road, dim)
    return info


def _rail(col, m, road: vm.Road, dim: float) -> None:
    rail, post = m("metal", adjust("#B5B9BF", light=dim)), m("metal", adjust("#6C6F75", light=dim))
    rp = PartMesh()
    half = road.width / 2
    for side in (1, -1):
        off = side * (half + 3.5)
        step = 8
        pts = [road.at(s) for s in (i * vm.ROAD_STEP * step for i in range(int(road.length / (vm.ROAD_STEP * step)) - 1))]
        for (x, y, z, h, _), (x2, y2, z2, h2, _) in zip(pts, pts[1:], strict=False):
            nx, ny, nx2, ny2 = -math.sin(h), math.cos(h), -math.sin(h2), math.cos(h2)
            a = (x + nx * off, y + ny * off, z + 0.62)
            b = (x2 + nx2 * off, y2 + ny2 * off, z2 + 0.62)
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
            rp.box((math.dist(a, b) + 0.05, 0.05, 0.3), trs(mid, rot=(0, 0, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))),
                   rail)
            rp.cylinder(0.035, 0.035, 0.75, trs((a[0], a[1], z + 0.375)), post, seg=6)
    rp.to_object("guard_rail", col)
