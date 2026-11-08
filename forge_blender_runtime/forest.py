"""A forest from photographs of real scanned plants (bpy): each plant is three crossed planes carrying its picture, a few triangles a tree.

The pictures come from ``scripts/bake_foliage.py``. Colour differs from tree to tree, and the shading leans towards the viewer and away from the
trunk, so a flat picture is lit as if it had a round crown: headlights brighten the side they reach, and the far edge falls away into the dark.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

import bpy


@dataclass
class Plant:
    name: str
    mesh: bpy.types.Mesh
    tall: float


def _library() -> Path:
    return Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library") / "foliage"


def _material(name: str, path: Path, height: float, tint: tuple[float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"  # hard-edged leaves, softened by the render samples: no sorting, and none of the cost of blending
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    tex.extension = "CLIP"
    keep = nt.nodes.new("ShaderNodeMath")
    keep.operation = "GREATER_THAN"
    keep.inputs[1].default_value = 0.42
    nt.links.new(tex.outputs["Alpha"], keep.inputs[0])
    nt.links.new(keep.outputs[0], bsdf.inputs["Alpha"])
    # every tree its own green
    info = nt.nodes.new("ShaderNodeObjectInfo")
    hsv = nt.nodes.new("ShaderNodeHueSaturation")

    def over(a: float, b: float):
        m = nt.nodes.new("ShaderNodeMapRange")
        m.inputs["To Min"].default_value, m.inputs["To Max"].default_value = a, b
        nt.links.new(info.outputs["Random"], m.inputs["Value"])
        return m.outputs["Result"]

    nt.links.new(over(0.46, 0.54), hsv.inputs["Hue"])
    nt.links.new(over(0.9, 1.35), hsv.inputs["Saturation"])
    nt.links.new(over(0.6, 1.1), hsv.inputs["Value"])
    nt.links.new(tex.outputs["Color"], hsv.inputs["Color"])
    shade = nt.nodes.new("ShaderNodeMix")
    shade.data_type = "RGBA"
    shade.blend_type = "MULTIPLY"
    shade.inputs["Factor"].default_value = 1.0
    shade.inputs["B"].default_value = (*tint, 1.0)
    nt.links.new(hsv.outputs["Color"], shade.inputs["A"])
    nt.links.new(shade.outputs["Result"], bsdf.inputs["Base Color"])
    # a round crown out of a flat picture
    coord = nt.nodes.new("ShaderNodeTexCoord")
    centre = nt.nodes.new("ShaderNodeVectorMath")
    centre.operation = "SUBTRACT"
    centre.inputs[1].default_value = (0.0, 0.0, height * 0.55)
    nt.links.new(coord.outputs["Object"], centre.inputs[0])
    world = nt.nodes.new("ShaderNodeVectorTransform")
    world.vector_type = "VECTOR"
    world.convert_from, world.convert_to = "OBJECT", "WORLD"
    nt.links.new(centre.outputs["Vector"], world.inputs["Vector"])
    unit = nt.nodes.new("ShaderNodeVectorMath")
    unit.operation = "NORMALIZE"
    nt.links.new(world.outputs["Vector"], unit.inputs[0])
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(unit.outputs["Vector"], add.inputs[0])
    nt.links.new(geo.outputs["Incoming"], add.inputs[1])
    final = nt.nodes.new("ShaderNodeVectorMath")
    final.operation = "NORMALIZE"
    nt.links.new(add.outputs["Vector"], final.inputs[0])
    nt.links.new(final.outputs["Vector"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.85
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.2
    return mat


def _crossed(name: str, wide: float, tall: float, pivot: float, planes: int, mat: bpy.types.Material) -> bpy.types.Mesh:
    verts, faces, uvs = [], [], []
    left, right = -wide * pivot, wide * (1 - pivot)
    for k in range(planes):
        a = k / planes * math.pi + 0.3
        c, s = math.cos(a), math.sin(a)
        base = len(verts)
        verts += [(left * c, left * s, -0.08), (right * c, right * s, -0.08), (right * c, right * s, tall), (left * c, left * s, tall)]
        faces.append((base, base + 1, base + 2, base + 3))
        uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    for i, loop in enumerate(mesh.loops):
        layer.data[i].uv = uvs[loop.vertex_index]
    mesh.materials.append(mat)
    mesh.update()
    return mesh


def load_species(name: str, tint: tuple[float, float, float] = (1.0, 1.0, 1.0), planes: int = 3, keep: tuple[int, ...] | None = None) -> list[Plant]:
    """Every plant in one species' scan, ready to place. Empty if it has not been baked: a forest is optional, the road is not."""
    meta_path = _library() / f"{name}.json"
    if not meta_path.is_file():
        return []
    plants = json.loads(meta_path.read_text(encoding="utf-8")).get("plants", [])
    out = []
    for k, p in enumerate(plants):
        if keep is not None and k not in keep:
            continue
        path = _library() / p["file"]
        if path.is_file():
            mat = _material(f"{name}_{k}", path, p["tall"], tint)
            out.append(Plant(f"{name}_{k}", _crossed(f"{name}_{k}", p["wide"], p["tall"], p["pivot"], planes, mat), p["tall"]))
    return out


__all__ = ["Plant", "load_species"]
