"""A Japanese mountain pass at dusk (bpy): worn asphalt, a concrete retaining wall, a bank of forest above it and treetops
below the guard rail. It dresses the road ``vehicles.build_mountain_road`` lays, so the drift plan needs no changes.

Trees are a few meshes shared by a thousand objects: a dense forest costs little memory on a 4 GB card. When the scanned plants are
installed (``scripts/bake_foliage.py``) the forest is made of those. Trees never stand between a camera and the cars.
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

import bmesh
import bpy

from forge_blender_runtime import forest
from forge_blender_runtime import vehicle_motion as vm
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import hex_to_linear
from forge_blender_runtime.vehicles import _buckets, _ribbon, terrain_height

UPHILL = 1  # the wall and the forest bank stand on the road's left; the guard rail and the drop are on its right
WALL_BASE = 1.9   # metres beyond the road edge
WALL_HEIGHT = 3.2
BANK_REACH = 26.0


def _node_material(name: str, build) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    build(mat.node_tree, mat.node_tree.nodes.get("Principled BSDF"))
    return mat


def _mottled(nt, bsdf, dark: str, light: str, scale: float, *, rough: float = 0.8, bump: float = 0.25, coord: str = "Object") -> None:
    """Colour broken up by large and fine noise, and a bump from the fine one: nothing real is one flat colour."""
    tex = nt.nodes.new("ShaderNodeTexCoord")
    big = nt.nodes.new("ShaderNodeTexNoise")
    fine = nt.nodes.new("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = scale * 0.07
    big.inputs["Detail"].default_value = 4.0
    fine.inputs["Scale"].default_value = scale
    fine.inputs["Detail"].default_value = 8.0
    nt.links.new(tex.outputs[coord], big.inputs["Vector"])
    nt.links.new(tex.outputs[coord], fine.inputs["Vector"])
    mix = nt.nodes.new("ShaderNodeMath")
    mix.operation = "MULTIPLY"
    nt.links.new(big.outputs["Fac"], mix.inputs[0])
    nt.links.new(fine.outputs["Fac"], mix.inputs[1])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.12
    ramp.color_ramp.elements[0].color = hex_to_linear(dark)
    ramp.color_ramp.elements[1].position = 0.42
    ramp.color_ramp.elements[1].color = hex_to_linear(light)
    nt.links.new(mix.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    if bump:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.02
        nt.links.new(fine.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])


def _photo(name: str, folder: str, tile: float, *, tint: tuple[float, float, float] = (1.0, 1.0, 1.0), grime: float = 0.0) -> bpy.types.Material | None:
    """A real surface scan (Poly Haven, CC0), projected in world space so it never stretches along a curving road. None if the
    texture is not installed: the procedural look is still a good road."""
    base = Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library") / "textures" / folder
    if not (base / "diff.jpg").is_file():
        return None

    def build(nt, bsdf) -> None:
        tex = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (1 / tile, 1 / tile, 1 / tile)
        nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])

        def image(file: str, data: bool):
            node = nt.nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(str(base / file), check_existing=True)
            if data:
                node.image.colorspace_settings.name = "Non-Color"
            node.projection = "BOX"
            node.projection_blend = 0.2
            nt.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
            return node

        diff = image("diff.jpg", False)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(diff.outputs["Color"], mix.inputs["A"])
        mix.inputs["B"].default_value = (*tint, 1.0)
        if grime > 0:  # years of rain down the face: dark runs, longer than they are wide
            stretch = nt.nodes.new("ShaderNodeMapping")
            stretch.inputs["Scale"].default_value = (0.9, 0.9, 0.09)
            nt.links.new(tex.outputs["Object"], stretch.inputs["Vector"])
            runs = nt.nodes.new("ShaderNodeTexNoise")
            runs.inputs["Scale"].default_value = 2.2
            runs.inputs["Detail"].default_value = 7.0
            nt.links.new(stretch.outputs["Vector"], runs.inputs["Vector"])
            span = nt.nodes.new("ShaderNodeMapRange")
            span.inputs["From Min"].default_value, span.inputs["From Max"].default_value = 0.34, 0.66
            span.inputs["To Min"].default_value, span.inputs["To Max"].default_value = 1.0 - grime, 1.0
            nt.links.new(runs.outputs["Fac"], span.inputs["Value"])
            dirty = nt.nodes.new("ShaderNodeMix")
            dirty.data_type = "RGBA"
            dirty.blend_type = "MULTIPLY"
            dirty.inputs["Factor"].default_value = 1.0
            nt.links.new(mix.outputs["Result"], dirty.inputs["A"])
            nt.links.new(span.outputs["Result"], dirty.inputs["B"])
            nt.links.new(dirty.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(image("rough.jpg", True).outputs["Color"], bsdf.inputs["Roughness"])
        normal = nt.nodes.new("ShaderNodeNormalMap")
        normal.inputs["Strength"].default_value = 1.3
        nt.links.new(image("nor_gl.jpg", True).outputs["Color"], normal.inputs["Color"])
        nt.links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])

    return _node_material(name, build)


def asphalt() -> bpy.types.Material:
    return _photo("touge_asphalt", "asphalt_track", 2.2, tint=(0.85, 0.85, 0.88), grime=0.42) or _node_material(
        "touge_asphalt", lambda nt, b: _mottled(nt, b, "#1C1D21", "#51535A", 26.0, rough=0.62, bump=0.5))


def _panels(pm: PartMesh, road: vm.Road, off0: float, off1: float, z0: float, z1: float, mat, step: float) -> None:
    """A wall of slabs along the road, each with its own angle: real retaining walls are built in sections."""
    s = 0.0
    while s + step < road.length:
        x, y, z, h, _ = road.at(s)
        x2, y2, z2, h2, _ = road.at(s + step)
        nx, ny, nx2, ny2 = -math.sin(h), math.cos(h), -math.sin(h2), math.cos(h2)
        before = set(pm.bm.verts)
        vs = [pm.bm.verts.new(p) for p in ((x + nx * off0, y + ny * off0, z + z0), (x2 + nx2 * off0, y2 + ny2 * off0, z2 + z0),
                                           (x2 + nx2 * off1, y2 + ny2 * off1, z2 + z1), (x + nx * off1, y + ny * off1, z + z1))]
        face = pm.bm.faces.new(vs)
        bmesh.ops.recalc_face_normals(pm.bm, faces=[face])
        pm._finish(before, mat, None, False)
        s += step


def _panels_at(pm: PartMesh, road: vm.Road, s0: float, s1: float, off0: float, off1: float, z0: float, z1: float, mat) -> None:
    x, y, z, h, _ = road.at(s0)
    x2, y2, z2, h2, _ = road.at(s1)
    nx, ny, nx2, ny2 = -math.sin(h), math.cos(h), -math.sin(h2), math.cos(h2)
    before = set(pm.bm.verts)
    vs = [pm.bm.verts.new(p) for p in ((x + nx * off0, y + ny * off0, z + z0), (x2 + nx2 * off0, y2 + ny2 * off0, z2 + z0),
                                       (x2 + nx2 * off1, y2 + ny2 * off1, z2 + z1), (x + nx * off1, y + ny * off1, z + z1))]
    face = pm.bm.faces.new(vs)
    bmesh.ops.recalc_face_normals(pm.bm, faces=[face])
    pm._finish(before, mat, None, False)


def _plant_forest(col, road: vm.Road, cedars, broads, floor, blocked, top: float, wall_off: float, half: float, rng: random.Random, seed: int) -> dict[str, int]:
    """Cedar up the bank, treetops rising from the valley below the rail, ferns and scrub along both edges. Nothing that would hit a camera or hide the cars is planted."""
    buckets = _buckets(road)
    seed_f = (seed % 97) * 0.37
    planted = {"touge_trees": 0, "touge_bushes": 0, "touge_kept_clear": 0}

    def plant(p: forest.Plant, loc, scale: float, shadow: bool) -> None:
        o = bpy.data.objects.new(p.name, p.mesh)
        col.objects.link(o)
        o.location = loc
        o.scale = (scale * rng.choice((1, -1)), scale, scale * rng.uniform(0.94, 1.12))
        o.rotation_euler = (rng.uniform(-0.025, 0.025), rng.uniform(-0.025, 0.025), rng.uniform(0, math.tau))
        o.visible_shadow = shadow

    def tree(px: float, py: float, ground: float, shadow: bool, leafy: float = 0.2) -> None:
        kind = rng.choice(broads) if broads and rng.random() < leafy else rng.choice(cedars)
        scale = rng.uniform(0.75, 1.2) * (1.15 if kind in broads else 1.0)
        if blocked(px, py, 1.7 + 0.08 * kind.tall, ground + kind.tall * scale):
            planted["touge_kept_clear"] += 1
            return
        plant(kind, (px, py, ground), scale, shadow)
        planted["touge_trees"] += 1

    s = 0.0
    while s < road.length:
        x, y, z, h, _ = road.at(s)
        nx, ny = -math.sin(h), math.cos(h)
        def bank_height(off: float) -> float:
            if off < top + 8:
                return WALL_HEIGHT + (off - top) / 8.0 * 4.5 - 0.2
            return WALL_HEIGHT + 4.5 + (off - top - 8.0) / (BANK_REACH - 8.0) * 12.5 - 0.2

        for _ in range(5):  # the bank above the wall
            off = top + rng.uniform(0.6, BANK_REACH)
            tree(x + nx * off, y + ny * off, z + bank_height(off), off < top + 7, 0.34)
        for _ in range(3):  # and what grows under them
            off = top + rng.uniform(0.1, BANK_REACH)
            if floor:
                plant(rng.choice(floor), (x + nx * off, y + ny * off, z + bank_height(off) + 0.1), rng.uniform(2.2, 4.0), False)
                planted["touge_bushes"] += 1
        for _ in range(3):  # the valley
            off = half + rng.uniform(6.0, 34.0)
            px, py = x - nx * off, y - ny * off
            ground, near_road = terrain_height(road, buckets, px, py, seed_f)
            if near_road > half + 4.5:  # on the inside of a bend this point could be over the road itself
                tree(px, py, ground, off < half + 14, 0.28)
        if int(s / 2.4) % 2 == 0:  # further down, in less detail: the canopy seen from above
            off = half + rng.uniform(34.0, 120.0)
            px, py = x - nx * off, y - ny * off
            ground, near_road = terrain_height(road, buckets, px, py, seed_f)
            if near_road > 30:
                tree(px, py, ground, False, 0.15)
        for _ in range(2):  # undergrowth
            side = rng.choice((1, -1))
            off = half + rng.uniform(2.05, 3.3) if side < 0 else top + rng.uniform(0.1, 3.0)
            px, py = x + side * nx * off, y + side * ny * off
            ground = z - 0.22 if side < 0 else z + WALL_HEIGHT + (off - top) / 8.0 * 4.5 - 0.05
            if floor and not blocked(px, py, 0.5):
                plant(rng.choice(floor), (px, py, ground), rng.uniform(1.3, 2.6), False)
                planted["touge_bushes"] += 1
        s += 2.4
    return planted


def _fir(s: float, trunk, leaf_a, leaf_b) -> bpy.types.Mesh:
    """A Japanese cedar: a tall trunk and tiers of drooping, pointed boughs. Boughs, not lumps: it is the jagged edge against
    the sky that says "conifer"."""
    pm = PartMesh()
    pm.cylinder(0.05 * s, 0.26 * s, 10.6 * s, trs((0, 0, 5.3 * s)), trunk, seg=7)
    pm.cylinder(0.55 * s, 0.02, 2.2 * s, trs((0, 0, 10.2 * s)), leaf_a, seg=7, smooth=False)  # the leader: a point, not a bare pole
    rng = random.Random(int(s * 1000))
    for i in range(13):
        z = (1.9 + i * 0.72) * s
        reach = (2.7 - i * 0.16) * s * rng.uniform(0.9, 1.1)
        for k in range(8):
            az = k * 45.0 + rng.uniform(-14, 14) + i * 17.0
            droop = rng.uniform(6, 20) - i * 0.6
            length = reach * rng.uniform(0.72, 1.05)
            ca, sa = math.cos(math.radians(az)), math.sin(math.radians(az))
            cd, sd = math.cos(math.radians(droop)), math.sin(math.radians(droop))
            pm.cylinder(0.5 * s * (1 - i * 0.035), 0.012, length,
                        trs((ca * cd * length / 2, sa * cd * length / 2, z - sd * length / 2), rot=(0, 90 + droop, az)),
                        leaf_a if (i + k) % 3 else leaf_b, seg=5, smooth=False)
    o = pm.to_object("tmp_tree", bpy.context.scene.collection)
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    return mesh


def _broadleaf(s: float, trunk, leaf_a, leaf_b) -> bpy.types.Mesh:
    """A crown of many small leaf clumps with gaps between them: a few big smooth lumps read as balloons, not as a tree."""
    pm = PartMesh()
    pm.cylinder(0.12 * s, 0.26 * s, 5.0 * s, trs((0, 0, 2.5 * s)), trunk, seg=7)
    rng = random.Random(int(s * 777))
    for k in range(70):
        a, u = rng.uniform(0, math.tau), rng.uniform(-0.25, 1.0)
        spread = 3.0 * s * math.sqrt(max(0.0, 1 - u * u)) * rng.uniform(0.55, 1.0)
        q = rng.uniform(0.34, 0.68) * s
        pm.superellipsoid((q, q * rng.uniform(0.8, 1.1), q * 0.72), 1.0,
                          trs((math.cos(a) * spread, math.sin(a) * spread, (5.6 + 2.5 * u) * s), rot=(rng.uniform(-30, 30), rng.uniform(-30, 30), rng.uniform(0, 360))),
                          leaf_a if k % 3 else leaf_b, cuts=1)
    for k in range(6):  # the boughs that hold it up
        a = k / 6 * math.tau
        pm.capsule((0, 0, 4.2 * s), (math.cos(a) * 2.0 * s, math.sin(a) * 2.0 * s, 6.0 * s), 0.07 * s, trunk)
    o = pm.to_object("tmp_tree", bpy.context.scene.collection)
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    return mesh


def _bush(s: float, leaf_a, leaf_b) -> bpy.types.Mesh:
    pm = PartMesh()
    rng = random.Random(int(s * 313))
    for k in range(26):
        a = rng.uniform(0, math.tau)
        r = 0.85 * s * math.sqrt(rng.random())
        q = rng.uniform(0.13, 0.3) * s
        pm.superellipsoid((q, q, q * 0.8), 1.0, trs((math.cos(a) * r, math.sin(a) * r, rng.uniform(0.1, 0.72) * s * (1 - r / (1.1 * s))),
                                                    rot=(rng.uniform(-30, 30), rng.uniform(-30, 30), rng.uniform(0, 360))), leaf_a if k % 2 else leaf_b, cuts=1)
    o = pm.to_object("tmp_bush", bpy.context.scene.collection)
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    return mesh


def dusk(scene: bpy.types.Scene, deep: float = 0.0) -> None:
    """The blue hour: dark enough for headlights to matter, light enough to see the forest. The night world, with a brighter
    sky and more of its light on the scene. *deep* (0-1) takes it towards full night, where a car with no lights nearly disappears."""
    keep = 1.0 - 0.72 * deep
    for node in scene.world.node_tree.nodes:
        if node.type == "VALTORGB":
            node.color_ramp.elements[0].color = hex_to_linear("#2F4C82")
            node.color_ramp.elements[1].color = hex_to_linear("#0A1538")
        if node.type == "BACKGROUND":
            node.inputs["Strength"].default_value = max(node.inputs["Strength"].default_value * 3.0, 0.9) * keep
            if not node.inputs["Color"].is_linked:  # the light on the scene is greyer than the sky: leaves stay green
                node.inputs["Color"].default_value = (*hex_to_linear("#8FA3B8")[:3], 1.0)
    for light in bpy.data.lights:  # same for the rig that travels with the car
        if light.name.startswith("car_key"):
            light.color = hex_to_linear("#D6E0F0")[:3]
        if light.name.startswith(("car_key", "car_rim", "sun")):
            light.energy *= keep


def _ridges(col: bpy.types.Collection, road: vm.Road, rng: random.Random) -> None:
    """Range after range fading into the sky, the way mountains look at dusk: rings of rough ridgeline, each paler than the one in front, hazier towards its foot."""
    xs, ys = (min(road.x) + max(road.x)) / 2, (min(road.y) + max(road.y)) / 2
    base = min(road.z) - 240.0
    mid = (min(road.z) + max(road.z)) / 2
    reach = max(max(road.x) - min(road.x), max(road.y) - min(road.y)) / 2
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int, int]] = []
    layers = ((reach + 520, 95, 60), (reach + 950, 165, 90), (reach + 1600, 245, 120), (reach + 2500, 330, 150))
    colour_index: list[int] = []
    for li, (radius, height, swing) in enumerate(layers):
        octaves = [(f, swing / (f ** 0.82) * rng.uniform(0.7, 1.2), rng.uniform(0, math.tau)) for f in (3, 7, 13, 29, 61, 127)]
        trees = [(f, (5.5 - li * 1.5) * rng.uniform(0.7, 1.2), rng.uniform(0, math.tau)) for f in (311, 701, 1303)]  # the fuzz of a tree line against the sky
        count = 2880
        start = len(verts)
        for i in range(count):
            a = i / count * math.tau
            top = mid + height + sum(w * math.sin(f * a + ph) for f, w, ph in octaves) + sum(w * math.sin(f * a + ph) for f, w, ph in trees)
            cx, sx = xs + math.cos(a) * radius, ys + math.sin(a) * radius
            verts += [(cx, sx, base), (cx, sx, top)]
        for i in range(count):
            j = (i + 1) % count
            faces.append((start + i * 2, start + j * 2, start + j * 2 + 1, start + i * 2 + 1))
            colour_index.append(li)
    mesh = bpy.data.meshes.new("ridges")
    mesh.from_pydata(verts, [], faces)
    tones = (("#04070F", "#121C33"), ("#070C1C", "#1B2846"), ("#0C1429", "#26355A"), ("#121C38", "#30436E"))
    for li, (top, foot) in enumerate(tones):
        mat = bpy.data.materials.new(f"ridge_{li}")
        mat.use_nodes = True
        nt = mat.node_tree
        out = nt.nodes.get("Material Output")
        emit = nt.nodes.new("ShaderNodeEmission")
        coord = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(coord.outputs["Object"], sep.inputs[0])
        span = nt.nodes.new("ShaderNodeMapRange")
        span.inputs["From Min"].default_value, span.inputs["From Max"].default_value = mid - 60.0, mid + layers[li][1]
        nt.links.new(sep.outputs["Z"], span.inputs["Value"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = hex_to_linear(foot)
        ramp.color_ramp.elements[1].color = hex_to_linear(top)
        nt.links.new(span.outputs["Result"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
        emit.inputs["Strength"].default_value = 1.0
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        mesh.materials.append(mat)
    for poly, li in zip(mesh.polygons, colour_index, strict=True):
        poly.material_index = li
    mesh.update()
    o = bpy.data.objects.new("ridges", mesh)
    o.visible_shadow = False
    col.objects.link(o)


def _rock_cut(pm: PartMesh, road: vm.Road, s0: float, s1: float, off: float, height: float, mat, rng: random.Random) -> None:
    """A face cut through the hill: rough, leaning back, and never the same twice."""
    rows = []
    n = int((s1 - s0) / 1.6)
    ribs = 7
    phase = rng.uniform(0, 50)
    before = set(pm.bm.verts)
    for i in range(n + 1):
        x, y, z, h, _ = road.at(s0 + i * (s1 - s0) / n)
        nx, ny = -math.sin(h), math.cos(h)
        row = []
        edge = 1.0 if 0 < i < n else 0.0
        for k in range(ribs):
            u = k / (ribs - 1)
            lump = edge * (math.sin(i * 0.61 + k * 1.3 + phase) * 0.28 + math.sin(i * 1.37 + k * 2.9) * 0.16 + rng.uniform(-0.12, 0.12)) * (0.4 if k == 0 else 1.0)
            d = off + u * 2.4 + lump
            row.append(pm.bm.verts.new((x + nx * d, y + ny * d, z + u * height * (1.0 + 0.1 * edge * math.sin(i * 0.23 + phase)))))
        rows.append(row)
    faces = []
    for a, b in zip(rows, rows[1:], strict=False):
        for k in range(ribs - 1):
            faces.append(pm.bm.faces.new((a[k], b[k], b[k + 1], a[k + 1])))
    bmesh.ops.recalc_face_normals(pm.bm, faces=faces)
    pm._finish(before, mat, None, True)


def _road_furniture(col: bpy.types.Collection, road: vm.Road, avoid, rng: random.Random) -> int:
    """The things that make it a real road at night: reflectors along the edges, chevron boards round the bends, and a curve mirror on the blind ones."""
    half = road.width / 2
    glow = bpy.data.materials.new("reflector")
    glow.use_nodes = True
    b = glow.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*hex_to_linear("#FFB347")[:3], 1.0)
    b.inputs["Emission Color"].default_value = (*hex_to_linear("#FFB347")[:3], 1.0)
    b.inputs["Emission Strength"].default_value = 2.6
    white = bpy.data.materials.new("reflector_white")
    white.use_nodes = True
    b = white.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (0.9, 0.9, 0.9, 1.0)
    b.inputs["Emission Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    b.inputs["Emission Strength"].default_value = 1.6
    post = _node_material("post", lambda nt, bs: _mottled(nt, bs, "#A9ABA8", "#E8E8E2", 7.0, rough=0.6, bump=0.1))
    board = _node_material("board", lambda nt, bs: _mottled(nt, bs, "#0C0C0C", "#1A1A1A", 12.0, rough=0.6, bump=0.05))
    arrow = bpy.data.materials.new("chevron")
    arrow.use_nodes = True
    b = arrow.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*hex_to_linear("#F3C013")[:3], 1.0)
    b.inputs["Emission Color"].default_value = (*hex_to_linear("#F3C013")[:3], 1.0)
    b.inputs["Emission Strength"].default_value = 0.55
    orange = _node_material("mirror_pole", lambda nt, bs: _mottled(nt, bs, "#D2531A", "#F06A22", 9.0, rough=0.45, bump=0.1))
    chrome = bpy.data.materials.new("curve_mirror")
    chrome.use_nodes = True
    b = chrome.node_tree.nodes.get("Principled BSDF")
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = 0.08
    pm = PartMesh()
    count = 0
    s = 6.0
    while s < road.length - 6:
        x, y, z, h, _ = road.at(s)
        nx, ny = -math.sin(h), math.cos(h)
        for side, off in ((-1, half + 1.68), (1, half + 1.72)):  # on the rail, and at the foot of the wall
            px, py = x + side * nx * off, y + side * ny * off
            ang = math.degrees(h)
            pm.box((0.02, 0.09, 0.09), trs((px, py, z + (0.62 if side < 0 else 0.5)), rot=(0, 0, ang)), glow if side < 0 else white)
            count += 1
        s += 14.0
    for corner in road.corners:
        outside = -corner.direction  # the outside of the bend is where a driver is looking
        boards = max(3, int((corner.s1 - corner.s0) / 13.0))
        for k in range(boards):
            at = corner.s0 + (corner.s1 - corner.s0) * (k + 0.5) / boards
            x, y, z, h, _ = road.at(at)
            nx, ny = -math.sin(h), math.cos(h)
            off = half + (2.25 if outside < 0 else 1.3)
            px, py = x + outside * nx * off, y + outside * ny * off
            if avoid(px, py, 1.2):
                continue
            face = h + (math.pi / 2 if outside > 0 else -math.pi / 2) * 0.72 + math.pi  # turned to meet the car coming round
            deg = math.degrees(face)
            cx, cy = math.cos(face), math.sin(face)
            pm.cylinder(0.03, 0.03, 1.0, trs((px, py, z + 0.5)), post, seg=6)
            pm.box((0.015, 0.62, 0.8), trs((px, py, z + 1.25), rot=(0, 0, deg)), board)
            # the arrow points the way the road goes
            sign = corner.direction
            for lift in (-0.16, 0.16):
                before = set(pm.bm.verts)
                ux, uy = -math.sin(face) * sign, math.cos(face) * sign
                fx, fy = cx * 0.012, cy * 0.012
                pts = [(-0.21, -0.2), (-0.03, -0.2), (0.21, 0.0), (-0.03, 0.2), (-0.21, 0.2), (0.03, 0.0)]
                vs = [pm.bm.verts.new((px + fx + ux * a, py + fy + uy * a, z + 1.25 + lift * 1.0 + c * 0.7)) for a, c in pts]
                bm_face = pm.bm.faces.new(vs)
                bmesh.ops.recalc_face_normals(pm.bm, faces=[bm_face])
                pm._finish(before, arrow, None, False)
            count += 1
    for corner in road.corners[1::2]:  # a round mirror on the inside of a blind bend, on an orange pole
        at = corner.s0 + 0.2 * (corner.s1 - corner.s0)
        x, y, z, h, _ = road.at(at)
        nx, ny = -math.sin(h), math.cos(h)
        off = corner.direction * (half + (2.4 if corner.direction < 0 else 1.25))
        px, py = x + nx * off, y + ny * off
        if avoid(px, py, 1.6):
            continue
        pm.cylinder(0.045, 0.045, 3.2, trs((px, py, z + 1.6)), orange, seg=8)
        deg = math.degrees(h) + 180 + (-30 * corner.direction)
        pm.cylinder(0.43, 0.43, 0.05, trs((px, py, z + 3.25), rot=(0, 90, deg)), orange, seg=24)
        pm.cylinder(0.385, 0.385, 0.06, trs((px, py, z + 3.25), rot=(0, 90, deg)), chrome, seg=24)
        count += 1
    pm.to_object("road_furniture", col)
    return count


W_BEAM = ((0.0, 0.45), (0.06, 0.49), (0.06, 0.55), (0.0, 0.59), (0.06, 0.63), (0.06, 0.69), (0.0, 0.73))   # (towards the road, height): the folded steel of a real guard rail


def _guard_rail(col: bpy.types.Collection, road: vm.Road, side: int, off: float) -> None:
    """One continuous rail that follows the curve, on posts: a chain of straight boxes shows its joints on every bend."""
    paint = _node_material("touge_rail", lambda nt, b: _mottled(nt, b, "#B9BCBC", "#E9EAE6", 3.0, rough=0.42, bump=0.08))
    steel = _node_material("touge_post", lambda nt, b: _mottled(nt, b, "#6F7276", "#A2A5A8", 6.0, rough=0.5, bump=0.1))
    pm = PartMesh()
    rows = []
    n = int((road.length - 1) / 1.5)
    before = set(pm.bm.verts)
    for i in range(n + 1):
        x, y, z, h, _ = road.at(i * 1.5)
        nx, ny = -math.sin(h) * side, math.cos(h) * side
        rows.append([pm.bm.verts.new((x + nx * (off - t), y + ny * (off - t), z + hgt)) for t, hgt in W_BEAM])
    faces = []
    for a, b in zip(rows, rows[1:], strict=False):
        for k in range(len(W_BEAM) - 1):
            faces.append(pm.bm.faces.new((a[k], b[k], b[k + 1], a[k + 1])))
    bmesh.ops.recalc_face_normals(pm.bm, faces=faces)
    pm._finish(before, paint, None, False)
    at = 0.0
    while at < road.length - 1:
        x, y, z, h, _ = road.at(at)
        nx, ny = -math.sin(h) * side, math.cos(h) * side
        pm.cylinder(0.04, 0.04, 1.0, trs((x + nx * (off + 0.06), y + ny * (off + 0.06), z + 0.3)), steel, seg=6)
        at += 4.0
    pm.to_object("guard_rail", col)


def _sight_lines(plan: vm.VehiclePlan) -> tuple[list[tuple[float, float]], list[tuple[float, float, float, float, float]]]:
    """Camera paths and what they look at, every few frames: (x, y) points to stay away from, and the segments that must stay clear."""
    cams = getattr(plan, "cameras", None) or []
    points: list[tuple[float, float]] = []
    lines: list[tuple[float, float, float, float, float]] = []
    extras = getattr(plan, "rival_frames", None)
    for i in range(0, len(cams), 3):
        c = cams[i]
        points.append((c.pos[0], c.pos[1]))
        lines.append((c.pos[0], c.pos[1], c.target[0], c.target[1], c.pos[2]))
        for car in (plan.frames[i], extras[i] if extras else None):
            if car is not None:
                lines.append((c.pos[0], c.pos[1], car.pos[0], car.pos[1], c.pos[2]))
    return points, lines


def _clearances(plan: vm.VehiclePlan):
    """A test for "would anything here hit a camera or block its view of the cars". Spatially bucketed: thousands of plants meet thousands of sight lines."""
    points, lines = _sight_lines(plan)
    cell = 12.0
    grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
    for x0, y0, x1, y1, z in lines:
        steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / cell) + 1)
        for k in range(steps + 1):
            u = k / steps
            key = (int((x0 + (x1 - x0) * u) // cell), int((y0 + (y1 - y0) * u) // cell))
            grid.setdefault(key, []).append((x0, y0, x1, y1, z))
    near: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for x, y in points:
        near.setdefault((int(x // cell), int(y // cell)), []).append((x, y))

    def blocked(px: float, py: float, radius: float, top: float | None = None) -> bool:
        cx, cy = int(px // cell), int(py // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for qx, qy in near.get((cx + dx, cy + dy), ()):
                    if (qx - px) ** 2 + (qy - py) ** 2 < (radius + 1.2) ** 2:
                        return True
                for x0, y0, x1, y1, z in grid.get((cx + dx, cy + dy), ()):
                    vx, vy = x1 - x0, y1 - y0
                    lv = vx * vx + vy * vy
                    t = 0.0 if lv < 1e-9 else max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / lv))
                    if (x0 + vx * t - px) ** 2 + (y0 + vy * t - py) ** 2 < radius * radius and (top is None or top > z - 8.0):
                        return True
        return False

    return blocked


def dress(col: bpy.types.Collection, plan: vm.VehiclePlan, tod: str, seed: int) -> dict[str, int]:
    """Everything that turns a road on a hill into a pass. Returns counts for the job report."""
    road = plan.road
    half = road.width / 2
    rng = random.Random(f"touge:{seed}")
    road_obj = bpy.data.objects.get("road")
    if road_obj is not None and road_obj.data.materials:  # the carriageway (its first slot) gets worn asphalt
        road_obj.data.materials[0] = asphalt()
    rail = bpy.data.objects.get("guard_rail")
    if rail is not None:  # white paint on folded steel catches what light there is: it draws the line of the road
        bpy.data.objects.remove(rail, do_unlink=True)
        _guard_rail(col, road, -1, half + 1.7)

    night = tod in ("night", "evening")
    concrete = _photo("touge_concrete", "concrete_wall_004", 3.6, tint=(0.62, 0.62, 0.58), grime=0.72) or _node_material(
        "touge_concrete", lambda nt, b: _mottled(nt, b, "#4C4E4F", "#8F918D", 12.0, rough=0.9, bump=0.35))
    earth = _photo("touge_floor", "forest_leaves_04", 4.0, tint=(0.34, 0.42, 0.26), grime=0.5) or _node_material(
        "touge_bank", lambda nt, b: _mottled(nt, b, "#12301A", "#2F5A2C", 2.4, rough=1.0, bump=0.6))
    rock = _photo("touge_rock", "rock_face_03", 5.0, tint=(0.72, 0.72, 0.7)) or concrete
    hillside = bpy.data.objects.get("hillside")
    if hillside is not None:
        for i in range(len(hillside.data.materials)):
            hillside.data.materials[i] = earth
    mountains = bpy.data.objects.get("mountains")
    if mountains is not None:
        bpy.data.objects.remove(mountains, do_unlink=True)
    _ridges(col, road, rng)
    gutter = _node_material("touge_gutter", lambda nt, b: _mottled(nt, b, "#393A3B", "#6A6B69", 18.0, rough=0.9, bump=0.2))

    pm = PartMesh()
    _ribbon(pm, road, half, half + WALL_BASE, 0.01, gutter)
    wall_off = half + WALL_BASE
    # most of the wall is poured concrete; every so often the road was blasted through the rock instead
    cuts = []
    at = rng.uniform(40, 110)
    while at < road.length - 40:
        length = rng.uniform(28, 62)
        cuts.append((at, at + length))
        at += length + rng.uniform(70, 160)
    s_ = 0.0
    step = 6.0
    while s_ + step < road.length:
        if not any(a - step < s_ < b for a, b in cuts):
            _panels_at(pm, road, s_, s_ + step, wall_off, wall_off + 1.2, 0.0, WALL_HEIGHT, concrete)
        s_ += step
    for a, b in cuts:
        _rock_cut(pm, road, a, b, wall_off, WALL_HEIGHT + 2.8, rock, rng)
    pm.to_object("retaining_wall", col)
    # the road has been repaired, more than once
    patch = _photo("touge_patch", "asphalt_track", 2.6, tint=(0.62, 0.62, 0.66))
    if patch is not None:
        pp = PartMesh()
        for _ in range(int(road.length / 34)):
            at = rng.uniform(5, road.length - 30)
            width = rng.uniform(1.1, 2.6)
            left = rng.uniform(-half + 0.5, half - 0.5 - width)
            _ribbon(pp, road, left, left + width, 0.006, patch, step=1, s0=at, s1=at + rng.uniform(5, 22))
        pp.to_object("road_patches", col)

    blocked = _clearances(plan)
    info_furniture = _road_furniture(col, road, blocked, rng)

    bank = PartMesh()
    top = wall_off + 1.2
    _panels(bank, road, top, top + 8.0, WALL_HEIGHT, WALL_HEIGHT + 4.5, earth, 4.0)
    _panels(bank, road, top + 8.0, top + BANK_REACH, WALL_HEIGHT + 4.5, WALL_HEIGHT + 17.0, earth, 4.0)
    bank.to_object("forest_bank", col)

    cedars = forest.load_species("fir_tree_01", (0.8, 1.0, 0.72), keep=(0, 1))
    broads = forest.load_species("tree_small_02", (0.82, 1.0, 0.72))
    ferns = forest.load_species("fern_02", (0.8, 0.95, 0.7), planes=2)
    shrubs_ = forest.load_species("shrub_03", (0.85, 0.95, 0.7), planes=2)
    if cedars:
        counts = _plant_forest(col, road, cedars, broads, ferns + shrubs_, blocked, top, wall_off, half, rng, seed)
        return {**counts, "touge_furniture": info_furniture, "touge_dusk": int(night)}

    trunk = _node_material("touge_trunk", lambda nt, b: _mottled(nt, b, "#1C130D", "#4A3524", 9.0, rough=0.9, bump=0.5))
    leaf = [_node_material(f"touge_leaf_{i}", lambda nt, b, a=a, c=c: _mottled(nt, b, a, c, 7.0, rough=0.75, bump=0.7))
            for i, (a, c) in enumerate((("#123A1E", "#3E8A40"), ("#1A4A24", "#5CA648"), ("#10361D", "#357C40"), ("#265C2A", "#7AB84E")))]
    firs = [_fir(s, trunk, leaf[i % 4], leaf[(i + 2) % 4]) for i, s in enumerate((1.0, 1.25, 1.5))]
    broad = [_broadleaf(s, trunk, leaf[3 - i], leaf[1]) for i, s in enumerate((1.0, 1.3))]
    bushes = [_bush(s, leaf[i + 1], leaf[3]) for i, s in enumerate((0.9, 1.3))]

    def plant(mesh: bpy.types.Mesh, loc, scale: float, name: str, shadow: bool) -> None:
        o = bpy.data.objects.new(name, mesh)
        col.objects.link(o)
        o.location = loc
        o.scale = (scale, scale, scale * rng.uniform(0.92, 1.12))
        o.rotation_euler = (rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04), rng.uniform(0, math.tau))
        o.visible_shadow = shadow

    buckets = _buckets(road)
    seed_f = (seed % 97) * 0.37
    trees = shrubs = 0
    s = 0.0
    while s < road.length:
        x, y, z, h, _ = road.at(s)
        nx, ny = -math.sin(h), math.cos(h)
        # uphill: rows of trees on the bank, climbing away from the wall
        for _ in range(2):
            off = top + rng.uniform(1.0, BANK_REACH)
            rise = WALL_HEIGHT + (off - top) / BANK_REACH * 17.0 - 0.4
            mesh = rng.choice(firs * 3 + broad)  # a Japanese hillside is mostly cedar
            plant(mesh, (x + nx * off, y + ny * off, z + rise), rng.uniform(0.8, 1.2), "tree", off < top + 10)
            trees += 1
        # downhill: treetops beyond the rail, from far below the road
        for _ in range(2):
            off = half + rng.uniform(4.0, 30.0)
            px, py = x - nx * off, y - ny * off
            ground, _d = terrain_height(road, buckets, px, py, seed_f)
            if _d < half + 3.0:  # on the inside of a bend this point is over the road itself
                continue
            plant(rng.choice(firs + broad), (px, py, ground), rng.uniform(0.9, 1.3), "tree", off < 12)
            trees += 1
        # undergrowth along both edges
        if rng.random() < 0.8:
            side = rng.choice((1, -1))
            off = half + rng.uniform(2.1, 3.1) if side < 0 else wall_off + 1.5
            lift = 0.0 if side < 0 else WALL_HEIGHT
            plant(rng.choice(bushes), (x + side * nx * off, y + side * ny * off, z + lift - (0.25 if side < 0 else 0.0)),
                  rng.uniform(0.8, 1.4), "bush", False)
            shrubs += 1
        s += 2.6
    return {"touge_trees": trees, "touge_bushes": shrubs, "touge_dusk": int(night)}


__all__ = ["asphalt", "dress", "dusk"]
