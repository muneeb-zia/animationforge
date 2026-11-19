"""The canonical toy-humanoid skeleton (pure Python).

Coordinates are Blender's: metres, Z up, the character stands at the origin FACING -Y (towards a camera on
the -Y side), so the character's LEFT is +X — Blender's ``.L`` convention.

Every bone is a rigid segment: body parts are skinned 100 % to one bone ("rigid skinning"), the look of
stop-motion and designer toys. It is deterministic, cheap, exports to glTF as a proper skin, and cannot
produce the candy-wrapper artefacts of automatic weights.

Rotations produced by ``motion`` are expressed in *armature axes* about each joint (X = pitch: a hanging
limb swings back for +X; Y = roll: a hanging limb swings towards -X for +Y; Z = yaw: the face turns towards
+X for +Z). ``animate`` converts them to each bone's local frame, so the animation code never depends on
bone roll conventions.
"""

from __future__ import annotations

import os
from pathlib import Path

Bone = tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]

# name, parent, head (x, y, z), tail (x, y, z): the toy humanoid of the MVP (big head, short legs)
TOY_SKELETON: list[Bone] = [
    ("root", None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.25)),
    ("hips", "root", (0.0, 0.0, 0.60), (0.0, 0.0, 0.72)),
    ("spine", "hips", (0.0, 0.0, 0.72), (0.0, 0.0, 1.02)),
    ("neck", "spine", (0.0, 0.0, 1.02), (0.0, 0.0, 1.08)),
    ("head", "neck", (0.0, 0.0, 1.08), (0.0, 0.0, 1.56)),
    ("eye.L", "head", (0.085, -0.195, 1.335), (0.085, -0.30, 1.335)),
    ("eye.R", "head", (-0.085, -0.195, 1.335), (-0.085, -0.30, 1.335)),
    ("brow.L", "head", (0.09, -0.20, 1.435), (0.09, -0.30, 1.435)),
    ("brow.R", "head", (-0.09, -0.20, 1.435), (-0.09, -0.30, 1.435)),
    ("upper_arm.L", "spine", (0.255, 0.0, 0.975), (0.265, 0.0, 0.745)),
    ("forearm.L", "upper_arm.L", (0.265, 0.0, 0.745), (0.27, 0.0, 0.54)),
    ("hand.L", "forearm.L", (0.27, 0.0, 0.54), (0.27, 0.0, 0.46)),
    ("upper_arm.R", "spine", (-0.255, 0.0, 0.975), (-0.265, 0.0, 0.745)),
    ("forearm.R", "upper_arm.R", (-0.265, 0.0, 0.745), (-0.27, 0.0, 0.54)),
    ("hand.R", "forearm.R", (-0.27, 0.0, 0.54), (-0.27, 0.0, 0.46)),
    ("thigh.L", "hips", (0.095, 0.0, 0.60), (0.095, 0.0, 0.33)),
    ("shin.L", "thigh.L", (0.095, 0.0, 0.33), (0.095, 0.0, 0.07)),
    ("foot.L", "shin.L", (0.095, 0.0, 0.07), (0.095, -0.14, 0.03)),
    ("thigh.R", "hips", (-0.095, 0.0, 0.60), (-0.095, 0.0, 0.33)),
    ("shin.R", "thigh.R", (-0.095, 0.0, 0.33), (-0.095, 0.0, 0.07)),
    ("foot.R", "shin.R", (-0.095, 0.0, 0.07), (-0.095, -0.14, 0.03)),
]

# The kit skeleton (MVP 2): the same 21 bones with the proportions of the Quaternius kit characters (a 65-bone UE
# rig, ``kit.py``), measured from the free Superhero_Male base at scale 1 (1.81 m). Arms hang (our motion convention);
# the kit's T-pose is aligned to this rest when its bones are driven (``kitdrive``). Legs keep the kit's 3.6 cm hip
# offset and a vertical shin, so a driven kit foot lands exactly where the foot lock planted ours.
KIT_SKELETON: list[Bone] = [
    ("root", None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.25)),
    ("hips", "root", (0.0, 0.0, 0.949), (0.0, 0.0, 1.072)),
    ("spine", "hips", (0.0, 0.0, 1.072), (0.0, 0.0, 1.52)),
    ("neck", "spine", (0.0, 0.0, 1.52), (0.0, 0.0, 1.60)),
    ("head", "neck", (0.0, 0.0, 1.60), (0.0, 0.0, 1.81)),
    ("eye.L", "head", (0.034, -0.066, 1.699), (0.034, -0.16, 1.699)),
    ("eye.R", "head", (-0.034, -0.066, 1.699), (-0.034, -0.16, 1.699)),
    ("brow.L", "head", (0.035, -0.08, 1.71), (0.035, -0.17, 1.71)),
    ("brow.R", "head", (-0.035, -0.08, 1.71), (-0.035, -0.17, 1.71)),
    ("upper_arm.L", "spine", (0.212, 0.0, 1.456), (0.222, 0.0, 1.205)),
    ("forearm.L", "upper_arm.L", (0.222, 0.0, 1.205), (0.228, 0.0, 0.962)),
    ("hand.L", "forearm.L", (0.228, 0.0, 0.962), (0.228, 0.0, 0.86)),
    ("upper_arm.R", "spine", (-0.212, 0.0, 1.456), (-0.222, 0.0, 1.205)),
    ("forearm.R", "upper_arm.R", (-0.222, 0.0, 1.205), (-0.228, 0.0, 0.962)),
    ("hand.R", "forearm.R", (-0.228, 0.0, 0.962), (-0.228, 0.0, 0.86)),
    ("thigh.L", "hips", (0.114, 0.036, 0.971), (0.114, 0.036, 0.542)),
    ("shin.L", "thigh.L", (0.114, 0.036, 0.542), (0.114, 0.036, 0.086)),
    ("foot.L", "shin.L", (0.114, 0.036, 0.086), (0.114, -0.107, 0.015)),
    ("thigh.R", "hips", (-0.114, 0.036, 0.971), (-0.114, 0.036, 0.542)),
    ("shin.R", "thigh.R", (-0.114, 0.036, 0.542), (-0.114, 0.036, 0.086)),
    ("foot.R", "shin.R", (-0.114, 0.036, 0.086), (-0.114, -0.107, 0.015)),
]

# Which skeleton this process animates. Every process of a run must agree (the API, forge-motion, forge-blender and
# its Blender children, forge-previs): the gateway forwards the resolved value as FORGE_SKELETON to every server.
# "auto" = kit when the free kit is installed. Tests pin "toy" (tests/conftest.py).
KIT_MARKER = Path("quaternius") / "universal-base-characters" / "Universal Base Characters[Standard]" / \
    "Base Characters" / "Godot - UE" / "Superhero_Male_FullBody.gltf"


def _resolve_profile() -> str:
    want = os.environ.get("FORGE_SKELETON", "toy").strip().lower()
    if want in ("toy", "kit", "toon"):  # toon: the toy skeleton under the new toy bodies (``toon``)
        return want
    lib = Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")
    return "kit" if (lib / KIT_MARKER).is_file() else "toy"


PROFILE = _resolve_profile()

if PROFILE == "kit":
    SKELETON = KIT_SKELETON
    HEAD_CENTER = (0.0, -0.01, 1.70)
    HEAD_RADIUS = 0.115
    EYE_HEIGHT = 1.699
    CHEST_HEIGHT = 1.30
    HEIGHT = 1.81
    LEG_LENGTH = 0.885
    SCALE = 0.96  # an average man 1.74 m
else:
    SKELETON = TOY_SKELETON
    HEAD_CENTER = (0.0, 0.0, 1.30)
    HEAD_RADIUS = 0.25
    EYE_HEIGHT = 1.335
    CHEST_HEIGHT = 0.90
    HEIGHT = 1.56
    LEG_LENGTH = 0.53  # hip joint to ankle; drives the "keep the planted foot on the floor" hip drop
    # The skeleton is modelled at 1.56 m and scaled at the object level, so the IR's human-scale camera
    # positions (eye height 1.6 m) frame our characters at eye level.
    SCALE = 1.12

BONES = [b[0] for b in SKELETON]

# The toy rig's own extra bones. Clips, QC and the foot lock never see them: only the toy's hands and hair hang on them.
# A hand has four shapes, one bone each; the shape showing has scale 1, the others scale 0 (replacement animation, like the face).
HAND_SHAPE_NAMES = ("relax", "open", "grip", "point")
TOON_EXTRA_BONES: list[Bone] = [
    *[(f"h_{shape}.{side}", f"hand.{side}", (s * 0.27, 0.0, 0.54), (s * 0.27, 0.0, 0.46))
      for side, s in (("L", 1.0), ("R", -1.0)) for shape in HAND_SHAPE_NAMES],
    ("sec.L", "head", (0.2, 0.0, 1.5), (0.2, 0.0, 1.62)),   # hair puffs, floppy ears
    ("sec.R", "head", (-0.2, 0.0, 1.5), (-0.2, 0.0, 1.62)),
    ("sec.S", "hips", (0.0, 0.0, 0.76), (0.0, 0.0, 0.66)),  # a skirt
]

# Body plans: one skeleton for everyone, so every clip works on every body — a child is the same rig at 2/3 of the
# size (with a bigger head, see ``characters``), an elder slightly shorter and stooped. Motion code scales travel
# speed by the same factor, so a child takes child-sized steps and its feet still stay planted.
AGES = ("child", "teen", "adult", "elder")
BUILDS = ("slim", "average", "heavy")
GENDERS = ("male", "female", "neutral")
STATURE = {"child": 0.66, "teen": 0.88, "adult": 1.0, "elder": 0.95}
HEAD_GAIN = {"child": 1.22, "teen": 1.07, "adult": 1.0, "elder": 1.0}  # children read as children by head size


def body_scale(ident: dict | None, profile: str | None = None) -> float:
    """The armature object scale of a character (``SCALE`` for an average adult). *profile* names the cast when it is not
    this process's own (a check of toon episodes run where the toy cast was imported)."""
    ident = ident or {}
    if ident.get("kind", "human") != "human":
        if (profile or PROFILE) == "toon" and ident.get("kind") == "creature":  # a pet is pet-sized
            return round(SCALE * STATURE.get(str(ident.get("age", "adult")), 1.0) * 0.8, 4)
        return SCALE
    s = STATURE.get(str(ident.get("age", "adult")), 1.0)
    if ident.get("gender") == "female" and ident.get("age", "adult") in ("adult", "elder", "teen"):
        s *= 0.95
    return round(SCALE * s, 4)


def bone(name: str) -> tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]:
    for b in SKELETON:
        if b[0] == name:
            return b
    raise KeyError(name)


HIGH_AIM = 1.5


def target_point(target: str, marks: dict[str, tuple[float, float, float]],
                 scales: dict[str, float] | None = None) -> tuple[float, float, float]:
    """World position of an IR look-at target (``<character>.<head|body|feet>``, ``set.center``, or an explicit point
    ``at:x,y,z`` from a camera move). *scales* gives each character's body scale (a child's head is lower); absent ones
    are average adults."""
    scales = scales or {}
    if target.startswith("at:"):
        x, y, z = target[3:].split(",")
        return (float(x), float(y), float(z))
    if target == "set.high":  # above the group's heads: in a tall frame the group sits low, the caption above it
        x, y, z = target_point("set.center", marks, scales)
        return (x, y, z * HIGH_AIM)
    if target == "set.center" or "." not in target:
        if not marks:
            return (0.0, 0.0, CHEST_HEIGHT)
        xs = [m[0] for m in marks.values()]
        ys = [m[1] for m in marks.values()]
        s = sum(scales.get(c.split("~")[0], SCALE) for c in marks) / len(marks)
        return (sum(xs) / len(xs), sum(ys) / len(ys), s * (CHEST_HEIGHT + 0.15))
    who, part = target.split(".", 1)
    x, y, z = marks.get(who, (0.0, 0.0, 0.0))
    s = scales.get(who, SCALE)
    return (x, y, z + s * {"head": EYE_HEIGHT - 0.03, "body": CHEST_HEIGHT, "feet": 0.1}.get(part, CHEST_HEIGHT))
