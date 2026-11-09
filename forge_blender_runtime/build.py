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
        self.limb_seg = 20  # segments of a capsule; close-ups of toy limbs want more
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
        seg = self.limb_seg
        self.cylinder(radius, r_end, length, m, mat, bone, seg=seg)
        self.sphere(radius, Matrix.Translation(Vector(p0)), mat, bone, seg=seg, rings=seg // 2)
        self.sphere(r_end, Matrix.Translation(Vector(p1)), mat, bone, seg=seg, rings=seg // 2)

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

    def superellipsoid(self, radii, e: float, m: Matrix, mat, bone: str | None = None, cuts: int = 12,
                       smooth: bool = True) -> list:
        """A rounded box (*e* = 1 a plain ellipsoid, smaller = squarer): a cube grid pushed out onto the surface, so
        there are no poles and the mesh is even, which a painted face needs. The toy characters are built of these.

        The grid is made vertex by vertex: ``bmesh.ops.subdivide_edges`` invalidates the wrappers of earlier parts, so
        ``_finish`` would mistake them for new and move them all."""
        before = set(self.bm.verts)
        n = cuts + 1
        p = 2.0 / e
        rx, ry, rz = radii
        grid: dict[tuple[int, int, int], object] = {}

        def vert(i: int, j: int, k: int):
            key = (i, j, k)
            if key not in grid:
                d = Vector((2 * i / n - 1, 2 * j / n - 1, 2 * k / n - 1)).normalized()
                t = (abs(d.x / rx) ** p + abs(d.y / ry) ** p + abs(d.z / rz) ** p) ** (-1.0 / p)
                grid[key] = self.bm.verts.new(m @ (d * t))
            return grid[key]

        for a in range(n):
            for b in range(n):
                self.bm.faces.new((vert(a, b, n), vert(a + 1, b, n), vert(a + 1, b + 1, n), vert(a, b + 1, n)))  # +z
                self.bm.faces.new((vert(a, b + 1, 0), vert(a + 1, b + 1, 0), vert(a + 1, b, 0), vert(a, b, 0)))  # -z
                self.bm.faces.new((vert(a, 0, b), vert(a + 1, 0, b), vert(a + 1, 0, b + 1), vert(a, 0, b + 1)))  # -y
                self.bm.faces.new((vert(a, n, b + 1), vert(a + 1, n, b + 1), vert(a + 1, n, b), vert(a, n, b)))  # +y
                self.bm.faces.new((vert(n, a, b), vert(n, a + 1, b), vert(n, a + 1, b + 1), vert(n, a, b + 1)))  # +x
                self.bm.faces.new((vert(0, a, b + 1), vert(0, a + 1, b + 1), vert(0, a + 1, b), vert(0, a, b)))  # -x
        return self._finish(before, mat, bone, smooth)

    def cut(self, verts: list, point, normal) -> None:
        """Slice the part made of *verts* by a plane, keeping the side *normal* points to. The new vertices and faces
        inherit the part's material and bone weight, so nothing else needs doing or tracking."""
        edges = list({ed for v in verts for ed in v.link_edges})
        faces = list({f for v in verts for f in v.link_faces})
        bmesh.ops.bisect_plane(self.bm, geom=verts + edges + faces, plane_co=Vector(point),
                               plane_no=Vector(normal).normalized(), clear_inner=True)

    def lathe(self, profile, m: Matrix, mat, bone: str | None = None, seg: int = 40, closed: bool = True) -> list:
        """A profile of (radius, z) points turned around the Z axis, with both ends closed unless told otherwise. Skirts, lampshades."""
        before = set(self.bm.verts)
        rings = [[self.bm.verts.new(m @ Vector((r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), z)))
                  for i in range(seg)] for r, z in profile]
        for a, b in zip(rings, rings[1:], strict=False):
            for i in range(seg):
                j = (i + 1) % seg
                self.bm.faces.new((a[i], a[j], b[j], b[i]))
        if closed:
            self.bm.faces.new(rings[0])
            self.bm.faces.new(list(reversed(rings[-1])))
        return self._finish(before, mat, bone, True)

    def prism(self, outline, depth: float, m: Matrix, mat, bone: str | None = None) -> list:
        """A flat badge: a closed 2-D *outline* (x, z) extruded along Y by *depth* (stars, hearts, patches)."""
        before = set(self.bm.verts)
        front = [self.bm.verts.new(m @ Vector((x, -depth / 2, z))) for x, z in outline]
        back = [self.bm.verts.new(m @ Vector((x, depth / 2, z))) for x, z in outline]
        self.bm.faces.new(front)
        self.bm.faces.new(list(reversed(back)))
        n = len(outline)
        for i in range(n):
            self.bm.faces.new((front[(i + 1) % n], front[i], back[i], back[(i + 1) % n]))
        return self._finish(before, mat, bone, False)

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
