"""The scene composer (bpy): a set described entirely in data, so a new location needs no new code.

An episode says what is in the room: a floor, walls, and a list of items. An item is a toy-style library model, a shape
in any colour, a piece of 3D lettering, a crowd, or one of the builders the set kit already has. It is plain, validated
data with no code, so it stays safe, repeatable and cacheable, while a director can invent any place a story needs.

    {"floor": {"pattern": "wood", "color": "#E8A35F"}, "walls": {"color": "#BDE3FF", "trim": "#FFFFFF", "y": 2.6},
     "items": [{"prop": "bed_single_A", "at": [-1.4, 1.6], "rot": 0},
               {"text": "ZOO", "at": [0, 2.5], "z": 1.6, "size": 0.4, "color": "#FF5A5F"},
               {"shape": "ball", "size": 0.3, "at": [1, 1], "z": 0.3, "color": "#3A86FF", "finish": "glossy"},
               {"crowd": {"rows": 4, "cols": 12, "at": [0, 3.0], "dx": 0.55, "dy": 0.5, "dz": 0.32}},
               {"kit": "tree", "at": [3, 4], "scale": 1.2}]}
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import hex_to_linear

# one library unit in metres, per pack: the toy characters are about 1.15 m (children) to 1.75 m (adults) tall
PACK_SCALE = {"furniture": 0.55, "restaurant": 0.55, "city": 4.0}
KIT_ITEMS = ("tree", "bench", "plant", "street_lamp", "playground", "clouds", "flower_bed", "window")
SPECTATOR_COLORS = ("#FF5A5F", "#3A86FF", "#FFD23F", "#2EC4B6", "#C77DFF", "#FF9F45", "#7BD651", "#FF7AB6")
SKINS = ("#F6CFAE", "#C98A5E", "#A8683F", "#E8B48C")

_LOADED: dict[str, list[tuple[bpy.types.Mesh, Matrix]]] = {}
_BOUNDS: dict[str, tuple[Vector, Vector]] = {}
_IMAGES: dict[str, bpy.types.Image] = {}
_MATERIALS: dict[str, bpy.types.Material] = {}


def reset() -> None:
    _LOADED.clear()
    _BOUNDS.clear()
    _IMAGES.clear()
    _MATERIALS.clear()


def _stem(name: str) -> str:
    return name.split(".")[0]


def _shared_material(mat: bpy.types.Material) -> bpy.types.Material:
    """One material and one texture per pack: every glTF import brings its own copy of the same atlas, and a set of 40
    props would otherwise put 40 copies of it on a 4 GB GPU."""
    key = _stem(mat.name)
    if key in _MATERIALS:
        return _MATERIALS[key]
    if mat.use_nodes:
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None:
                ikey = _stem(node.image.name)
                node.image = _IMAGES.setdefault(ikey, node.image)
    _MATERIALS[key] = mat
    return mat


def _load(path: str) -> list[tuple[bpy.types.Mesh, Matrix]]:
    """Import a glTF once. Later placements share its meshes, so 30 chairs cost one chair's memory."""
    if path in _LOADED:
        return _LOADED[path]
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    parts: list[tuple[bpy.types.Mesh, Matrix]] = []
    pts: list[Vector] = []
    for o in new:
        if o.type == "MESH":
            for slot in range(len(o.data.materials)):
                if o.data.materials[slot] is not None:
                    o.data.materials[slot] = _shared_material(o.data.materials[slot])
            m = o.matrix_world.copy()
            parts.append((o.data, m))
            pts += [m @ Vector(c) for c in o.bound_box]
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    if pts:
        _BOUNDS[path] = (Vector([min(p[i] for p in pts) for i in range(3)]),
                         Vector([max(p[i] for p in pts) for i in range(3)]))
    _LOADED[path] = parts
    return parts


def _rot(value) -> Euler:
    if isinstance(value, (int, float)):
        return Euler((0.0, 0.0, math.radians(value)), "XYZ")
    return Euler([math.radians(v) for v in (list(value) + [0, 0, 0])[:3]], "XYZ")


def place_prop(kit, item: dict) -> list[bpy.types.Object]:
    """A library model on the floor (or at ``z``), its footprint centred on ``at``, facing ``rot`` degrees."""
    path = item["gltf"]
    parts = _load(path)
    if not parts or path not in _BOUNDS:
        return []
    lo, hi = _BOUNDS[path]
    scale = float(item.get("scale", 1.0)) * PACK_SCALE.get(str(item.get("pack")), 1.0)
    x, y = item["at"][0], item["at"][1]
    base = Matrix.Translation((x, y, float(item.get("z", 0.0)))) @ _rot(item.get("rot", 0)).to_matrix().to_4x4() \
        @ Matrix.Scale(scale, 4) @ Matrix.Translation((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
    out = []
    for mesh, m in parts:
        o = bpy.data.objects.new(f"prop_{Path(path).stem}"[:60], mesh)
        kit.col.objects.link(o)
        o.matrix_world = base @ m
        kit.objects.append(o)
        out.append(o)
    return out


def _finish(kit, item: dict):
    finish = str(item.get("finish", "plastic"))
    color = str(item.get("color", "#FFFFFF"))
    if finish == "rainbow":
        return _rainbow(item.get("id", "rainbow"))
    return kit.m(finish, color)


def _rainbow(name: str) -> bpy.types.Material:
    """A glowing rainbow gradient: LED walls, stage screens."""
    key = f"rainbow_{name}"
    if key in _MATERIALS:
        return _MATERIALS[key]
    mat = bpy.data.materials.new(key)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out, em = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeEmission")
    coord, sep, ramp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    colors = ("#FF5FA2", "#FFD23F", "#7BE35C", "#3DD6F5", "#8E7BFF")
    els[0].color, els[0].position = hex_to_linear(colors[0]), 0.0
    els[1].color, els[1].position = hex_to_linear(colors[-1]), 1.0
    for i, c in enumerate(colors[1:-1]):
        e = els.new((i + 1) / (len(colors) - 1))
        e.color = hex_to_linear(c)
    em.inputs["Strength"].default_value = 2.6
    nt.links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    _MATERIALS[key] = mat
    return mat


def place_shape(kit, item: dict) -> None:
    mat = _finish(kit, item)
    x, y = item["at"][0], item["at"][1]
    z = float(item.get("z", 0.0))
    shape = str(item["shape"])
    rot = [math.degrees(a) for a in _rot(item.get("rot", 0))]
    size = item.get("size", 0.3)
    name = f"shape_{shape}"

    def build(pm: PartMesh) -> None:
        if shape == "box":
            sx, sy, sz = size if isinstance(size, (list, tuple)) else (size, size, size)
            pm.box((sx, sy, sz), trs((x, y, z + sz / 2), rot=rot), mat, bevel=min(0.03, min(sx, sy, sz) / 5))
        elif shape == "ball":
            r = float(size[0] if isinstance(size, (list, tuple)) else size)
            pm.sphere(r, trs((x, y, z + r), rot=rot), mat, seg=28, rings=16)
        elif shape in ("cylinder", "cone"):
            r, h = (size[0], size[-1]) if isinstance(size, (list, tuple)) else (size, size * 2)
            pm.cylinder(r, r if shape == "cylinder" else 0.005, h, trs((x, y, z + h / 2), rot=rot), mat, seg=28)
        elif shape == "torus":
            r = float(size[0] if isinstance(size, (list, tuple)) else size)
            pm.torus(r, r * 0.28, trs((x, y, z), rot=rot), mat)
        else:  # rounded box
            sx, sy, sz = size if isinstance(size, (list, tuple)) else (size, size, size)
            pm.superellipsoid((sx / 2, sy / 2, sz / 2), 0.6, trs((x, y, z + sz / 2), rot=rot), mat, cuts=8)

    kit.obj(name, build)


def _font() -> bpy.types.VectorFont | None:
    lib = Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")
    path = lib / "fonts" / "LuckiestGuy-Regular.ttf"
    return bpy.data.fonts.load(str(path), check_existing=True) if path.is_file() else None


def place_text(kit, item: dict) -> bpy.types.Object:
    """Real 3D lettering standing up and facing the camera: shop signs, book covers, score cards."""
    curve = bpy.data.curves.new("sign", "FONT")
    curve.body = str(item["text"])
    font = _font()
    if font is not None:
        curve.font = font
    curve.size = float(item.get("size", 0.3))
    curve.extrude = float(item.get("depth", 0.012))
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    curve.materials.append(kit.m(str(item.get("finish", "plastic")), str(item.get("color", "#FFFFFF"))))
    o = bpy.data.objects.new("sign", curve)
    kit.col.objects.link(o)
    o.location = (item["at"][0], item["at"][1], float(item.get("z", 1.0)))
    rot = _rot(item.get("rot", 0))
    o.rotation_euler = (math.radians(90) + rot.x, rot.y, rot.z)
    return o


def _spectator(kit, skin: str, shirt: str) -> bpy.types.Mesh:
    pm = PartMesh()
    s, c = kit.m("skin", skin), kit.m("cloth", shirt)
    ink = kit.m("glossy", "#1E1A22")
    pm.superellipsoid((0.2, 0.15, 0.22), 0.65, trs((0, 0, 0.22)), c, cuts=4)
    pm.superellipsoid((0.2, 0.18, 0.19), 0.7, trs((0, 0, 0.6)), s, cuts=5)
    for sx in (1, -1):
        pm.sphere(0.035, trs((sx * 0.08, -0.17, 0.63)), ink, seg=8, rings=5)
        pm.capsule((sx * 0.22, 0, 0.36), (sx * 0.3, -0.04, 0.72), 0.05, c)
    o = pm.to_object("spectator_tmp", kit.col)
    mesh = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    return mesh


def place_crowd(kit, spec: dict, rng: random.Random) -> None:
    """Rows of cheering toy spectators on stepped stands. Linked copies of a few meshes: hundreds cost almost nothing."""
    rows, cols = int(spec.get("rows", 4)), int(spec.get("cols", 12))
    x0, y0 = spec.get("at", [0.0, 3.0])[:2]
    dx, dy, dz = float(spec.get("dx", 0.55)), float(spec.get("dy", 0.5)), float(spec.get("dz", 0.32))
    z0 = float(spec.get("z", 0.0))
    meshes = [_spectator(kit, SKINS[i % len(SKINS)], SPECTATOR_COLORS[i % len(SPECTATOR_COLORS)]) for i in range(8)]
    step = kit.m("plastic", str(spec.get("stand", "#5B6ED6")))
    width = cols * dx + 1.0

    def stands(pm: PartMesh) -> None:
        for r in range(rows):
            pm.box((width, dy, z0 + dz * r + 0.2), trs((x0, y0 + r * dy, (z0 + dz * r + 0.2) / 2)), step)

    kit.obj("stands", stands)
    for r in range(rows):
        for c in range(cols):
            o = bpy.data.objects.new("spectator", meshes[rng.randrange(len(meshes))])
            kit.col.objects.link(o)
            o.location = (x0 + (c - (cols - 1) / 2) * dx + rng.uniform(-0.05, 0.05), y0 + r * dy,
                          z0 + dz * r + 0.2)
            kit.objects.append(o)
            o.rotation_euler = (0.0, 0.0, math.radians(float(spec.get("facing", 0.0)) + rng.uniform(-14, 14)))
            o.scale = (float(spec.get("scale", 1.0)) * rng.uniform(0.85, 1.05),) * 3


def textured(name: str, tex: str, color: str, scale: float, *, bump: float = 0.25, grain: float = 0.6,
             rough: float = 0.75, planks: bool = False) -> bpy.types.Material | None:
    """A set surface in its own art-directed colour with a real CC0 texture's grain (``assets_library/textures/<tex>``).

    Multiplying a photo texture into the palette muddied it, so only the texture's light and dark around its own average
    are kept (*grain*: how strongly), along with its relief (*bump*) and its roughness. None when the texture is missing:
    the caller keeps its plain colour, so a set still renders on a machine without the asset."""
    from forge_blender_runtime import docisle
    from forge_blender_runtime.colors import hex_to_linear

    folder = docisle._library() / "textures" / tex
    if not (folder / "diff.jpg").is_file():
        print(f"[forge] texture '{tex}' is not installed: plain colour (python scripts/fetch_models.py)")
        return None
    mat = bpy.data.materials.new(name)
    n = docisle._N(mat)
    colour, roughness, height = docisle._pbr_parts(n, tex, scale)
    image = bpy.data.images.load(str(folder / "diff.jpg"), check_existing=True)
    px = list(image.pixels[:])
    mean = sum(0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2] for i in range(0, len(px), 16)) / max(1, len(px) // 16)
    lum = n.new("ShaderNodeRGBToBW")
    n.link(colour, lum.inputs[0])
    rel = n.new("ShaderNodeMath")  # 1 + grain * (lum / mean - 1): the texture's light and dark around its average
    rel.operation = "MULTIPLY_ADD"
    rel.inputs[1].default_value = grain / max(mean, 0.05)
    rel.inputs[2].default_value = 1.0 - grain
    n.link(lum.outputs[0], rel.inputs[0])
    tint = n.new("ShaderNodeMix")
    tint.data_type, tint.blend_type = "RGBA", "MULTIPLY"
    tint.inputs["Factor"].default_value = 1.0
    tint.inputs["A"].default_value = (*hex_to_linear(color)[:3], 1.0)
    relief = height
    if planks:  # a toy room's floor reads by its plank seams: keep them, with the real grain and relief on top
        from forge_blender_runtime.colors import adjust

        brick = n.new("ShaderNodeTexBrick")
        brick.inputs["Scale"].default_value = 1.0
        brick.inputs["Brick Width"].default_value = 1.6
        brick.inputs["Row Height"].default_value = 0.16
        brick.inputs["Mortar Size"].default_value = 0.008
        brick.inputs["Color1"].default_value = hex_to_linear(color)
        brick.inputs["Color2"].default_value = hex_to_linear(adjust(color, light=0.88))
        brick.inputs["Mortar"].default_value = hex_to_linear(adjust(color, light=0.55))
        n.link(n.new("ShaderNodeTexCoord").outputs["Object"], brick.inputs["Vector"])
        n.link(brick.outputs["Color"], tint.inputs["A"])
        seams = n.new("ShaderNodeMath")  # the seams sit lower than the boards
        seams.operation = "SUBTRACT"
        n.link(height, seams.inputs[0])
        n.link(brick.outputs["Fac"], seams.inputs[1])
        relief = seams.outputs[0]
    n.link(rel.outputs[0], tint.inputs["B"])
    bsdf = n.new("ShaderNodeBsdfPrincipled")
    n.link(tint.outputs["Result"], bsdf.inputs["Base Color"])
    gain = n.new("ShaderNodeMath")
    gain.operation, gain.use_clamp = "MULTIPLY", True
    gain.inputs[1].default_value = rough / 0.75
    n.link(roughness, gain.inputs[0])
    n.link(gain.outputs[0], bsdf.inputs["Roughness"])
    n.link(docisle._bump(n, relief, bump), bsdf.inputs["Normal"])
    n.out(bsdf.outputs[0])
    return mat


def build_set(kit, spec: dict, tod: str, accent: str, rng: random.Random) -> None:
    from forge_blender_runtime import environments as env
    from forge_blender_runtime import nature

    reset()
    floor = spec.get("floor") or {}
    pattern = str(floor.get("pattern", "plain"))
    color = str(floor.get("color", "#FFD8A8"))
    surface = textured("set_floor", str(floor["texture"]), color, float(floor.get("texture_scale", 1.5)), bump=0.35,
                       grain=0.85, planks=pattern == "wood") if floor.get("texture") else None
    if surface is not None and pattern not in ("none", "grass", "sand", "snow"):  # real grain on the set's own colour
        kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), surface))
    elif pattern == "none":  # the set brings its own ground
        pass
    elif pattern == "grass":
        grass = env._grass(kit)
        kit.obj("ground", lambda pm: pm.box((90, 90, 0.1), trs((0, 0, -0.05)), grass))
    elif pattern in ("sand", "snow"):  # big enough to reach the horizon from any camera
        ground = kit.m("stone" if pattern == "sand" else "cloth", color if floor.get("color") else
                       ("#F2D59B" if pattern == "sand" else "#F4F8FF"))
        kit.obj("ground", lambda pm: pm.box((400, 400, 0.1), trs((0, 0, -0.05)), ground))
    elif pattern == "wood":
        env._floor(kit, color, planks=True)
    elif pattern == "tile":
        tiles = env._tiles(kit, "floor_tiles", color, float(floor.get("tile", 0.5)), str(floor.get("grout", "#FFFFFF")))
        kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), tiles))
    else:
        finish = "plastic" if pattern == "shiny" else "stone"
        kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), kit.m(finish, color)))
    walls = spec.get("walls")
    if walls:
        wall_mat = textured("set_walls", str(walls["texture"]), str(walls.get("color", "#FFF2B3")),
                            float(walls.get("texture_scale", 1.5)), bump=0.3, grain=0.6, rough=0.9) \
            if walls.get("texture") else None
        env._walls(kit, str(walls.get("color", "#FFF2B3")), trim=walls.get("trim"), y=float(walls.get("y", 2.6)),
                   material=wall_mat)
        wy = float(walls.get("y", 2.6))
        high = wall_mat or kit.m("stone", str(walls.get("color", "#FFF2B3")))
        kit.obj("back_wall", lambda pm: pm.box((60, 0.2, 40), trs((0, wy + 0.1, 23)), high))
    for item in spec.get("items") or []:
        try:
            if "gltf" in item:
                place_prop(kit, item)
            elif "shape" in item:
                place_shape(kit, item)
            elif "text" in item:
                place_text(kit, item)
            elif "crowd" in item:
                place_crowd(kit, item["crowd"], rng)
            elif "light" in item:
                _light(kit, item)
            elif item.get("kit") in KIT_ITEMS:
                _kit_item(kit, item, rng)
            elif item.get("kit") in nature.NATURE_ITEMS:
                nature.place(kit, item, rng)
        except Exception as exc:  # one broken item must not lose the whole shot
            print(f"[forge] set item failed: {type(exc).__name__}: {exc}: {str(item)[:90]}")


def _kit_item(kit, item: dict, rng: random.Random) -> None:
    name = str(item["kit"])
    at = item.get("at", [0.0, 0.0])
    s = float(item.get("scale", 1.0))
    if name in ("clouds", "flower_bed"):
        getattr(kit, name)(rng)
    elif name == "playground":
        kit.playground()
    elif name == "tree":
        kit.tree(at[0], at[1], s)
    elif name == "plant":
        kit.plant(at[0], at[1], s)
    elif name == "bench":
        kit.bench(at[0], at[1])
    elif name == "street_lamp":
        kit.street_lamp(at[0], at[1], bool(item.get("lit", False)))
    elif name == "window":
        size = item.get("size", [1.2, 1.0])
        w, h = size if isinstance(size, (list, tuple)) else (size, size)
        kit.window(at[0], at[1], float(item.get("z", 1.5)), w, h, str(item.get("color", "#CFE8FF")))


def _light(kit, item: dict) -> None:
    """A coloured lamp: a stage wash, a sunbeam through a window."""
    spec = item["light"]
    data = bpy.data.lights.new("set_light", "POINT")
    data.energy = float(spec.get("power", 200.0))
    data.color = hex_to_linear(str(spec.get("color", "#FFFFFF")))[:3]
    data.shadow_soft_size = float(spec.get("soft", 0.5))
    o = bpy.data.objects.new("set_light", data)
    o.location = (item["at"][0], item["at"][1], float(item.get("z", 3.0)))
    kit.col.objects.link(o)


__all__ = ["KIT_ITEMS", "PACK_SCALE", "build_set", "place_prop", "reset"]
