"""Mesh toolkit (bpy/bmesh): compose primitives into one mesh with per-part materials and bone weights.

Characters and props are built from parametric primitives instead of downloaded models, so every look is
generated from the IR (colours, proportions, accessories) and is identical on every run.
"""

from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from forge_blender_runtime.flatshape import flat_surface_point, is_flat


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

    def soft_limb(self, joints, profile, bones, mats, *, seg: int | None = None, step: float = 0.012, blend: float = 0.05,
                  root: str | None = None, root_blend: float = 0.0, cap_start: bool = True, cap_end: bool = True) -> list:
        """One smooth tube through *joints* (shoulder, elbow, wrist) that bends at each joint instead of breaking.

        Each ring is weighted between the bones on either side of the nearest joint over ``blend`` metres, so a bent elbow
        is a curve, not two cylinders meeting (use it with dual-quaternion skinning, which keeps the volume).
        ``profile`` [(metres along, radius)] shapes it; ``mats`` [(until metres along, material)] dresses it, a sleeve and
        then skin; ``root`` takes part of the first ``root_blend`` metres, so a shoulder never comes away from the chest."""
        pts = [Vector(p) for p in joints]
        lengths = [0.0]
        for a, b in zip(pts, pts[1:], strict=False):
            lengths.append(lengths[-1] + (b - a).length)
        total = lengths[-1]
        seg = seg or self.limb_seg
        ss = [min(total, k * step) for k in range(int(math.ceil(total / step)) + 1)]
        ps, rs = [p for p, _ in profile], [r for _, r in profile]

        def radius(s: float) -> float:
            if s <= ps[0]:
                return rs[0]
            for (s0, r0), (s1, r1) in zip(profile, profile[1:], strict=False):
                if s0 <= s <= s1:
                    u = (s - s0) / max(1e-6, s1 - s0)
                    return r0 + (r1 - r0) * u * u * (3 - 2 * u)
            return rs[-1]

        def point(s: float) -> tuple[Vector, Vector]:
            for i in range(len(pts) - 1):
                if s <= lengths[i + 1] or i == len(pts) - 2:
                    d = pts[i + 1] - pts[i]
                    u = (s - lengths[i]) / max(1e-6, d.length)
                    return pts[i] + d * u, d.normalized()
            return pts[-1], (pts[-1] - pts[-2]).normalized()

        def weights(s: float) -> dict[str, float]:
            seg_i = max(0, min(len(bones) - 1, next((i for i in range(len(pts) - 1) if s <= lengths[i + 1]), len(pts) - 2)))
            w = {bones[seg_i]: 1.0}
            for k in range(1, len(pts) - 1):
                if abs(s - lengths[k]) < blend:
                    t = (s - (lengths[k] - blend)) / (2 * blend)
                    t = t * t * (3 - 2 * t)
                    w = {bones[k - 1]: 1.0 - t, bones[k]: t}
            if root and root_blend and s < root_blend:
                r = 0.5 * (1.0 - (s / root_blend) ** 2)
                w = {b: v * (1.0 - r) for b, v in w.items()}
                w[root] = w.get(root, 0.0) + r
            return w

        def mat_at(s: float):
            return next((m for until, m in mats if s <= until), mats[-1][1])

        before = set(self.bm.verts)
        rings: list[tuple[float, list]] = []
        ref = Vector((1.0, 0.0, 0.0))

        def ring(s: float, centre: Vector, axis: Vector, r: float) -> list:
            side = ref - axis * ref.dot(axis)
            if side.length < 1e-4:
                side = Vector((0.0, 1.0, 0.0)) - axis * axis.y
            side.normalize()
            up = axis.cross(side)
            return [self.bm.verts.new(centre + (side * math.cos(2 * math.pi * k / seg) + up * math.sin(2 * math.pi * k / seg)) * r)
                    for k in range(seg)]

        p0, a0 = point(0.0)
        if cap_start:  # a rounded end, made of rings that close in
            r0 = radius(0.0)
            for i in range(5, 0, -1):
                ang = math.pi / 2 * i / 6
                rings.append((0.0, ring(0.0, p0 - a0 * r0 * math.sin(ang), a0, r0 * math.cos(ang))))
        for s in ss:
            c, a = point(s)
            rings.append((s, ring(s, c, a, radius(s))))
        p1, a1 = point(total)
        if cap_end:
            r1 = radius(total)
            for i in range(1, 6):
                ang = math.pi / 2 * i / 6
                rings.append((total, ring(total, p1 + a1 * r1 * math.sin(ang), a1, r1 * math.cos(ang))))
        for (s0, r0), (s1, r1) in zip(rings, rings[1:], strict=False):
            mi = self._slot(mat_at((s0 + s1) / 2))
            for k in range(seg):
                f = self.bm.faces.new((r0[k], r0[(k + 1) % seg], r1[(k + 1) % seg], r1[k]))
                f.material_index, f.smooth = mi, True
        for end, outward in ((rings[0], -a0), (rings[-1], a1)):
            s, ring_v = end
            centre = sum((v.co for v in ring_v), Vector()) / len(ring_v) + outward * 0.002
            pole = self.bm.verts.new(centre)
            mi = self._slot(mat_at(s))
            for k in range(seg):
                f = self.bm.faces.new((ring_v[k], pole, ring_v[(k + 1) % seg]) if outward is a1 else (ring_v[(k + 1) % seg], pole, ring_v[k]))
                f.material_index, f.smooth = mi, True
            rings.append((s, [pole]))
        for s, ring_v in rings:
            for bone, w in weights(s).items():
                gi = self._group(bone)
                for v in ring_v:
                    v[self.deform][gi] = w
        made = [v for v in self.bm.verts if v not in before]
        bmesh.ops.recalc_face_normals(self.bm, faces=list({f for v in made for f in v.link_faces}))  # the end caps face out
        return made

    def blend_weights(self, verts: list, bone_a: str, bone_b: str, z0: float, z1: float) -> None:
        """Re-weight a rigid part between two bones by height: below *z0* all *bone_a*, above *z1* all *bone_b* (a waist)."""
        ga, gb = self._group(bone_a), self._group(bone_b)
        for v in verts:
            t = min(1.0, max(0.0, (v.co.z - z0) / max(1e-6, z1 - z0)))
            t = t * t * (3 - 2 * t)
            layer = v[self.deform]
            for key in list(layer.keys()):
                del layer[key]
            layer[ga] = 1.0 - t
            layer[gb] = t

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
        flat = is_flat(radii)  # a pond, an apron, a cap's brim: laid out to reach its full width (flatshape)

        def vert(i: int, j: int, k: int):
            key = (i, j, k)
            if key not in grid:
                c = (2 * i / n - 1, 2 * j / n - 1, 2 * k / n - 1)
                if flat:
                    grid[key] = self.bm.verts.new(m @ Vector(flat_surface_point(c, radii, p)))
                else:
                    d = Vector(c).normalized()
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
