"""A downloaded car model on our drift rig (bpy): import, face +X, true size, on the ground, wheels that spin and steer.

The result is the same ``CarRig`` our built car gives, so the drift, the smoke, the skid marks, the cameras and the sound
all work unchanged. The car frame is the same too: +X forward, +Y left, origin on the ground midway between the axles.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Vector

from forge_blender_runtime import carfit
from forge_blender_runtime.colors import hex_to_linear


def _islands(mesh: bpy.types.Mesh) -> list[list[int]]:
    """Vertex indices of each connected piece of a mesh."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    seen = [False] * len(bm.verts)
    out: list[list[int]] = []
    for v in bm.verts:
        if seen[v.index]:
            continue
        stack, part = [v], []
        seen[v.index] = True
        while stack:
            cur = stack.pop()
            part.append(cur.index)
            for e in cur.link_edges:
                o = e.other_vert(cur)
                if not seen[o.index]:
                    seen[o.index] = True
                    stack.append(o)
        out.append(part)
    bm.free()
    return out


def _flatten(col: bpy.types.Collection, path: str) -> list[bpy.types.Object]:
    """Import the file and bake every transform into its own mesh, so all that is left is world-space triangles."""
    before = set(bpy.data.objects)
    if path.lower().endswith((".gltf", ".glb")):
        bpy.ops.import_scene.gltf(filepath=path)
    elif path.lower().endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.wm.obj_import(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    meshes = []
    for o in new:
        if o.type != "MESH" or not o.data.vertices:
            continue
        o.data = o.data.copy()  # wheels are often four instances of one mesh: each gets its own
        o.data.transform(o.matrix_world.copy())
        meshes.append(o)
    for o in meshes:
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
    for o in new:
        if o not in meshes:
            bpy.data.objects.remove(o, do_unlink=True)
    return meshes


def _carve(obj: bpy.types.Object, keep: set[int], name: str, col: bpy.types.Collection) -> bpy.types.Object:
    """A new object holding only vertices *keep* of *obj*, which loses them."""
    mesh = obj.data.copy()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in keep], context="VERTS")
    bm.to_mesh(mesh)
    bm.free()
    new = bpy.data.objects.new(name, mesh)
    col.objects.link(new)
    return new


def _remove_verts(obj: bpy.types.Object, gone: set[int]) -> None:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index in gone], context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()


def _lacquer(meshes: list[bpy.types.Object], lit: float = 0.0) -> None:
    """Models from the web are often matte in our renderer: paint gets a clear coat, so the road's lights slide over it. A
    model's own lit lamps get brighter after dark, so the bloom can catch them."""
    done = set()
    for o in meshes:
        for slot in o.material_slots:
            mat = slot.material
            if mat is None or mat in done or not mat.use_nodes:
                continue
            done.add(mat)
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None or "Coat Weight" not in bsdf.inputs:
                continue
            glow = bsdf.inputs["Emission Color"]
            if bsdf.inputs["Emission Strength"].default_value > 0 and (glow.is_linked or max(glow.default_value[:3]) > 0.01):
                bsdf.inputs["Emission Strength"].default_value *= 1.0 + 3.5 * lit
                continue
            if bsdf.inputs["Alpha"].default_value < 0.99 or bsdf.inputs["Alpha"].is_linked:
                continue
            bsdf.inputs["Coat Weight"].default_value = 0.6
            bsdf.inputs["Coat Roughness"].default_value = 0.08


def _emission_of(mat: bpy.types.Material) -> Any:
    """A material's emission, switched on with whatever colour it already has. None if it has no standard shader."""
    if mat is None or not mat.use_nodes:
        return None
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return None
    base = bsdf.inputs["Base Color"]
    glow = bsdf.inputs["Emission Color"]
    if base.is_linked and not glow.is_linked:  # a lens painted in its texture lights up in that pattern
        mat.node_tree.links.new(base.links[0].from_socket, glow)
    elif not glow.is_linked and max(glow.default_value[:3]) < 0.01:
        glow.default_value = base.default_value
    return bsdf


def _rig_popups(col: bpy.types.Collection, chassis: bpy.types.Object, bodies: list[bpy.types.Object], cfg: dict[str, Any]) -> tuple[Any, float]:
    """Everything named as the pop-up lamps hangs from one hinge across the car, as both lamps do on the real thing."""
    pop = cfg.get("popups")
    if not pop:
        return None, 0.0
    hinge = Vector((float(pop["hinge"][0]), 0.0, float(pop["hinge"][1])))
    holder = bpy.data.objects.new("popup_hinge", None)
    holder.rotation_mode = "XYZ"
    col.objects.link(holder)
    holder.parent = chassis
    holder.location = hinge
    moved = 0
    for o in bodies:
        if o.name.startswith(str(pop["parts"])):
            o.data.transform(Matrix.Translation(-hinge))
            o.parent = holder
            moved += 1
    print(f"[forge] pop-ups: {moved} parts on a hinge at x={hinge.x:.2f}, z={hinge.z:.2f}")
    return (holder if moved else None), float(pop.get("open", -85.0))


def _lit_lenses(col: bpy.types.Collection, holder: Any, bodies: list[bpy.types.Object], cfg: dict[str, Any]) -> tuple[Any, str, float] | None:
    """A glowing face behind each pop-up's glass, the part of a headlight that actually blinds you. It moves with the pod."""
    pop = cfg.get("popups") or {}
    glass = [o for o in bodies if o.name.startswith(str(pop.get("glass", "\0")))]
    if holder is None or not glass:
        return None
    verts = [v.co for o in glass for v in o.data.vertices]
    verts_out: list[tuple[float, float, float]] = []
    faces = []
    for side in (1, -1):
        pts = [c for c in verts if c.y * side > 0.02]
        if not pts:
            continue
        x0, x1 = min(c.x for c in pts), max(c.x for c in pts)
        y0, y1 = min(c.y for c in pts), max(c.y for c in pts)
        z = max(c.z for c in pts) + 0.004  # behind the glass as seen from in front, when the pod is up
        at = len(verts_out)
        verts_out += [(x0 + 0.012, y0 + 0.012, z), (x1 - 0.012, y0 + 0.012, z), (x1 - 0.012, y1 - 0.012, z), (x0 + 0.012, y1 - 0.012, z)]
        faces.append((at, at + 1, at + 2, at + 3))
    mesh = bpy.data.meshes.new("popup_lens")
    mesh.from_pydata(verts_out, [], faces)
    mat = bpy.data.materials.new("popup_lens")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    colour = hex_to_linear("#FFF3E0")[:3]
    bsdf.inputs["Base Color"].default_value = (0.65, 0.65, 0.62, 1.0)
    bsdf.inputs["Emission Color"].default_value = (*colour, 1.0)
    strength = float(pop.get("glow", 40.0))
    bsdf.inputs["Emission Strength"].default_value = strength
    mat.use_backface_culling = False
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("popup_lens", mesh)
    col.objects.link(obj)
    obj.parent = holder
    obj.visible_shadow = False
    return (mat.node_tree, bsdf.name, strength)


def _flare(col: bpy.types.Collection, name: str, root: bpy.types.Object, loc, radius: float, color: str, strength: float) -> None:
    """A small, very bright point: the compositor's bloom turns it into the glare of a real lamp."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = hex_to_linear(color)
    bsdf.inputs["Base Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Emission Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=radius)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    o = bpy.data.objects.new(name, mesh)
    col.objects.link(o)
    o.parent = root
    o.location = loc
    o.scale = (0.5, 1.0, 0.7)


def _lamps(col: bpy.types.Collection, root: bpy.types.Object, cfg: dict[str, Any], lo: Vec3, hi: Vec3, lit: float) -> list[tuple[Any, float]]:
    """The lights themselves. Returns the headlight beams with their strength, so a chase can switch them."""
    beams: list[tuple[Any, float]] = []
    width = hi[1] - lo[1]
    # just outside the bodywork by default: inside it they light nothing and show nothing. car.json can place them exactly
    head = cfg.get("head") or [hi[0] + 0.03, width * 0.34, 0.62]
    tail = cfg.get("tail") or [lo[0] + 0.02, width * 0.36, 0.72]
    glare = 6.0 + 60.0 * lit
    for side in (1, -1):
        data = bpy.data.lights.new("headlight", "SPOT")
        data.energy = (200 + 1500 * lit) * float(cfg.get("beam", 1.0))
        data.spot_size = math.radians(64)
        data.spot_blend = 1.0
        data.shadow_soft_size = 0.08
        data.color = hex_to_linear("#FFF1D6")[:3]
        beams.append((data, data.energy))
        lamp = bpy.data.objects.new("headlight", data)
        col.objects.link(lamp)
        lamp.parent = root
        lamp.location = (head[0], side * head[1], head[2])
        lamp.rotation_euler = (0, math.radians(-87), 0)
        if cfg.get("flares", True):  # a model with lamps of its own says so in car.json
            _flare(col, "head_flare", root, (head[0] + 0.02, side * head[1], head[2]), 0.075, "#FFF4DE", glare)
            _flare(col, "tail_flare", root, (tail[0] - 0.02, side * tail[1], tail[2]), 0.1, "#FF2410", 3.0 + 20.0 * lit)
    glow = bpy.data.lights.new("tail_glow", "POINT")
    glow.energy = 10 + 40 * lit
    glow.color = hex_to_linear("#FF2A1A")[:3]
    lamp = bpy.data.objects.new("tail_glow", glow)
    col.objects.link(lamp)
    lamp.parent = root
    lamp.location = (tail[0] - 0.4, 0, tail[2])
    beams.append((glow, glow.energy))
    return beams


Vec3 = tuple[float, float, float]


def build_imported_car(col: bpy.types.Collection, spec: dict, lit: float, rig_class: Any) -> Any:
    """The model named in ``spec["car_model_path"]`` as a ``CarRig``. Without four clean wheels it still drives, with its
    wheels fixed, and says so in the job log."""
    path = str(spec["car_model_path"])
    cfg_file = Path(path).parent / "car.json"
    cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.is_file() else {}
    meshes = _flatten(col, path)
    if not meshes:
        raise ValueError(f"no meshes in {path}")

    # every island in world space
    islands: list[carfit.Island] = []
    verts: dict[tuple[int, int], list[int]] = {}
    points: list[Vec3] = []
    for m, o in enumerate(meshes):
        co = [v.co for v in o.data.vertices]
        points += [tuple(c) for c in co[:: max(1, len(co) // 4000)]]
        for i, part in enumerate(_islands(o.data)):
            xs, ys, zs = [co[v].x for v in part], [co[v].y for v in part], [co[v].z for v in part]
            islands.append(carfit.Island((m, i), (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))))
            verts[(m, i)] = part
        if co:  # a tyre whose tread is hundreds of separate blocks is one piece only as a whole object
            xs, ys, zs = [c.x for c in co], [c.y for c in co], [c.z for c in co]
            islands.append(carfit.Island((m, -1), (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))))
            verts[(m, -1)] = list(range(len(co)))
    lo, hi = carfit.bounds(islands)
    set_facing = carfit.facing_from(cfg.get("forward", ""))
    along, forward = set_facing if set_facing else (carfit.long_axis(lo, hi), 0)
    if not forward:
        forward = carfit.front_sign(points, along, lo, hi)
    wheels = carfit.find_wheels(islands, along=along, forward=forward)
    print(f"[forge] car: along {'xy'[along]}, forward {forward:+d}, islands {len(islands)}, "
          f"wheels {[w.corner for w in wheels] if wheels else 'NOT FOUND'}")

    # face +X, true length, wheels on the ground, midway between the axles at the origin
    turn = {(0, 1): 0.0, (0, -1): 180.0, (1, 1): -90.0, (1, -1): 90.0}[(along, forward)]
    length = float(cfg.get("length_m", 4.2))
    k = length / (hi[along] - lo[along])
    rot = Matrix.Rotation(math.radians(turn), 4, "Z")
    floor = min(w.centre[2] - w.radius for w in wheels) if wheels else lo[2]
    if wheels:
        fronts = [w.centre for w in wheels if w.corner[0] == "f"]
        rears = [w.centre for w in wheels if w.corner[0] == "r"]
        mid = Vector([sum(c[a] for c in fronts + rears) / 4 for a in range(3)])
    else:
        mid = Vector([(lo[a] + hi[a]) / 2 for a in range(3)])
    mid.z = floor
    to_car = Matrix.Scale(k, 4) @ rot @ Matrix.Translation(-mid)

    root = bpy.data.objects.new("car_root", None)
    root.rotation_mode = "ZYX"
    col.objects.link(root)
    pivots: dict[str, Any] = {}
    wheel_objs: dict[str, Any] = {}
    if wheels:
        for w in wheels:
            by_mesh: dict[int, set[int]] = {}
            for key in w.members:
                by_mesh.setdefault(key[0], set()).update(verts[key])
            parts = []
            for m, keep in by_mesh.items():
                piece = _carve(meshes[m], keep, f"w_{w.corner}_{m}", col)
                parts.append(piece)
            for piece in parts:
                piece.data.transform(to_car)
            centre = to_car @ Vector(w.centre)
            holder = bpy.data.objects.new(f"wheel_{w.corner}", None)
            holder.rotation_mode = "XYZ"
            col.objects.link(holder)
            for piece in parts:
                piece.data.transform(Matrix.Translation(-centre))
                piece.parent = holder
            if w.corner[0] == "f":
                pivot = bpy.data.objects.new(f"steer_{w.corner}", None)
                col.objects.link(pivot)
                pivot.parent = root
                pivot.location = centre
                holder.parent = pivot
                pivots[w.corner] = pivot
            else:
                holder.parent = root
                holder.location = centre
            wheel_objs[w.corner] = holder
        gone: dict[int, set[int]] = {}
        for w in wheels:
            for key in w.members:
                gone.setdefault(key[0], set()).update(verts[key])
        for m, indices in gone.items():
            _remove_verts(meshes[m], indices)
    chassis = bpy.data.objects.new("car_chassis", None)  # the body rolls and dives on this, over wheels that stay on the road
    chassis.rotation_mode = "XYZ"
    col.objects.link(chassis)
    chassis.parent = root
    bodies = [o for o in meshes if o.data.vertices]
    for o in bodies:
        o.data.transform(to_car)
        o.parent = chassis
    for o in meshes:
        if not o.data.vertices:
            bpy.data.objects.remove(o, do_unlink=True)
    _lacquer(bodies, lit)
    bpy.context.view_layer.update()
    corners = [Vector(c) for o in bodies for c in o.bound_box]
    body_lo = tuple(min(c[a] for c in corners) for a in range(3))
    body_hi = tuple(max(c[a] for c in corners) for a in range(3))
    beams = _lamps(col, chassis, cfg, body_lo, body_hi, lit)
    popup, popup_open = _rig_popups(col, chassis, bodies, cfg)
    glows: list[tuple[Any, str, float]] = []
    for name, strength in (cfg.get("lit_materials") or {}).items():  # the lens materials a chase can switch off
        for o in bodies:
            for mat in o.data.materials:
                if mat is not None and mat.name == name and not any(g[0] == mat.node_tree for g in glows):
                    bsdf = _emission_of(mat)
                    if bsdf is not None:
                        recolour = (cfg.get("lit_colours") or {}).get(name)
                        if recolour:  # a model's yellow lamp, in the colour a real one burns
                            bsdf.inputs["Base Color"].default_value = (*hex_to_linear(recolour)[:3], 1.0)
                            bsdf.inputs["Emission Color"].default_value = (*hex_to_linear(recolour)[:3], 1.0)
                        bsdf.inputs["Emission Strength"].default_value = float(strength) * (0.6 + 0.4 * lit)
                        glows.append((mat.node_tree, bsdf.name, float(strength) * (0.6 + 0.4 * lit)))
    if not wheels:  # the drift code bakes these: give it something to turn, so a model with welded wheels still drives
        for name in carfit.CORNERS:
            holder = bpy.data.objects.new(f"wheel_{name}", None)
            col.objects.link(holder)
            holder.parent = root
            wheel_objs[name] = holder
            if name[0] == "f":
                pivots[name] = holder
    rig = rig_class(root, pivots, {}, wheel_objs, bodies[0] if bodies else root)
    rig.chassis = chassis
    lens = _lit_lenses(col, popup, bodies, cfg)
    if lens is not None:
        glows.append(lens)
    rig.popup, rig.popup_open, rig.beams, rig.glows = popup, popup_open, beams, glows
    return rig


__all__ = ["build_imported_car"]
