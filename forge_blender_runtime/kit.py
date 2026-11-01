"""Kit characters (bpy): build a dressed, rigged Quaternius kit character from a ``kitplan.KitPlan``.

One armature per character (the base body's 65-bone UE-style skeleton); the outfit, hair, beard and brows come with
their own copy of the same skeleton and are rebound to it by name. The base body is cut to the head and neck when an
outfit is worn (the kit's own advice: the full body clips through the clothes). Colours are applied in the materials:
hair and brows multiplied by the hair colour (the free kit ships them grey, to be tinted by a shader we do not get),
skin by a tone ratio, the outfit recoloured towards the character's primary colour ("Color" blend keeps the texture's
shading and stitching). Accessories the kit lacks (chef hat, apron, glasses, hat, cap, scarf) are modelled here and
bone-parented, measured from the character's own head and torso so they fit every body.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

from forge_blender_runtime.kitplan import KitPlan, skin_ratio, srgb_to_linear

HEAD_KEEP = {"Head", "neck_01"}
HAIR_MATS = ("MI_Hair", "Hair")
SKIN_MATS = ("MI_Superhero", "MI_Regular")
OUTFIT_MATS = ("MI_Peasant", "MI_Ranger")


@dataclass
class KitRig:
    id: str
    armature: bpy.types.Object
    meshes: list[bpy.types.Object]
    plan: KitPlan
    head_top: float = 1.8
    face_front: float = -0.1
    eyes: tuple[float, float, float] = (0.0, -0.1, 1.68)
    accessories_used: list[str] = field(default_factory=list)


def _import(path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    for o in [o for o in new if o.type == "MESH" and o.name.startswith("Icosphere")]:
        new.remove(o)
        bpy.data.objects.remove(o, do_unlink=True)
    return new


def _head_only(mesh: bpy.types.Object) -> None:
    names = {g.index: g.name for g in mesh.vertex_groups}
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    deform = bm.verts.layers.deform.active
    drop = []
    for v in bm.verts:
        weights = v[deform] if deform else {}
        best = max(weights.items(), key=lambda kv: kv[1], default=(None, 0.0))[0]
        if names.get(best) not in HEAD_KEEP:
            drop.append(v)
    bmesh.ops.delete(bm, geom=drop, context="VERTS")
    bm.to_mesh(mesh.data)
    bm.free()


def _world_box(objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    lo, hi = Vector((9, 9, 9)), Vector((-9, -9, -9))
    for o in objs:
        for v in o.data.vertices:
            p = o.matrix_world @ v.co
            lo = Vector(map(min, lo, p))
            hi = Vector(map(max, hi, p))
    return lo, hi


def _tint(mat: bpy.types.Material, rgb: tuple[float, float, float], blend: str, fac: float) -> None:
    """Insert a colour mix in front of the Principled BSDF's Base Color."""
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return
    base = bsdf.inputs["Base Color"]
    src = base.links[0].from_socket if base.is_linked else None
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = blend
    mix.inputs["Factor"].default_value = fac
    if src is not None:
        links.new(src, mix.inputs["A"])
    else:
        mix.inputs["A"].default_value = base.default_value
    mix.inputs["B"].default_value = (*rgb, 1.0)
    links.new(mix.outputs["Result"], base)


def _dress_materials(meshes: list[bpy.types.Object], plan: KitPlan) -> None:
    done: dict[str, bpy.types.Material] = {}
    hair = srgb_to_linear(plan.hair_color)
    for o in meshes:
        for slot in o.material_slots:
            m = slot.material
            if m is None or not m.use_nodes:
                continue
            if m.name not in done:  # each character gets its own copy: two characters, two hair colours
                c = m.copy()
                if any(m.name.startswith(p) for p in HAIR_MATS):
                    _tint(c, tuple(min(1.0, 2.2 * v) for v in hair), "MULTIPLY", 1.0)  # grey 0.5 texture * colour
                elif any(m.name.startswith(p) for p in SKIN_MATS):
                    _tint(c, skin_ratio(plan.skin), "MULTIPLY", 1.0)
                elif any(m.name.startswith(p) for p in OUTFIT_MATS):
                    _tint(c, srgb_to_linear(plan.primary), "COLOR", 0.55)
                done[m.name] = c
            slot.material = done[m.name]


def _material(name: str, hex_color: str, roughness: float = 0.6) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*srgb_to_linear(hex_color), 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    return m


def _mesh_obj(name: str, bm: bmesh.types.BMesh, mat: bpy.types.Material, col: bpy.types.Collection,
              arm: bpy.types.Object, bone: str | Callable[[Vector], dict[str, float]]) -> bpy.types.Object:
    """An accessory skinned to the kit skeleton like its clothes (built in rest pose, armature at the origin), so it
    follows the bones exactly: bone parenting placed props relative to bone tails and drifted in headless builds."""
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    col.objects.link(o)
    weigh = bone if callable(bone) else (lambda _co, b=bone: {b: 1.0})
    groups: dict[str, bpy.types.VertexGroup] = {}
    for v in me.vertices:
        for b, w in weigh(v.co).items():
            if w <= 0:
                continue
            if b not in groups:
                groups[b] = o.vertex_groups.new(name=b)
            groups[b].add([v.index], w, "REPLACE")
    o.parent = arm
    o.matrix_parent_inverse.identity()
    o.modifiers.new("Armature", "ARMATURE").object = arm
    return o


def _torso_front(meshes: list[bpy.types.Object]) -> Callable[[float], float]:
    """Front surface (min y) of the clothed torso near the midline, as a function of height."""
    bins: dict[int, float] = {}
    for o in meshes:
        if not any(k in o.name for k in ("Body", "Legs")):
            continue
        for v in o.data.vertices:
            q = o.matrix_world @ v.co
            if abs(q.x) < 0.12:
                k = round(q.z / 0.03)
                bins[k] = min(bins.get(k, 9.0), q.y)
    keys = sorted(bins)
    # smooth over +-2 bins and never step back more than 2 cm per bin: a corset ridge or belt must not crease the cloth
    smooth = {k: min(bins[j] for j in keys if abs(j - k) <= 2) for k in keys}

    def front(z: float) -> float:
        if not keys:
            return -0.13
        k = min(keys, key=lambda kk: abs(kk - z / 0.03))
        return smooth[k]
    return front


def _cyl(bm: bmesh.types.BMesh, r1: float, r2: float, depth: float, at: Matrix, segs: int = 32) -> None:
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=depth, matrix=at)


def _accessories(rig: KitRig, col: bpy.types.Collection) -> list[str]:
    plan, arm = rig.plan, rig.armature
    top, front, (_ex, ey, ez) = rig.head_top, rig.face_front, rig.eyes
    used = []
    for a in plan.accessories:
        bm = bmesh.new()
        if "chef" in a:  # band + puffed crown, the classic toque
            _cyl(bm, 0.105, 0.11, 0.06, Matrix.Translation((0, ey + 0.08, top - 0.035)))
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.112,
                                      matrix=Matrix.Translation((0, ey + 0.08, top + 0.055)) @ Matrix.Diagonal(
                                          (1, 1, 0.72, 1)))
            _mesh_obj("acc_chef_hat", bm, _material("chef_hat", "#F7F5F0", 0.8), col, arm, "Head")
        elif "glass" in a:
            for sx in (-1, 1):
                bmesh.ops.create_cone(bm, cap_ends=False, segments=24, radius1=0.026, radius2=0.026, depth=0.006,
                                      matrix=Matrix.Translation((sx * 0.034, front - 0.012, ez))
                                      @ Matrix.Rotation(math.radians(90), 4, "X"))
            _cyl(bm, 0.003, 0.003, 0.02, Matrix.Translation((0, front - 0.012, ez + 0.004))
                 @ Matrix.Rotation(math.radians(90), 4, "Y"), segs=8)
            _mesh_obj("acc_glasses", bm, _material("glasses", "#1E1E24", 0.3), col, arm, "Head")
        elif "apron" in a:  # a cloth panel that follows the belly's curve, waist-tied, falling to above the knee
            front = rig.torso_front_at  # type: ignore[attr-defined]
            z0, z1, nx, nz = 0.6, 1.3, 9, 16
            grid = [[bm.verts.new((x, front(z) - 0.012 + 1.3 * x * x, z))
                     for x in (-0.15 + 0.30 * i / (nx - 1) for i in range(nx))]
                    for z in (z0 + (z1 - z0) * j / (nz - 1) for j in range(nz))]
            for j in range(nz - 1):
                for i in range(nx - 1):
                    bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.006)

            def apron_weights(co: Vector) -> dict[str, float]:
                """Bib on the chest, waist on the pelvis, skirt on the thighs (each half on its own leg, the middle
                shared), so the cloth swings with the stride instead of standing off the hips like a board."""
                up = min(1.0, max(0.0, (co.z - 1.0) / 0.2))
                down = min(1.0, max(0.0, (0.93 - co.z) / 0.2)) * (1 - up)
                side = min(1.0, max(0.0, 0.5 + co.x / 0.12))  # 0 = right leg, 1 = left leg
                waist = max(0.0, 1 - up - down)
                return {"spine_02": up, "pelvis": waist, "thigh_l": down * side, "thigh_r": down * (1 - side)}
            _mesh_obj("acc_apron", bm, _material("apron", plan.secondary if plan.secondary else "#C0392B", 0.85),
                      col, arm, apron_weights)
        elif "hat" in a or "cap" in a:
            _cyl(bm, 0.17 if "hat" in a else 0.12, 0.17 if "hat" in a else 0.12, 0.012,
                 Matrix.Translation((0, ey + 0.06 - (0.04 if "cap" in a else 0), top - 0.065)))
            _cyl(bm, 0.112, 0.104, 0.1, Matrix.Translation((0, ey + 0.08, top - 0.02)))
            _mesh_obj("acc_hat", bm, _material("hat", plan.secondary, 0.7), col, arm, "Head")
        elif "scarf" in a:
            bmesh.ops.create_cone(bm, cap_ends=False, segments=24, radius1=0.085, radius2=0.08, depth=0.07,
                                  matrix=Matrix.Translation((0, ey + 0.09, ez - 0.17)))
            _mesh_obj("acc_scarf", bm, _material("scarf", plan.primary, 0.9), col, arm, "neck_01")
        else:
            bm.free()
            continue
        used.append(a)
    return used


MOUTH_BELOW_EYES = 0.07  # the painted lips sit 7 cm below the eye line on both base bodies (measured on renders)
MOUTH_R = 0.05           # radius of influence of the mouth shapes (lips, cheeks, chin follow with a soft falloff)
BROW_UP_M = 0.01         # "brow_up" lifts the brows 1 cm at 1.0


def _falloff(d: float, r: float) -> float:
    return 0.0 if d >= r else (1 - d / r) ** 2


def _add_face_keys(rig: KitRig, body: bpy.types.Object, eyes: bpy.types.Object | None,
                   brows: list[bpy.types.Object]) -> None:
    """Shape keys for the lip-sync and the face (``face.SHAPES`` + brows + blink): the free kit has none. The mouth
    shapes deform the head around the painted lips (open drops the lower lip and chin, wide/round pull the corners,
    smile/frown lift or drop them); brows move their own mesh; a blink flattens the eyeballs towards their centre
    line, so the skin of the socket closes over them."""
    cz = rig.eyes[2] - MOUTH_BELOW_EYES
    me = body.data
    co = [body.matrix_world @ v.co for v in me.vertices]
    front = min((c.y for c in co if abs(c.x) < 0.02 and abs(c.z - cz) < 0.02), default=rig.face_front)
    centre = Vector((0.0, front + 0.01, cz))
    body.shape_key_add(name="Basis", from_mix=False)
    inv = body.matrix_world.inverted().to_3x3()

    def key(name: str, move) -> None:
        k = body.shape_key_add(name=name, from_mix=False)
        for i, c in enumerate(co):
            d = c - centre
            if d.y > 0.06:  # back of the head never moves
                continue
            off = move(d, (d.x ** 2 + (d.z * 1.4) ** 2) ** 0.5)
            if off is not None:
                k.data[i].co = me.vertices[i].co + inv @ off

    def open_(d, r):
        w = _falloff(r, MOUTH_R * 1.25)
        if not w or d.z > 0.004:
            return None
        return Vector((0.0, 0.004, -0.016)) * w  # lower lip and jaw drop, slightly back

    def wide(d, r):
        w = _falloff(r, MOUTH_R)
        return Vector((d.x * 0.35, 0.0, 0.0)) * w if w else None

    def round_(d, r):
        w = _falloff(r, MOUTH_R)
        return Vector((-d.x * 0.35, -0.006, 0.0)) * w if w else None

    def corners(lift: float):
        def move(d, r):
            w = _falloff(r, MOUTH_R) * min(1.0, abs(d.x) / 0.025)
            return Vector((d.x * 0.12, 0.0, lift)) * w if w else None
        return move

    key("open", open_)
    key("wide", wide)
    key("round", round_)
    key("smile", corners(0.006))
    key("frown", corners(-0.006))
    for b in brows:
        b.shape_key_add(name="Basis", from_mix=False)
        up = b.shape_key_add(name="brow_up", from_mix=False)
        tilt = b.shape_key_add(name="brow_in_up", from_mix=False)
        up.slider_min = tilt.slider_min = -1.5
        for i, v in enumerate(b.data.vertices):
            up.data[i].co = v.co + inv @ Vector((0, 0, BROW_UP_M))
            x = abs((b.matrix_world @ v.co).x)
            tilt.data[i].co = v.co + inv @ Vector((0, 0, 0.007 * max(-0.4, 1 - x / 0.035)))
    if eyes is not None:
        eyes.shape_key_add(name="Basis", from_mix=False)
        blink = eyes.shape_key_add(name="blink", from_mix=False)
        ez = rig.eyes[2]
        for i, v in enumerate(eyes.data.vertices):
            w = eyes.matrix_world @ v.co
            blink.data[i].co = v.co + inv @ Vector((0, 0, (ez - w.z) * 0.9))
    rig.face = {"body": body, "eyes": eyes, "brows": brows,  # type: ignore[attr-defined]
                "mouth": _mouth_interior(rig, body, co, centre)}


MOUTH_HALF_W = 0.021  # half the painted mouth's width


def _mouth_interior(rig: KitRig, body: bpy.types.Object, co: list[Vector], centre: Vector) -> bpy.types.Object:
    """The dark inside of the mouth: the kit's face is one closed skin, so an "open" lip shape only stretches it.
    A thin curved lens on the lip line, collapsed at rest (invisible), opens with the same keys as the lips."""
    cz = centre.z

    def surface_y(x: float) -> float:
        near = [c.y for c in co if abs(c.x - x) < 0.006 and abs(c.z - cz) < 0.008 and c.y < centre.y + 0.03]
        return (min(near) if near else centre.y - 0.01) - 0.0015

    n = 13
    xs = [-MOUTH_HALF_W + 2 * MOUTH_HALF_W * i / (n - 1) for i in range(n)]
    bm = bmesh.new()
    top = [bm.verts.new((x, surface_y(x), cz + 0.0002)) for x in xs]
    bot = [bm.verts.new((x, surface_y(x), cz - 0.0002)) for x in xs]
    for i in range(n - 1):
        bm.faces.new((top[i], top[i + 1], bot[i + 1], bot[i]))
    o = _mesh_obj("kit_mouth", bm, _material("mouth_inside", "#3B1518", 0.9), body.users_collection[0],
                  rig.armature, "Head")
    o.shape_key_add(name="Basis", from_mix=False)
    shapes = {"open": (1.0, 0.016), "wide": (1.3, 0.0), "round": (0.6, 0.004)}
    for name, (width, gape) in shapes.items():
        key = o.shape_key_add(name=name, from_mix=False)
        for i, v in enumerate(o.data.vertices):
            t = v.co.x / MOUTH_HALF_W
            lens = 1 - t * t  # open widest in the middle, closed at the corners
            dz = -gape * lens if v.co.z < cz else gape * 0.2 * lens  # the lower lip drops, the upper barely moves
            key.data[i].co = Vector((v.co.x * width, v.co.y, v.co.z + dz))
    return o


def build_kit_character(ident: dict, library: Path, collection: bpy.types.Collection, plan: KitPlan) -> KitRig:
    """A dressed kit character at the origin, facing -Y, at rest. Scale and body plan are applied on the armature."""
    parts = _import(library / plan.body)
    arm = next(o for o in parts if o.type == "ARMATURE")
    meshes = [o for o in parts if o.type == "MESH"]
    body = next(o for o in meshes if o.name.lower().startswith("superhero"))
    extra: list[bpy.types.Object] = []
    if plan.outfit is not None:
        _head_only(body)
        extra += _import(library / plan.outfit)
    for h in plan.hair:
        extra += _import(library / h)
    for o in extra:
        if o.type != "MESH":
            continue
        if any(tag in o.name for tag in plan.hide):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        mod = next((m for m in o.modifiers if m.type == "ARMATURE"), None)
        o.parent = arm
        o.matrix_parent_inverse.identity()
        if mod is not None:
            mod.object = arm
        meshes.append(o)
    for o in extra:
        try:
            if o.type == "ARMATURE":
                bpy.data.objects.remove(o, do_unlink=True)
        except ReferenceError:
            pass
    for o in [arm, *meshes]:  # into the character's collection
        for c in list(o.users_collection):
            c.objects.unlink(o)
        collection.objects.link(o)
    arm.name = f"kit_{ident.get('id', 'character')}"
    _dress_materials(meshes, plan)

    head = [o for o in meshes if o is body or "Eye" in o.name]
    lo, hi = _world_box(head)
    eyes = next((o for o in meshes if o.name.startswith("Eyes")), None)
    elo, ehi = _world_box([eyes]) if eyes else (lo, hi)
    torso = [o for o in meshes if "Body" in o.name and o is not body]
    tlo, _ = _world_box(torso) if torso else (Vector((0, -0.14, 0)), hi)
    rig = KitRig(id=str(ident.get("id", "character")), armature=arm, meshes=meshes, plan=plan, head_top=hi.z,
                 face_front=lo.y, eyes=tuple((elo + ehi) / 2))
    rig.torso_front = tlo.y  # type: ignore[attr-defined]
    rig.torso_front_at = _torso_front(meshes)  # type: ignore[attr-defined]
    rig.accessories_used = _accessories(rig, collection)
    _add_face_keys(rig, body, eyes, [o for o in meshes if o.name.startswith("Eyebrows")])

    arm.scale = (plan.scale,) * 3
    pb = arm.pose.bones
    if plan.head_gain != 1.0 and "Head" in pb:
        pb["Head"].scale = (plan.head_gain,) * 3
    if plan.torso != 1.0:
        for name in ("clavicle_l", "clavicle_r", "neck_01", "thigh_l", "thigh_r"):  # wider torso, not bigger limbs
            if name in arm.data.bones:
                arm.data.bones[name].inherit_scale = "NONE"
        for name in ("pelvis", "spine_01", "spine_02", "spine_03"):
            if name in pb:
                pb[name].scale = (plan.torso, 1.0, plan.torso)  # girth only: bone Y is the bone's length
    return rig


__all__ = ["KitRig", "build_kit_character"]
