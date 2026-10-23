"""Mesh toolkit (bpy/bmesh): compose primitives into one mesh with per-part materials and bone weights.

Characters and props are built from parametric primitives instead of downloaded models, so every look is
generated from the IR (colours, proportions, accessories) and is identical on every run.
"""

from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector


def trs(loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)) -> Matrix:
    """Location / rotation (degrees, XYZ) / scale matrix."""
    q = Euler([math.radians(a) for a in rot], "XYZ").to_quaternion()
    if isinstance(scale, (int, float)):
        scale = (scale, scale, scale)
    return Matrix.LocRotScale(Vector(loc), q, Vector(scale))


def align_z(p0, p1) -> tuple[Matrix, float]:
    """Matrix placing a Z-aligned primitive centred between *p0* and *p1*; returns (matrix, length)."""
    a, b = Vector(p0), Vector(p1)
    d = b - a
    length = d.length or 1e-6
    rot = d.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
    return Matrix.Translation((a + b) / 2) @ rot, length


class PartMesh:
    """Accumulates primitives into one bmesh. Each part gets a material slot and (optionally) a bone weight."""

    def __init__(self) -> None:
        self.bm = bmesh.new()
        self.deform = self.bm.verts.layers.deform.verify()
        self.materials: list[bpy.types.Material] = []
        self.groups: list[str] = []

    def _slot(self, mat: bpy.types.Material) -> int:
        if mat not in self.materials:
            self.materials.append(mat)
        return self.materials.index(mat)

    def _group(self, name: str) -> int:
        if name not in self.groups:
            self.groups.append(name)
        return self.groups.index(name)

    def _finish(self, before: set, mat, bone: str | None, smooth: bool) -> list:
        verts = [v for v in self.bm.verts if v not in before]
        mi = self._slot(mat)
        for f in {f for v in verts for f in v.link_faces}:
            f.material_index = mi
            f.smooth = smooth
        if bone:
            gi = self._group(bone)
            for v in verts:
                v[self.deform][gi] = 1.0
        return verts

    # ── primitives ─────────────────────────────────────

    def sphere(self, radius: float, m: Matrix, mat, bone: str | None = None, seg: int = 32, rings: int = 16,
               smooth: bool = True) -> list:
        before = set(self.bm.verts)
        bmesh.ops.create_uvsphere(self.bm, u_segments=seg, v_segments=rings, radius=radius, matrix=m)
        return self._finish(before, mat, bone, smooth)

    def box(self, size, m: Matrix, mat, bone: str | None = None, bevel: float = 0.0, segments: int = 3,
            smooth: bool | None = None) -> list:
        before = set(self.bm.verts)
        res = bmesh.ops.create_cube(self.bm, size=1.0, matrix=m @ Matrix.Diagonal((*size, 1.0)))
        if bevel > 0:
            edges = list({e for v in res["verts"] for e in v.link_edges})
            bmesh.ops.bevel(self.bm, geom=list(res["verts"]) + edges, offset=bevel, segments=segments,
                            profile=0.5, affect="EDGES", clamp_overlap=True)
        return self._finish(before, mat, bone, bevel > 0 if smooth is None else smooth)

    def cylinder(self, r1: float, r2: float, depth: float, m: Matrix, mat, bone: str | None = None,
                 seg: int = 24, smooth: bool = True) -> list:
        before = set(self.bm.verts)
        bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r1, radius2=r2,
                              depth=depth, matrix=m)
        return self._finish(before, mat, bone, smooth)

    def capsule(self, p0, p1, radius: float, mat, bone: str | None = None, r_end: float | None = None) -> None:
        """Limb segment: a cylinder between two joints with spheres capping (and hiding) both joints."""
        m, length = align_z(p0, p1)
        r_end = radius if r_end is None else r_end
        self.cylinder(radius, r_end, length, m, mat, bone, seg=20)
        self.sphere(radius, Matrix.Translation(Vector(p0)), mat, bone, seg=20, rings=10)
        self.sphere(r_end, Matrix.Translation(Vector(p1)), mat, bone, seg=20, rings=10)

    def torus(self, major: float, minor: float, m: Matrix, mat, bone: str | None = None, seg: int = 32,
              ring: int = 12) -> list:
        before = set(self.bm.verts)
        grid = []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            row = []
            for k in range(ring):
                b = 2 * math.pi * k / ring
                p = Vector(((major + minor * math.cos(b)) * math.cos(a), (major + minor * math.cos(b)) * math.sin(a),
                            minor * math.sin(b)))
                row.append(self.bm.verts.new(m @ p))
            grid.append(row)
        for i in range(seg):
            for k in range(ring):
                self.bm.faces.new((grid[i][k], grid[(i + 1) % seg][k], grid[(i + 1) % seg][(k + 1) % ring],
                                   grid[i][(k + 1) % ring]))
        return self._finish(before, mat, bone, True)

    def cap(self, radius: float, center, mat, bone: str | None, plane_no, offset: float) -> list:
        """A sphere cut by a plane (clean edge, no vertex stair-steps), keeping the side *plane_no* points to.

        Hair caps and helmets: the plane passes ``offset`` metres from the centre along ``plane_no``.
        """
        before = set(self.bm.verts)
        verts = self.sphere(radius, Matrix.Translation(Vector(center)), mat, bone, seg=48, rings=24)
        edges = list({e for v in verts for e in v.link_edges})
        faces = list({f for v in verts for f in v.link_faces})
        n = Vector(plane_no).normalized()
        bmesh.ops.bisect_plane(self.bm, geom=verts + edges + faces, plane_co=Vector(center) + n * offset,
                               plane_no=n, clear_inner=True)
        kept = self._finish(before, mat, bone, True)  # includes the vertices the cut created
        faces = list({f for v in kept for f in v.link_faces})
        bmesh.ops.solidify(self.bm, geom=faces, thickness=0.014)  # copies keep material + bone weight
        return kept

    # ── output ─────────────────────────────────────────

    def to_object(self, name: str, collection: bpy.types.Collection) -> bpy.types.Object:
        mesh = bpy.data.meshes.new(name)
        self.bm.normal_update()
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mat in self.materials:
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        for g in self.groups:
            obj.vertex_groups.new(name=g)
        collection.objects.link(obj)
        return obj


def new_collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def empty(name: str, loc, collection: bpy.types.Collection) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, None)
    obj.location = loc
    collection.objects.link(obj)
    return obj


def reset_scene() -> bpy.types.Scene:
    """Start from an empty scene (factory startup still ships a cube, light and camera)."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.armatures):
        for item in list(block):
            block.remove(item)
    return bpy.context.scene
