"""Look development: materials per style preset, toon outlines, colour management and render settings.

Presets (architecture §8)
* ``pixar_like`` — Principled BSDF, subsurface skin, sheen on cloth, soft area lights, AgX "Punchy".
* ``toon``       — cel shading (Diffuse -> Shader to RGB -> constant ramp -> Emission), inverted-hull
                   outlines, Standard view transform so the palette is reproduced exactly.
* ``clay``       — rough, slightly desaturated plasticine materials, AgX base contrast.
* ``vinyl_toy``  — kids' Shorts: glossy vinyl plastic (roughness 0.35 + a light clear coat), colours pushed 25 %
                   more saturated, AgX "Punchy", motion blur, and a compositor pass with bloom and a saturation lift
                   (``toy_compositor``). Brighter, warmer lights are set by ``environments``.

Outlines use the inverted-hull technique (Solidify with flipped normals + a back-face-culled black
material) rather than Line Art: it is renderer-agnostic, costs one modifier, and cannot break across the
Grease Pencil v3 API change in Blender 4.3+.
"""

from __future__ import annotations

import bpy

from forge_blender_runtime.colors import adjust, hex_to_linear
from forge_blender_runtime.rig import PROFILE

_CACHE: dict[tuple, bpy.types.Material] = {}

QUALITY = {
    #           samples, raytracing, shadow_rays, film filter
    # Measured on the RTX 3050 at 720p: render time is ~linear in samples (64: 3.4 s, 32: 1.9 s, 16: 1.0 s per
    # frame) and 16 is visually indistinguishable from 64 for these stylised looks; 24 keeps a margin for DOF.
    "final": {"samples": 24, "raytracing": True, "shadow_rays": 2},
    "still": {"samples": 32, "raytracing": True, "shadow_rays": 2},
    "preview": {"samples": 8, "raytracing": False, "shadow_rays": 1},
}

MOUTH = "#5B1F27"
TOON_VIEW = "Standard:-1.25"
TOON_SAMPLES = 16  # flat bright toys need no more; measured against 24 at full size: no visible difference, a third faster


def reset_cache() -> None:
    _CACHE.clear()


def _set(node, name: str, value) -> None:
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def _principled(name: str, color: str, **inputs) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    _set(bsdf, "Base Color", hex_to_linear(color))
    for key, value in inputs.items():
        _set(bsdf, key, value)
    mat.diffuse_color = hex_to_linear(color)
    return mat


def _emission(name: str, color: str, strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_linear(color)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = hex_to_linear(color)
    return mat


TOON_BANDS = ((0.0, 0.62), (0.18, 1.0), (0.62, 1.16))  # (light level where a band starts, how bright it paints the colour)


def _toon(name: str, color: str) -> bpy.types.Material:
    """Cel shading: the surface colour times hard light bands (shadow, lit, highlight), unaffected by light colour casts.

    The colour is one node, ``toon_color``, and the bands multiply it in ``toon_bands``: a painted face (``toon``) feeds
    its layered colour into the same multiply, so the face is banded exactly like the skin around it."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    diffuse = nt.nodes.new("ShaderNodeBsdfDiffuse")
    to_rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    base = nt.nodes.new("ShaderNodeRGB")
    base.name = "toon_color"
    base.outputs[0].default_value = hex_to_linear(color)
    mul = nt.nodes.new("ShaderNodeMix")
    mul.name = "toon_bands"
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs[0].default_value = 1.0
    em = nt.nodes.new("ShaderNodeEmission")
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    for i, (pos, gain) in enumerate(TOON_BANDS):
        el = els[i] if i < len(els) else els.new(pos)
        el.position = pos
        el.color = (gain, gain, gain, 1.0)
    nt.links.new(diffuse.outputs["BSDF"], to_rgb.inputs["Shader"])
    nt.links.new(to_rgb.outputs["Color"], bw.inputs["Color"])
    nt.links.new(bw.outputs["Val"], ramp.inputs["Fac"])
    nt.links.new(base.outputs[0], mul.inputs[6])
    nt.links.new(ramp.outputs["Color"], mul.inputs[7])
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = hex_to_linear(color)
    return mat


def material(style: str, kind: str, color: str) -> bpy.types.Material:
    """Shared material for (*style*, *kind*, *color*). *kind* says how the surface behaves, not its colour."""
    key = (style, kind, color.upper())
    if key in _CACHE:
        return _CACHE[key]
    name = f"{kind}_{color.lstrip('#')}_{style}"
    if kind in ("emit", "catchlight", "screen"):
        strength = {"emit": 3.0, "catchlight": 6.0, "screen": 1.6}[kind]
        mat = _emission(name, color, strength if style != "toon" else max(1.0, strength * 0.5))
    elif style == "toon" and kind not in ("glass",):
        mat = _toon(name, color)
    elif style == "vinyl_toy" and kind not in ("glass", "eye", "iris", "mouth", "metal"):
        vinyl = {"skin": 0.42, "hair": 0.38, "cloth": 0.45, "rubber": 0.5, "wood": 0.5, "stone": 0.6,
                 "foliage": 0.5}.get(kind, 0.35)
        if PROFILE == "toon" and kind == "hair":  # a glossy dome mirrored the sky and read as a bald patch
            vinyl = 0.62
        # the toy characters' finish (Standard view) keeps colours as they are; AgX needs the lift to look saturated
        lift = 1.0 if PROFILE == "toon" else 1.04 if kind == "skin" else 1.25
        coat = 0.0 if PROFILE == "toon" and kind in ("hair", "stone", "wood", "foliage") else 0.25
        if PROFILE == "toon" and kind in ("stone", "wood"):
            vinyl = 0.85
        mat = _principled(name, adjust(color, sat=lift), Roughness=vinyl,
                          **{"Coat Weight": coat, "Coat Roughness": 0.2})
    else:
        clay = style == "clay"
        c = adjust(color, light=1.05, sat=0.6) if clay else color
        presets = {
            "skin": {"Roughness": 0.5, "Subsurface Weight": 0.0 if clay else 0.22,
                     "Subsurface Radius": (1.0, 0.45, 0.3), "Subsurface Scale": 0.04},
            "cloth": {"Roughness": 0.8, "Sheen Weight": 0.0 if clay else 0.35},
            "hair": {"Roughness": 0.5, "Coat Weight": 0.0 if clay else 0.15},
            "metal": {"Metallic": 0.0 if clay else 0.7, "Roughness": 0.34},
            "plastic": {"Roughness": 0.4},
            "rubber": {"Roughness": 0.65},
            "eye": {"Roughness": 0.08, "Coat Weight": 0.0 if clay else 0.8},
            "iris": {"Roughness": 0.15},
            "mouth": {"Roughness": 0.55},
            "wood": {"Roughness": 0.6},
            "stone": {"Roughness": 0.85},
            "glossy": {"Roughness": 0.12},
            "glass": {"Roughness": 0.05, "Transmission Weight": 0.0 if clay else 0.9, "IOR": 1.45},
            "foliage": {"Roughness": 0.7, "Sheen Weight": 0.2},
        }.get(kind, {"Roughness": 0.5})
        if clay:
            presets = {**presets, "Roughness": 0.9}
        mat = _principled(name, c, **presets)
    _CACHE[key] = mat
    return mat


def toy_compositor(scene: bpy.types.Scene, *, night: bool = False) -> bool:
    """The vinyl_toy finish: soft bloom on highlights and a saturation lift. At night what glows must really glow: a lower
    threshold and a wider, stronger bloom. Best effort (False = rendered without)."""
    try:
        ng = bpy.data.node_groups.new("toy_look", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        glare = ng.nodes.new("CompositorNodeGlare")
        glare.inputs["Type"].default_value = "Bloom"
        glare.inputs["Threshold"].default_value = 0.55 if night else 0.9
        glare.inputs["Strength"].default_value = 0.42 if night else 0.14 if PROFILE == "toon" else 0.35
        glare.inputs["Size"].default_value = 0.78 if night else 0.6
        sat = ng.nodes.new("CompositorNodeHueSat")
        sat.inputs["Saturation"].default_value = 1.0 if PROFILE == "toon" else 1.12
        out = ng.nodes.new("NodeGroupOutput")
        ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
        ng.links.new(glare.outputs["Image"], sat.inputs["Image"])
        ng.links.new(sat.outputs["Image"], out.inputs["Image"])
        scene.compositing_node_group = ng
        return True
    except Exception:
        return False


def outline_material() -> bpy.types.Material:
    key = ("outline",)
    if key not in _CACHE:
        mat = _emission("outline", "#141418", 1.0)
        mat.use_backface_culling = True
        _CACHE[key] = mat
    return _CACHE[key]


def add_outline(obj: bpy.types.Object, thickness: float = 0.012) -> None:
    """Inverted-hull outline: the hull's back faces show as a dark rim around the silhouette."""
    if obj.type != "MESH":
        return
    obj.data.materials.append(outline_material())
    mod = obj.modifiers.new("outline", "SOLIDIFY")
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.material_offset = len(obj.data.materials) - 1
    mod.material_offset_rim = len(obj.data.materials) - 1


GRADE = {"bloom_threshold": 0.9, "bloom": 0.3, "vignette": 0.35, "vignette_size": 0.92, "vignette_soft": 0.17}


def _socket(sockets, identifier: str):  # noqa: ANN001, ANN202
    return next(s for s in sockets if s.identifier == identifier)


def finishing_grade(scene: bpy.types.Scene) -> None:
    """The finishing a TV show's frames get: highlights bloom softly and the edges fall off a little (a vignette), so
    the eye goes to the faces in the middle. Blender 5's compositor, as a node group on the scene."""
    ng = bpy.data.node_groups.new("forge_grade", "CompositorNodeTree")
    ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = ng.nodes.new("CompositorNodeRLayers")
    glare = ng.nodes.new("CompositorNodeGlare")
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Threshold"].default_value = GRADE["bloom_threshold"]
    glare.inputs["Strength"].default_value = GRADE["bloom"]
    mask = ng.nodes.new("CompositorNodeEllipseMask")
    mask.inputs["Size"].default_value = (GRADE["vignette_size"], GRADE["vignette_size"])
    blur = ng.nodes.new("CompositorNodeBlur")
    soft = int(GRADE["vignette_soft"] * max(scene.render.resolution_x, scene.render.resolution_y))
    blur.inputs["Size"].default_value = (soft, soft)
    mix = ng.nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    _socket(mix.inputs, "Factor_Float").default_value = GRADE["vignette"]
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(layers.outputs["Image"], glare.inputs["Image"])
    ng.links.new(mask.outputs["Mask"], blur.inputs["Image"])
    ng.links.new(glare.outputs["Image"], _socket(mix.inputs, "A_Color"))
    ng.links.new(blur.outputs["Image"], _socket(mix.inputs, "B_Color"))
    ng.links.new(_socket(mix.outputs, "Result_Color"), out.inputs[0])
    scene.compositing_node_group = ng
    scene.render.use_compositing = True


def configure_render(scene: bpy.types.Scene, *, style: str, quality: str, width: int, height: int,
                     fps: float) -> None:
    q = QUALITY.get(quality, QUALITY["final"])
    r = scene.render
    r.engine = "BLENDER_EEVEE"
    r.resolution_x, r.resolution_y = int(width), int(height)
    r.resolution_percentage = 100
    r.fps = int(round(fps))
    r.fps_base = 1.0
    r.film_transparent = False
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 15
    ee = scene.eevee
    ee.taa_render_samples = q["samples"]
    if hasattr(ee, "use_raytracing"):
        ee.use_raytracing = bool(q["raytracing"]) and style != "toon"
    if hasattr(ee, "use_shadows"):
        ee.use_shadows = True
    if hasattr(ee, "shadow_ray_count"):
        ee.shadow_ray_count = q["shadow_rays"]
    if hasattr(ee, "use_fast_gi"):
        ee.use_fast_gi = bool(q["raytracing"]) and style != "toon"
    vs = scene.view_settings
    if style == "toon":
        vs.view_transform = "Standard"
        vs.look = "None"
    else:
        vs.view_transform = "AgX"
        vs.look = "AgX - Punchy" if style in ("pixar_like", "vinyl_toy") else "AgX - Base Contrast"
    if style == "vinyl_toy" and hasattr(scene, "compositing_node_group"):
        finishing_grade(scene)
    if style == "vinyl_toy":  # fast action reads as motion, not as a strobe of sharp poses
        r.use_motion_blur = True
        r.motion_blur_shutter = 0.2 if PROFILE == "toon" else 0.4  # a face must not smear on every hop
    vs.exposure = 0.0
    vs.gamma = 1.0
    if style == "vinyl_toy" and PROFILE == "toon":  # candy colours stay candy: no filmic desaturation of bright reds
        import os

        view, _, exposure = os.environ.get("FORGE_TOON_VIEW", TOON_VIEW).partition(":")
        vs.view_transform = view
        vs.look = "None"
        vs.exposure = float(exposure or 0.0)
        options = getattr(ee, "ray_tracing_options", None)
        if options is not None and hasattr(options, "trace_max_roughness"):
            options.trace_max_roughness = 0.12
        if hasattr(ee, "use_fast_gi"):  # at grazing angles it speckled the vinyl skin and cloth; soft lights do the job
            ee.use_fast_gi = False
        # few shadow rays left a sparkle of grain on vinyl: side-by-side tests showed these values remove it
        if hasattr(ee, "shadow_ray_count"):
            ee.shadow_ray_count, ee.shadow_step_count = 3, 10
        ee.taa_render_samples = min(ee.taa_render_samples, TOON_SAMPLES)
