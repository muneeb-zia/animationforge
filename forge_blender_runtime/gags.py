"""Gag props and weather on stage (bpy): ``gagplan`` says where every piece is on every frame, this builds and bakes it.

Pieces of one kind share one mesh, so a hundred snowflakes or raindrops cost one mesh and a hundred objects.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import bpy

from forge_blender_runtime import gagplan, rig
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import hex_to_linear
from forge_blender_runtime.environments import Kit
from forge_blender_runtime.motion import Pose


def _bubble_material(name: str, color: str) -> bpy.types.Material:
    """A soap film: see-through in the middle, bright at the edge."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    fres = nt.nodes.new("ShaderNodeLayerWeight")
    fres.inputs[0].default_value = 0.35
    rgba = hex_to_linear(color)
    bsdf.inputs["Base Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Roughness"].default_value = 0.05
    nt.links.new(fres.outputs["Facing"], bsdf.inputs["Alpha"])
    mat.surface_render_method = "BLENDED"
    return mat


def _glow_material(name: str, color: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = hex_to_linear(color)
    bsdf.inputs["Emission Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Emission Strength"].default_value = 9.0
    return mat


def _quilt_material(name: str, color: str, color2: str) -> bpy.types.Material:
    """A patchwork blanket: big soft squares of two colours."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    check = nt.nodes.new("ShaderNodeTexChecker")
    check.inputs["Scale"].default_value = 6.0
    check.inputs["Color1"].default_value = hex_to_linear(color)
    check.inputs["Color2"].default_value = hex_to_linear(color2)
    nt.links.new(coord.outputs["Object"], check.inputs["Vector"])
    nt.links.new(check.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.85
    return mat


def _material(kit: Kit, finish: str, color: str, color2: str = "#FFFFFF") -> bpy.types.Material:
    if finish == "bubble":
        return _bubble_material(f"bubble_{color}", color)
    if finish == "glow":
        return _glow_material(f"glow_{color}", color)
    if finish == "glow_soft":
        mat = _glow_material(f"glow_soft_{color}", color)
        mat.node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value = 2.2
        return mat
    if finish == "glow_dim":
        mat = _glow_material(f"glow_dim_{color}", color)
        mat.node_tree.nodes.get("Principled BSDF").inputs["Emission Strength"].default_value = 1.05
        return mat
    if finish == "quilt":
        return _quilt_material(f"quilt_{color}", color, color2)
    return kit.m(finish, color)


def _pip_mesh(kit: Kit, r: float, color: str, style: str, name: str) -> tuple[bpy.types.Mesh, bpy.types.NodeTree, bpy.types.NodeTree]:
    """A puffy little star with a painted face: a sphere whose outline is a soft five-point star, so it has no sharp edge to
    look wrong in a close-up and catches its own glow. Faces -y, like everybody else."""
    from forge_blender_runtime import toon

    plan = {"skin": color, "decal": "none", "brow": "#8A5A12"}
    # its glow is the effect, so the star keeps the vinyl face (an emission it can brighten) in every style
    face = toon._face_material(f"{name}_face", plan, "vinyl_toy")
    nt = face.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    source = bsdf.inputs["Base Color"].links[0].from_socket
    nt.links.new(source, bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 1.0
    body = _glow_material(f"{name}_body", color)
    b_bsdf = body.node_tree.nodes.get("Principled BSDF")
    b_bsdf.inputs["Base Color"].default_value = (*hex_to_linear(color)[:3], 1.0)
    b_bsdf.inputs["Emission Strength"].default_value = 1.0
    n_theta, n_phi = 100, 30
    depth = r * 0.52
    fw, fh = r * 0.5, r * 0.5
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []

    def radial(theta: float) -> float:
        star = (0.5 + 0.5 * math.cos(5.0 * (theta - math.pi / 2))) ** 1.25
        return r * (0.6 + 0.4 * star)

    for j in range(n_phi + 1):
        phi = math.pi * j / n_phi
        for i in range(n_theta):
            theta = 2 * math.pi * i / n_theta
            rr = radial(theta) * math.sin(phi) ** 0.82
            verts.append((rr * math.cos(theta), -depth * math.cos(phi), rr * math.sin(theta)))
    for j in range(n_phi):
        for i in range(n_theta):
            a, b = j * n_theta + i, j * n_theta + (i + 1) % n_theta
            c, d = (j + 1) * n_theta + (i + 1) % n_theta, (j + 1) * n_theta + i
            faces.append((a, d, c, b))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(body)
    mesh.materials.append(face)
    uv = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        cy = sum(verts[v][1] for v in poly.vertices) / len(poly.vertices)
        poly.use_smooth = True
        poly.material_index = 1 if cy < 0 else 0
        for li in poly.loop_indices:
            v = verts[mesh.loops[li].vertex_index]
            uv.data[li].uv = (min(0.998, max(0.002, 0.5 + v[0] / (2 * fw))), min(0.998, max(0.002, 0.5 + v[2] / (2 * fh))))
    mesh.update()
    return mesh, body.node_tree, nt


def _blanket_mesh(kit: Kit, size: Any, mat: bpy.types.Material) -> bpy.types.Mesh:
    """A quilt with three shapes it can take: sagging under a weight, snapping up, and rippling."""
    w, d = float(size[0]), float(size[1])
    nx, ny = 32, 22
    verts = [((i / nx - 0.5) * w, (j / ny - 0.5) * d, 0.0) for j in range(ny + 1) for i in range(nx + 1)]
    faces = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i) for j in range(ny) for i in range(nx)]
    mesh = bpy.data.meshes.new("blanket")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True
    o = bpy.data.objects.new("blanket_tmp", mesh)
    kit.col.objects.link(o)
    o.shape_key_add(name="Basis", from_mix=False)
    sag, dome, ripple = o.shape_key_add(name="sag", from_mix=False), o.shape_key_add(name="dome", from_mix=False), o.shape_key_add(name="ripple", from_mix=False)
    for i, (x, y, _z) in enumerate(verts):
        u, v = x / (w / 2), y / (d / 2)
        hold = (1 - u * u) * (1 - v * v)  # the corners and hems are held; the middle is free
        sag.data[i].co = (x, y, -0.34 * hold)
        dome.data[i].co = (x, y, 0.16 * hold)
        ripple.data[i].co = (x, y, 0.09 * hold * math.sin(u * 5.5) * math.cos(v * 4.5))
    kit.col.objects.unlink(o)
    bpy.data.objects.remove(o)
    return mesh


def _mesh_for(kit: Kit, shape: str, size: Any, mat: bpy.types.Material) -> bpy.types.Mesh:
    pm = PartMesh()
    if shape == "box":
        sx, sy, sz = size if isinstance(size, (list, tuple)) else (size, size, size)
        pm.box((sx, sy, sz), trs(), mat, bevel=min(0.03, min(sx, sy, sz) / 5))
    elif shape in ("cylinder", "cone"):
        r, h = (size[0], size[-1]) if isinstance(size, (list, tuple)) else (size, size * 2)
        pm.cylinder(r, r if shape == "cylinder" else 0.005, h, trs(), mat, seg=20)
    elif shape == "flake":  # a leaf, a petal, a shred of balloon
        s = float(size)
        pm.superellipsoid((s, s * 0.62, s * 0.08), 0.8, trs(), mat, cuts=3)
    elif shape == "drop":
        s = float(size)
        pm.capsule((0, 0, -s * 5), (0, 0, s * 5), s, mat)
    elif shape == "dome":  # a jelly on a plate
        s = float(size)
        pm.superellipsoid((s, s, s * 0.8), 0.72, trs(), mat, cuts=8)
    elif shape == "balloon":  # the story's hero prop: round, a knot, and a string with a little wave in it
        r = float(size)
        pm.superellipsoid((r, r, r * 1.14), 1.0, trs(), mat, cuts=10)
        pm.cylinder(r * 0.13, 0.004, r * 0.2, trs((0, 0, -r * 1.2), rot=(180, 0, 0)), mat, seg=10)
        string = kit.m("cloth", "#F4F1EA")
        last = (0.0, 0.0, -r * 1.28)
        for i in range(1, 7):
            p = (0.05 * r * math.sin(i * 1.3), 0.0, -r * 1.28 - i * r * 0.32)
            pm.capsule(last, p, 0.006, string)
            last = p
    elif shape == "rod":  # one unit long and one thick: a string segment is this, scaled
        pm.limb_seg = 8
        pm.cylinder(1.0, 1.0, 1.0, trs(), mat, seg=8)
    elif shape == "balloon_bare":  # a balloon whose string is real: its neck is at the origin of a string's end, so it leans with it
        r = float(size)
        pm.superellipsoid((r, r, r * 1.14), 1.0, trs(), mat, cuts=10)
        pm.cylinder(r * 0.13, 0.004, r * 0.2, trs((0, 0, -r * 1.2), rot=(180, 0, 0)), mat, seg=10)
    elif shape == "sky_star":  # a bright heart with four long points: how a star looks to a child
        s = float(size)
        pm.sphere(s * 0.42, trs(), mat, seg=10, rings=6)
        pm.superellipsoid((s * 0.13, s * 0.08, s * 1.2), 0.7, trs(), mat, cuts=3)
        pm.superellipsoid((s * 1.2, s * 0.08, s * 0.13), 0.7, trs(), mat, cuts=3)
    elif shape == "basket":  # a little woven basket, open at the top
        s = float(size)
        pm.lathe([(s * 0.55, -s * 0.5), (s * 0.82, -s * 0.42), (s, 0.0), (s * 1.08, s * 0.32), (s * 0.98, s * 0.34), (s * 0.9, 0.0), (s * 0.5, -s * 0.34), (0.001, -s * 0.36)],
                 trs(), mat, seg=24)
    elif shape in ("umbrella", "umbrella_out"):  # the grip is at the origin, so a hand holds it where a hand would
        r = float(size)
        stick, rib = kit.m("plastic", "#6B3F1D"), kit.m("plastic", "#E5E7EB")
        top = r * 1.18
        pm.cylinder(r * 0.03, r * 0.03, top + r * 0.2, trs((0, 0, (top - r * 0.2) / 2)), stick, seg=10)
        pm.capsule((0, 0, -r * 0.2), (r * 0.11, 0, -r * 0.3), r * 0.03, stick)
        if shape == "umbrella":
            profile = [(r, top - r * 0.46), (r * 0.86, top - r * 0.24), (r * 0.56, top - r * 0.07), (r * 0.24, top), (0.001, top + r * 0.03)]
        else:  # the wind has had it: a bowl on a stick
            profile = [(0.001, top - r * 0.02), (r * 0.26, top + r * 0.02), (r * 0.58, top + r * 0.22), (r * 0.86, top + r * 0.55), (r * 0.98, top + r * 0.85)]
        pm.lathe(profile, trs(), mat, seg=18, closed=False)
        for i in range(8):
            a = math.radians(45 * i + 11)
            last = None
            for rr, z in profile:
                p = (rr * math.cos(a), rr * math.sin(a), z - r * 0.012)
                if last is not None:
                    pm.capsule(last, p, r * 0.012, rib)
                last = p
    elif shape == "rainbow":
        s = float(size)
        for i, colour in enumerate(("#EF4444", "#F97316", "#FACC15", "#22C55E", "#3B82F6", "#A855F7")):
            pm.torus(s * (1.0 - i * 0.085), s * 0.044, trs(rot=(90, 0, 0)), kit.m("glow_dim", colour), seg=72)
    elif shape == "star":
        s = float(size)
        for i in range(5):
            a = math.radians(72 * i + 90)
            pm.capsule((0, 0, 0), (math.cos(a) * s, 0, math.sin(a) * s), s * 0.2, mat)
    elif shape == "heart":
        s = float(size)
        pm.sphere(s * 0.55, trs((-s * 0.42, 0, s * 0.25)), mat, seg=16, rings=10)
        pm.sphere(s * 0.55, trs((s * 0.42, 0, s * 0.25)), mat, seg=16, rings=10)
        pm.cylinder(s * 0.72, 0.005, s * 1.15, trs((0, 0, -s * 0.42), rot=(180, 0, 0)), mat, seg=16)
    else:
        r = float(size[0] if isinstance(size, (list, tuple)) else size)
        pm.sphere(r, trs(), mat, seg=20 if r > 0.05 else 10, rings=12 if r > 0.05 else 6)
    o = pm.to_object("gag_tmp", kit.col)
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    return mesh


def _bake(baker: Baker, o: bpy.types.Object, track: Sequence[gagplan.Sample], frames: int) -> None:
    """One key per frame. A hidden piece waits where it will appear, so motion blur never draws a streak to it."""
    samples = list(track[:frames])
    visible = [i for i, s in enumerate(samples) if s[2] != (0.0, 0.0, 0.0)]
    for i, (loc, rot, scale) in enumerate(samples):
        if scale == (0.0, 0.0, 0.0) and visible:
            near = min(visible, key=lambda v: abs(v - i))
            loc, rot = samples[near][0], samples[near][1]
        baker.vector(o, "location", 1 + i, loc)
        baker.vector(o, "rotation_euler", 1 + i, [math.radians(a) for a in rot])
        baker.vector(o, "scale", 1 + i, scale)


def _stage_light(baker: Baker, p: Mapping[str, Any], collection: bpy.types.Collection, frames: int) -> None:
    """A real lamp inside a glowing prop: what the star lights up, it really lights up."""
    spec = p["light"]
    data = bpy.data.lights.new(f"{p['name']}_light", "POINT")
    data.color = hex_to_linear(str(spec.get("color", "#FFE9A8")))[:3]
    data.shadow_soft_size = float(spec.get("soft", 0.08))
    power = float(spec.get("power", 8.0))
    o = bpy.data.objects.new(f"{p['name']}_light", data)
    collection.objects.link(o)
    dz = float(spec.get("z", 0.0))
    dy = float(spec.get("y", 0.0))
    track = spec.get("track") or []
    for i, (loc, _rot, scale) in enumerate(list(p["track"])[:frames]):
        baker.vector(o, "location", 1 + i, (loc[0], loc[1] + dy, loc[2] + dz))
        lit = 0.0 if scale == (0.0, 0.0, 0.0) else (float(track[i]) if i < len(track) else 1.0)
        baker.add(data, "energy", 0, 1 + i, power * lit)


def _stage_pip(baker: Baker, p: Mapping[str, Any], kit: Kit, style: str, collection: bpy.types.Collection, frames: int, fps: float) -> None:
    """The star: its mesh, its glow, its changing face, its lamp."""
    from types import SimpleNamespace

    from forge_blender_runtime import motion, toonface
    from forge_blender_runtime.toon import bake_face

    mesh, body_tree, face_tree = _pip_mesh(kit, float(p["size"]), p["color"], style, p["name"])
    o = bpy.data.objects.new(p["name"], mesh)
    collection.objects.link(o)
    o.visible_shadow = False  # its lamp is inside it: a star that shadowed its own lamp would light nothing
    _bake(baker, o, p["track"], frames)
    glow = p.get("glow") or [1.0] * frames
    strength = 2.4
    for tree in (body_tree, face_tree):
        node = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        path = f'nodes["{node.name}"].inputs["Emission Strength"].default_value'
        scale_here = strength if tree is body_tree else strength * 0.42
        for i, v in enumerate(glow[:frames]):
            baker.add(tree, path, 0, 1 + i, v * scale_here)
    beats = [{"t": float(f.get("t", 0.0)), "face": str(f.get("face", "happy"))} for f in p.get("faces") or []]
    track = toonface.frames_track(frames, fps, emotion="happy", beats=beats, lines=[], blinks=motion.blink_times(len(p["name"]) + 3, frames / fps + 1),
                                  eye_angles=[(0.0, 0.0)] * frames)
    bake_face(baker, SimpleNamespace(face_tree=face_tree), track, 1)
    if p.get("light"):
        _stage_light(baker, p, collection, frames)


def stage_gags(spec: Mapping[str, Any], *, poses: Mapping[str, Sequence[Pose]], scales: Mapping[str, float], style: str,
               collection: bpy.types.Collection, baker: Baker, fps: float, frames: int) -> dict[str, Any]:
    """Build and bake every gag and the shot's weather. Returns what was staged, for the job report."""
    kit = Kit(style, collection)

    def head_of(who: str, t: float) -> gagplan.Vec:
        seq = poses.get(who)
        if not seq:
            return (0.0, 0.0, 1.0)
        pose = seq[min(len(seq) - 1, max(0, int(round(t * fps))))]
        posed = k.Posed(pose.joints, pose.hips_offset)
        tail = k.add(posed.head["head"], k.apply(posed.w["head"], k.sub(k.REST_TAIL["head"], k.REST_HEAD["head"])))
        return k.to_world(tail, pose.location, pose.yaw, scales.get(who, 1.0))

    def yaw_of(who: str, t: float) -> float:
        seq = poses.get(who)
        return float(seq[min(len(seq) - 1, max(0, int(round(t * fps))))].yaw) if seq else 0.0

    from forge_blender_runtime import touch
    from forge_blender_runtime.contactplan import planners

    bodies = {c: touch.body_of(spec["characters"][c]) for c in poses if c in spec.get("characters", {})} if rig.PROFILE == "toon" else {}
    if bodies:
        pieces, _anchors = gagplan.plan_all(spec.get("gags") or [], frames=frames, fps=fps, **planners(poses, bodies, fps))
    else:
        pieces = []
        for gag in spec.get("gags") or []:
            try:
                pieces += gagplan.plan_gag(gag, frames=frames, fps=fps, head_of=head_of, yaw_of=yaw_of)
            except Exception as exc:  # one broken gag must not lose the whole shot
                print(f"[forge] gag failed: {type(exc).__name__}: {exc}: {str(gag)[:90]}")
    weather = str(spec.get("weather") or "")
    if weather:
        # the air fills everywhere the action goes: a chase runs through it, not out of it
        points = [a.get("mark", [0, 0]) for a in spec.get("actors", [])] or [[0, 0]]
        points += [b["to"] for a in spec.get("actors", []) for b in a.get("acting") or [] if b.get("to")]
        xs, ys = [float(m[0]) for m in points], [float(m[1]) for m in points]
        pieces += gagplan.plan_weather(weather, frames=frames, fps=fps, center=((min(xs) + max(xs)) / 2, sum(ys) / len(ys)),
                                       seed=len(spec.get("id", "")), wide=4.2 + (max(xs) - min(xs)) / 2)
    meshes: dict[tuple, bpy.types.Mesh] = {}
    for p in pieces:
        try:
            if p["shape"] == "pip":
                _stage_pip(baker, p, kit, style, collection, frames, fps)
                continue
            if p["shape"] == "blanket":
                mesh = _blanket_mesh(kit, p["size"], _material(kit, "quilt", p["color"], p.get("color2", "#FFFFFF")))
                o = bpy.data.objects.new(p["name"], mesh)
                collection.objects.link(o)
                _bake(baker, o, p["track"], frames)
                for key_name, values in (p.get("shape_keys") or {}).items():
                    for i, v in enumerate(values[:frames]):
                        baker.add(mesh.shape_keys, f'key_blocks["{key_name}"].value', 0, 1 + i, v)
                continue
            key = (p["shape"], str(p["size"]), p["color"], p["finish"])
            if key not in meshes:
                meshes[key] = _mesh_for(kit, p["shape"], p["size"], _material(kit, p["finish"], p["color"]))
            o = bpy.data.objects.new(p["name"], meshes[key])
            collection.objects.link(o)
            _bake(baker, o, p["track"], frames)
            if p.get("light"):
                o.visible_shadow = False  # the lamp is inside it
                _stage_light(baker, p, collection, frames)
        except Exception as exc:  # one broken piece must not lose the whole shot
            print(f"[forge] gag piece failed: {type(exc).__name__}: {exc}: {p.get('name')}")
    return {"gags": len(spec.get("gags") or []), "weather": weather, "pieces": len(pieces)}


__all__ = ["stage_gags"]
