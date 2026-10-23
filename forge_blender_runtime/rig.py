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

# name, parent, head (x, y, z), tail (x, y, z)
SKELETON: list[tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]] = [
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

BONES = [b[0] for b in SKELETON]
HEAD_CENTER = (0.0, 0.0, 1.30)
HEAD_RADIUS = 0.25
EYE_HEIGHT = 1.335
CHEST_HEIGHT = 0.90
HEIGHT = 1.56
LEG_LENGTH = 0.53  # hip joint to ankle; drives the "keep the planted foot on the floor" hip drop
# The skeleton is modelled at 1.56 m and scaled at the object level, so the IR's human-scale camera
# positions (eye height 1.6 m) frame our characters at eye level.
SCALE = 1.12


def bone(name: str) -> tuple[str, str | None, tuple[float, float, float], tuple[float, float, float]]:
    for b in SKELETON:
        if b[0] == name:
            return b
    raise KeyError(name)


def target_point(target: str, marks: dict[str, tuple[float, float, float]]) -> tuple[float, float, float]:
    """World position of an IR look-at target (``<character>.<head|body|feet>`` or ``set.center``)."""
    if target == "set.center" or "." not in target:
        if not marks:
            return (0.0, 0.0, CHEST_HEIGHT)
        xs = [m[0] for m in marks.values()]
        ys = [m[1] for m in marks.values()]
        return (sum(xs) / len(xs), sum(ys) / len(ys), SCALE * (CHEST_HEIGHT + 0.15))
    who, part = target.split(".", 1)
    x, y, z = marks.get(who, (0.0, 0.0, 0.0))
    return (x, y, z + SCALE * {"head": EYE_HEIGHT - 0.03, "body": CHEST_HEIGHT, "feet": 0.1}.get(part, CHEST_HEIGHT))
