"""The previs mannequin: rough primitives riding on the canonical skeleton (pure Python).

Previs answers *timing, camera and blocking* questions, not looks, so characters are boxes, capsules and spheres in
their own colours with a nose to show which way they face. Every part is fixed to one bone; its centre and size
come from the same rest geometry the real character is built on (``forge_blender_runtime.rig``), so a part sits
where the real body part will be and moves with the exact motion track that will render.

Sizes are in rig units (the object scale ``rig.SCALE`` is applied by the compiler). Box sizes are written in
*Godot* axes (x = our x, y = our z, z = our y), as Godot's ``BoxMesh`` wants them.
"""

from __future__ import annotations

from dataclasses import dataclass

from forge_blender_runtime import kinematics as k

# role -> which identity colour paints it (the previs figure wears the character's own palette)
ROLES = ("primary", "secondary", "accent", "skin")


@dataclass(frozen=True)
class Part:
    name: str
    bone: str
    shape: str                       # box | sphere | capsule
    size: tuple[float, ...]          # box: Godot (x, y, z); sphere: (radius,); capsule: (radius, height)
    center: k.Vec                    # rest-pose centre, our armature axes
    role: str


def _mid(a: k.Vec, b: k.Vec) -> k.Vec:
    return k.scale(k.add(a, b), 0.5)


def _limb(bone: str, radius: float, extra: float, role: str) -> Part:
    head, tail = k.REST_HEAD[bone], k.REST_TAIL[bone]
    return Part(bone, bone, "capsule", (radius, round(k.norm(k.sub(tail, head)) + extra, 4)), _mid(head, tail), role)


def _build() -> list[Part]:
    parts = [
        Part("hips", "hips", "box", (0.36, 0.22, 0.22), (0.0, 0.0, 0.66), "secondary"),
        Part("spine", "spine", "box", (0.46, 0.36, 0.27), (0.0, 0.0, 0.87), "primary"),
        Part("head", "head", "sphere", (0.25,), (0.0, 0.0, 1.30), "skin"),
        Part("nose", "head", "box", (0.07, 0.07, 0.09), (0.0, -0.255, 1.26), "accent"),  # points where it faces
    ]
    for s in "LR":
        x = 1.0 if s == "L" else -1.0
        parts += [
            _limb(f"upper_arm.{s}", 0.05, 0.10, "primary"),
            _limb(f"forearm.{s}", 0.045, 0.09, "skin"),
            Part(f"hand.{s}", f"hand.{s}", "sphere", (0.055,), _mid(k.REST_HEAD[f"hand.{s}"], k.REST_TAIL[f"hand.{s}"]),
                 "skin"),
            _limb(f"thigh.{s}", 0.075, 0.10, "secondary"),
            _limb(f"shin.{s}", 0.065, 0.09, "secondary"),
            # the shoe is the box the foot lock and the QC measure: heel y = +0.075, toe y = -0.165
            Part(f"foot.{s}", f"foot.{s}", "box", (0.10, 0.06, 0.24), (0.095 * x, -0.045, 0.03), "accent"),
        ]
    return parts


PARTS: list[Part] = _build()


def descriptor(scale: float) -> list[dict]:
    """The parts as the previs document lists them (sizes already multiplied by the character scale)."""
    return [{"name": p.name, "shape": p.shape, "size": [round(v * scale, 4) for v in p.size], "role": p.role}
            for p in PARTS]
