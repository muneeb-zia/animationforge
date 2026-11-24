"""Characters (bpy): a locked identity (kind, colours, accessories, hair) -> a rigged, animatable 3D model.

One armature per character (``rig.SKELETON``), one rigid-skinned body mesh, and a separate mouth mesh that
carries the lip-sync shape keys. Three body plans share the skeleton, so every animation works on all:

* ``human``    — skin, shirt (primary), trousers (secondary), shoes, hair styles 0–2;
* ``robot``    — bevelled metal shell, a dark face screen with glowing accent eyes/brows/mouth, antenna;
* ``creature`` — round furry body with belly patch, muzzle, ears and tail.

The identity dict is the same one the 2D renderer locks at the character gate, which is why a character
keeps its colours and accessories when the film moves from 2D concept sheets to 3D shots.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Vector

from forge_blender_runtime import styles
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import adjust, luminance
from forge_blender_runtime.face import SHAPES
from forge_blender_runtime.rig import (
    HEAD_CENTER,
    HEAD_GAIN,
    HEAD_RADIUS,
    PROFILE,
    SCALE,
    SKELETON,
    TOON_EXTRA_BONES,
    body_scale,
)

HC = Vector(HEAD_CENTER)
ACCESSORY_WORDS = ("hat", "cap", "glasses", "tie", "bow", "scarf", "apron", "backpack", "headphone", "crown",
                   "helmet", "badge", "beard", "moustache", "coat", "shawl")


@dataclass
class CharacterRig:
    id: str
    armature: bpy.types.Object
    body: bpy.types.Object
    mouth: bpy.types.Object
    kind: str
    accessories_used: list[str]
    accessories_unmapped: list[str]


def _armature(name: str, collection: bpy.types.Collection) -> bpy.types.Object:
    data = bpy.data.armatures.new(name + "_rig")
    obj = bpy.data.objects.new(name, data)
    obj.scale = (SCALE, SCALE, SCALE)
    collection.objects.link(obj)
    view_layer = bpy.context.view_layer
    for o in view_layer.objects:
        if o is not None:
            o.select_set(False)
    view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    from forge_blender_runtime import hands

    for bname, parent, head, tail in (SKELETON + TOON_EXTRA_BONES + hands.bones() if PROFILE == "toon" else SKELETON):
        eb = data.edit_bones.new(bname)
        eb.head, eb.tail = head, tail
        eb.roll = 0.0
        if parent:
            eb.parent = data.edit_bones[parent]
            eb.use_connect = False
        eb.use_deform = True
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
    obj.select_set(False)
    return obj


def _face(pm: PartMesh, ident: dict, style: str, kind: str) -> None:
    eye_y = -0.195
    if kind == "robot":
        glow = styles.material(style, "emit", ident["accent"])
        for side, sx in (("L", 1), ("R", -1)):
            pm.sphere(0.047, trs((sx * 0.085, -0.212, 1.335), scale=(1, 0.3, 1.25)), glow, f"eye.{side}", seg=20,
                      rings=10)
            pm.box((0.075, 0.012, 0.014), trs((sx * 0.09, -0.214, 1.425), rot=(0, sx * 5, 0)), glow,
                   f"brow.{side}", bevel=0.005, segments=2)
        return
    white = styles.material(style, "eye", "#FBFBF8")
    iris_col = ident.get("iris") or ("#3B2A20" if kind == "human" else "#1E1E26")
    iris = styles.material(style, "iris", iris_col)
    pupil = styles.material(style, "iris", "#0B0B0E")
    spark = styles.material(style, "catchlight", "#FFFFFF")
    brow = styles.material(style, "hair", adjust(ident.get("hair", "#2B1B12"), light=0.8))
    big = 1.18 if kind == "creature" else 1.0
    for side, sx in (("L", 1), ("R", -1)):
        bone = f"eye.{side}"
        x = sx * 0.085
        pm.sphere(0.058 * big, trs((x, eye_y, 1.335), scale=(1.0, 0.78, 1.12)), white, bone, seg=24, rings=12)
        pm.sphere(0.037 * big, trs((x, eye_y - 0.046 * big, 1.333), scale=(1.0, 0.5, 1.1)), iris, bone, seg=20,
                  rings=10)
        pm.sphere(0.019 * big, trs((x, eye_y - 0.062 * big, 1.333), scale=(1.0, 0.45, 1.1)), pupil, bone, seg=16,
                  rings=8)
        pm.sphere(0.0085 * big, trs((x + 0.013, eye_y - 0.07 * big, 1.352)), spark, bone, seg=10, rings=6)
        if kind != "creature":
            pm.sphere(1.0, trs((sx * 0.09, -0.205, 1.437), rot=(0, sx * 3, 0), scale=(0.056, 0.016, 0.016)), brow,
                      f"brow.{side}", seg=16, rings=8)


HAIR_STYLES = 6  # 0 side volume, 1 top bun, 2 swept fringe, 3 long, 4 bob, 5 balding


def _hair(pm: PartMesh, ident: dict, style: str) -> None:
    mat = styles.material(style, "hair", ident.get("hair", "#2B1B12"))
    variant = int(ident.get("hair_style", 0)) % HAIR_STYLES

    if variant == 5:    # balding: a fringe of hair around the back and the sides, a bare crown
        pm.cap(HEAD_RADIUS + 0.012, HEAD_CENTER, mat, "head", plane_no=(0.0, 0.85, -0.5), offset=0.02)
        for sx in (1, -1):
            pm.sphere(0.06, trs((sx * 0.222, 0.05, 1.33), scale=(0.55, 1.0, 1.0)), mat, "head", seg=16, rings=8)
        return
    # cut plane tilted forward: the hairline sits above the brows at the front and low at the nape
    pm.cap(HEAD_RADIUS + 0.016, HEAD_CENTER, mat, "head", plane_no=(0.0, 0.62, 1.0), offset=0.05)
    if variant == 1:    # top bun
        pm.sphere(0.095, trs((0, 0.12, 1.53)), mat, "head", seg=20, rings=10)
    elif variant == 2:  # swept fringe tufts
        for i, (x, tilt) in enumerate(((-0.11, 20), (-0.03, 8), (0.06, -6), (0.14, -18))):
            pm.cylinder(0.05, 0.004, 0.13, trs((x, -0.17 + 0.01 * i, 1.53), rot=(-55, tilt, 0)), mat, "head", seg=12)
    elif variant == 3:  # long hair: a fall down the back to the shoulders, locks framing the face
        pm.sphere(1.0, trs((0, 0.1, 1.2), rot=(-8, 0, 0), scale=(0.25, 0.14, 0.3)), mat, "head", seg=24, rings=12)
        for sx in (1, -1):
            pm.sphere(1.0, trs((sx * 0.2, -0.04, 1.2), scale=(0.07, 0.09, 0.2)), mat, "head", seg=16, rings=8)
        pm.box((0.34, 0.05, 0.07), trs((0, -0.2, 1.48), rot=(-28, 0, 0)), mat, "head", bevel=0.03)  # fringe
    elif variant == 4:  # bob: jaw-length volume at the sides and back, the face left open
        pm.sphere(1.0, trs((0, 0.07, 1.31), scale=(0.27, 0.22, 0.2)), mat, "head", seg=24, rings=12)
        for sx in (1, -1):
            pm.sphere(1.0, trs((sx * 0.215, -0.06, 1.24), scale=(0.065, 0.1, 0.13)), mat, "head", seg=16, rings=8)
    else:               # side volume
        for sx in (1, -1):
            pm.sphere(0.07, trs((sx * 0.215, 0.03, 1.38), scale=(0.6, 1.0, 1.0)), mat, "head", seg=16, rings=8)


# torso (x, y, z radii), hips radii, limb radii (arm, leg) per build
BUILD_SHAPE = {
    "slim": ((0.21, 0.165, 0.27), (0.185, 0.15, 0.12), 0.05, 0.066),
    "average": ((0.235, 0.185, 0.27), (0.205, 0.165, 0.12), 0.058, 0.075),
    "heavy": ((0.285, 0.255, 0.29), (0.25, 0.215, 0.14), 0.068, 0.085),
}
TROUSER_WORDS = ("trouser", "pants", "jeans", "shorts", "suit", "overalls", "uniform")


def wears_skirt(ident: dict) -> bool:
    """A woman or girl wears a skirt or dress unless her description says otherwise (a silhouette that tells two
    characters apart at a glance, which colour alone could not)."""
    if ident.get("gender") != "female":
        return False
    words = " ".join(str(a) for a in ident.get("accessories", [])) + " " + str(ident.get("outfit", ""))
    return not any(w in words.lower() for w in TROUSER_WORDS)


def _human(pm: PartMesh, ident: dict, style: str) -> None:
    skin = styles.material(style, "skin", ident.get("skin", "#F5CBA7"))
    shirt = styles.material(style, "cloth", ident["primary"])
    pants = styles.material(style, "cloth", ident["secondary"])
    shoes = styles.material(style, "rubber", adjust(ident["secondary"], light=0.55))
    torso, hips, arm_r, leg_r = BUILD_SHAPE.get(str(ident.get("build", "average")), BUILD_SHAPE["average"])
    female = ident.get("gender") == "female"
    if female and ident.get("build", "average") != "heavy":  # a narrower waist and shoulders
        torso = (torso[0] * 0.93, torso[1], torso[2])
    belly = -0.03 if ident.get("build") == "heavy" else 0.0
    pm.sphere(1.0, trs((0, belly, 0.85), scale=torso), shirt, "spine")
    pm.sphere(1.0, trs((0, 0, 0.645), scale=hips), pants, "hips")
    if wears_skirt(ident):  # a flared skirt from the waist to the knee, swinging with the hips
        pm.cylinder(hips[0] * 1.38, hips[0] * 0.95, 0.38, trs((0, 0, 0.52)), pants, "hips", seg=28)
    pm.cylinder(0.056, 0.056, 0.12, trs((0, 0, 1.065)), skin, "neck", seg=16)
    pm.sphere(HEAD_RADIUS, trs(HEAD_CENTER, scale=(1.0, 0.96, 0.98)), skin, "head")
    pm.sphere(0.034, trs((0, -0.252, 1.262), scale=(1.0, 1.0, 0.9)), skin, "head", seg=16, rings=8)
    for sx in (1, -1):
        pm.sphere(0.055, trs((sx * 0.245, 0.01, 1.3), scale=(0.5, 0.9, 1.0)), skin, "head", seg=16, rings=8)
    if ident.get("age") == "elder":  # cheek lines read as age at film resolution
        lines = styles.material(style, "skin", adjust(ident.get("skin", "#F5CBA7"), light=0.8))
        for sx in (1, -1):
            pm.cylinder(0.006, 0.006, 0.07, trs((sx * 0.07, -0.235, 1.215), rot=(80, 0, sx * 25)), lines, "head", seg=6)
    _limbs(pm, sleeve=shirt, skin=skin, legs=pants, shoes=shoes, arm_r=arm_r, leg_r=leg_r)
    _hair(pm, ident, style)


def _limbs(pm: PartMesh, *, sleeve, skin, legs, shoes, arm_r: float = 0.058, leg_r: float = 0.075) -> None:
    for side, sx in (("L", 1), ("R", -1)):
        pm.capsule((sx * 0.255, 0, 0.975), (sx * 0.265, 0, 0.745), arm_r, sleeve, f"upper_arm.{side}")
        pm.capsule((sx * 0.265, 0, 0.745), (sx * 0.27, 0, 0.56), arm_r * 0.86, skin, f"forearm.{side}")
        pm.sphere(1.0, trs((sx * 0.272, -0.005, 0.5), scale=(0.058, 0.05, 0.068)), skin, f"hand.{side}", seg=20,
                  rings=10)
        pm.sphere(0.026, trs((sx * 0.262, -0.05, 0.525)), skin, f"hand.{side}", seg=12, rings=6)
        pm.capsule((sx * 0.095, 0, 0.6), (sx * 0.095, 0, 0.33), leg_r, legs, f"thigh.{side}")
        pm.capsule((sx * 0.095, 0, 0.33), (sx * 0.095, 0, 0.1), leg_r * 0.88, legs, f"shin.{side}")
        pm.sphere(1.0, trs((sx * 0.095, -0.045, 0.055), scale=(0.08, 0.135, 0.06)), shoes, f"foot.{side}", seg=20,
                  rings=10)


def _robot(pm: PartMesh, ident: dict, style: str) -> None:
    metal = styles.material(style, "metal", ident["primary"])
    dark = styles.material(style, "plastic", adjust(ident["secondary"], light=0.7))
    screen = styles.material(style, "glossy", "#0E1116")
    glow = styles.material(style, "emit", ident["accent"])
    pm.box((0.46, 0.34, 0.42), trs((0, 0, 0.84)), metal, "spine", bevel=0.07)
    pm.box((0.27, 0.02, 0.15), trs((0, -0.172, 0.87)), dark, "spine", bevel=0.01, segments=2)
    pm.sphere(0.026, trs((0.08, -0.182, 0.9)), glow, "spine", seg=12, rings=6)
    pm.box((0.34, 0.27, 0.12), trs((0, 0, 0.64)), dark, "hips", bevel=0.04)
    pm.cylinder(0.05, 0.05, 0.12, trs((0, 0, 1.065)), dark, "neck", seg=16)
    pm.box((0.47, 0.41, 0.4), trs(HEAD_CENTER), metal, "head", bevel=0.09)
    pm.box((0.37, 0.02, 0.29), trs((0, -0.199, 1.30)), screen, "head", bevel=0.035)
    pm.cylinder(0.012, 0.012, 0.14, trs((0, 0, 1.56)), dark, "head", seg=8)
    pm.sphere(0.032, trs((0, 0, 1.645)), glow, "head", seg=16, rings=8)
    for sx in (1, -1):
        pm.cylinder(0.065, 0.065, 0.05, trs((sx * 0.245, 0, 1.3), rot=(0, 90, 0)), dark, "head", seg=20)
    _limbs(pm, sleeve=metal, skin=metal, legs=metal, shoes=dark, arm_r=0.05, leg_r=0.065)
    for side, sx in (("L", 1), ("R", -1)):  # ball joints hide the seams of the rigid segments
        pm.sphere(0.062, trs((sx * 0.255, 0, 0.975)), dark, f"upper_arm.{side}", seg=16, rings=8)
        pm.sphere(0.052, trs((sx * 0.265, 0, 0.745)), dark, f"forearm.{side}", seg=16, rings=8)
        pm.sphere(0.07, trs((sx * 0.095, 0, 0.33)), dark, f"shin.{side}", seg=16, rings=8)


def _creature(pm: PartMesh, ident: dict, style: str) -> None:
    fur = styles.material(style, "cloth", ident["primary"])
    light = adjust(ident["accent"], light=1.1, sat=0.7) if luminance(ident["accent"]) > 0.25 else "#F3E3C8"
    belly = styles.material(style, "cloth", light)
    nose = styles.material(style, "glossy", "#2A1E1E")
    pm.sphere(1.0, trs((0, 0, 0.8), scale=(0.27, 0.24, 0.31)), fur, "spine")
    pm.sphere(1.0, trs((0, -0.17, 0.78), scale=(0.19, 0.09, 0.22)), belly, "spine")
    pm.sphere(1.0, trs((0, 0, 0.62), scale=(0.22, 0.2, 0.13)), fur, "hips")
    pm.sphere(HEAD_RADIUS + 0.01, trs(HEAD_CENTER), fur, "head")
    pm.sphere(1.0, trs((0, -0.215, 1.235), scale=(0.13, 0.085, 0.09)), belly, "head")
    pm.sphere(1.0, trs((0, -0.292, 1.272), scale=(0.042, 0.03, 0.03)), nose, "head", seg=16, rings=8)
    for sx in (1, -1):
        pm.cylinder(0.085, 0.01, 0.22, trs((sx * 0.16, 0.0, 1.55), rot=(0, sx * 22, 0)), fur, "head", seg=16)
        pm.cylinder(0.05, 0.006, 0.15, trs((sx * 0.155, -0.03, 1.54), rot=(0, sx * 22, 0)), belly, "head", seg=12)
    pm.capsule((0, 0.2, 0.62), (0, 0.4, 0.82), 0.05, fur, "hips", r_end=0.04)
    pm.sphere(0.06, trs((0, 0.43, 0.88)), belly, "hips", seg=16, rings=8)
    _limbs(pm, sleeve=fur, skin=belly, legs=fur, shoes=belly, arm_r=0.062, leg_r=0.082)


def _accessories(pm: PartMesh, ident: dict, style: str) -> tuple[list[str], list[str]]:
    used, unmapped = [], []
    acc_col = ident["accent"]
    dark = adjust(ident["secondary"], light=0.6)
    for raw in ident.get("accessories", []):
        a = raw.lower()
        if "glasses" in a or "spectacles" in a:
            frame = styles.material(style, "plastic", "#1C1C22")
            for sx in (1, -1):
                pm.torus(0.052, 0.007, trs((sx * 0.085, -0.262, 1.335), rot=(90, 0, 0)), frame, "head", seg=24,
                         ring=8)
            pm.cylinder(0.006, 0.006, 0.07, trs((0, -0.27, 1.345), rot=(0, 90, 0)), frame, "head", seg=8)
        elif "chef" in a or "toque" in a:  # the tall white chef's hat: a band and a puffed crown
            white = styles.material(style, "cloth", "#F7F7F2")
            pm.cylinder(0.215, 0.215, 0.1, trs((0, 0.01, 1.52)), white, "head", seg=32)
            pm.sphere(1.0, trs((0, 0.01, 1.68), scale=(0.25, 0.24, 0.16)), white, "head", seg=28, rings=14)
        elif "hat" in a or "cap" in a or "helmet" in a:
            mat = styles.material(style, "cloth", dark if "hat" in a else acc_col)
            pm.cylinder(0.31 if "hat" in a else 0.27, 0.31 if "hat" in a else 0.27, 0.025,
                        trs((0, -0.03 if "cap" in a else 0, 1.5), rot=(-8 if "cap" in a else 0, 0, 0)), mat, "head")
            pm.cylinder(0.205, 0.19, 0.17, trs((0, 0, 1.59)), mat, "head")
        elif "crown" in a:
            gold = styles.material(style, "metal", "#E9B83A")
            pm.cylinder(0.17, 0.19, 0.09, trs((0, 0, 1.56)), gold, "head")
        elif "tie" in a and "bow" not in a:
            mat = styles.material(style, "cloth", acc_col)
            pm.box((0.055, 0.015, 0.2), trs((0, -0.188, 0.87), rot=(6, 0, 0)), mat, "spine", bevel=0.005, segments=2)
            pm.box((0.06, 0.02, 0.04), trs((0, -0.182, 0.985)), mat, "spine", bevel=0.008, segments=2)
        elif "bow" in a:
            mat = styles.material(style, "cloth", acc_col)
            for sx in (1, -1):
                pm.cylinder(0.04, 0.008, 0.07, trs((sx * 0.035, -0.185, 1.0), rot=(0, sx * 90, 0)), mat, "spine",
                            seg=12)
        elif "scarf" in a:
            mat = styles.material(style, "cloth", acc_col)
            pm.torus(0.1, 0.05, trs((0, 0, 1.085)), mat, "neck", seg=28, ring=10)
            pm.box((0.075, 0.035, 0.24), trs((0.075, -0.17, 0.95), rot=(10, 0, -8)), mat, "spine", bevel=0.012,
                   segments=2)
        elif "apron" in a:
            mat = styles.material(style, "cloth", adjust(acc_col, light=0.9, sat=0.8))
            pm.box((0.33, 0.02, 0.44), trs((0, -0.19, 0.76), rot=(4, 0, 0)), mat, "spine", bevel=0.012, segments=2)
            pm.box((0.025, 0.02, 0.22), trs((0, -0.17, 1.02), rot=(12, 0, 0)), mat, "spine")
        elif "backpack" in a:
            mat = styles.material(style, "cloth", acc_col)
            pm.box((0.3, 0.14, 0.34), trs((0, 0.23, 0.86)), mat, "spine", bevel=0.05)
        elif "headphone" in a:
            mat = styles.material(style, "plastic", "#23232A")
            pm.torus(0.27, 0.014, trs((0, 0.0, 1.32), rot=(0, 90, 0)), mat, "head", seg=32, ring=8)
            for sx in (1, -1):
                pm.cylinder(0.07, 0.07, 0.05, trs((sx * 0.262, 0, 1.3), rot=(0, 90, 0)), mat, "head")
        elif "badge" in a:
            mat = styles.material(style, "metal", "#E9B83A")
            pm.cylinder(0.03, 0.03, 0.01, trs((0.1, -0.19, 0.95), rot=(90, 0, 0)), mat, "spine", seg=16)
        elif "beard" in a or "moustache" in a or "mustache" in a:
            mat = styles.material(style, "hair", adjust(ident.get("hair", "#2B1B12"), light=0.95))
            if "beard" in a:  # round full beard along the jaw, below the mouth
                pm.sphere(1.0, trs((0, -0.15, 1.115), scale=(0.19, 0.12, 0.115)), mat, "head", seg=24, rings=12)
                for sx in (1, -1):
                    pm.sphere(1.0, trs((sx * 0.17, -0.07, 1.2), scale=(0.07, 0.09, 0.11)), mat, "head", seg=16,
                              rings=8)
            for sx in (1, -1):  # moustache above the lip
                pm.sphere(1.0, trs((sx * 0.04, -0.238, 1.218), rot=(0, sx * 18, 0), scale=(0.045, 0.02, 0.016)),
                          mat, "head", seg=16, rings=8)
        elif "coat" in a or "cloak" in a or "robe" in a:
            # a padded coat over the torso, flaring over the hips, with a turned-up collar (a long skirted coat
            # cannot follow the thighs of a rigid rig: seated, it stuck out behind like a crate)
            mat = styles.material(style, "cloth", adjust(ident["primary"], light=0.85))
            torso = BUILD_SHAPE.get(str(ident.get("build", "average")), BUILD_SHAPE["average"])[0]
            pm.sphere(1.0, trs((0, 0.005, 0.84), scale=(torso[0] * 1.09, torso[1] * 1.12, torso[2] * 1.06)), mat,
                      "spine")
            pm.cylinder(torso[0] * 1.14, torso[0] * 0.98, 0.16, trs((0, 0.0, 0.66)), mat, "hips", seg=28)
            pm.torus(0.085, 0.032, trs((0, 0.01, 1.03)), mat, "spine", seg=24, ring=8)
        elif "shawl" in a:
            mat = styles.material(style, "cloth", acc_col)
            pm.sphere(1.0, trs((0, 0.01, 1.0), scale=(0.27, 0.21, 0.09)), mat, "spine", seg=24, rings=12)
        else:
            unmapped.append(raw)
            continue
        used.append(raw)
    return used, unmapped


def _mouth(ident: dict, style: str, kind: str, collection, armature) -> bpy.types.Object:
    """Mouth mesh with the shape keys the lip-sync drives (``face.SHAPES``)."""
    pm = PartMesh()
    color = ident["accent"] if kind == "robot" else styles.MOUTH
    mat = styles.material(style, "emit" if kind == "robot" else "mouth", color)
    tilt = 0 if kind == "robot" else 26
    y = -0.212 if kind == "robot" else -0.228
    z = 1.215 if kind == "robot" else 1.19
    if kind == "creature":
        y, z = -0.29, 1.205
    pm.sphere(1.0, trs((0, y, z), rot=(tilt, 0, 0), scale=(0.058, 0.012, 0.016)), mat, "head", seg=24, rings=12)
    obj = pm.to_object(f"{ident['id']}_mouth", collection)
    basis = [v.co.copy() for v in obj.data.vertices]
    centre = Vector((0, y, z))
    obj.shape_key_add(name="Basis", from_mix=False)
    for name in SHAPES:
        key = obj.shape_key_add(name=name, from_mix=False)
        for i, co in enumerate(basis):
            d = co - centre
            nx = d.x / 0.058
            if name == "open":
                new = centre + Vector((d.x * 0.92, d.y * 1.4, d.z * 4.2 - 0.012 * (1 - nx * nx)))
            elif name == "wide":
                new = centre + Vector((d.x * 1.35, d.y, d.z * 0.85))
            elif name == "round":
                new = centre + Vector((d.x * 0.55, d.y * 1.6, d.z * 2.1))
            elif name == "smile":
                new = centre + Vector((d.x * 1.12, d.y, d.z)) + Vector((0, 0, 0.022 * nx * nx - 0.004))
            else:  # frown
                new = centre + Vector((d.x * 1.05, d.y, d.z)) + Vector((0, 0, -0.018 * nx * nx + 0.004))
            key.data[i].co = new
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = armature
    obj.parent = armature
    return obj


def build_character(ident: dict, style: str, collection: bpy.types.Collection, *,
                    driver_only: bool = False) -> CharacterRig:
    kind = ident.get("kind", "human")
    if kind not in ("human", "robot", "creature"):
        kind = "human"
    name = ident["id"]
    arm = _armature(name, collection)
    s = body_scale({**ident, "kind": "human" if driver_only else kind})
    arm.scale = (s, s, s)
    if driver_only:  # MVP 2: an invisible skeleton the kit body follows; the mouth keeps the lip-sync track
        mouth = _mouth(ident, style, "human", collection, arm)
        mouth.hide_render = mouth.hide_viewport = True
        return CharacterRig(id=name, armature=arm, body=mouth, mouth=mouth, kind="human", accessories_used=[],
                            accessories_unmapped=[])
    gain = HEAD_GAIN.get(str(ident.get("age", "adult")), 1.0) if kind == "human" else 1.0
    if gain != 1.0:  # constant: the head bone is never scale-keyed (only the eyes, for blinks)
        arm.pose.bones["head"].scale = (gain, gain, gain)
    if PROFILE == "toon":  # the toy body and painted face; a hidden mouth keeps the lip-sync bake uniform
        from forge_blender_runtime.toon import build_toon

        hidden = _mouth(ident, style, "human", collection, arm)
        hidden.hide_render = hidden.hide_viewport = True
        return build_toon({**ident, "kind": kind}, style, collection, arm, hidden)  # type: ignore[return-value]
    pm = PartMesh()
    {"robot": _robot, "creature": _creature}.get(kind, _human)(pm, ident, style)
    _face(pm, ident, style, kind)
    used, unmapped = _accessories(pm, ident, style)
    body = pm.to_object(f"{name}_body", collection)
    mod = body.modifiers.new("rig", "ARMATURE")
    mod.object = arm
    body.parent = arm
    mouth = _mouth(ident, style, kind, collection, arm)
    if style == "toon":
        styles.add_outline(body, 0.011)
    return CharacterRig(id=name, armature=arm, body=body, mouth=mouth, kind=kind, accessories_used=used,
                        accessories_unmapped=unmapped)


def rest_matrices(rig: CharacterRig) -> dict[str, Matrix]:
    return {b.name: b.matrix_local.to_3x3() for b in rig.armature.data.bones}


def yaw_matrix(deg: float) -> Matrix:
    return Matrix.Rotation(math.radians(deg), 4, "Z")
