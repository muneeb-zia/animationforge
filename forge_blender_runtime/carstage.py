"""The stage real vehicles are filmed on (bpy): downloaded models with wheels that turn, scanned ground, real skies, dust.

A model lives in ``assets_library/models3d/<slug>/model.glb`` beside ``model.json`` (written by scripts/fetch_models3d.py
from config/models3d.json): its true scale, which way it faces, which parts are its wheels, what each part is made of.
In the scene every vehicle is the same: +X forward, +Y left, wheels on the ground, origin midway between the axles.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from mathutils import Matrix, Vector

Rgb = tuple[float, float, float]
Height = Callable[[float, float], float]

# base colour, metallic, roughness, coat, emission strength
PAINTS: dict[str, tuple[Rgb, float, float, float, float]] = {
    "aluminium": ((0.66, 0.67, 0.69), 0.85, 0.36, 0.0, 0.0),
    "zinc_wire": ((0.55, 0.57, 0.6), 0.9, 0.32, 0.0, 0.0),
    "titanium": ((0.42, 0.42, 0.43), 0.9, 0.42, 0.0, 0.0),
    "blanket": ((0.78, 0.76, 0.7), 0.0, 0.7, 0.0, 0.0),
    "gold_foil": ((0.95, 0.62, 0.2), 1.0, 0.24, 0.0, 0.0),
    "mirror": ((0.9, 0.92, 0.95), 1.0, 0.06, 0.0, 0.0),
    "fender": ((0.62, 0.13, 0.05), 0.0, 0.42, 0.3, 0.0),
    "dish_mesh": ((0.5, 0.3, 0.16), 0.55, 0.45, 0.0, 0.0),
    "webbing": ((0.62, 0.6, 0.54), 0.0, 0.85, 0.0, 0.0),
    "brass": ((0.88, 0.62, 0.24), 1.0, 0.2, 0.0, 0.0),
    "copper": ((0.85, 0.42, 0.24), 1.0, 0.24, 0.0, 0.0),
    "steel": ((0.5, 0.5, 0.52), 1.0, 0.3, 0.0, 0.0),
    "iron": ((0.16, 0.16, 0.17), 0.8, 0.45, 0.0, 0.0),
    "black_enamel": ((0.012, 0.012, 0.014), 0.0, 0.25, 0.8, 0.0),
    "green_enamel": ((0.016, 0.06, 0.032), 0.0, 0.28, 0.8, 0.0),
    "red_enamel": ((0.35, 0.02, 0.012), 0.0, 0.3, 0.7, 0.0),
    "leather": ((0.085, 0.035, 0.016), 0.0, 0.5, 0.15, 0.0),
    "belt": ((0.2, 0.1, 0.045), 0.0, 0.65, 0.0, 0.0),
    "rubber": ((0.025, 0.024, 0.023), 0.0, 0.75, 0.0, 0.0),
    "wood": ((0.2, 0.09, 0.035), 0.0, 0.45, 0.4, 0.0),
    "glass": ((0.75, 0.85, 0.85), 0.0, 0.05, 0.0, 0.0),
}


def library() -> Path:
    return Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")


def collection(scene: bpy.types.Scene, name: str) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


# ── materials ────────────────────────────────────────────


def paint(name: str, rgb: Rgb | None = None) -> bpy.types.Material:
    """One of ``PAINTS`` as a material, shared by everything that wears it."""
    key = f"paint_{name}" + ("" if rgb is None else "_" + "_".join(f"{c:.3f}" for c in rgb))
    if key in bpy.data.materials:
        return bpy.data.materials[key]
    base, metal, rough, coat, glow = PAINTS[name]
    base = rgb or base
    mat = bpy.data.materials.new(key)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*base, 1.0)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.06
    if glow:
        b.inputs["Emission Color"].default_value = (*base, 1.0)
        b.inputs["Emission Strength"].default_value = glow
    if name == "glass":
        b.inputs["Alpha"].default_value = 0.22
        mat.surface_render_method = "BLENDED"
    return mat


def foil(name: str = "gold_foil", scale: float = 62.0) -> bpy.types.Material:
    """Crinkled thermal foil: the same metal, dented by noise."""
    key = f"foil_{name}_{scale:g}"
    if key in bpy.data.materials:
        return bpy.data.materials[key]
    mat = paint(name).copy()
    mat.name = key
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, noise, bump = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeTexVoronoi"), nt.nodes.new("ShaderNodeBump")
    noise.inputs["Scale"].default_value = scale
    bump.inputs["Strength"].default_value = 0.7
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return mat


def _image(path: Path, colour: bool) -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    return img


def scanned(name: str, texture: str, tile_m: float, *, tint: Rgb = (1.0, 1.0, 1.0), rough: tuple[float, float] | None = None, bump: float = 1.0,
            second: tuple[str, float, float] | None = None, coat: float = 0.0, coords: str = "Object", patches: tuple[float, tuple[float, ...]] | None = None, upright: bool = False) -> bpy.types.Material:
    """A photo-scanned surface laid flat in metres; ``upright`` for walls, laid on whichever way each side faces. ``second``: another scan (texture, tile, how much) mixed in by noise, so a
    big field never shows its tiles. ``rough`` remaps the scan's roughness (a wet road is ``(0.05, 0.5)``). ``patches``:
    lighter and darker areas, ``(how strong, (sizes in metres))``: from far off a scan averages to one flat colour."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    new, link = nt.nodes.new, nt.links.new
    b = nt.nodes["Principled BSDF"]
    tc = new("ShaderNodeTexCoord")
    root = library() / "textures"

    def layer(tex: str, tile: float, turn: float) -> tuple[Any, Any, Any]:
        mp = new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / tile,) * 3
        mp.inputs["Rotation"].default_value = (0, 0, turn)
        link(tc.outputs[coords], mp.inputs["Vector"])
        outs = []
        for part, colour in (("diff", True), ("rough", False), ("nor_gl", False)):
            node = new("ShaderNodeTexImage")
            node.image = _image(next((root / tex).glob(f"{part}.*")), colour)
            if upright:
                node.projection, node.projection_blend = "BOX", 0.05
            link(mp.outputs[0], node.inputs["Vector"])
            outs.append(node.outputs["Color"])
        return tuple(outs)

    colour, roughness, normal = layer(texture, tile_m, 0.0)
    if second:
        c2, r2, n2 = layer(second[0], second[1], 0.7)
        noise, ramp = new("ShaderNodeTexNoise"), new("ShaderNodeValToRGB")
        noise.inputs["Scale"].default_value = 1.0 / (tile_m * 2.3)
        noise.inputs["Detail"].default_value = 5.0
        ramp.color_ramp.elements[0].position = max(0.0, 0.62 - 0.4 * second[2])
        ramp.color_ramp.elements[1].position = min(1.0, 0.82 - 0.4 * second[2])
        link(tc.outputs[coords], noise.inputs["Vector"])
        link(noise.outputs[0], ramp.inputs[0])
        mixed = []
        for one, two in ((colour, c2), (roughness, r2), (normal, n2)):
            m = new("ShaderNodeMix")
            m.data_type = "RGBA"
            link(ramp.outputs[0], m.inputs[0])
            link(one, m.inputs[6])
            link(two, m.inputs[7])
            mixed.append(m.outputs[2])
        colour, roughness, normal = mixed
    tinted = new("ShaderNodeMix")
    tinted.data_type, tinted.blend_type = "RGBA", "MULTIPLY"
    tinted.inputs[0].default_value = 1.0
    tinted.inputs[7].default_value = (*tint, 1.0)
    if patches:
        for size in patches[1]:
            blot, span, dim = new("ShaderNodeTexNoise"), new("ShaderNodeMapRange"), new("ShaderNodeVectorMath")
            blot.inputs["Scale"].default_value = 1.0 / size
            blot.inputs["Detail"].default_value = 6.0
            span.inputs["From Min"].default_value, span.inputs["From Max"].default_value = 0.3, 0.7
            span.inputs["To Min"].default_value, span.inputs["To Max"].default_value = 1.0 - patches[0], 1.0 + 0.5 * patches[0]
            dim.operation = "SCALE"
            link(tc.outputs[coords], blot.inputs["Vector"])
            link(blot.outputs[0], span.inputs["Value"])
            link(colour, dim.inputs[0])
            link(span.outputs[0], dim.inputs["Scale"])
            colour = dim.outputs[0]
    link(colour, tinted.inputs[6])
    link(tinted.outputs[2], b.inputs["Base Color"])
    if rough:
        remap = new("ShaderNodeMapRange")
        remap.inputs["To Min"].default_value, remap.inputs["To Max"].default_value = rough
        link(roughness, remap.inputs["Value"])
        link(remap.outputs[0], b.inputs["Roughness"])
    else:
        link(roughness, b.inputs["Roughness"])
    nm = new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = bump
    link(normal, nm.inputs["Color"])
    link(nm.outputs[0], b.inputs["Normal"])
    b.inputs["Coat Weight"].default_value = coat
    return mat


def glow(name: str, rgb: Rgb, strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0, 0, 0, 1)
    b.inputs["Emission Color"].default_value = (*rgb, 1.0)
    b.inputs["Emission Strength"].default_value = strength
    return mat


# ── vehicles ─────────────────────────────────────────────


@dataclass
class Wheel:
    holder: Any       # turns about its own Y as it rolls
    pivot: Any        # turns about Z to steer
    radius: float
    at: Vector        # where its hub is on the car
    front: bool


@dataclass
class Vehicle:
    root: Any         # where the vehicle is and which way it points
    body: Any         # rides on the wheels: rolls, dives, shakes
    parts: list[Any]
    wheels: list[Wheel] = field(default_factory=list)
    lo: Vector = field(default_factory=Vector)
    hi: Vector = field(default_factory=Vector)
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def length(self) -> float:
        return self.hi.x - self.lo.x


def _empty(col: bpy.types.Collection, name: str, parent: Any = None, at: Vector | None = None) -> bpy.types.Object:
    o = bpy.data.objects.new(name, None)
    o.rotation_mode = "XYZ"
    col.objects.link(o)
    if parent is not None:
        o.parent = parent
    if at is not None:
        o.location = at
    return o


def _bounds(objs: Sequence[bpy.types.Object]) -> tuple[Vector, Vector]:
    """Corners of some meshes in their own space, from the vertices: ``bound_box`` still holds the old box after a mesh is moved."""
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for o in objs:
        co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        if len(co):
            rows = co.reshape(-1, 3)
            lo, hi = np.minimum(lo, rows.min(axis=0)), np.maximum(hi, rows.max(axis=0))
    return Vector(lo.tolist()), Vector(hi.tolist())


def _straighten(parts: Sequence[bpy.types.Object], hub: Vector) -> Matrix:
    """Many models are parked with their front wheels turned. A wheel is thinnest along its axle: turn it until that is straight across."""
    pts = []
    for o in parts:
        co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        pts.append(co.reshape(-1, 3))
    if not pts:
        return Matrix.Identity(4)
    p = np.concatenate(pts)[:, :2] - np.array([hub.x, hub.y])
    p -= p.mean(axis=0)
    _, axes = np.linalg.eigh(p.T @ p)
    ax, ay = axes[:, 0]
    angle = math.atan2(ax, ay)  # from +Y to the axle
    angle = (angle + math.pi / 2) % math.pi - math.pi / 2
    return Matrix.Rotation(angle, 4, "Z") if 0.02 < abs(angle) < 0.8 else Matrix.Identity(4)


def load_vehicle(col: bpy.types.Collection, slug: str, colour: Rgb | None = None) -> Vehicle:
    """Import ``models3d/<slug>``, at its true size, facing +X, with every wheel on its own axle."""
    folder = library() / "models3d" / slug
    cfg = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(folder / "model.glb"))
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    drop = re.compile("|".join(cfg.get("drop", [])) or r"\b\B")
    turn = Matrix.Rotation(math.radians(float(cfg.get("turn", 0.0))), 4, "Z") @ Matrix.Scale(float(cfg.get("scale", 1.0)), 4)
    parts = []
    for o in new:
        if o.type != "MESH" or not o.data.vertices or drop.search(o.name):
            continue
        o.data = o.data.copy()
        o.data.transform(turn @ o.matrix_world)
        parts.append(o)
    keep = set(parts)
    for o in parts:
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)

    # wheels: parts that sit round a hub named in model.json
    hubs = [(Vector(h["at"]), float(h["radius"]), bool(h.get("front"))) for h in cfg.get("wheels", [])]
    floor = min((h.z - r for h, r, _ in hubs), default=_bounds(parts)[0].z)
    mid_x = (min(h.x for h, _, _ in hubs) + max(h.x for h, _, _ in hubs)) / 2 if hubs else sum(_bounds(parts)[i].x for i in (0, 1)) / 2
    shift = Vector((-mid_x, -float(cfg.get("aside", 0.0)), -floor))  # ``aside``: how far to the left of its own middle it was modelled
    for o in parts:
        o.data.transform(Matrix.Translation(shift))
    root = _empty(col, f"{slug}_root")
    body = _empty(col, f"{slug}_body", root)
    car = Vehicle(root, body, parts, config=cfg)
    owner: dict[Any, int] = {}
    for o in parts:
        lo, hi = _bounds([o])
        c, d = (lo + hi) / 2, hi - lo
        if min(d.x, d.z) < 0.55 * max(d.x, d.z) or d.y > 1.4 * max(d.x, d.z):
            continue  # a wheel's parts are round seen from the side
        for i, (at, radius, _) in enumerate(hubs):
            h = at + shift
            if abs(c.x - h.x) < 0.09 * radius + 0.012 and abs(c.z - h.z) < 0.09 * radius + 0.012 and abs(c.y - h.y) < radius * 0.7:
                owner[o] = i
    for i, (at, radius, front) in enumerate(hubs):
        h = at + shift
        pivot = _empty(col, f"{slug}_steer{i}", root, h)
        holder = _empty(col, f"{slug}_wheel{i}", pivot)
        mine = [p for p, k in owner.items() if k == i]
        straight = _straighten(mine, h)
        for o in mine:
            o.data.transform(straight @ Matrix.Translation(-h))
            o.parent = holder
        car.wheels.append(Wheel(holder, pivot, radius, h, front))
    for o in parts:
        if o not in owner:
            o.parent = body
    for rule, name in cfg.get("paint", {}).items():
        want = re.compile(rule)
        for o in parts:
            for slot in o.material_slots:
                label = f"{o.name}|{slot.material.name if slot.material else ''}"
                if want.search(label):
                    slot.material = foil(name[5:]) if name.startswith("foil:") else paint(name)
    for mat in {s.material for o in parts for s in o.material_slots if s.material}:
        b = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if mat.use_nodes else None
        if b is None:
            continue
        if colour is not None and mat.name.split(".")[0] == cfg.get("body_paint"):
            b.inputs["Base Color"].default_value = (*colour, 1.0)
            b.inputs["Metallic"].default_value = 0.0
            b.inputs["Roughness"].default_value = 0.32
            b.inputs["Coat Weight"].default_value = 1.0
            b.inputs["Coat Roughness"].default_value = 0.03
    loose = [o for o in parts if o not in owner]
    car.lo, car.hi = _bounds(loose) if loose else (Vector(), Vector())
    if cfg.get("smooth", True):
        for o in parts:
            o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
            o.data.update()
    print(f"[forge] {slug}: {len(parts)} parts, {len(set(owner.values()))}/{len(hubs)} wheels turn, {car.length:.2f} m long")
    return car


def place(car: Vehicle, x: float, y: float, yaw: float, height: Height | None = None, frame: float | None = None, bob: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
    """Stand the vehicle on the ground: its wheels touch, so it tips and leans as the ground does. ``yaw`` in degrees.
    ``bob``: extra lift (m), pitch and roll (degrees) of the body on its springs."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    z = pitch = roll = 0.0
    if height is not None and car.wheels:
        spots = []
        for w in car.wheels:
            spots.append((w.at.x, w.at.y, height(x + w.at.x * c - w.at.y * s, y + w.at.x * s + w.at.y * c)))
        a = np.array([[px, py, 1.0] for px, py, _ in spots])
        (gx, gy, z), *_ = np.linalg.lstsq(a, np.array([p[2] for p in spots]), rcond=None)
        pitch, roll = -math.atan(gx), math.atan(gy)
    car.root.location = (x, y, float(z))
    car.root.rotation_euler = (Matrix.Rotation(math.radians(yaw), 4, "Z") @ Matrix.Rotation(pitch, 4, "Y") @ Matrix.Rotation(roll, 4, "X")).to_euler("XYZ", car.root.rotation_euler)
    car.body.location = (0, 0, bob[0])
    car.body.rotation_euler = (math.radians(bob[2]), math.radians(bob[1]), 0)
    if frame is not None:
        for o in (car.root, car.body):
            o.keyframe_insert("location", frame=frame)
            o.keyframe_insert("rotation_euler", frame=frame)


def drive(car: Vehicle, path: Callable[[float], tuple[float, float]], seconds: float, fps: float, height: Height | None = None, shake: float = 0.0,
          seed: int = 3) -> list[tuple[float, float, float, float]]:
    """Drive along ``path(t) -> (x, y)`` in metres. The heading, the steering and every wheel's turn come from the path itself.
    ``shake``: how hard the ground works the body (degrees). Returns ``(x, y, yaw, travelled)`` for every frame."""
    frames = max(1, int(round(seconds * fps)))
    rng = np.random.default_rng(seed)
    wobble = rng.normal(0, 1, (frames + 40, 3))
    kernel = np.hanning(9) / np.hanning(9).sum()
    wobble = np.stack([np.convolve(wobble[:, i], kernel, mode="same") for i in range(3)], axis=1) * 1.8
    base = max((w.at.x for w in car.wheels), default=1.0) - min((w.at.x for w in car.wheels), default=-1.0) or 2.0
    out, travelled, last_yaw = [], 0.0, None
    dt = 1.0 / fps
    for f in range(1, frames + 1):
        t = (f - 1) * dt
        x, y = path(t)
        x1, y1 = path(t + dt)
        x0, y0 = path(t - dt)
        yaw = math.degrees(math.atan2(y1 - y0, x1 - x0))
        if last_yaw is not None:
            yaw += 360.0 * round((last_yaw - yaw) / 360.0)
        step = math.hypot(x1 - x, y1 - y)
        turn = yaw - last_yaw if last_yaw is not None else 0.0
        last_yaw = yaw
        steer = math.degrees(math.atan2(base * math.radians(turn), max(step, 1e-4))) if step > 1e-4 else 0.0
        steer = max(-32.0, min(32.0, steer))
        w3 = wobble[f + 10]
        place(car, x, y, yaw, height, f, (0.006 * shake * w3[0], shake * w3[1], shake * w3[2]))
        for w in car.wheels:
            w.holder.rotation_euler = (0, travelled / w.radius, 0)
            w.holder.keyframe_insert("rotation_euler", frame=f)
            if w.front:
                w.pivot.rotation_euler = (0, 0, math.radians(steer))
                w.pivot.keyframe_insert("rotation_euler", frame=f)
        out.append((x, y, yaw, travelled))
        travelled += step
    return out


# ── ground, sky, light ───────────────────────────────────


def polar_ground(col: bpy.types.Collection, name: str, height: Callable[[Any, Any], Any], mat: bpy.types.Material, centre: tuple[float, float] = (0.0, 0.0),
                 near: float = 0.05, far: float = 900.0, rings: int = 330, spokes: int = 560) -> bpy.types.Object:
    """Ground whose cells are centimetres underfoot and metres at the horizon: rings that grow outwards from *centre*."""
    r = np.concatenate([[0.0], np.geomspace(near * 8, far, rings)])
    a = np.linspace(0, 2 * math.pi, spokes, endpoint=False)
    rr, aa = np.meshgrid(r[1:], a, indexing="ij")
    x, y = centre[0] + rr * np.cos(aa), centre[1] + rr * np.sin(aa)
    xs, ys = np.concatenate([[centre[0]], x.ravel()]), np.concatenate([[centre[1]], y.ravel()])
    zs = np.asarray(height(xs, ys), dtype=float)
    idx = 1 + np.arange(rings * spokes).reshape(rings, spokes)
    nxt = np.roll(idx, -1, axis=1)
    quads = np.stack([idx[:-1], idx[1:], nxt[1:], nxt[:-1]], axis=-1).reshape(-1, 4)
    fan = [(0, int(idx[0, j]), int(nxt[0, j])) for j in range(spokes)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(np.stack([xs, ys, zs], axis=1).tolist(), [], [*fan, *map(tuple, quads.tolist())])
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    col.objects.link(o)
    return o


# where the sun stands in each photographed sky before it is turned (degrees from +X), measured from its brightest spot
SKY_SUN = {"belfast_sunset_puresky_4k.hdr": -39.8, "evening_road_01_puresky_4k.hdr": -38.8, "kloofendal_48d_partly_cloudy_puresky_1k.hdr": -34.2, "kloofendal_misty_morning_puresky_4k.hdr": -37.2,
           "kloofendal_overcast_puresky_2k.hdr": -29.8, "qwantani_dawn_puresky_4k.hdr": -32.8, "qwantani_moonrise_puresky_2k.hdr": -36.2, "qwantani_sunset_puresky_4k.hdr": -36.2, "snowy_forest_2k.hdr": 114.8}


def sky(scene: bpy.types.Scene, hdri: str, strength: float = 1.0, turn: float = 0.0, seen: float | None = None, tint: Rgb = (1, 1, 1), sun_at: float | None = None) -> None:
    """A photographed sky lights the scene. ``sun_at``: the azimuth its sun should stand at (or ``turn``, raw degrees); ``seen``: how bright it looks to the camera itself."""
    if sun_at is not None:
        turn = SKY_SUN[hdri] - sun_at
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    tc, mp, env, bg, out = (new(f"ShaderNode{k}") for k in ("TexCoord", "Mapping", "TexEnvironment", "Background", "OutputWorld"))
    env.image = bpy.data.images.load(str(library() / "hdri" / hdri), check_existing=True)
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(turn))
    link(tc.outputs["Generated"], mp.inputs[0])
    link(mp.outputs[0], env.inputs[0])
    tinted = new("ShaderNodeMix")
    tinted.data_type, tinted.blend_type = "RGBA", "MULTIPLY"
    tinted.inputs[0].default_value = 1.0
    tinted.inputs[7].default_value = (*tint, 1.0)
    link(env.outputs[0], tinted.inputs[6])
    link(tinted.outputs[2], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    if seen is None:
        link(bg.outputs[0], out.inputs[0])
        return
    ray, bg2, mix = new("ShaderNodeLightPath"), new("ShaderNodeBackground"), new("ShaderNodeMixShader")
    bg2.inputs["Strength"].default_value = seen
    link(tinted.outputs[2], bg2.inputs["Color"])
    link(ray.outputs["Is Camera Ray"], mix.inputs[0])
    link(bg.outputs[0], mix.inputs[1])
    link(bg2.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs[0])


def black_sky(scene: bpy.types.Scene, fill: float = 0.004, seen: float | None = None) -> None:
    """Nothing up there. ``fill``: the little light that finds its way into the shadows; ``seen``: how bright the black itself looks."""
    world = bpy.data.worlds.new("space")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    bg.inputs["Color"].default_value = (0.9, 0.95, 1.0, 1.0)
    bg.inputs["Strength"].default_value = fill
    if seen is not None or fill > 0.01:
        ray, pick = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMapRange")
        pick.inputs["To Min"].default_value, pick.inputs["To Max"].default_value = fill, seen or 0.0
        nt.links.new(ray.outputs["Is Camera Ray"], pick.inputs["Value"])
        nt.links.new(pick.outputs[0], bg.inputs["Strength"])


def sun(col: bpy.types.Collection, azimuth: float, height_deg: float, energy: float, rgb: Rgb = (1, 1, 1), size_deg: float = 0.5) -> bpy.types.Object:
    data = bpy.data.lights.new("sun", "SUN")
    data.energy, data.color, data.angle = energy, rgb, math.radians(size_deg)
    o = bpy.data.objects.new("sun", data)
    a, h = math.radians(azimuth), math.radians(height_deg)
    toward = Vector((math.cos(a) * math.cos(h), math.sin(a) * math.cos(h), math.sin(h)))
    o.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
    col.objects.link(o)
    return o


def area(col: bpy.types.Collection, at: Sequence[float], aim: Sequence[float], size: tuple[float, float], energy: float, rgb: Rgb = (1, 1, 1), seen: bool = False) -> bpy.types.Object:
    data = bpy.data.lights.new("area", "AREA")
    data.shape, data.size, data.size_y, data.energy, data.color = "RECTANGLE", size[0], size[1], energy, rgb
    o = bpy.data.objects.new("area", data)
    o.location = at
    o.rotation_euler = (Vector(aim) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    o.visible_camera = seen
    col.objects.link(o)
    return o


# ── set dressing ─────────────────────────────────────────


def prop_mesh(asset: str, part: int | None = None) -> list[bpy.types.Object]:
    """A Poly Haven model from ``assets_library/objects`` as loose meshes in metres, not yet in any collection. ``part``: only that piece of a set."""
    folder = library() / "objects" / asset
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(next(folder.glob("*.gltf"))))
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    meshes = sorted((o for o in new if o.type == "MESH"), key=lambda o: o.name)
    for o in meshes:
        o.data.transform(o.matrix_world)
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        if o not in meshes:
            bpy.data.objects.remove(o)
    return meshes if part is None else [meshes[part % len(meshes)]]


def put(col: bpy.types.Collection, meshes: Sequence[bpy.types.Object], at: Sequence[float], turn: float = 0.0, scale: float = 1.0, grounded: bool = True) -> bpy.types.Object:
    """Stand a prop somewhere: one empty holding copies that share the mesh."""
    lo, hi = _bounds(meshes)
    holder = _empty(col, "prop", at=Vector(at))
    holder.rotation_euler = (0, 0, math.radians(turn))
    holder.scale = (scale,) * 3
    for m in meshes:
        o = bpy.data.objects.new(m.name, m.data)
        o.parent = holder
        if grounded:
            o.location = (-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)
        col.objects.link(o)
    return holder


def scatter(col: bpy.types.Collection, sources: Sequence[bpy.types.Object], spots: Sequence[tuple[float, float, float]], scales: Sequence[float],
            seed: int = 5, tilt: float = 0.0, sink: float = 0.0) -> None:
    """Copies of small things on the ground, sharing their meshes. A source's own origin is ignored: its foot is put on the spot."""
    rng = np.random.default_rng(seed)
    feet = [_bounds([s]) for s in sources]
    for (x, y, z), k in zip(spots, scales, strict=True):
        i = int(rng.integers(len(sources)))
        lo, hi = feet[i]
        o = bpy.data.objects.new("s", sources[i].data)
        rot = Matrix.Rotation(rng.uniform(0, 2 * math.pi), 4, "Z") @ Matrix.Rotation(rng.uniform(-tilt, tilt), 4, "X")
        o.matrix_world = Matrix.Translation((x, y, z - sink * k)) @ rot @ Matrix.Scale(k, 4) @ Matrix.Translation((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
        col.objects.link(o)


def thrown_dust(col: bpy.types.Collection, births: Any, starts: Any, speeds: Any, radii: Any, mat: bpy.types.Material, gravity: float, fps: float,
                drag: float = 0.0, life: float = 4.0, grow: float = 0.0, floor: float | None = None, balls: bool = False) -> bpy.types.Object:
    """Thousands of grains, each thrown once and falling under *gravity*: on the Moon a wheel throws a clean arc, with no air to
    make it billow. ``drag`` and ``grow`` make the same thing earthly dust. ``floor``: the height a grain vanishes at (else just below where it started).
    ``balls``: real little spheres, for grains seen close up; a point is drawn as a diamond. The path is worked out in geometry nodes, so nothing is baked."""
    n = len(births)
    mesh = bpy.data.meshes.new("dust")
    mesh.from_pydata(np.asarray(starts, dtype=float).tolist(), [], [])
    for name, kind, values in (("born", "FLOAT", births), ("size", "FLOAT", radii), ("throw", "FLOAT_VECTOR", speeds)):
        layer = mesh.attributes.new(name, kind, "POINT")
        layer.data.foreach_set("vector" if kind == "FLOAT_VECTOR" else "value", np.asarray(values, dtype=np.float32).ravel())
    mesh.materials.append(mat)
    o = bpy.data.objects.new("dust", mesh)
    col.objects.link(o)
    ng = bpy.data.node_groups.new("thrown", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    new, link = ng.nodes.new, ng.links.new

    def math_node(op: str, a: Any, b: Any = None) -> Any:
        m = new("ShaderNodeMath")
        m.operation = op
        for sock, v in zip(m.inputs, (a, b), strict=False):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                sock.default_value = v
            else:
                link(v, sock)
        return m.outputs[0]

    def attr(name: str, kind: str) -> Any:
        node = new("GeometryNodeInputNamedAttribute")
        node.data_type = kind
        node.inputs["Name"].default_value = name
        return node.outputs["Attribute"]

    gin, gout, clock = new("NodeGroupInput"), new("NodeGroupOutput"), new("GeometryNodeInputSceneTime")
    now = math_node("DIVIDE", math_node("SUBTRACT", clock.outputs["Frame"], 1.0), fps)
    age = math_node("SUBTRACT", now, attr("born", "FLOAT"))
    throw = attr("throw", "FLOAT_VECTOR")
    reach = age if drag <= 0 else math_node("DIVIDE", math_node("SUBTRACT", 1.0, math_node("EXPONENT", math_node("MULTIPLY", age, -drag))), drag)
    move = new("ShaderNodeVectorMath")
    move.operation = "SCALE"
    link(throw, move.inputs[0])
    link(reach, move.inputs["Scale"])
    fall = new("ShaderNodeCombineXYZ")
    link(math_node("MULTIPLY", math_node("MULTIPLY", age, age), -0.5 * gravity), fall.inputs["Z"])
    total = new("ShaderNodeVectorMath")
    link(move.outputs[0], total.inputs[0])
    link(fall.outputs[0], total.inputs[1])
    setp = new("GeometryNodeSetPosition")
    link(gin.outputs[0], setp.inputs["Geometry"])
    link(total.outputs[0], setp.inputs["Offset"])
    gone = new("FunctionNodeBooleanMath")
    gone.operation = "OR"
    for i, test in enumerate((math_node("LESS_THAN", age, 0.0), math_node("GREATER_THAN", age, life))):
        link(test, gone.inputs[i])
    below = new("FunctionNodeBooleanMath")
    below.operation = "OR"
    pos = new("GeometryNodeInputPosition")
    sep = new("ShaderNodeSeparateXYZ")
    link(pos.outputs[0], sep.inputs[0])
    start_z = attr("floor", "FLOAT")
    ends = mesh.attributes.new("floor", "FLOAT", "POINT")
    ends.data.foreach_set("value", np.asarray(starts, dtype=np.float32)[:, 2] - 0.02 if floor is None else np.full(n, floor, dtype=np.float32))
    link(gone.outputs[0], below.inputs[0])
    link(math_node("LESS_THAN", sep.outputs["Z"], start_z), below.inputs[1])
    cut = new("GeometryNodeDeleteGeometry")
    link(setp.outputs[0], cut.inputs["Geometry"])
    link(below.outputs[0], cut.inputs["Selection"])
    pts = new("GeometryNodeMeshToPoints")
    link(cut.outputs[0], pts.inputs["Mesh"])
    link(math_node("MULTIPLY", attr("size", "FLOAT"), math_node("ADD", 1.0, math_node("MULTIPLY", age, grow))), pts.inputs["Radius"])
    dress = new("GeometryNodeSetMaterial")
    dress.inputs["Material"].default_value = mat
    if balls:
        ico, smooth, put_at = new("GeometryNodeMeshIcoSphere"), new("GeometryNodeSetShadeSmooth"), new("GeometryNodeInstanceOnPoints")
        ico.inputs["Radius"].default_value, ico.inputs["Subdivisions"].default_value = 1.0, 2
        size = new("GeometryNodeInputRadius")
        link(ico.outputs["Mesh"], smooth.inputs[0])
        link(pts.outputs[0], put_at.inputs["Points"])
        link(smooth.outputs[0], put_at.inputs["Instance"])
        link(size.outputs[0], put_at.inputs["Scale"])
        link(put_at.outputs[0], dress.inputs["Geometry"])
    else:
        link(pts.outputs[0], dress.inputs["Geometry"])
    link(dress.outputs[0], gout.inputs[0])
    mod = o.modifiers.new("thrown", "NODES")
    mod.node_group = ng
    print(f"[forge] dust: {n} grains")
    return o


# ── cameras ──────────────────────────────────────────────


def fly(scene: bpy.types.Scene, frames: int, fps: float, at: Callable[[float], dict[str, Any]], shake: float = 0.0, seed: int = 11) -> bpy.types.Object:
    """A camera from a function of time: ``at(t)`` gives ``pos``, ``aim``, ``lens`` and, if wanted, ``focus`` (metres, or a point),
    ``fstop``, ``roll`` (degrees). ``shake``: hand-held sway in metres."""
    data = bpy.data.cameras.new("doc_cam")
    cam = bpy.data.objects.new("doc_cam", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.rotation_mode = "QUATERNION"
    data.clip_start, data.clip_end = 0.02, 9000.0
    rng = np.random.default_rng(seed)
    n = frames + 60
    sway = np.stack([np.convolve(rng.normal(0, 1, n), np.hanning(25) / 6.0, mode="same") for _ in range(6)], axis=1)
    last = None
    for f in range(1, frames + 1):
        k = at((f - 1) / fps)
        pos = Vector(k["pos"]) + Vector(sway[f + 20][:3]) * shake
        aim = Vector(k["aim"]) + Vector(sway[f + 20][3:]) * shake * 1.4
        q = (aim - pos).to_track_quat("-Z", "Y") @ Matrix.Rotation(math.radians(k.get("roll", 0.0)), 4, "Z").to_quaternion()
        if last is not None and last.dot(q) < 0:
            q.negate()
        last = q
        cam.location, cam.rotation_quaternion, data.lens = pos, q, k["lens"]
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
        data.keyframe_insert("lens", frame=f)
        if k.get("focus") is not None:
            data.dof.use_dof = True
            point = k["focus"]
            data.dof.focus_distance = float(point) if isinstance(point, (int, float)) else (Vector(point) - pos).length
            data.dof.aperture_fstop = float(k.get("fstop", 2.8))
            data.dof.keyframe_insert("focus_distance", frame=f)
    return cam


def smooth(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def mix(a: Sequence[float], b: Sequence[float], u: float) -> tuple[float, ...]:
    return tuple(p + (q - p) * u for p, q in zip(a, b, strict=True))


def sine_ease(u: float) -> float:
    """Eased at both ends, but already moving: a cut in or out of the shot never lands on a camera that has stopped."""
    u = max(0.0, min(1.0, u))
    return 0.72 * u + 0.28 * smooth(u)
