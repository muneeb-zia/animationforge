"""3D eyes and brows on a toy character (bpy): eyeballs, irises with glints, lids with a lash line, and brows.

``rigface`` says what every part does on every frame; this builds the parts and keys them. Each part is its own object
parented to the head bone, so it turns with the head, and its origin is where it pivots: a lid turns about its eye's
middle line, a pupil slides over its eye, a brow rises and tilts about its centre. The parent inverse is the head bone's
rest frame, so every part is placed in the same armature coordinates the body is built in.
"""

from __future__ import annotations

import math
from typing import Any

import bpy
from mathutils import Euler, Matrix, Vector

from forge_blender_runtime import rigface, styles, toonface
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import adjust

INK = "#2A1A1E"
IRIS_COLOR = "#26181E"
BLANK = (5.0, 5.0, 0.0)  # a painted layer's offset that shows nothing (the texture clips to transparent)
GLASSES_RIM = 0.106      # the top of a pair of glasses above the eye's centre (``toon``: lens 0.094 plus the rim)
IRIS_R = 1.035  # over the eyeball, with room for a resizing iris to sag (keys blend in straight lines)
GLINTS = ((-0.32, 0.40, 0.34), (0.34, -0.38, 0.16))  # (x, z, size) as shares of the iris, light from the upper left


def _cap(pm: PartMesh, radius: float, toward: Vector, half_width: float, mat, seg: int = 32) -> list:
    """The part of a sphere round the eye's centre within *half_width* (unit eye) of the direction *toward*."""
    d = toward.normalized()
    turn = Vector((0.0, 0.0, 1.0)).rotation_difference(d).to_matrix().to_4x4()  # the sphere's pole on the cap's middle,
    verts = pm.sphere(radius, turn, mat, seg=seg, rings=seg)                     # so the cap is round rings, not a star
    pm.cut(verts, d * (radius * math.sqrt(max(0.0, 1.0 - half_width**2))), d)
    return verts


def _iris(pm: PartMesh, iris, glint) -> None:
    ir = rigface.IRIS
    _cap(pm, IRIS_R, Vector((0.0, -1.0, 0.0)), ir, iris, seg=36)
    for gx, gz, size in GLINTS:
        x, z = gx * ir, gz * ir
        _cap(pm, IRIS_R + 0.012, Vector((x, -math.sqrt(1.0 - x * x - z * z), z)), size * ir, glint, seg=48)


def _pupil_keys(o: bpy.types.Object) -> None:
    """Two shape keys that make the iris smaller or bigger by sliding it over the ball (``rigface.resize_on_ball``)."""
    o.shape_key_add(name="Basis", from_mix=False)
    for name, scale in (("pupil_small", rigface.PUPIL_SMALL), ("pupil_big", rigface.PUPIL_BIG)):
        key = o.shape_key_add(name=name, from_mix=False)
        for i, v in enumerate(o.data.vertices):
            key.data[i].co = rigface.resize_on_ball(tuple(v.co), scale)


def _front_y(plan: dict, x: float, z: float) -> float:
    h = plan["head"]
    return -toonface.superellipse_y(x, z - h["z"], h["rx"], h["ry"], h["rz"], h["e"])


def _on_head(o: bpy.types.Object, armature: bpy.types.Object, at: tuple[float, float, float]) -> bpy.types.Object:
    """Parent *o* to the head bone so that its location is in the armature's rest coordinates."""
    bone = armature.data.bones["head"]
    o.parent = armature
    o.parent_type = "BONE"
    o.parent_bone = "head"
    o.matrix_parent_inverse = (bone.matrix_local @ Matrix.Translation((0.0, bone.length, 0.0))).inverted()
    o.location = at
    o.rotation_mode = "XYZ"
    return o


def _object(pm: PartMesh, name: str, collection: bpy.types.Collection, armature: bpy.types.Object,
            at: tuple[float, float, float]) -> bpy.types.Object:
    o = _on_head(pm.to_object(name, collection), armature, at)
    o.visible_shadow = False  # a brow's shadow on the face reads as dirt
    return o


def _in_eye(pm: PartMesh, name: str, collection: bpy.types.Collection, root: bpy.types.Object) -> bpy.types.Object:
    """A part of one eye, built in the round unit eye and flattened by its root's scale."""
    o = pm.to_object(name, collection)
    o.parent = root
    o.matrix_parent_inverse.identity()
    o.rotation_mode = "XYZ"
    o.visible_shadow = False
    return o


def geometry(plan: dict) -> dict[str, Any]:
    """Where each eye and brow sits and how big it is, in armature coordinates."""
    h = plan["head"]
    fw, fh = h["face_w"], h["face_h"]
    ex, ez = toonface.face_point(rigface.EYE_U, rigface.EYE_V, fw, fh, h["z"])
    erx, erz = rigface.EYE_RU * 2 * fw, rigface.EYE_RV * 2 * fh
    ery = erx * rigface.DEPTH
    bx, bz = toonface.face_point(rigface.EYE_U, rigface.BROW_V, fw, fh, h["z"])
    brow_r = 0.017 * 2 * fh
    if any("glasses" in a or "spectacle" in a for a in plan.get("accessories", [])):
        bz = max(bz, ez + GLASSES_RIM + brow_r + 0.012)  # brows sit above the frames, where they can be seen
    out: dict[str, Any] = {"rx": erx, "rz": erz, "ry": ery, "brow_half": rigface.BROW_HALF * 2 * fw, "brow_r": brow_r}
    for side, s in (("L", 1.0), ("R", -1.0)):
        x = s * ex
        out[side] = {"eye": (x, _front_y(plan, x, ez) + ery * 0.3, ez),
                     "brow": (s * bx, _front_y(plan, s * bx, bz) - 0.006, bz)}
    return out


def build(plan: dict, style: str, collection: bpy.types.Collection, armature: bpy.types.Object, name: str) -> dict:
    """The parts of both eyes and both brows, at rest (open, neutral)."""
    g = geometry(plan)
    erx, ery, erz = g["rx"], g["ry"], g["rz"]
    white = styles.material(style, "eye", "#FFFDF8")
    iris = styles.material(style, "iris", IRIS_COLOR)
    glint = styles.material(style, "catchlight", "#FFFFFF")
    lid_skin = styles.material(style, "skin", adjust(plan["skin"], light=0.93))  # a shade under the fur, so a lid reads
    ink = styles.material(style, "plastic", INK)
    brow = styles.material(style, "hair", plan["brow"])
    parts: dict[str, Any] = {"geometry": g}
    lid = rigface.LID_GROW
    for side, s in (("L", 1.0), ("R", -1.0)):
        center = g[side]["eye"]
        # the eye is built round, radius 1, and its root flattens it to the painted eye's size: a round lid turning about a
        # round eye always hugs it, and the root's scale keeps that true for the flattened eye
        root = bpy.data.objects.new(f"{name}_eyes_{side}", None)
        collection.objects.link(root)
        _on_head(root, armature, center)
        root.scale = (erx, ery, erz)

        pm = PartMesh()
        pm.superellipsoid((1.0, 1.0, 1.0), 1.0, trs(), white, cuts=10)
        eye = _in_eye(pm, f"{name}_eye_{side}", collection, root)

        pm = PartMesh()  # the iris and the two glints a painted eye has, lying on the ball so the lids close over them
        _iris(pm, iris, glint)
        pupil = _in_eye(pm, f"{name}_pupil_{side}", collection, root)
        _pupil_keys(pupil)

        lids = {}
        for which, keep in (("up", (0, 0, 1)), ("lo", (0, 0, -1))):
            pm = PartMesh()
            verts = pm.superellipsoid((lid, lid, lid), 1.0, trs(), lid_skin, cuts=10)
            pm.cut(verts, (0, 0, 0), keep)
            ring = pm.torus(lid, 0.075 if which == "up" else 0.04, trs(), ink, seg=40, ring=6)
            pm.cut(ring, (0, 0, 0), (0, -1, 0))  # the lash line along the lid's front edge only
            lids[which] = _in_eye(pm, f"{name}_lid_{which}_{side}", collection, root)

        bc = g[side]["brow"]
        half, r = g["brow_half"], g["brow_r"]
        pm = PartMesh()  # an arch: outer end, the high middle, the inner end (the inner end points to the nose)
        outer, mid, inner = Vector((s * half, 0.0, -0.012)), Vector((0.0, 0.0, 0.006)), Vector((-s * half, 0.0, -0.008))
        for p in (outer, inner):
            p.y = _front_y(plan, bc[0] + p.x, bc[2] + p.z) - 0.006 - bc[1]
        pm.capsule(outer, mid, r, brow, r_end=r * 0.95)
        pm.capsule(mid, inner, r * 0.95, brow, r_end=r * 1.05)
        brow_obj = _object(pm, f"{name}_brow_{side}", collection, armature, bc)
        parts[side] = {"root": root, "eye": eye, "pupil": pupil, "lid_up": lids["up"], "lid_lo": lids["lo"],
                       "brow": brow_obj, "center": center, "brow_at": bc, "sign": s}
    pose(parts, rigface.track([{"eyes": "open", "brows": "neutral"}], 24.0)[0])
    return parts


def _transforms(parts: dict, frame: dict) -> dict[str, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """(location, rotation in radians, scale) of every part for one ``rigface.track`` frame."""
    g = parts["geometry"]
    out = {}
    eyes, brows = frame.get("eyes"), frame.get("brows")
    for side in rigface.SIDES:
        p = parts[side]
        s, center = p["sign"], p["center"]
        if eyes is None:  # a drawn eye this frame: the whole 3D eye hides with its root
            out[f"{side}.root"] = (center, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        else:
            e = eyes[side]
            size = e["size"]
            out[f"{side}.root"] = (center, (0.0, 0.0, 0.0), (g["rx"] * size, g["ry"] * size, g["rz"] * size))
            turn_x, turn_z = rigface.look_angles(e["x"], e["y"])  # the iris rolls over the ball to look
            out[f"{side}.pupil"] = ((0.0, 0.0, 0.0), (math.radians(turn_x), 0.0, math.radians(turn_z)), (1.0, 1.0, 1.0))
            tilt = math.radians(s * e["tilt"])
            out[f"{side}.lid_up"] = ((0.0, 0.0, 0.0), (math.radians(rigface.lid_angle(e["up"], True)), tilt, 0.0), (1.0,) * 3)
            out[f"{side}.lid_lo"] = ((0.0, 0.0, 0.0), (math.radians(rigface.lid_angle(e["lo"], False)), 0.0, 0.0), (1.0,) * 3)
        bx, by, bz = p["brow_at"]
        if brows is None:
            out[f"{side}.brow"] = ((bx, by, bz), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        else:
            b = brows[side]
            out[f"{side}.brow"] = ((bx, by, bz + b["raise"] * 2 * g["rz"]), (0.0, math.radians(s * b["tilt"]), 0.0), (1.0, 1.0, 1.0))
    return out


def _part(parts: dict, key: str) -> bpy.types.Object:
    side, name = key.split(".")
    return parts[side][name]


def _sizes(parts: dict, frame: dict) -> dict[str, tuple[float, float]]:
    """(small, big) pupil shape-key values per eye; a drawn eye keeps its last ones (it is hidden anyway)."""
    eyes = frame.get("eyes")
    return {} if eyes is None else {side: rigface.pupil_keys(eyes[side]["pupil"]) for side in rigface.SIDES}


def pose(parts: dict, frame: dict) -> None:
    """Set every part for one frame (stills and casting sheets)."""
    for key, (loc, rot, scale) in _transforms(parts, frame).items():
        o = _part(parts, key)
        o.location, o.rotation_euler, o.scale = loc, Euler(rot, "XYZ"), scale
    for side, (small, big) in _sizes(parts, frame).items():
        blocks = parts[side]["pupil"].data.shape_keys.key_blocks
        blocks["pupil_small"].value, blocks["pupil_big"].value = small, big


def bake(baker, parts: dict, frames: list[dict], frame_start: int = 1) -> None:
    """Key every part on every frame (``rigface.track``): values already eased, so plain keys play smoothly."""
    for i, frame in enumerate(frames):
        f = frame_start + i
        for key, (loc, rot, scale) in _transforms(parts, frame).items():
            o = _part(parts, key)
            baker.vector(o, "location", f, loc)
            baker.vector(o, "rotation_euler", f, rot)
            baker.vector(o, "scale", f, scale)
        for side, (small, big) in _sizes(parts, frame).items():
            keys = parts[side]["pupil"].data.shape_keys
            baker.add(keys, 'key_blocks["pupil_small"].value', 0, f, small)
            baker.add(keys, 'key_blocks["pupil_big"].value', 0, f, big)


__all__ = ["BLANK", "bake", "build", "geometry", "pose"]
