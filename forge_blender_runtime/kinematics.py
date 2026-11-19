"""Rotation maths and forward kinematics of the canonical skeleton (pure Python, no numpy, no bpy).

Used on both sides of the process boundary: by the motion-library builder and the foot-slide QC in our own
Python, and by the renderer inside Blender — so a pose is evaluated by exactly the same code everywhere.

Conventions (identical to ``mathutils``, verified against Blender 5.2 in tests/integration):
* matrices are 3x3 tuples of rows, column vectors: ``v' = M v``;
* an ``XYZ`` Euler ``(x, y, z)`` in degrees is the matrix ``Rz(z) @ Ry(y) @ Rx(x)``;
* a joint rotation ``Q`` is expressed in *armature axes* about the joint (see ``rig``), so a bone's accumulated
  rotation is ``W(bone) = W(parent) @ Q(bone)`` and a point fixed to the bone moves with ``W(bone)``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from forge_blender_runtime.rig import PROFILE, SKELETON

Vec = tuple[float, float, float]
Mat = tuple[Vec, Vec, Vec]

IDENTITY: Mat = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


# ── vectors ─────────────────────────────────────────────


def add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a: Vec) -> float:
    return math.sqrt(dot(a, a))


def unit(a: Vec) -> Vec:
    n = norm(a)
    if n < 1e-12:
        raise ValueError("zero-length vector has no direction")
    return (a[0] / n, a[1] / n, a[2] / n)


# ── matrices ────────────────────────────────────────────


def mul(a: Mat, b: Mat) -> Mat:
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))  # type: ignore[return-value]


def apply(m: Mat, v: Vec) -> Vec:
    return (dot(m[0], v), dot(m[1], v), dot(m[2], v))


def transpose(m: Mat) -> Mat:
    return ((m[0][0], m[1][0], m[2][0]), (m[0][1], m[1][1], m[2][1]), (m[0][2], m[1][2], m[2][2]))


def from_columns(x: Vec, y: Vec, z: Vec) -> Mat:
    return ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))


def axis_angle(axis: Vec, angle: float) -> Mat:
    """Rotation of *angle* radians about the unit *axis* (Rodrigues)."""
    x, y, z = axis
    c, s = math.cos(angle), math.sin(angle)
    t = 1 - c
    return ((t * x * x + c, t * x * y - s * z, t * x * z + s * y),
            (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
            (t * x * z - s * y, t * y * z + s * x, t * z * z + c))


def rotation_between(a: Vec, b: Vec) -> Mat:
    """The smallest rotation taking direction *a* onto direction *b* (no twist about either)."""
    a, b = unit(a), unit(b)
    c = max(-1.0, min(1.0, dot(a, b)))
    axis = cross(a, b)
    if norm(axis) < 1e-9:
        if c > 0:
            return IDENTITY
        # opposite: any axis perpendicular to a
        helper = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0)
        return axis_angle(unit(cross(a, helper)), math.pi)
    return axis_angle(unit(axis), math.acos(c))


def frame(x_hint: Vec, up: Vec) -> Mat:
    """Orthonormal frame (columns x, y, z) with z along *up* and x as close to *x_hint* as possible."""
    z = unit(up)
    y = unit(cross(z, x_hint))
    x = cross(y, z)
    return from_columns(x, y, z)


def euler_to_matrix(e: Iterable[float]) -> Mat:
    """``XYZ`` Euler in degrees -> ``Rz @ Ry @ Rx`` (the ``mathutils`` convention)."""
    x, y, z = (math.radians(v) for v in e)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return ((cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
            (-sy, cy * sx, cy * cx))


def matrix_to_euler(m: Mat, near: Vec | None = None) -> Vec:
    """Inverse of ``euler_to_matrix`` in degrees. With *near*, of the two equivalent solutions the one closest
    to it is returned and each angle is unwrapped towards it, so baked curves never jump by 360 degrees."""
    sy = max(-1.0, min(1.0, -m[2][0]))
    y = math.asin(sy)
    if abs(math.cos(y)) > 1e-6:
        x = math.atan2(m[2][1], m[2][2])
        z = math.atan2(m[1][0], m[0][0])
    else:  # gimbal lock: only x - z (or x + z) is defined; put it all in x
        x = math.atan2(-m[1][2], m[1][1])
        z = 0.0
    a = (math.degrees(x), math.degrees(y), math.degrees(z))
    if near is None:
        return a
    b = (a[0] + 180.0, 180.0 - a[1], a[2] + 180.0)  # the other Euler triple for the same rotation

    def wrap(v: Vec) -> Vec:
        return tuple(near[i] + ((v[i] - near[i] + 180.0) % 360.0) - 180.0 for i in range(3))  # type: ignore[return-value]

    a, b = wrap(a), wrap(b)
    return a if sum((a[i] - near[i]) ** 2 for i in range(3)) <= sum((b[i] - near[i]) ** 2 for i in range(3)) else b


def matrix_to_quaternion(m: Mat) -> tuple[float, float, float, float]:
    """Unit quaternion ``(x, y, z, w)`` of a rotation matrix (Shepperd's method: always divides by a large term)."""
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        q = ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, 0.25 * s)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        q = (0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s, (m[2][1] - m[1][2]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        q = ((m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s, (m[0][2] - m[2][0]) / s)
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        q = ((m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s, (m[1][0] - m[0][1]) / s)
    n = math.sqrt(sum(c * c for c in q))
    q = tuple(c / n for c in q)
    return q if q[3] >= 0 else tuple(-c for c in q)  # type: ignore[return-value]


# Godot is Y-up and looks down -Z; we are Z-up and our characters face -Y. (x, y, z) -> (x, z, -y) is a proper
# rotation (determinant +1): nothing is mirrored, a character's left stays +X, and a character facing the camera
# (-Y) ends up facing Godot's +Z, towards a camera that looks down -Z.
GODOT_FROM_OURS: Mat = ((1, 0, 0), (0, 0, 1), (0, -1, 0))  # type: ignore[assignment]


def to_godot(v: Vec) -> Vec:
    return (v[0], v[2], -v[1])


def to_godot_quaternion(m: Mat) -> tuple[float, float, float, float]:
    """Our rotation matrix, expressed as a Godot-space quaternion (conjugation by the axis change)."""
    c = GODOT_FROM_OURS
    return matrix_to_quaternion(mul(mul(c, m), transpose(c)))


# ── skeleton ────────────────────────────────────────────

REST_HEAD: dict[str, Vec] = {name: head for name, _, head, _ in SKELETON}
REST_TAIL: dict[str, Vec] = {name: tail for name, _, _, tail in SKELETON}
PARENT: dict[str, str | None] = {name: parent for name, parent, _, _ in SKELETON}
ORDER: list[str] = [name for name, _, _, _ in SKELETON]  # parents always precede children

# Points on the shoe that touch the floor (armature units, rest pose): heel and toe of each sole. The shoe
# is an ellipsoid centred 0.045 m in front of the ankle, 0.135 m long, its sole at z = 0.
CONTACT_POINTS: dict[str, dict[str, Vec]] = {
    "foot.L": {"heel": (0.095, 0.075, 0.0), "toe": (0.095, -0.165, 0.0)},
    "foot.R": {"heel": (-0.095, 0.075, 0.0), "toe": (-0.095, -0.165, 0.0)},
}
if PROFILE == "toon":  # the toon shoe's sole (``toon._body``): 0.162 m half-length centred 5 cm in front of the ankle, its
    # bottom 2 mm up. The toy's numbers were 4-5 cm short at each end, so a rolling foot sank its tip into the floor.
    CONTACT_POINTS = {
        "foot.L": {"heel": (0.1, 0.1, 0.002), "toe": (0.1, -0.2, 0.002)},
        "foot.R": {"heel": (-0.1, 0.1, 0.002), "toe": (-0.1, -0.2, 0.002)},
    }
if PROFILE == "kit":  # the kit's boot: heel 6 cm behind the ankle, toe tip 28 cm in front (measured on the meshes)
    CONTACT_POINTS = {
        "foot.L": {"heel": (0.114, 0.095, 0.0), "toe": (0.114, -0.245, 0.0)},
        "foot.R": {"heel": (-0.114, 0.095, 0.0), "toe": (-0.114, -0.245, 0.0)},
    }


class Posed:
    """Forward kinematics of one pose: every bone's accumulated rotation and head position (armature space)."""

    def __init__(self, joints: Mapping[str, Iterable[float]], hips_offset: Vec = (0.0, 0.0, 0.0)) -> None:
        self.w: dict[str, Mat] = {}
        self.head: dict[str, Vec] = {}
        for name in ORDER:
            q = euler_to_matrix(joints[name]) if name in joints else IDENTITY
            parent = PARENT[name]
            if parent is None:
                self.w[name] = q
                self.head[name] = REST_HEAD[name]
                continue
            self.w[name] = mul(self.w[parent], q)
            offset = sub(REST_HEAD[name], REST_HEAD[parent])
            self.head[name] = add(self.head[parent], apply(self.w[parent], offset))
            if name == "hips":
                self.head[name] = add(self.head[name], hips_offset)

    def point(self, bone: str, rest_point: Vec) -> Vec:
        """Where a point that sits at *rest_point* in the rest pose, fixed to *bone*, is now."""
        return add(self.head[bone], apply(self.w[bone], sub(rest_point, REST_HEAD[bone])))

    def contacts(self) -> dict[str, dict[str, Vec]]:
        return {foot: {k: self.point(foot, p) for k, p in pts.items()} for foot, pts in CONTACT_POINTS.items()}

    def lowest_contact(self) -> float:
        return min(p[2] for pts in self.contacts().values() for p in pts.values())


def to_world(p: Vec, location: Vec, yaw_deg: float, object_scale: float) -> Vec:
    """Armature-space point -> world, for an armature object at *location*, turned *yaw_deg* about Z."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    x, y, z = p[0] * object_scale, p[1] * object_scale, p[2] * object_scale
    return (location[0] + c * x - s * y, location[1] + s * x + c * y, location[2] + z)
