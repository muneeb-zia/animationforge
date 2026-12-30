"""Toy characters (bpy): chunky rigid parts on our 21-bone skeleton, with a painted face that swaps per beat.

Every part is a rounded primitive skinned 100 % to one bone: nothing clips or stretches, and the whole body can squash
and stretch. It uses the same skeleton as the ``toy`` profile, so every clip, the foot lock, the hand contacts and the
QC work unchanged. Only the body and the face are new.

The face is one material on the front of the head: five painted atlases (``toonface``) layered over the skin colour.
The UVs are a straight projection from the front, clamped, so nothing outside the face region can reach a neighbouring
cell. Changing an expression only moves a texture offset, keyed per frame.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bpy

from forge_blender_runtime import styles, toonface
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import adjust
from forge_blender_runtime.toonplan import plan_toon

LAYER_ORDER = ("decal", "extras", "mouth", "eyes", "brows")  # bottom to top
OUTLINE = 0.011  # m: the ink line round a character in the toon style (about 1 % of a child's height)


def atlas_path(layer: str) -> Path:
    lib = Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")
    return lib / toonface.ATLAS_DIR / f"v{toonface.ATLAS_VERSION}" / f"{layer}.png"


def _image(layer: str) -> bpy.types.Image:
    img = bpy.data.images.load(str(atlas_path(layer)), check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.alpha_mode = "STRAIGHT"
    return img


def _face_material(name: str, plan: dict, style: str) -> bpy.types.Material:
    """The skin, with the five painted layers on top. Same surface as the skin, so the seam never shows."""
    mat = styles.material(style, "skin", plan["skin"]).copy()
    mat.name = f"{name}_face"
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        skin = bsdf.inputs["Base Color"].default_value[:]
        target = bsdf.inputs["Base Color"]
    else:  # the toon style: the painted colour goes into the cel bands' multiply (styles._toon)
        skin = nt.nodes["toon_color"].outputs[0].default_value[:]
        target = nt.nodes["toon_bands"].inputs[6]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    prev = None
    from forge_blender_runtime.colors import hex_to_linear

    for layer in LAYER_ORDER:
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.name = f"map_{layer}"
        sx, sy = toonface.cell_scale(layer)
        mapping.inputs["Scale"].default_value = (sx, sy, 1.0)
        first = plan["decal"] if layer == "decal" else toonface.LAYERS[layer][0]
        ox, oy = toonface.cell_offset(layer, first if first in toonface.LAYERS[layer] else toonface.LAYERS[layer][0])
        mapping.inputs["Location"].default_value = (ox, oy, 0.0)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = _image(layer)
        tex.extension = "CLIP"
        tex.interpolation = "Linear"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.name = f"mix_{layer}"
        nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
        nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
        if prev is None:
            mix.inputs[6].default_value = skin
        else:
            nt.links.new(prev, mix.inputs[6])
        if layer == "brows":  # brows take the character's own colour
            mix.inputs[7].default_value = hex_to_linear(plan["brow"])
        else:
            nt.links.new(tex.outputs["Color"], mix.inputs[7])
        prev = mix.outputs[2]
    nt.links.new(prev, target)
    return mat


def _face_mass(body: bpy.types.Object, plan: dict) -> None:
    """Shape keys under the painted face (``facemass``): a jaw and cheeks sculpted on the head's own surface."""
    from forge_blender_runtime import facemass

    att = body.data.attributes.get("head_shell")
    if att is None:
        return
    shell = [i for i, d in enumerate(att.data) if d.value]
    if not shell:
        return
    body.shape_key_add(name="Basis", from_mix=False)
    keys = {k: body.shape_key_add(name=f"fm_{k}", from_mix=False) for k in facemass.KEYS}
    for i in shell:
        co = body.data.vertices[i].co
        for k, (dx, dy, dz) in facemass.offsets((co.x, co.y, co.z), plan["head"]).items():
            keys[k].data[i].co = (co.x + dx, co.y + dy, co.z + dz)


def _head(pm: PartMesh, plan: dict, skin, face) -> None:
    h = plan["head"]
    # the head's own surface, marked so the face's jaw and cheeks shape it (``facemass``) and not the hair or ears. The layer
    # comes first: adding a layer to a bmesh invalidates every vertex already taken from it.
    shell = pm.bm.verts.layers.int.get("head_shell") or pm.bm.verts.layers.int.new("head_shell")
    pm.deform = pm.bm.verts.layers.deform.verify()
    verts = pm.superellipsoid((h["rx"], h["ry"], h["rz"]), h["e"], trs((0, 0, h["z"])), skin, "head", cuts=22)
    for v in verts:
        v[shell] = 1
    uv = pm.bm.loops.layers.uv.verify()
    slot = pm._slot(face)
    for f in {f for v in verts for f in v.link_faces}:
        if f.calc_center_median().y < -0.02:
            f.material_index = slot
        for loop in f.loops:
            co = loop.vert.co
            u = 0.5 + co.x / (2 * h["face_w"])
            v = 0.5 + (co.z - h["z"]) / (2 * h["face_h"])
            loop[uv].uv = (min(max(u, 0.002), 0.998), min(max(v, 0.002), 0.998))


def _front_y(plan: dict, x: float, z: float) -> float:
    """Y of the head's front surface at (x, z)."""
    h = plan["head"]
    return -toonface.superellipse_y(x, z - h["z"], h["rx"], h["ry"], h["rz"], h["e"])


def _hair_cap(pm: PartMesh, plan: dict, mat, *, front: float = 0.62, tilt: float = 0.55, grow: float = 1.075) -> None:
    """Hair as a slightly larger copy of the head, cut by a plane sloping from the brow line down to the nape."""
    h = plan["head"]
    verts = pm.superellipsoid((h["rx"] * grow, h["ry"] * grow, h["rz"] * grow), h["e"], trs((0, 0, h["z"])), mat, "head",
                              cuts=14)
    hairline = h["z"] + h["rz"] * front
    pm.cut(verts, (0, -h["ry"], hairline), (0, tilt, 1.0))


def _hair(pm: PartMesh, plan: dict, style: str) -> None:
    hair = plan["hair"]
    name = hair["style"]
    if name == "none":
        return
    mat = styles.material(style, "hair", hair["color"])
    h = plan["head"]
    rx, ry, rz, z = h["rx"], h["ry"], h["rz"], h["z"]
    top = z + rz

    def blob(x, y, zz, r, sx=1.0, sy=1.0, sz=1.0, bone="head"):
        pm.superellipsoid((r * sx, r * sy, r * sz), 0.9, trs((x, y, zz)), mat, bone, cuts=6)

    if name == "side_puffs":  # a bald crown with cloud-like puffs above the ears
        for s in (1, -1):
            blob(s * (rx + 0.015), 0.04, z + 0.05, 0.09, 0.85, 1.05, 1.0)
            blob(s * (rx - 0.02), 0.13, z - 0.005, 0.07)
        return
    if name in ("short", "swoop", "bob", "pigtails", "bun", "ponytail", "long", "spiky"):
        _hair_cap(pm, plan, mat)
    if name == "short":
        for x, dz in ((-0.1, 0.0), (0.0, 0.022), (0.1, 0.0)):
            blob(x, -ry * 0.55, top - 0.02 + dz, 0.075, 1.1, 0.8, 0.7)
    elif name == "swoop":
        pm.superellipsoid((rx * 0.74, 0.11, 0.075), 0.6, trs((0.05, -ry * 0.72, top - 0.04), rot=(-20, 10, -12)), mat,
                          "head", cuts=8)
        blob(-rx * 0.62, -ry * 0.25, top - 0.035, 0.09, 1.0, 1.2, 0.8)
    elif name == "flat_top":
        pm.superellipsoid((rx * 0.97, ry * 0.95, 0.105), 0.42, trs((0, 0.015, top - 0.012)), mat, "head", cuts=8)
        for s in (1, -1):
            pm.superellipsoid((0.042, ry * 0.75, rz * 0.5), 0.6, trs((s * (rx - 0.012), 0.05, z + 0.09)), mat, "head",
                              cuts=5)
    elif name == "bob":
        pm.superellipsoid((rx * 1.1, ry * 1.04, rz * 0.82), 0.72, trs((0, 0.075, z - 0.03)), mat, "head", cuts=10)
        for s in (1, -1):
            pm.superellipsoid((0.075, 0.11, rz * 0.72), 0.75, trs((s * (rx - 0.005), -ry * 0.28, z - 0.055)), mat, "head",
                              cuts=6)
    elif name == "pigtails":
        tie = styles.material(style, "plastic", plan["accent"])
        for s in (1, -1):
            blob(s * (rx + 0.1), 0.02, z + 0.02, 0.11, 0.9, 0.95, 1.2)
            blob(s * (rx + 0.135), 0.03, z - 0.105, 0.075, 0.9, 0.95, 1.15)
            pm.sphere(0.034, trs((s * (rx + 0.022), 0.0, z + 0.08)), tie, "head", seg=12, rings=8)
    elif name == "bun":
        blob(0, 0.03, top + 0.075, 0.115)
        pm.torus(0.066, 0.016, trs((0, 0.03, top + 0.0)), styles.material(style, "plastic", plan["accent"]), "head",
                 seg=18, ring=6)
    elif name == "puffs":  # two big round puffs on top of the head, on a thin cap
        _hair_cap(pm, plan, mat, front=0.72)
        tie = styles.material(style, "plastic", plan["accent"])
        for s in (1, -1):
            sec = "sec.L" if s > 0 else "sec.R"
            blob(s * rx * 0.74, 0.02, top + 0.085, 0.145, bone=sec)
            blob(s * rx * 0.97, 0.02, top + 0.02, 0.09, bone=sec)
            blob(s * rx * 0.47, 0.03, top + 0.16, 0.08, bone=sec)
            pm.torus(0.052, 0.016, trs((s * rx * 0.58, 0.015, top - 0.008), rot=(0, s * 24, 0)), tie, "head", seg=16, ring=6)
    elif name == "curly":
        for i in range(13):
            a = i / 13 * 2 * math.pi
            blob(math.cos(a) * rx * 0.92, 0.04 + math.sin(a) * ry * 0.84, top - 0.03 + 0.04 * math.sin(a * 3 + 1), 0.105)
        blob(0, 0.03, top + 0.03, 0.16, 1.2, 1.1, 0.8)
        for s in (1, -1):
            blob(s * (rx + 0.01), 0.02, z + 0.08, 0.075)
    elif name == "spiky":
        for x, y, lean in ((-0.17, -0.1, -20), (-0.06, -0.13, -8), (0.06, -0.13, 8), (0.17, -0.1, 20), (0.0, 0.04, 0),
                           (-0.15, 0.06, -18), (0.15, 0.06, 18)):
            pm.cylinder(0.07, 0.008, 0.16, trs((x, y, top + 0.015), rot=(-12, lean, 0)), mat, "head", seg=10)
    elif name == "ponytail":
        pm.capsule((0, ry * 0.86, z + 0.17), (0.02, ry + 0.16, z - 0.08), 0.082, mat, "head", r_end=0.05)
        blob(0, ry * 0.8, z + 0.17, 0.09)
    elif name == "long":
        pm.superellipsoid((rx * 1.1, 0.105, rz * 1.32), 0.78, trs((0, ry * 0.62, z - 0.15)), mat, "head", cuts=8)
        for s in (1, -1):
            pm.superellipsoid((0.07, 0.09, rz * 1.02), 0.8, trs((s * (rx + 0.005), -ry * 0.22, z - 0.105)), mat, "head",
                              cuts=6)


def _star(r: float, inner: float = 0.45, n: int = 5) -> list[tuple[float, float]]:
    return [((r if i % 2 == 0 else r * inner) * math.cos(math.radians(90 + i * 180 / n)),
             (r if i % 2 == 0 else r * inner) * math.sin(math.radians(90 + i * 180 / n))) for i in range(2 * n)]


def _heart(s: float) -> list[tuple[float, float]]:
    out = []
    for i in range(32):
        a = i / 32 * 2 * math.pi
        out.append((s * (16 * math.sin(a) ** 3) / 16,
                    s * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 16))
    return list(reversed(out))


def _emblem(pm: PartMesh, plan: dict, style: str, y: float) -> None:
    top = plan["top"]
    if top["emblem"] == "none":
        return
    mat = styles.material(style, "plastic", top["emblem_color"])
    m = trs((0, y, 0.875))
    if top["emblem"] == "star":
        pm.prism(_star(0.082), 0.012, m, mat, "spine")
    elif top["emblem"] == "heart":
        pm.prism(_heart(0.074), 0.012, m, mat, "spine")
    elif top["emblem"] == "circle":
        pm.cylinder(0.07, 0.07, 0.012, trs((0, y, 0.875), rot=(90, 0, 0)), mat, "spine", seg=28)
    elif top["emblem"] == "bolt":
        pm.prism([(0.03, 0.09), (-0.05, -0.01), (-0.004, -0.01), (-0.03, -0.09), (0.055, 0.02), (0.008, 0.02)], 0.012, m,
                 mat, "spine")


def _body(pm: PartMesh, plan: dict, style: str) -> None:
    tx, ty, tz, limb = plan["torso"]
    top = plan["top"]
    bottom = plan["bottom"]
    shirt = styles.material(style, "cloth", top["color"])
    trim = styles.material(style, "cloth", top["trim"])
    legs = styles.material(style, "cloth", bottom["color"])
    skin = styles.material(style, "skin", plan["skin"])
    shoe = styles.material(style, "rubber", plan["shoes"]["color"])
    sole = styles.material(style, "rubber", plan["shoes"]["sole"])
    sock = styles.material(style, "cloth", plan["shoes"]["socks"])
    furry = plan["kind"] == "creature"

    # torso + hips
    chest = pm.superellipsoid((tx, ty, tz), 0.62, trs((0, -0.012 if ty > 0.2 else 0, 0.845)), shirt, "spine", cuts=8)
    seat = pm.superellipsoid((tx * 0.93, ty * 0.96, 0.125), 0.7, trs((0, 0, 0.645)), legs if not furry else shirt, "hips", cuts=6)
    pm.blend_weights(chest, "hips", "spine", 0.70, 0.80)  # a soft waist: chest and seat bend together, not as two blocks
    pm.blend_weights(seat, "hips", "spine", 0.68, 0.80)
    pm.cylinder(0.075, 0.075, 0.1, trs((0, 0, 1.065)), skin if not furry else shirt, "neck", seg=16)
    y_front = -ty - 0.002
    if furry:
        pm.superellipsoid((tx * 0.68, 0.02, tz * 0.72), 0.8, trs((0, y_front + 0.008, 0.82)),
                          styles.material(style, "cloth", plan["belly"]), "spine", cuts=6)
    if top["stripes"]:  # bands around the torso: thin rounded slices a little larger than the torso
        band = styles.material(style, "cloth", top["stripes"])
        for z in (0.935, 0.86, 0.785):  # sized to the torso at that height, so a band never floats or sinks
            k = max(0.0, 1.0 - abs((z - 0.845) / tz) ** (2 / 0.62)) ** (0.62 / 2)
            pm.superellipsoid((tx * k * 1.04, ty * k * 1.05, 0.034), 0.62, trs((0, 0, z)), band, "spine", cuts=8)
    if top["style"] in ("tee", "tank", "sweater", "hoodie"):
        pm.torus(0.082, 0.024, trs((0, -0.006, 1.052)), trim, "spine", seg=22, ring=8)
    if top["style"] == "hoodie":
        pm.superellipsoid((0.18, 0.1, 0.11), 0.85, trs((0, ty * 0.95, 1.02)), shirt, "spine", cuts=6)
        pm.superellipsoid((tx * 0.6, 0.02, 0.06), 0.7, trs((0, y_front + 0.002, 0.73)), trim, "spine", cuts=5)
    if top["style"] == "cardigan":  # an open front with buttons
        pm.superellipsoid((0.05, 0.02, tz * 0.92), 0.7, trs((0, y_front + 0.004, 0.845)), trim, "spine", cuts=5)
        for z in (0.93, 0.85, 0.77):
            pm.sphere(0.016, trs((0, y_front - 0.012, z)), styles.material(style, "plastic", plan["accent"]), "spine",
                      seg=10, rings=6)
    if top["style"] == "overalls":
        pm.superellipsoid((tx * 0.62, 0.02, 0.1), 0.6, trs((0, y_front + 0.002, 0.8)), legs, "spine", cuts=5)
        for s in (1, -1):
            pm.superellipsoid((0.028, 0.018, 0.11), 0.7, trs((s * tx * 0.5, y_front + 0.012, 0.965)), legs, "spine", cuts=4)
    if top["style"] == "dress" or bottom["style"] == "skirt":
        long_dress = top["style"] == "dress"
        mat = shirt if long_dress else legs
        top_z, h = 0.76, 0.44 if long_dress else 0.3
        hem = tx * (1.5 if long_dress else 1.36)
        pm.lathe([(tx * 0.72, top_z), (tx * 0.86, top_z - h * 0.3), (hem * 0.88, top_z - h * 0.78), (hem, top_z - h * 0.95),
                  (hem * 0.98, top_z - h), (hem * 0.86, top_z - h - 0.012)], trs(), mat, "sec.S", seg=72)
    _emblem(pm, plan, style, y_front - 0.003)

    # arms
    long_sleeve = top["style"] in ("hoodie", "sweater", "cardigan") or furry
    arm_r = 0.078 * limb
    sleeve_to = 0.745 if long_sleeve else 0.835
    for side, s in (("L", 1), ("R", -1)):
        # one soft tube from the shoulder to the wrist: it bends at the elbow like a vinyl toy's arm, never as two parts
        shoulder, elbow, wrist = (s * 0.255, 0, 0.975), (s * 0.265, 0, 0.745), (s * 0.27, 0, 0.575)
        sleeve_len = 0.975 - sleeve_to
        if top["style"] == "tank":
            profile, dress = [(0.0, arm_r), (0.23, arm_r * 0.94), (0.40, arm_r * 0.86)], [(1.0, skin)]
        elif long_sleeve:
            profile, dress = [(0.0, arm_r * 1.08), (0.23, arm_r * 1.0), (0.40, arm_r * 0.97)], [(1.0, shirt)]
        else:
            profile = [(0.0, arm_r * 1.08), (sleeve_len - 0.006, arm_r * 1.08), (sleeve_len + 0.012, arm_r * 0.92), (0.23, arm_r * 0.9), (0.40, arm_r * 0.86)]
            dress = [(sleeve_len, shirt), (1.0, skin)]
        pm.soft_limb([shoulder, elbow, wrist], profile, [f"upper_arm.{side}", f"forearm.{side}"], dress, root="spine", root_blend=0.07)
        hand = styles.material(style, "cloth", plan["belly"]) if furry else skin
        _hands(pm, side, s, hand)

    # legs
    leg_r = 0.098 * limb
    shorts = bottom["style"] in ("shorts", "skirt")
    hide_legs = top["style"] == "dress"
    for side, s in (("L", 1), ("R", -1)):
        # one soft tube from the hip to the ankle, bending at the knee, its top held by the hips
        hip, knee, ankle = (s * 0.1, 0, 0.6), (s * 0.1, 0, 0.33), (s * 0.1, 0, 0.13)
        bare = skin if not furry else shirt
        if shorts and not hide_legs and bottom["style"] == "shorts":
            profile = [(0.0, leg_r * 1.1), (0.15, leg_r * 1.1), (0.175, leg_r * 0.88), (0.27, leg_r * 0.86), (0.47, leg_r * 0.8)]
            dress = [(0.16, legs), (1.0, bare)]
        elif shorts or hide_legs:
            profile, dress = [(0.0, leg_r * 0.9), (0.27, leg_r * 0.86), (0.47, leg_r * 0.8)], [(1.0, bare)]
        else:
            profile, dress = [(0.0, leg_r), (0.27, leg_r * 0.97), (0.47, leg_r * 0.92)], [(1.0, legs if not furry else shirt)]
        pm.soft_limb([hip, knee, ankle], profile, [f"thigh.{side}", f"shin.{side}"], dress, root="hips", root_blend=0.06)
        if not furry:
            pm.cylinder(leg_r * 0.95, leg_r * 0.95, 0.07, trs((s * 0.1, 0, 0.125)), sock, f"shin.{side}", seg=16)
        foot_mat = styles.material(style, "cloth", plan["belly"]) if furry else shoe
        pm.superellipsoid((0.102, 0.158, 0.068), 0.62, trs((s * 0.1, -0.05, 0.078)), foot_mat, f"foot.{side}", cuts=6)
        if not furry:
            pm.superellipsoid((0.104, 0.162, 0.024), 0.5, trs((s * 0.1, -0.05, 0.026)), sole, f"foot.{side}", cuts=5)


def _hands(pm: PartMesh, side: str, s: float, mat) -> None:
    """A real hand: a soft palm on the hand bone, and a thumb and three fingers, each one smooth tube bending at its three
    joints (``hands`` lays them out and poses them). Drawn a little big (``hands.HAND_SIZE``) so a grip reads in a wide.

    It replaced four rigid hand shapes swapped by scale, which could never close round what they held (2026-11-24)."""
    from forge_blender_runtime import hands

    seg = pm.limb_seg
    pm.limb_seg = 12
    palm = hands.palm_center(side)
    pm.superellipsoid(hands.PALM_HALF, 0.78, trs(palm), mat, f"hand.{side}", cuts=7)
    # the heel of the hand meets the wrist without a seam
    pm.superellipsoid((hands.PALM_HALF[0] * 0.92, hands.PALM_HALF[1] * 0.7, 0.03), 0.9,
                      trs((palm[0], palm[1], palm[2] + hands.PALM_HALF[2] * 0.75)), mat, f"hand.{side}", cuts=5)
    for finger in hands.FINGERS:
        pts = hands.finger_points(side, finger, 0.0)
        total = sum(hands.lengths(finger))
        r = hands.radius(finger)
        pm.soft_limb(pts, [(0.0, r), (total * 0.55, r * 0.97), (total, r * hands.TAPER)],
                     [hands.bone_name(finger, i, side) for i in range(3)], [(total + 1.0, mat)],
                     step=0.006, blend=0.008, root=f"hand.{side}", root_blend=0.008, cap_start=True, cap_end=True)
    pm.limb_seg = seg


def _creature_parts(pm: PartMesh, plan: dict, style: str) -> None:
    """A pup, kitty, bunny, bear or fox: ears, a nose and a tail on the toy body."""
    h = plan["head"]
    fur = styles.material(style, "cloth", plan["top"]["color"])
    dark = styles.material(style, "cloth", plan["hair"]["color"])
    inner = styles.material(style, "cloth", plan["belly"])
    nose = styles.material(style, "glossy", "#2A1E1E")
    species = plan["species"]
    z, rx = h["z"], h["rx"]
    y0 = _front_y(plan, 0.0, z - 0.0)
    pm.superellipsoid((0.042, 0.03, 0.03), 0.8, trs((0, y0 - 0.008, z - 0.03)), nose, "head", cuts=4)
    for s in (1, -1):
        if species == "pup":  # big floppy ears: the silhouette is the character
            pm.superellipsoid((0.085, 0.05, 0.2), 0.85, trs((s * (rx + 0.04), 0.0, z + 0.03), rot=(0, s * 12, 0)), dark,
                              "sec.L" if s > 0 else "sec.R", cuts=6)
        elif species == "kitty":
            pm.cylinder(0.115, 0.012, 0.2, trs((s * rx * 0.68, 0, z + h["rz"] + 0.045), rot=(0, s * 12, 0)), fur, "head", seg=4)
            pm.cylinder(0.07, 0.008, 0.13, trs((s * rx * 0.68, -0.04, z + h["rz"] + 0.03), rot=(0, s * 12, 0)), inner, "head",
                        seg=4)
        elif species == "fox":  # taller, wider-set pointed ears than a kitty's: the fox's silhouette
            pm.cylinder(0.125, 0.01, 0.27, trs((s * rx * 0.66, 0, z + h["rz"] + 0.07), rot=(0, s * 14, 0)), fur, "head", seg=4)
            pm.cylinder(0.075, 0.006, 0.18, trs((s * rx * 0.66, -0.045, z + h["rz"] + 0.05), rot=(0, s * 14, 0)), inner, "head",
                        seg=4)
        elif species == "bunny":
            pm.superellipsoid((0.065, 0.045, 0.21), 0.85, trs((s * 0.13, 0.0, z + h["rz"] + 0.15), rot=(0, s * 7, 0)), fur, "head",
                              cuts=6)
            pm.superellipsoid((0.036, 0.015, 0.15), 0.85, trs((s * 0.13, -0.038, z + h["rz"] + 0.15), rot=(0, s * 7, 0)), inner,
                              "head", cuts=4)
        else:
            pm.superellipsoid((0.09, 0.05, 0.09), 0.9, trs((s * rx * 0.78, 0.0, z + h["rz"] * 0.92)), fur, "head", cuts=5)
    if species == "pup":
        pm.capsule((0, 0.14, 0.68), (0, 0.33, 0.86), 0.042, dark, "hips", r_end=0.055)
    elif species == "bunny":
        pm.sphere(0.09, trs((0, 0.2, 0.66)), inner, "hips", seg=14, rings=8)
    elif species == "fox":  # a big bushy tail swept up behind, with a cream tip
        pm.superellipsoid((0.085, 0.16, 0.09), 0.92, trs((0, 0.27, 0.74), rot=(-38, 0, 0)), fur, "hips", cuts=6)
        pm.sphere(0.075, trs((0, 0.4, 0.86)), inner, "hips", seg=14, rings=8)
    else:
        pm.capsule((0, 0.14, 0.66), (0, 0.32, 0.72), 0.045, fur, "hips", r_end=0.03)


def _accessories(pm: PartMesh, plan: dict, style: str) -> tuple[list[str], list[str]]:
    used, unmapped = [], []
    h = plan["head"]
    z, rx, ry, rz = h["z"], h["rx"], h["ry"], h["rz"]
    top = z + rz
    accent = plan["accent"]
    tx, ty, tz, _ = plan["torso"]
    for raw in plan["accessories"]:
        a = raw.lower()
        if "glasses" in a or "spectacle" in a:
            frame = styles.material(style, "plastic", "#2B2B36")
            ex, ez = toonface.face_point(0.69, 0.44, h["face_w"], h["face_h"], z)
            rim = 0.006 if style == "toon" else 0.012  # the toon style's ink line doubles a frame: draw it thinner
            for s in (1, -1):
                pm.torus(0.094, rim, trs((s * ex, _front_y(plan, ex, ez) - 0.016, ez), rot=(90, 0, 0)), frame, "head", seg=28, ring=8)
                pm.capsule((s * (ex + 0.092), _front_y(plan, ex, ez) - 0.008, ez), (s * rx * 0.99, -0.02, ez + 0.01), 0.008, frame, "head")
            pm.capsule((-ex + 0.09, _front_y(plan, 0.0, ez) - 0.022, ez + 0.012), (ex - 0.09, _front_y(plan, 0.0, ez) - 0.022, ez + 0.012), 0.009, frame, "head")
        elif "cap" in a:
            mat = styles.material(style, "cloth", accent)
            verts = pm.superellipsoid((rx * 1.06, ry * 1.08, rz * 0.92), h["e"], trs((0, 0.0, z + rz * 0.26)), mat, "head", cuts=12)
            pm.cut(verts, (0, 0, z + rz * 0.5), (0, 0.18, 1.0))
            pm.superellipsoid((rx * 0.72, 0.15, 0.024), 0.75, trs((0, -ry - 0.09, z + rz * 0.58), rot=(-8, 0, 0)), mat, "head", cuts=6)
        elif "hat" in a:
            mat = styles.material(style, "cloth", accent)
            pm.cylinder(rx * 1.3, rx * 1.3, 0.03, trs((0, 0, top - 0.02)), mat, "head", seg=32)
            pm.superellipsoid((rx * 0.78, ry * 0.8, 0.12), 0.7, trs((0, 0, top + 0.08)), mat, "head", cuts=8)
        elif "bow" in a:
            mat = styles.material(style, "plastic", accent)
            bx, bz = rx * 0.55, top - 0.005
            for s in (1, -1):
                pm.superellipsoid((0.085, 0.03, 0.06), 0.8, trs((bx + s * 0.08, -0.07, bz), rot=(0, s * 12, 0)), mat, "head", cuts=4)
            pm.sphere(0.03, trs((bx, -0.085, bz)), mat, "head", seg=12, rings=8)
        elif "bandana" in a or "scarf" in a:
            mat = styles.material(style, "cloth", accent)
            pm.torus(0.1, 0.038, trs((0, -0.008, 1.05)), mat, "spine", seg=24, ring=8)
            pm.cylinder(0.11, 0.008, 0.16, trs((0, -ty * 0.88, 0.97), rot=(180, 0, 45)), mat, "spine", seg=4)
        elif "apron" in a:
            mat = styles.material(style, "cloth", accent)
            pm.superellipsoid((tx * 0.72, 0.018, tz * 0.9), 0.6, trs((0, -ty - 0.004, 0.78)), mat, "spine", cuts=5)
        elif "backpack" in a:
            mat = styles.material(style, "cloth", accent)
            pm.superellipsoid((tx * 0.82, 0.095, tz * 0.82), 0.62, trs((0, ty + 0.09, 0.85)), mat, "spine", cuts=6)
        elif "moustache" in a or "mustache" in a:
            mat = styles.material(style, "hair", plan["hair"]["color"])
            for s in (1, -1):
                mx, mz = s * 0.07, z - rz * 0.33
                pm.superellipsoid((0.08, 0.026, 0.032), 0.85, trs((mx, _front_y(plan, mx, mz) - 0.004, mz), rot=(0, s * 12, 0)), mat, "head", cuts=4)
        elif "beard" in a:
            mat = styles.material(style, "hair", plan["hair"]["color"])
            pm.superellipsoid((rx * 0.84, ry * 0.5, rz * 0.34), 0.8, trs((0, -ry * 0.52, z - rz * 0.92)), mat, "head", cuts=7)
        elif "tie" in a:
            mat = styles.material(style, "cloth", accent)
            pm.superellipsoid((0.036, 0.012, 0.11), 0.75, trs((0, -ty - 0.006, 0.9)), mat, "spine", cuts=3)
        else:
            unmapped.append(raw)
            continue
        used.append(raw)
    return used, unmapped


def _details(pm: PartMesh, plan: dict, style: str) -> None:
    h = plan["head"]
    skin = styles.material(style, "skin", plan["skin"])
    z, rx = h["z"], h["rx"]
    if plan["species"]:
        _creature_parts(pm, plan, style)
        return
    if plan["ears"]:
        for s in (1, -1):
            pm.superellipsoid((0.04, 0.052, 0.062), 0.85, trs((s * (rx + 0.005), 0.0, z - 0.012)), skin, "head", cuts=4)
    if plan["nose"]:
        nz = z - h["face_h"] * 0.13
        pm.superellipsoid((0.03, 0.026, 0.025), 0.9, trs((0, _front_y(plan, 0.0, nz) - 0.01, nz)),
                          styles.material(style, "skin", adjust(plan["skin"], light=0.94)), "head", cuts=4)


@dataclass
class ToonRig:
    """Same surface as ``characters.CharacterRig``, plus what the painted face needs."""

    id: str
    armature: bpy.types.Object
    body: bpy.types.Object
    mouth: bpy.types.Object
    kind: str
    accessories_used: list[str]
    accessories_unmapped: list[str]
    face_tree: bpy.types.NodeTree
    plan: dict
    face_parts: dict | None = None  # 3D eyes, lids and brows (``faceparts``) when the design asks for a rigged face


def build_toon(ident: dict, style: str, collection: bpy.types.Collection, armature: bpy.types.Object,
               hidden_mouth: bpy.types.Object) -> ToonRig:
    """Build the toy body around an existing armature (``characters`` makes it, with the hidden lip-sync mouth that
    keeps the animation code uniform)."""
    plan = plan_toon(ident)
    pm = PartMesh()
    pm.limb_seg = 36
    face = _face_material(ident["id"], plan, style)
    skin = styles.material(style, "skin", plan["skin"] if plan["kind"] != "creature" else plan["top"]["color"])
    if plan["kind"] == "creature":
        plan = {**plan, "skin": plan["top"]["color"]}
        face = _face_material(ident["id"], plan, style)
    _head(pm, plan, skin, face)
    _body(pm, plan, style)
    _hair(pm, plan, style)
    _details(pm, plan, style)
    used, unmapped = _accessories(pm, plan, style)
    body = pm.to_object(f"{ident['id']}_body", collection)
    _face_mass(body, plan)
    mod = body.modifiers.new("rig", "ARMATURE")
    mod.object = armature
    mod.use_deform_preserve_volume = True  # dual-quaternion skinning: a soft limb keeps its thickness where it bends
    if style == "toon":  # ink lines round the silhouette (inverted hull), after the skin so they follow every pose
        styles.add_outline(body, OUTLINE)
    body.parent = armature
    parts = None
    if plan["face"] == "rig":
        from forge_blender_runtime import faceparts

        parts = faceparts.build(plan, style, collection, armature, ident["id"])
    rig = ToonRig(id=ident["id"], armature=armature, body=body, mouth=hidden_mouth, kind=plan["kind"],
                  accessories_used=used, accessories_unmapped=unmapped, face_tree=face.node_tree, plan=plan, face_parts=parts)
    if parts is not None:
        set_static_face(rig, "neutral")
    return rig


_VALUE = 'nodes["map_{}"].inputs["Location"].default_value'


def bake_face(baker, rig: ToonRig, track: list[dict[str, str]], frame_start: int = 1, fps: float = 24.0) -> None:
    """Key the texture offsets. Stepped keys, written only when a cell changes: a swap is instant by design. The face's
    mass under the paint (jaw, cheeks: ``facemass``) eases with it."""
    from forge_blender_runtime import facemass

    body = getattr(rig, "body", None)  # a gag's painted face (Pip) has no head of its own to shape
    keys = body.data.shape_keys if body is not None else None
    if keys is not None and "fm_jaw" in keys.key_blocks:
        for i, (jaw, cheeks) in enumerate(facemass.track(track, fps)):
            baker.add(keys, 'key_blocks["fm_jaw"].value', 0, frame_start + i, jaw)
            baker.add(keys, 'key_blocks["fm_cheeks"].value', 0, frame_start + i, cheeks)
    parts = getattr(rig, "face_parts", None)
    if parts:  # 3D eyes and brows: eased keys every frame; the painted eyes show only for the drawn ones (hearts, stars)
        from forge_blender_runtime import faceparts, rigface

        faceparts.bake(baker, parts, rigface.track(track, fps), frame_start)
    last: dict[str, Any] = {}
    for i, cells in enumerate(track):  # noqa: B007
        lift = float(cells.get("lift", 0.0))
        for layer, cell in cells.items():
            if layer == "lift":
                continue
            state = (cell, lift) if layer == "brows" else cell
            if last.get(layer) == state:
                continue
            last[layer] = state
            ox, oy = _painted_offset(rig, layer, cell)
            if layer == "brows" and lift and not parts:  # the brows rise inside their own cell (the texture slides down)
                oy -= lift * toonface.BROW_SHIFT * toonface.cell_scale("brows")[1]
            baker.step(rig.face_tree, _VALUE.format(layer), 0, frame_start + i, ox)
            baker.step(rig.face_tree, _VALUE.format(layer), 1, frame_start + i, oy)


def _painted_offset(rig: ToonRig, layer: str, cell: str) -> tuple[float, float]:
    """The texture offset of a painted layer's cell. With 3D eyes and brows the painted eyes show only the drawn cells
    (hearts, stars ...) and the painted brows never show."""
    if getattr(rig, "face_parts", None):
        from forge_blender_runtime import faceparts, rigface

        if layer == "brows" or (layer == "eyes" and cell not in rigface.PAINTED_EYES):
            return faceparts.BLANK[0], faceparts.BLANK[1]
    return toonface.cell_offset(layer, cell)


def set_static_face(rig: ToonRig, expression: str) -> None:
    eyes, brows, mouth, extras = toonface.expression(toonface.EMOTION_FACE.get(expression, expression))
    for layer, cell in (("eyes", eyes), ("brows", brows), ("mouth", mouth), ("extras", extras)):
        ox, oy = _painted_offset(rig, layer, cell)
        rig.face_tree.nodes[f"map_{layer}"].inputs["Location"].default_value = (ox, oy, 0.0)
    parts = getattr(rig, "face_parts", None)  # a kit character has a face tree but no 3D parts
    if parts is not None:
        from forge_blender_runtime import faceparts, rigface

        faceparts.pose(parts, rigface.track([{"eyes": eyes, "brows": brows}], 24.0)[0])
    keys = rig.body.data.shape_keys if getattr(rig, "body", None) is not None else None
    if keys is not None and "fm_jaw" in keys.key_blocks:  # the face's mass under the paint (``facemass``)
        from forge_blender_runtime import facemass

        jaw, cheeks = facemass.targets({"mouth": mouth, "eyes": eyes})
        keys.key_blocks["fm_jaw"].value = jaw
        keys.key_blocks["fm_cheeks"].value = cheeks


__all__ = ["ToonRig", "atlas_path", "bake_face", "build_toon", "set_static_face"]
