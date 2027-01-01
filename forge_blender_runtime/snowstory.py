"""The Snowflake Who Stayed (bpy): the shots of a storybook Short, each a named view.

Pom, a small round chick, meets a snowflake called Lumi in the first snow. They play. The sun comes back, and Lumi melts into
the ground. Pom waits there until spring, and a white flower comes up in the same place. Winter and spring are one set: the
snow is a second skin over the ground that sinks away.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import fluff
from forge_blender_runtime.fluff import Pose, hop, keys
from forge_blender_runtime.forest import load_species

SPOT = (0.30, 0.0)       # where Lumi melts and the flower grows: just in front of Pom
STUMP_TOP = 0.0


# ── the ground ───────────────────────────────────────────


def _bumps(x: Any, y: Any, seed: int, waves: Sequence[tuple[float, float]]) -> Any:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    z = np.zeros(np.broadcast(x, y).shape)
    rng = np.random.default_rng(seed)
    for wave, high in waves:
        for _ in range(3):
            a, p = rng.uniform(0, math.pi), rng.uniform(0, 7)
            z = z + high * np.sin((x * math.cos(a) + y * math.sin(a)) * 2 * math.pi / wave + p)
    return z


def earth(x: Any, y: Any) -> Any:
    d = np.hypot(np.asarray(x, dtype=float) - 0.1, np.asarray(y, dtype=float))
    calm = np.clip((d - 0.45) / 1.6, 0, 1)
    return _bumps(x, y, 3, ((5.0, 0.05), (2.1, 0.022), (0.8, 0.008), (0.3, 0.003))) * calm + 0.42 * np.clip((d - 3.2) / 6.0, 0, 1) ** 1.5


def snow_top(x: Any, y: Any) -> Any:
    """Smooth, pillowy, and thinner in some places, which is where the ground shows first."""
    d = np.hypot(np.asarray(x, dtype=float) - 0.1, np.asarray(y, dtype=float))
    calm = np.clip((d - 0.35) / 1.2, 0, 1)
    return earth(x, y) * 0.8 + 0.055 + (_bumps(x, y, 8, ((1.9, 0.016), (0.9, 0.009), (0.42, 0.0035)))) * calm


def _snow_material() -> bpy.types.Material:
    """White, lit through, finely grained, with a crystal here and there that catches the light."""
    mat = bpy.data.materials.get("snow")
    if mat:
        return mat
    mat = fluff._plain("snow", (0.86, 0.90, 0.96), 0.62)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Subsurface Weight"].default_value = 0.4
    b.inputs["Subsurface Radius"].default_value = (0.35, 0.6, 1.0)
    b.inputs["Subsurface Scale"].default_value = 0.015
    tc, vor, pick, glint = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexVoronoi", "ValToRGB", "Mix"))
    last = None
    for scale, strength, dist in ((9.0, 0.35, 0.02), (55.0, 0.40, 0.004), (420.0, 0.55, 0.0009)):
        noise, bump = nt.nodes.new("ShaderNodeTexNoise"), nt.nodes.new("ShaderNodeBump")
        noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = scale, 3.0
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = strength, dist
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
        nt.links.new(noise.outputs[0], bump.inputs["Height"])
        if last is not None:
            nt.links.new(last, bump.inputs["Normal"])
        last = bump.outputs[0]
    nt.links.new(last, b.inputs["Normal"])
    vor.inputs["Scale"].default_value = 420.0
    pick.color_ramp.elements[0].position, pick.color_ramp.elements[1].position = 0.955, 0.985
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nt.links.new(vor.outputs["Color"], pick.inputs[0])
    glint.data_type = "FLOAT"
    glint.inputs[2].default_value, glint.inputs[3].default_value = 0.0, 0.6
    nt.links.new(pick.outputs[0], glint.inputs[0])
    b.inputs["Emission Color"].default_value = (0.9, 0.96, 1, 1)
    nt.links.new(glint.outputs[0], b.inputs["Emission Strength"])
    return mat


def _frost(mat: bpy.types.Material, amount: float) -> None:
    """Snow lying on whatever faces the sky."""
    nt = mat.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if b is None or amount <= 0 or mat.get("frosted"):
        return
    mat["frosted"] = True
    geo, sep, ramp, mix = (nt.nodes.new(f"ShaderNode{k}") for k in ("NewGeometry", "SeparateXYZ", "MapRange", "Mix"))
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.62 - 0.6 * amount, 0.95 - 0.5 * amount
    ramp.name = "frost"
    mix.data_type = "RGBA"
    mix.inputs[7].default_value = (0.86, 0.91, 0.98, 1)
    old = b.inputs["Base Color"].links
    if old:
        nt.links.new(old[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = b.inputs["Base Color"].default_value
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Value"])
    nt.links.new(ramp.outputs[0], mix.inputs[0])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])


def _prop(col: bpy.types.Collection, asset: str, at: tuple[float, float], turn: float, scale: float, frost: float, z: float | None = None, part: int | None = None) -> bpy.types.Object:
    meshes = cs.prop_mesh(asset, part)
    for m in meshes:
        for slot in m.material_slots:
            if slot.material:
                _frost(slot.material, frost)
    return cs.put(col, meshes, (at[0], at[1], float(earth(at[0], at[1])) if z is None else z), turn, scale)


def _woods(col: bpy.types.Collection, spots: Sequence[tuple[float, float, float]], talls: Sequence[float], frost: float, seed: int) -> None:
    """Firs from pictures of scanned ones, a few triangles each. They stand out of focus; real needles cost four gigabytes."""
    plants = load_species("fir_tree_01", tint=(0.85, 0.95, 0.85) if frost else (2.3, 2.5, 1.5), planes=4)
    if not plants:
        return
    for plant in plants:
        for mat in plant.mesh.materials:
            if mat and frost > 0 and not mat.get("snowed"):
                mat["snowed"] = True
                nt = mat.node_tree
                b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
                old = b.inputs["Base Color"].links[0].from_socket
                tc, noise, ramp, mix = (nt.nodes.new(f"ShaderNode{t}") for t in ("TexCoord", "TexNoise", "MapRange", "Mix"))
                noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.4, 5.0
                ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.62 - 0.30 * frost, 0.80 - 0.30 * frost
                ramp.inputs["To Max"].default_value = 0.92
                ramp.name = "frost"
                mix.data_type = "RGBA"
                mix.inputs[7].default_value = (0.74, 0.82, 0.92, 1)
                nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
                nt.links.new(noise.outputs[0], ramp.inputs["Value"])
                nt.links.new(ramp.outputs[0], mix.inputs[0])
                nt.links.new(old, mix.inputs[6])
                nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    rng = np.random.default_rng(seed)
    for (x, y, z), tall in zip(spots, talls, strict=True):
        plant = plants[int(rng.integers(len(plants)))]
        o = bpy.data.objects.new("fir", plant.mesh)
        o.location, o.rotation_euler, o.scale = (x, y, z), (0, 0, rng.uniform(0, 2 * math.pi)), (tall / plant.tall,) * 3
        col.objects.link(o)


LIGHTS: dict[str, dict[str, Any]] = {
    "snowy": {"hdri": "snowy_forest_2k.hdr", "sky": 0.85, "sun_at": 150.0, "tint": (0.86, 0.94, 1.10), "sun": (128.0, 27.0, 3.0, (1.0, 0.84, 0.66)), "exposure": 0.35},
    "golden": {"hdri": "snowy_forest_2k.hdr", "sky": 0.80, "sun_at": 150.0, "tint": (1.06, 0.94, 0.86), "sun": (150.0, 16.0, 6.5, (1.0, 0.72, 0.44)), "exposure": 0.62},
    "night": {"hdri": "snowy_forest_2k.hdr", "sky": 0.055, "sun_at": 150.0, "tint": (0.30, 0.52, 1.25), "sun": (118.0, 42.0, 0.42, (0.50, 0.68, 1.0)), "exposure": 0.9, "fill": (0.5, (0.4, 0.6, 1.0)), "rim": (2.6, (0.45, 0.65, 1.0))},
    "thaw": {"hdri": "snowy_forest_2k.hdr", "sky": 0.9, "sun_at": 150.0, "tint": (1.02, 0.98, 0.92), "sun": (120.0, 36.0, 6.0, (1.0, 0.86, 0.62)), "exposure": 0.25},
    "sunset": {"hdri": "snowy_forest_2k.hdr", "sky": 0.62, "sun_at": 150.0, "tint": (1.30, 0.86, 0.58), "sun": (138.0, 13.0, 7.5, (1.0, 0.56, 0.26)), "exposure": 0.72, "fill": (17.0, (1.0, 0.80, 0.62)), "rim": (26.0, (1.0, 0.60, 0.30))},
    "spring": {"hdri": "snowy_forest_2k.hdr", "sky": 1.05, "sun_at": 150.0, "tint": (1.0, 1.02, 0.84), "sun": (122.0, 38.0, 6.0, (1.0, 0.88, 0.64)), "exposure": 0.32, "fill": (26.0, (1.0, 0.94, 0.84))},
}


def _set(scene: bpy.types.Scene, col: bpy.types.Collection, season: str, light: str, trees: int = 34, seed: int = 4, green: float = 1.0) -> dict[str, Any]:
    """The clearing. ``season``: ``winter``, ``spring``, or ``both`` (the snow skin and the ground under it, for the thaw)."""
    look = LIGHTS[light]
    cs.sky(scene, look["hdri"], look["sky"], sun_at=look["sun_at"], tint=look["tint"], seen=look.get("seen"))
    azimuth, height, power, warm = look["sun"]
    sun = cs.sun(col, azimuth, height, power, warm, 2.2)
    out: dict[str, Any] = {"sun": sun, "exposure": look["exposure"]}
    fill = look.get("fill", (17.0, (1.0, 0.93, 0.84)))
    cs.area(col, (1.9, -1.5, 1.5), (0, 0, 0.15), (1.2, 1.2), *fill)
    rim = look.get("rim", (9.0, (1.0, 0.72, 0.44)))
    cs.area(col, (-1.3, 1.1, 1.15), (0, 0, 0.2), (0.5, 0.5), *rim)
    winter = season != "spring"
    if season != "winter":
        soil = _soil()
        out["earth"] = cs.polar_ground(col, "earth", earth, soil, centre=(0.1, 0), near=0.012, far=26.0, rings=170, spokes=220)
    if winter:
        out["snow"] = cs.polar_ground(col, "snow", snow_top, _snow_material(), centre=(0.1, 0), near=0.010, far=26.0, rings=210, spokes=260)
    frost = 0.75 if winter else 0.0
    rng = np.random.default_rng(seed)
    spots, sizes = [], []
    for i in range(trees):  # a ring behind and to the sides; the front stays open for the camera
        a = math.radians(rng.uniform(75, 285) if i % 5 else rng.choice([48, 312]))
        d = rng.uniform(1.9, 7.5)
        if abs((math.degrees(a) - look["sun"][0] + 180) % 360 - 180) < 13 or (d < 2.6 and abs(math.degrees(a) - 180) < 25):
            d = rng.uniform(9.0, 13.0)
        x, y = d * math.cos(a), d * math.sin(a)
        spots.append((x, y, float(earth(x, y))))
        sizes.append(rng.uniform(1.5, 3.6))
    _woods(col, spots, sizes, frost, seed)
    if not winter:  # and leafy ones between them, in new green
        leafy = load_species("tree_small_02", tint=(1.25, 1.55, 0.62), planes=4)
        for (x, y, _z), tall in zip(spots[::2], sizes[::2], strict=True):
            for plant in leafy[:1]:
                a, d = math.atan2(y, x) + 0.16, math.hypot(x, y) + 0.6
                o = bpy.data.objects.new("leafy", plant.mesh)
                o.location, o.rotation_euler, o.scale = (d * math.cos(a), d * math.sin(a), float(earth(d * math.cos(a), d * math.sin(a)))), (0, 0, 5.1 * tall), (0.62 * tall / plant.tall,) * 3
                col.objects.link(o)
    out["stump"] = _prop(col, "tree_stump_01", (-0.95, 0.95), 40, 0.75, frost)
    _prop(col, "dead_tree_trunk_02", (-1.55, -1.15), 72, 0.55, frost)
    out["near_rock"] = _prop(col, "rock_moss_set_01", (-0.55, -1.15), 200, 0.42, frost, part=0)
    _prop(col, "rock_moss_set_02", (0.35, 1.35), 20, 0.40, frost, part=1)
    if season != "winter":
        _meadow(col, green, out)
    return out


def _tint(mat: bpy.types.Material, rgb: tuple[float, float, float]) -> None:
    nt = mat.node_tree
    b = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if b is None or not b.inputs["Base Color"].is_linked or mat.get("tinted"):
        return
    mat["tinted"] = True
    src = b.inputs["Base Color"].links[0].from_socket
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type, m.blend_type = "RGBA", "MULTIPLY"
    m.inputs[0].default_value = 1.0
    m.inputs[7].default_value = (*rgb, 1)
    nt.links.new(src, m.inputs[6])
    nt.links.new(m.outputs[2], b.inputs["Base Color"])


def _soil() -> bpy.types.Material:
    """What shows between the blades: moss and earth in soft patches, with nothing lying on it."""
    mat = fluff._plain("moss", (0.1, 0.2, 0.04), 0.95)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    tc, noise, ramp = (nt.nodes.new(f"ShaderNode{k}") for k in ("TexCoord", "TexNoise", "ValToRGB"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1.7, 8.0
    e = ramp.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = 0.34, (0.085, 0.060, 0.026, 1), 0.60, (0.15, 0.30, 0.045, 1)
    e.new(0.46).color = (0.085, 0.155, 0.028, 1)
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return mat


def _blossoms() -> list[bpy.types.Object]:
    """A buttercup, a daisy and a small pink one: a stem, a few cupped petals and an eye. About as tall as the grass is."""
    stem, eye = fluff._plain("stem_small", (0.10, 0.30, 0.04), 0.6), fluff._plain("eye_small", (0.95, 0.52, 0.02), 0.6)
    made = []
    for name, rgb, petals, length, wide, cup, tall in (("buttercup", (1.0, 0.62, 0.015), 5, 0.013, 0.0075, 0.55, 0.075), ("daisy", (0.92, 0.92, 0.88), 11, 0.016, 0.0034, 0.12, 0.085), ("pink", (0.95, 0.30, 0.48), 5, 0.012, 0.0062, 0.30, 0.060)):
        petal = fluff._plain(f"petal_{name}", rgb, 0.45, emit=0.10)
        verts, faces, mats = [], [], []
        for i in range(6):  # the stem, gently bent
            u = i / 5
            for k in range(5):
                a = 2 * math.pi * k / 5
                verts.append((0.010 * u * u + 0.0011 * math.cos(a), 0.0011 * math.sin(a), tall * u))
        for i in range(5):
            for k in range(5):
                faces.append((i * 5 + k, i * 5 + (k + 1) % 5, (i + 1) * 5 + (k + 1) % 5, (i + 1) * 5 + k))
                mats.append(0)
        for j in range(petals):
            a = 2 * math.pi * j / petals
            base = len(verts)
            for u, w in ((0.0, 0.25), (0.35, 0.8), (0.7, 1.0), (0.92, 0.62), (1.0, 0.15)):
                r, z = 0.0015 + length * u, tall + length * cup * u * u + 0.0008 * (j % 2)
                for side in (-1, 1):
                    verts.append((0.010 + r * math.cos(a) - side * wide * w * math.sin(a), r * math.sin(a) + side * wide * w * math.cos(a), z))
            for i in range(4):
                faces.append((base + 2 * i, base + 2 * i + 2, base + 2 * i + 3, base + 2 * i + 1))
                mats.append(1)
        base = len(verts)
        for i in range(5):
            for k in range(10):
                th, a = math.pi / 2 * i / 4, 2 * math.pi * k / 10
                verts.append((0.010 + 0.0042 * math.cos(th) * math.cos(a), 0.0042 * math.cos(th) * math.sin(a), tall + 0.0028 * math.sin(th)))
        for i in range(4):
            for k in range(10):
                faces.append((base + i * 10 + k, base + i * 10 + (k + 1) % 10, base + (i + 1) * 10 + (k + 1) % 10, base + (i + 1) * 10 + k))
                mats.append(2)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        for m in (stem, petal, eye):
            mesh.materials.append(m)
        mesh.polygons.foreach_set("material_index", mats)
        mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
        made.append(bpy.data.objects.new(name, mesh))
    return made


def _blade_material() -> bpy.types.Material:
    """Young grass: its own colour per blade, shaded mostly from above so that a lawn looks soft and not like needles."""
    mat = bpy.data.materials.new("lawn")
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value, b.inputs["Specular IOR Level"].default_value = 0.55, 0.25
    tint, geo, up, unit = (nt.nodes.new(f"ShaderNode{k}") for k in ("Attribute", "NewGeometry", "VectorMath", "VectorMath"))
    tint.attribute_name = "tint"
    up.operation, unit.operation = "MULTIPLY_ADD", "NORMALIZE"
    up.inputs[1].default_value, up.inputs[2].default_value = (0.45, 0.45, 0.2), (0.0, 0.0, 0.8)
    nt.links.new(geo.outputs["Normal"], up.inputs[0])
    nt.links.new(up.outputs[0], unit.inputs[0])
    nt.links.new(unit.outputs[0], b.inputs["Normal"])
    nt.links.new(tint.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(tint.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 0.10  # the sun shines through young leaves
    return mat


def _lawn(col: bpy.types.Collection, patches: int = 6, count: int = 110_000, height: Callable[[Any, Any], Any] = earth, keep: Callable[[Any, Any], Any] | None = None) -> list[bpy.types.Object]:
    """A meadow of single curved blades, thick where the camera is and longer further off. Each patch has a shape key ``grown``.
    ``height``: the ground it stands on; ``keep``: where grass grows at all (a pond has none)."""
    rng = np.random.default_rng(31)
    mat, made = _blade_material(), []
    for _ in range(patches):
        n = count // patches
        d, a = 0.10 + 3.5 * rng.random(n) ** 1.45, rng.uniform(0, 2 * math.pi, n)
        x, y = 0.1 + d * np.cos(a), d * np.sin(a)
        if keep is not None:
            here = keep(x, y)
            d, x, y = d[here], x[here], y[here]
            n = len(d)
        clear = np.minimum(np.hypot(x, y) / 0.24, np.hypot(x - SPOT[0], y - SPOT[1]) / 0.13)  # short under him and round the flower
        tuft = 0.75 + 0.25 * np.sin(9.1 * x + 3 * np.sin(5.3 * y)) * np.sin(8.3 * y + 1.7)
        tall = (0.020 + 0.034 * rng.random(n)) * np.clip(clear, 0.30, 1.0) * tuft * (1 + 0.55 * np.clip(d - 0.9, 0, 2.0))
        wide = (0.0011 + 0.0011 * rng.random(n)) * (1 + 1.1 * np.clip(d - 0.7, 0, 2.5))
        way = rng.uniform(0, 2 * math.pi, n)
        lean = np.stack([np.cos(way), np.sin(way), np.zeros(n)], axis=1) * (tall * rng.uniform(0.1, 0.75, n))[:, None]
        side = np.stack([-np.sin(way), np.cos(way), np.zeros(n)], axis=1) * wide[:, None]
        root = np.stack([x, y, height(x, y) - 0.002], axis=1)
        mid, tip = root + lean * 0.32, root + lean
        mid[:, 2] += 0.60 * tall
        tip[:, 2] += tall
        full = np.stack([root - side, root + side, mid - side * 0.8, mid + side * 0.8, tip], axis=1).reshape(-1, 3)
        base = np.arange(n) * 5
        loops = np.stack([base, base + 1, base + 3, base + 2, base + 2, base + 3, base + 4], axis=1).ravel()
        mesh = bpy.data.meshes.new("lawn")
        mesh.vertices.add(5 * n)
        mesh.vertices.foreach_set("co", full.astype(np.float32).ravel())
        mesh.loops.add(len(loops))
        mesh.loops.foreach_set("vertex_index", loops.astype(np.int32))
        mesh.polygons.add(2 * n)
        mesh.polygons.foreach_set("loop_start", np.stack([np.arange(n) * 7, np.arange(n) * 7 + 4], axis=1).ravel().astype(np.int32))
        mesh.update(calc_edges=True)
        hue = rng.random((n, 1))
        green = (1 - hue) * np.array([[0.085, 0.30, 0.035]]) + hue * np.array([[0.30, 0.50, 0.055]])
        tone = np.repeat(green, 5, axis=0) * np.tile(np.array([[0.35], [0.35], [0.85], [0.85], [1.35]]), (n, 1))
        layer = mesh.attributes.new("tint", "FLOAT_COLOR", "POINT")
        layer.data.foreach_set("color", np.concatenate([tone, np.ones((5 * n, 1))], axis=1).astype(np.float32).ravel())
        mesh.materials.append(mat)
        o = bpy.data.objects.new("lawn", mesh)
        col.objects.link(o)
        o.shape_key_add(name="Basis").data.foreach_set("co", np.repeat(root - [0, 0, 0.004], 5, axis=0).astype(np.float32).ravel())
        grown = o.shape_key_add(name="grown")
        grown.data.foreach_set("co", full.astype(np.float32).ravel())
        grown.value = 1.0
        made.append(o)
    return made


def _meadow(col: bpy.types.Collection, green: float, out: dict[str, Any]) -> None:
    """A lawn, some taller grass and small flowers, thick at the edges and thin around the spot itself."""
    grass = [m for a in ("grass_medium_01", "grass_medium_02") for m in cs.prop_mesh(a)]
    flowers = _blossoms()
    for m in grass:
        for slot in m.material_slots:
            if slot.material:
                _tint(slot.material, (1.05, 1.45, 0.62))
    rng = np.random.default_rng(21)
    out["lawn"] = _lawn(col)
    before = set(col.objects)
    spots: list[tuple[float, float, float]] = []
    sizes: list[float] = []
    while len(spots) < int(500 * green):
        d, a = 5.2 * rng.random() ** 0.62, rng.uniform(0, 2 * math.pi)
        x, y = 0.1 + d * math.cos(a), d * math.sin(a)
        if math.hypot(x - SPOT[0], y - SPOT[1]) < 0.16 or math.hypot(x, y) < 0.20 or (x > -0.1 and d < 1.9):  # the lawn alone is in front
            continue
        spots.append((x, y, float(earth(x, y))))
        sizes.append(rng.uniform(0.22, 0.52) * (0.6 + 0.4 * min(1.0, d / 1.5)))
    cs.scatter(col, grass, spots, sizes, seed=5, tilt=0.2, sink=0.02)
    spots, sizes = [], []
    while len(spots) < int(420 * green):
        d, a = 0.35 + 3.4 * rng.random(), rng.uniform(0, 2 * math.pi)
        x, y = 0.1 + d * math.cos(a), d * math.sin(a)
        if math.hypot(x - SPOT[0], y - SPOT[1]) < 0.24 or math.hypot(x, y) < 0.25:
            continue
        spots.append((x, y, float(earth(x, y))))
        sizes.append(rng.uniform(0.75, 1.25))
    cs.scatter(col, flowers, spots, sizes, seed=6, tilt=0.15, sink=0.01)
    out["plants"] = [o for o in col.objects if o not in before]


def _snowfall(col: bpy.types.Collection, fps: float, seconds: float, count: int = 1500, reach: float = 3.2, amount: float = 1.0, seed: int = 9, wind: float = 0.10) -> None:
    rng = np.random.default_rng(seed)
    n = int(count * amount)
    top, fall = 2.6, 0.42
    life = top / fall
    births = rng.uniform(-life, seconds, n)
    starts = np.stack([rng.uniform(-reach, reach * 0.8, n), rng.uniform(-reach, reach, n), np.full(n, top)], axis=1)
    speeds = np.stack([rng.normal(wind, 0.05, n), rng.normal(0, 0.05, n), -fall * rng.uniform(0.75, 1.25, n)], axis=1)
    mat = fluff._plain("flurry", (0.93, 0.96, 1.0), 0.8, emit=0.35)
    cs.thrown_dust(col, births, starts, speeds, 0.0032 + 0.0085 * rng.random(n) ** 2.4, mat, 0.0, fps, life=life * 1.4, floor=-0.02, balls=True)


def _sparkle(col: bpy.types.Collection, fps: float, seconds: float, track: Callable[[float], Vector], per_second: int = 70, seed: int = 5, life: float = 0.9, spread: float = 0.035, big: float = 1.0, rgb: tuple[float, float, float] = (0.55, 0.85, 1.0)) -> None:
    """Glitter that comes off something as it moves."""
    rng = np.random.default_rng(seed)
    n = max(1, int(per_second * seconds))
    births = np.sort(rng.uniform(0, seconds, n))
    starts = np.array([list(track(float(t))) for t in births]) + rng.normal(0, spread, (n, 3))
    speeds = rng.normal(0, 0.05, (n, 3)) + [0, 0, 0.02]
    cs.thrown_dust(col, births, starts, speeds, big * (0.0010 + 0.0026 * rng.random(n) ** 2), cs.glow("glitter", rgb, 5.0), 0.22, fps, life=life, floor=-9.0, balls=True)


# ── the flower ───────────────────────────────────────────


def _curve(col: bpy.types.Collection, name: str, pts: Sequence[Sequence[float]], radius: float, mat: bpy.types.Material, parent: Any, taper: float = 0.6) -> bpy.types.Object:
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions, data.bevel_depth, data.bevel_resolution, data.use_fill_caps = "3D", radius, 4, True
    data.bevel_factor_mapping_end = "SPLINE"
    s = data.splines.new("NURBS")
    s.points.add(len(pts) - 1)
    for i, (p, q) in enumerate(zip(s.points, pts, strict=True)):
        p.co = (*q, 1.0)
        p.radius = 1.0 - (1 - taper) * i / (len(pts) - 1)
    s.use_endpoint_u, s.order_u, s.resolution_u = True, 4, 10
    data.materials.append(mat)
    o = bpy.data.objects.new(name, data)
    o.parent = parent
    col.objects.link(o)
    return o


class Snowdrop:
    """It grows: the stem lengthens, the leaves follow, the bud hangs and opens."""

    TALL = 0.205

    def __init__(self, col: bpy.types.Collection, at: Sequence[float], turn: float = 180.0, scale: float = 1.0, name: str = "drop") -> None:
        self.root = cs._empty(col, name, at=Vector(at))
        self.root.rotation_euler = (0, 0, math.radians(turn))
        self.root.scale = (scale,) * 3
        self.scale = scale
        stem_mat = fluff._plain("stem", (0.12, 0.34, 0.06), 0.5, 0.2)
        leaf_mat = fluff._plain("leaf", (0.09, 0.30, 0.09), 0.45, 0.3)
        white = fluff._plain("petal", (0.93, 0.95, 0.98), 0.5, emit=0.10)
        green = fluff._plain("petal_tip", (0.30, 0.60, 0.10), 0.5)
        h = self.TALL
        self.path = [(0, 0, -0.01), (0.002, 0, h * 0.45), (0.006, 0, h * 0.90), (0.022, 0, h * 1.07), (0.046, 0, h * 1.04), (0.056, 0, h * 0.94)]
        self.walk: list[tuple[float, Vector]] = []  # along the drawn curve: how far, and where
        self.stem = _curve(col, "stem", self.path, 0.0040, stem_mat, self.root)
        self.leaves = []
        for side, lean, tall in ((70, 0.32, 0.72), (-75, 0.42, 0.60), (170, 0.36, 0.50)):
            v, f, n = [], [], 12
            for i in range(n + 1):
                u = i / n
                w = 0.0115 * math.sin(math.pi * min(1, 0.18 + 0.82 * u)) ** 0.8 * (1 if i < n else 0.05)
                z, out = h * tall * u * (1 - 0.22 * u), lean * h * tall * u * u
                for k, s in ((-1, 0.0035), (0, 0.0), (1, 0.0035)):
                    v.append((out - s, k * w, z))
            for i in range(n):
                for k in range(2):
                    a = i * 3 + k
                    f.append((a, a + 1, a + 4, a + 3))
            mesh = bpy.data.meshes.new("leaf")
            mesh.from_pydata(v, [], f)
            mesh.polygons.foreach_set("use_smooth", [True] * len(f))
            mesh.materials.append(leaf_mat)
            o = bpy.data.objects.new("leaf", mesh)
            sol = o.modifiers.new("thick", "SOLIDIFY")
            sol.thickness = 0.0014
            o.parent = self.root
            o.rotation_euler = (0, 0, math.radians(side))
            col.objects.link(o)
            self.leaves.append(o)
        self.bell = cs._empty(col, "bell", self.root, Vector((0.056, 0, h * 0.94)))
        self.petals = []
        for ring, (count, long, wide, mat) in enumerate(((3, 0.052, 0.0205, white), (3, 0.030, 0.0165, white))):
            for i in range(count):
                hinge = cs._empty(col, "petal", self.bell)
                hinge.rotation_euler = (0, 0, math.radians(120 * i + 60 * ring + 15))
                v, f, n, m = [], [], 14, 6
                for a in range(n + 1):
                    u = a / n
                    w = wide * math.sin(math.pi * u**0.72) ** 0.75 if 0 < a < n else 0.0012
                    for b in range(m + 1):
                        q = -1 + 2 * b / m
                        cup = 0.45 * w * q * q
                        v.append((0.004 + 0.0125 * math.sin(math.pi * u * 0.92) - cup, w * q, -long * u))
                for a in range(n):
                    for b in range(m):
                        k = a * (m + 1) + b
                        f.append((k, k + 1, k + m + 2, k + m + 1))
                mesh = bpy.data.meshes.new("petal")
                mesh.from_pydata(v, [], f)
                mesh.polygons.foreach_set("use_smooth", [True] * len(f))
                mesh.materials.append(mat)
                mesh.materials.append(green)
                if ring:
                    for p in mesh.polygons:
                        c = p.center
                        if -long * 0.86 < c.z < -long * 0.60 and abs(c.y) < wide * 0.62:
                            p.material_index = 1
                o = bpy.data.objects.new("petal", mesh)
                sol = o.modifiers.new("thick", "SOLIDIFY")
                sol.thickness = 0.0011
                o.parent = hinge
                col.objects.link(o)
                self.petals.append((o, ring))
        fluff.ball(col, "calyx", 0.0068, stem_mat, self.bell, (0, 0, 0.002), (1, 1, 1.25), seg=20)
        lamp = bpy.data.lights.new("flower_light", "POINT")
        lamp.color, lamp.shadow_soft_size, lamp.energy = (0.55, 0.82, 1.0), 0.02, 0.0
        self.lamp = bpy.data.objects.new("flower_light", lamp)
        self.lamp.parent = self.bell
        self.lamp.location = (0, 0, -0.030)
        col.objects.link(self.lamp)

    def _along(self, u: float) -> tuple[Vector, float]:
        """Where the growing stem ends when ``u`` of its length is there, and how far it has bent over by then.

        The curve does not pass through the points it was drawn from, so it is walked here just as Blender draws it."""
        if not self.walk:
            n = len(self.path)
            knots = [0.0] * 3 + [float(i) for i in range(n - 2)] + [float(n - 3)] * 3
            for s in range(161):
                x = min((n - 3) * s / 160, n - 3 - 1e-6)
                i = 3 + int(x)
                d = [Vector(self.path[j]) for j in range(i - 3, i + 1)]
                for r in range(1, 4):  # de Boor
                    for j in range(3, r - 1, -1):
                        a, b = knots[i - 3 + j], knots[i + 1 + j - r]
                        d[j] = d[j - 1].lerp(d[j], (x - a) / (b - a))
                self.walk.append((self.walk[-1][0] + (d[3] - self.walk[-1][1]).length if self.walk else 0.0, d[3]))
        far = max(0.0, min(1.0, u)) * self.walk[-1][0]
        k = max(1, next((i for i, (at, _) in enumerate(self.walk) if at >= far), len(self.walk) - 1))
        (a, p), (b, q) = self.walk[k - 1], self.walk[k]
        way = (q - p).normalized()
        return p.lerp(q, (far - a) / max(1e-9, b - a)), math.degrees(math.atan2(way.x, way.z))

    def grow(self, frames: int, fps: float, at: Callable[[float], dict[str, float]]) -> None:
        """``at(t)``: ``up`` (0-1, the stem), ``leaf``, ``bud`` (its size), ``open`` (0-1), ``nod`` (degrees), ``sway`` (degrees), ``glow``."""
        for f in range(1, frames + 1):
            k = at((f - 1) / fps)
            up = max(0.001, min(1.0, k.get("up", 1.0)))
            self.stem.data.bevel_factor_end = up
            self.stem.data.keyframe_insert("bevel_factor_end", frame=f)
            tip, bend = self._along(up)
            self.bell.location = tip
            self.bell.rotation_euler = (0, math.radians(max(0.0, bend - 160) + k.get("nod", 0.0) + (bend - 180 if bend < 160 else 0.0)), 0)
            self.bell.scale = (max(0.001, k.get("bud", 1.0)),) * 3
            self.root.rotation_euler.y = math.radians(k.get("sway", 0.0))
            for i, leaf in enumerate(self.leaves):
                g = max(0.001, min(1.0, k.get("leaf", 1.0) * 1.15 - 0.10 * i))
                leaf.scale = (g, 0.45 + 0.55 * g, g)
                leaf.keyframe_insert("scale", frame=f)
            for o, ring in self.petals:
                o.rotation_euler = (0, math.radians(-(30.0 - 14.0 * ring) * k.get("open", 1.0)), 0)
                o.keyframe_insert("rotation_euler", frame=f)
            self.lamp.data.energy = 0.10 * k.get("glow", 0.0)
            self.lamp.data.keyframe_insert("energy", frame=f)
            for o, path in ((self.bell, "location"), (self.bell, "rotation_euler"), (self.bell, "scale"), (self.root, "rotation_euler")):
                o.keyframe_insert(path, frame=f)


# ── shots ────────────────────────────────────────────────


def _wobble(t: float, k: float = 1.0) -> float:
    return k * math.sin(t * 2.1)


def _first_snow(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Down out of the falling snow to a small round bird, looking up at all of it."""
    st = _set(scene, col, "winter", "golden")
    _snowfall(col, fps, seconds)
    z = float(snow_top(0, 0)) - 0.012
    pom = fluff.chick(col)

    def at(t: float) -> Pose:
        h, s = hop(t, 0.64 * seconds, 0.26, 0.055)
        up = keys(((0, 0.8), (0.55 * seconds, 1.0), (0.80 * seconds, 0.35)), t)
        flap = 0.5 + 0.5 * math.sin(t * 24) if 0.60 * seconds < t < 0.60 * seconds + 0.55 else 0.0
        return Pose(0, 0, z + h, yaw=keys(((0, 22), (0.45 * seconds, -20), (0.72 * seconds, 4)), t), lean=-15 * up, roll=6 * math.sin(t * 1.7), squash=s * (1 + 0.012 * math.sin(t * 6)),
                    look=(1.2, 0.8 * math.sin(t * 1.5), 1.3 * up), lift=1.0, smile=keys(((0.6 * seconds, 0), (0.75 * seconds, 0.8)), t), beak=keys(((0, 0.25), (0.6 * seconds, 0.3), (0.72 * seconds, 0.75)), t),
                    wing_l=0.55 * flap, wing_r=0.55 * flap)

    pom.act(scene, frames, fps, at, blinks=(0.42 * seconds,))

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(min(1.0, t / (0.80 * seconds)))
        return {"pos": cs.mix((2.35, -0.55, 1.35), (1.02, -0.20, 0.27), u), "aim": cs.mix((-0.7, 0.05, 1.05), (0.0, 0.0, z + 0.205), u), "lens": 36, "focus": (0.12, 0, z + 0.2), "fstop": 1.9}

    cs.fly(scene, frames, fps, cam, 0.002)
    return st


def _land(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """One flake, brighter than the rest, spirals down and lands on the very end of his beak."""
    st = _set(scene, col, "winter", "golden")
    _snowfall(col, fps, seconds, amount=0.5)
    z = float(snow_top(0, 0)) - 0.012
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.040)
    touch = 0.60 * seconds

    def pose(t: float, look: Any = None) -> Pose:
        after = max(0.0, t - touch)
        dip = 0.07 * math.sin(after * 20) * math.exp(-after * 6)
        return Pose(0, 0, z, yaw=0, lean=keys(((0, -13), (touch, -3), (touch + 0.25, 2)), t) + 40 * dip, roll=keys(((0, -5), (touch, 0), (seconds, 4)), t), squash=1 - 0.6 * dip, look=look, lift=keys(((0, 0.6), (touch, 1.0)), t),
                    beak=keys(((0, 0.12), (touch - 0.1, 0.18), (touch + 0.2, 0.0)), t), brow=-0.25)

    def fall(t: float) -> Vector:
        u = min(1.0, t / touch)
        tip = pom.beak_tip(pose(t)) + Vector((-0.004, 0, 0.034))
        r = 0.17 * (1 - u) ** 0.8
        return tip + Vector((0.10 * (1 - u) + 0.4 * r * math.cos(7 * u), r * math.sin(7.5 * u + 0.6), 0.40 * (1 - u) ** 1.25))

    pom.act(scene, frames, fps, lambda t: pose(t, tuple(fall(t))), blinks=(0.16 * seconds, touch + 0.42, touch + 0.66))
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(fall(t)), "spin": 200 * min(1.0, t / touch) + 6 * _wobble(t), "face": keys(((0, 0), (touch, 0)), t) + 12 * _wobble(t, 0.6), "tilt": 8 * math.sin(3 * t) * (1 - min(1, t / touch)), "glow": 1.0})
    _sparkle(col, fps, touch, fall, 80, spread=0.012)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.12, -0.20, z + 0.27), (0.80, -0.13, z + 0.225), u), "aim": cs.mix((0.02, 0.0, z + 0.29), (0.05, 0.0, z + 0.215), u), "lens": 40, "focus": (0.17, 0, z + 0.21), "fstop": 2.2}

    cs.fly(scene, frames, fps, cam, 0.001)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _hello(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Nose to nose: she tilts one way and he tilts with her."""
    st = _set(scene, col, "winter", "golden", seed=6)
    _snowfall(col, fps, seconds, amount=0.6, seed=3)
    z = float(snow_top(0, 0)) - 0.012
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.058)

    def where(t: float) -> Vector:
        return Vector((0.36, -0.035 + 0.012 * math.sin(2.4 * t), z + 0.245 + 0.018 * math.sin(3.3 * t) + 0.03 * math.sin(math.pi * min(1.0, t / 0.5)) * (t < 0.5)))

    def at(t: float) -> Pose:
        h, s = hop(t, 0.62 * seconds, 0.22, 0.045)
        return Pose(0, 0, z + h, yaw=-4, lean=keys(((0, -4), (0.4 * seconds, 5)), t), roll=keys(((0, 0), (0.22 * seconds, 0), (0.42 * seconds, 15), (0.60 * seconds, 13), (0.72 * seconds, -5)), t), squash=s,
                    look=tuple(where(t)), lift=0.9, smile=keys(((0.3 * seconds, 0.0), (0.5 * seconds, 0.9)), t), beak=keys(((0, 0.0), (0.58 * seconds, 0.1), (0.66 * seconds, 0.8), (0.9 * seconds, 0.45)), t),
                    wing_l=0.45 * abs(math.sin(t * 14)) * (0.60 * seconds < t < 0.86 * seconds), wing_r=0.45 * abs(math.sin(t * 14)) * (0.60 * seconds < t < 0.86 * seconds))

    pom.act(scene, frames, fps, at)
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(where(t)), "spin": keys(((0, -30), (0.35 * seconds, 24), (0.75 * seconds, -14)), t), "face": 180 + 62, "tilt": 0, "glow": 1.0})
    _sparkle(col, fps, seconds, where, 26, spread=0.045)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.80, -0.92, z + 0.28), (0.70, -0.80, z + 0.24), u), "aim": (0.150, 0.0, z + 0.205), "lens": 38, "focus": (0.20, -0.06, z + 0.2), "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.0015)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _dance(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He sways and spins, facing us; she flies round and round him and leaves a ribbon of glitter."""
    st = _set(scene, col, "winter", "golden", seed=6)
    _snowfall(col, fps, seconds, amount=0.8, seed=5)
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)
    beat = 0.42

    def seen_from(t: float) -> float:
        return -34 - 30 * t / seconds

    def star(t: float) -> Vector:
        a = 3.3 * t - 0.4
        return Vector((0.30 * math.cos(a), 0.30 * math.sin(a), 0.27 + 0.10 * math.sin(1.7 * t + 0.6) + 0.02 * math.sin(2 * math.pi * t / beat)))

    def at(t: float) -> Pose:
        way = math.sin(math.pi * t / (2 * beat))
        x, y = 0.05 * way * math.sin(math.radians(-seen_from(t))), 0.05 * way * math.cos(math.radians(seen_from(t)))
        h, s = hop(t % beat, 0.10, 0.26, 0.070)
        s = min(1.12, max(0.84, s))
        spin = cs.smooth((t - 0.46 * seconds) / (1.7 * beat))
        flap = 0.55 + 0.35 * math.sin(2 * math.pi * t / beat) + 0.35 * math.sin(math.pi * spin)
        return Pose(x, y, float(snow_top(x, y)) - 0.012 + h, yaw=seen_from(t) + 24 * way + 360 * spin, lean=2, roll=11 * way, squash=s, look=tuple(star(t)), lift=0.7, smile=1.0, brow=-0.3, beak=0.65, wing_l=flap, wing_r=flap)

    pom.act(scene, frames, fps, at)
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 170 * t, "face": seen_from(t) + 22 * math.sin(3 * t), "tilt": 10 * math.sin(4 * t), "glow": 1.15})
    _sparkle(col, fps, seconds, star, 260, spread=0.018, life=1.15, big=1.15)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        a = math.radians(seen_from(t) - 6)
        d = 1.24 - 0.10 * math.sin(math.pi * u)
        return {"pos": (d * math.cos(a), d * math.sin(a), 0.30 + 0.08 * u), "aim": (0, 0, 0.235), "lens": 35, "focus": d - 0.10, "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.003)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _slide(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Down the hill on his tummy, straight at us, with a bow wave of snow."""
    look = LIGHTS["golden"]
    cs.sky(scene, look["hdri"], look["sky"], sun_at=look["sun_at"], tint=look["tint"])
    cs.sun(col, 72.0, 30.0, 6.0, (1.0, 0.80, 0.56), 2.0)
    slope = math.tan(math.radians(17))

    def hill(x: Any, y: Any) -> Any:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        lane = np.clip((np.abs(y) - 0.25) / 1.0, 0, 1)
        return -slope * x + _bumps(x, y, 8, ((2.6, 0.045), (1.1, 0.016), (0.45, 0.004))) * lane + 0.10 * np.clip((np.abs(y) - 0.7) / 1.6, 0, 3) + 0.030 * np.sin(x * 2.4)

    cs.polar_ground(col, "snow", hill, _snow_material(), centre=(0.6, 0), near=0.012, far=40.0, rings=230, spokes=280)
    rng = np.random.default_rng(2)
    spots, sizes = [], []
    for _ in range(60):
        x, y = rng.uniform(-9.0, 3.0), rng.uniform(0.9, 5.5) * rng.choice([-1, 1])
        spots.append((x, y, float(hill(x, y))))
        sizes.append(rng.uniform(1.3, 3.4))
    _woods(col, spots, sizes, 0.75, 3)
    _snowfall(col, fps, seconds, amount=0.7, seed=6, wind=-0.6)
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)
    speed = 1.75

    def path(t: float) -> tuple[float, float]:
        return -speed * seconds * 0.62 + speed * t, 0.10 * math.sin(2.6 * t)

    def at(t: float) -> Pose:
        x, y = path(t)
        bump = 0.02 * max(0.0, math.sin(x * 2.4 + 1.0))
        return Pose(x, y, float(hill(x, y)) - 0.060 + bump, yaw=math.degrees(0.26 * math.cos(2.6 * t) * 0.6), lean=24 + 4 * math.sin(9 * t), roll=-14 * math.cos(2.6 * t), squash=0.96 + 0.03 * math.sin(11 * t), look=tuple(star(t)), lift=1.0, smile=0.6, brow=-0.8,
                    beak=0.95, wing_l=0.95 + 0.12 * math.sin(13 * t), wing_r=0.95 - 0.12 * math.sin(13 * t), feet=0.0)

    def star(t: float) -> Vector:
        x, y = path(t)
        return Vector((x + 0.34, y + 0.13 * math.sin(3.1 * t), float(hill(x + 0.34, y)) + 0.33 + 0.03 * math.sin(6 * t)))

    pom.act(scene, frames, fps, at, blinks=(9.0,))
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 230 * t, "face": 8, "tilt": -12, "glow": 1.1})
    _sparkle(col, fps, seconds, star, 200, spread=0.015, life=0.7)
    n = int(3600 * seconds)
    births = np.sort(rng.uniform(0, seconds, n))
    side = rng.choice([-1.0, 1.0], n)
    p = np.array([path(float(t)) for t in births])
    sx, sy = p[:, 0] + 0.09 + rng.normal(0, 0.03, n), p[:, 1] + side * rng.uniform(0.05, 0.13, n)
    starts = np.stack([sx, sy, hill(sx, sy) + 0.01], axis=1)
    speeds = np.stack([speed * rng.uniform(0.45, 1.05, n), side * rng.uniform(0.15, 0.95, n), rng.uniform(0.2, 1.25, n) - slope * speed * 0.6], axis=1)
    cs.thrown_dust(col, births, starts, speeds, 0.0022 + 0.0095 * rng.random(n) ** 2.6, fluff._plain("flurry", (0.93, 0.96, 1.0), 0.8, emit=0.35), 5.5, fps, life=0.8, floor=-9.0, balls=True)

    def cam(t: float) -> dict[str, Any]:
        x, y = path(t)
        u = t / seconds
        cx = x + 1.15 - 0.33 * u
        return {"pos": (cx, 0.30 - 0.45 * u, float(hill(cx, 0)) + 0.24), "aim": (x + 0.05, y * 0.6, float(hill(x, y)) + 0.19), "lens": 32, "focus": (x + 0.15, y, float(hill(x, y)) + 0.15), "fstop": 3.2, "roll": 5 * math.sin(1.7 * t)}

    cs.fly(scene, frames, fps, cam, 0.010)
    fluff.face_camera(lumi.halo, scene.camera)
    scene.render.motion_blur_shutter = 0.35
    return {"exposure": 0.42, "motion_blur": True}


def _night(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Blue dark, one small light, and somebody asleep beside it."""
    st = _set(scene, col, "winter", "night", seed=6)
    _snowfall(col, fps, seconds, amount=0.45, seed=4, wind=0.02)
    z = float(snow_top(0, 0)) - 0.012
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)

    def star(t: float) -> Vector:
        return Vector((0.235, -0.155, z + 0.125 + 0.006 * math.sin(1.6 * t)))

    def at(t: float) -> Pose:
        breath = math.sin(2 * math.pi * t / 2.6)
        return Pose(0, 0, z - 0.012, yaw=-22, lean=9 + 1.5 * breath, roll=-7, squash=0.93 + 0.022 * breath, look=tuple(star(t)), lid=keys(((0, 0.45), (0.22 * seconds, 0.5), (0.45 * seconds, 1.0)), t), smile=0.7, brow=-0.2, feet=0.0)

    pom.act(scene, frames, fps, at, blinks=(0.16 * seconds,))
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 10 * math.sin(0.9 * t), "face": 6, "tilt": 0, "glow": 2.6 + 0.35 * math.sin(2 * math.pi * t / 2.6), "scale": 1.0}, blinks=(1.2,))
    _sparkle(col, fps, seconds, star, 20, spread=0.05, life=1.8)
    warm = cs.area(col, (0.9, -0.7, 0.9), (0, 0, 0.15), (0.6, 0.6), 0.9, (0.45, 0.62, 1.0))
    warm.name = "moonfill"

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.00, -0.62, z + 0.32), (0.82, -0.48, z + 0.24), u), "aim": (0.07, -0.045, z + 0.165), "lens": 38, "focus": (0.14, -0.06, z + 0.15), "fstop": 2.4}

    cs.fly(scene, frames, fps, cam, 0.0008)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _drips(col: bpy.types.Collection, fps: float, seconds: float, track: Callable[[float], Vector], begin: float, per_second: float, floor: float) -> None:
    rng = np.random.default_rng(8)
    n = max(1, int(per_second * (seconds - begin)))
    births = np.sort(rng.uniform(begin, seconds, n))
    starts = np.array([list(track(float(t))) for t in births]) + rng.normal(0, 0.016, (n, 3)) * [0.4, 1, 0.2] - [0, 0, 0.035]
    water = fluff._plain("water", (0.55, 0.80, 0.95), 0.05, 1.0, emit=0.25)
    cs.thrown_dust(col, births, starts, np.zeros((n, 3)), np.full(n, 0.0052), water, 2.4, fps, life=2.0, floor=floor, balls=True)


def _melting(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The sun comes up. She is warm, and smaller than she was, and he has seen it."""
    st = _set(scene, col, "winter", "thaw", seed=6)
    z = float(snow_top(0, 0)) - 0.012
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)
    for f in range(1, frames + 1):
        u = cs.smooth(min(1.0, (f - 1) / (0.55 * frames)))
        st["sun"].data.energy = 1.0 + 5.8 * u
        st["sun"].data.keyframe_insert("energy", frame=f)

    def star(t: float) -> Vector:
        return Vector((0.315, -0.02, z + 0.265 - 0.075 * cs.smooth(t / seconds) + 0.008 * math.sin(3 * t)))

    def at(t: float) -> Pose:
        see = 0.42 * seconds
        h, s = hop(t, see, 0.16, 0.022)
        return Pose(-0.02 * keys(((see, 0), (see + 0.2, 1)), t), 0, z + h, yaw=-4, lean=keys(((0, 0), (see, 0), (see + 0.2, -6), (seconds, 7)), t), roll=keys(((0, 5), (see, 0), (seconds, -4)), t), squash=s, look=tuple(star(t)),
                    lift=keys(((0, 0.2), (see, 0.4), (see + 0.15, 1.0)), t), brow=keys(((0, 0), (see, 0), (see + 0.25, -1.0)), t), smile=keys(((0, 0.8), (see - 0.1, 0.6), (see + 0.1, 0.0)), t), beak=keys(((0, 0.2), (see, 0.1), (see + 0.18, 0.55), (seconds, 0.35)), t))

    pom.act(scene, frames, fps, at, blinks=(0.18 * seconds, 0.80 * seconds))
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 6 * math.sin(2 * t), "face": 180 + 66, "tilt": 0, "glow": 1.0 - 0.25 * t / seconds, "scale": 1.0 - 0.34 * cs.smooth(t / seconds), "droop": cs.smooth(t / seconds)})
    _drips(col, fps, seconds, star, 0.30 * seconds, 7, z - 0.01)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.80, -0.84, z + 0.26), (0.68, -0.70, z + 0.21), u), "aim": (0.135, 0.0, z + 0.200), "lens": 38, "focus": (0.18, -0.05, z + 0.2), "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.0015)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _shade(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He spreads his wings to make her some shade. They are very small wings."""
    st = _set(scene, col, "winter", "thaw", seed=6)
    z = float(snow_top(0, 0)) - 0.012
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)

    def star(t: float) -> Vector:
        return Vector((0.255, 0.0, z + 0.085 + 0.004 * math.sin(3 * t)))

    def at(t: float) -> Pose:
        up = keys(((0, 0.1), (0.16 * seconds, 0.0), (0.34 * seconds, 1.32)), t, snap=0.14)
        shake = 0.045 * math.sin(t * 40) * keys(((0.4 * seconds, 0), (0.6 * seconds, 1)), t)
        return Pose(0.05, 0, z, yaw=0, lean=keys(((0, 0), (0.16 * seconds, -5), (0.36 * seconds, 13)), t), roll=5 * math.sin(2.2 * t), squash=keys(((0, 1), (0.16 * seconds, 0.90), (0.36 * seconds, 1.06)), t), look=tuple(star(t)), lift=0.8, brow=-1.0,
                    beak=keys(((0, 0.1), (0.2 * seconds, 0.7), (0.5 * seconds, 0.6), (seconds, 0.2)), t), wing_l=up + shake, wing_r=up - shake)

    pom.act(scene, frames, fps, at, blinks=(0.74 * seconds,))
    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 5 * math.sin(2 * t), "face": 0, "tilt": -14, "glow": 0.8, "scale": 0.62 - 0.08 * t / seconds, "droop": 1.0}, blinks=(0.9, 2.2))
    _drips(col, fps, seconds, star, 0.0, 5, z - 0.01)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((1.02, -0.16, z + 0.15), (0.90, -0.05, z + 0.13), u), "aim": (0.08, 0.0, z + 0.185), "lens": 36, "focus": (0.20, 0, z + 0.17), "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.0015)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _changing(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Very close. She is not sad at all. Then she is a drop of water with a light in it, and the light goes into the ground."""
    st = _set(scene, col, "winter", "thaw", seed=6)
    x, y = SPOT
    z = float(snow_top(x, y))
    pom, lumi = fluff.chick(col), fluff.flake(scene, col, 0.055)
    gone = 0.66 * seconds
    here = float(snow_top(0, 0)) - 0.012
    pom.act(scene, frames, fps, lambda t: Pose(0.015, 0, here, lean=9 + 1.5 * math.sin(1.6 * t), roll=3 * math.sin(1.1 * t), look=(x, y, z + 0.02), lift=0.7, brow=-1.0, beak=keys(((gone, 0.05), (gone + 0.5, 0.35)), t)), blinks=(0.3 * seconds, 0.72 * seconds))

    def star(t: float) -> Vector:
        return Vector((x, y, z + 0.034 - 0.026 * cs.smooth(t / gone)))

    lumi.act(scene, frames, fps, lambda t: {"pos": tuple(star(t)), "spin": 5 * math.sin(2 * t), "face": -4, "tilt": -10, "glow": 0.9 + 1.6 * max(0.0, (t - 0.45 * seconds) / seconds), "scale": 0.52 * (1 - cs.smooth((t - 0.44 * seconds) / (gone - 0.44 * seconds))) + 0.001, "droop": 1.0},
             blinks=(0.8, 0.40 * seconds))
    water = fluff._plain("dew", (0.10, 0.42, 0.85), 0.02, 1.0, emit=1.0)  # deep blue at its edge, and a small light in the middle
    nt = water.node_tree
    b = nt.nodes["Principled BSDF"]
    edge, ramp = nt.nodes.new("ShaderNodeLayerWeight"), nt.nodes.new("ShaderNodeValToRGB")
    e = ramp.color_ramp.elements
    e[0].position, e[0].color, e[1].position, e[1].color = 0.0, (0.80, 0.97, 1.0, 1), 0.85, (0.01, 0.10, 0.28, 1)
    e.new(0.22).color = (0.22, 0.70, 1.0, 1)
    nt.links.new(edge.outputs["Facing"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Emission Color"])
    drop = fluff.ball(col, "dew", 0.019, water, None, (x, y, z + 0.012), (1, 1, 0.85), seg=40)
    light = bpy.data.lights.new("seed", "POINT")
    light.color, light.shadow_soft_size = (0.45, 0.80, 1.0), 0.015
    seed = bpy.data.objects.new("seed", light)
    col.objects.link(seed)
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        k = cs.smooth((t - 0.48 * seconds) / (0.16 * seconds))
        sink = cs.smooth((t - 0.72 * seconds) / (0.17 * seconds))
        drop.scale = (max(0.001, k * (1 + 0.25 * sink)), max(0.001, k * (1 + 0.25 * sink)), max(0.001, k * (1 - 0.9 * sink) * (1 + 0.10 * math.sin(16 * t) * math.exp(-3 * max(0.0, t - 0.64 * seconds)))))
        drop.location.z = z + 0.012 * (1 - sink) - 0.004 * sink
        seed.location = (x + 0.012 * (1 - sink), y - 0.006, z + 0.030 - 0.020 * sink)  # it stays, a small pool of light in the snow
        light.energy = 0.10 * k + 0.42 * sink * (1 + 0.25 * math.sin(5 * t))
        for o, path in ((drop, "scale"), (drop, "location"), (seed, "location"), (light, "energy")):
            o.keyframe_insert(path, frame=f)
    _sparkle(col, fps, seconds, lambda t: Vector((x, y, z + (0.004 if t > 0.80 * seconds else -0.5))), 90, spread=0.010, life=1.3, big=0.30)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((x + 0.30, y - 0.075, z + 0.070), (x + 0.175, y - 0.04, z + 0.062), u), "aim": cs.mix((x, y, z + 0.046), (x, y, z + 0.026), u), "lens": 42, "focus": (x + 0.012, y, z + 0.022), "fstop": 3.5}

    cs.fly(scene, frames, fps, cam, 0.0005)
    fluff.face_camera(lumi.halo, scene.camera)
    return st


def _waiting(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Days go by in seconds. The snow sinks away, the grass comes, and he has not moved."""
    st = _set(scene, col, "both", "thaw", seed=6)
    g = float(earth(0, 0))
    pom = fluff.chick(col)
    snow, sun = st["snow"], st["sun"]
    days = 4.0
    for f in range(1, frames + 1):
        t = (f - 1) / fps
        u = t / seconds
        snow.location.z = 0.0 - 0.125 * cs.smooth(u * 1.12)
        snow.keyframe_insert("location", frame=f)
        d = (u * days) % 1.0
        day = max(0.0, math.sin(math.pi * d)) ** 0.6
        a, h = math.radians(60 + 150 * d), math.radians(12 + 42 * math.sin(math.pi * d))
        toward = Vector((math.cos(a) * math.cos(h), math.sin(a) * math.cos(h), math.sin(h)))
        sun.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
        sun.data.energy = 0.3 + 6.0 * day
        sun.keyframe_insert("rotation_euler", frame=f)
        sun.data.keyframe_insert("energy", frame=f)
        if f % 2 == 1 or f == frames:
            for i, o in enumerate(st["lawn"]):
                key = o.data.shape_keys.key_blocks["grown"]
                key.value = cs.smooth((u - 0.30 - 0.05 * i) / 0.34)
                key.keyframe_insert("value", frame=f)
            for i, o in enumerate(st["plants"]):
                if f == 1:
                    o["full"] = o.scale.x
                k = cs.smooth((u - 0.34 - 0.30 * ((i * 37) % 100) / 100) / 0.32)
                o.scale = (max(0.001, o["full"] * k),) * 3
                o.keyframe_insert("scale", frame=f)

    def at(t: float) -> Pose:
        u = t / seconds
        d = (u * days) % 1.0
        night = 1 - max(0.0, math.sin(math.pi * d)) ** 0.5
        z = max(g, float(snow_top(0, 0)) - 0.012 - 0.125 * cs.smooth(u * 1.12))
        return Pose(0, 0, z - 0.010, yaw=keys(((0, 0), (0.3 * seconds, 10), (0.55 * seconds, -12), (0.8 * seconds, 5), (seconds, 0)), t), lean=6 + 6 * night, roll=8 * math.sin(2 * math.pi * u * 2.5), squash=0.96 - 0.05 * night + 0.01 * math.sin(9 * t),
                    look=(SPOT[0], 0, g) if d < 0.75 else (1, 0, 0.4), lid=0.95 * cs.smooth((night - 0.45) * 3), brow=-0.5, feet=0.4)

    pom.act(scene, frames, fps, at)
    for mat in bpy.data.materials:  # it goes from the trees and the stump as well
        ramp = mat.node_tree.nodes.get("frost") if mat.use_nodes else None
        if ramp is None:
            continue
        full = float(ramp.inputs["To Max"].default_value)
        for f in range(1, frames + 1, 2):
            ramp.inputs["To Max"].default_value = full * (1 - cs.smooth(((f - 1) / frames - 0.12) / 0.42))
            ramp.inputs["To Max"].keyframe_insert("default_value", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        a = math.radians(-46 + 26 * u)
        d = 1.32 - 0.10 * u
        return {"pos": (0.1 + d * math.cos(a), d * math.sin(a), g + 0.36), "aim": (0.09, 0.0, g + 0.15), "lens": 35, "focus": d - 0.12, "fstop": 3.2}

    cs.fly(scene, frames, fps, cam, 0.0)
    return st


def _sprout(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """In the same place: a green tip, two leaves, a white bud with a light in it."""
    st = _set(scene, col, "spring", "spring", seed=6, green=1.0)
    x, y = SPOT
    g = float(earth(x, y))
    drop = Snowdrop(col, (x, y, g), turn=0)

    def grown(t: float) -> dict[str, float]:
        u = t / seconds
        up = cs.smooth(u / 0.62)
        return {"up": 0.02 + 0.98 * up, "leaf": cs.smooth((u - 0.08) / 0.60), "bud": 0.30 + 0.70 * cs.smooth((u - 0.35) / 0.42), "open": cs.smooth((u - 0.62) / 0.34), "sway": 5 * math.sin(6 * t) * math.exp(-0.8 * t), "nod": 8 * math.sin(5 * t) * math.exp(-0.7 * t),
                "glow": 1.2 * cs.smooth((u - 0.60) / 0.3)}

    drop.grow(frames, fps, grown)
    _sparkle(col, fps, seconds, lambda t: Vector((x + 0.05, y, g + 0.02 + 0.17 * cs.smooth(t / seconds / 0.62))), 34, spread=0.028, life=1.2)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((x + 0.40, y - 0.34, g + 0.07), (x + 0.44, y - 0.36, g + 0.20), u), "aim": cs.mix((x, y, g + 0.045), (x + 0.025, y, g + 0.135), u), "lens": 40, "focus": (x + 0.02, y, g + 0.1), "fstop": 3.0}

    cs.fly(scene, frames, fps, cam, 0.0008)
    return st


def _touch(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He is asleep. The flower leans over and touches the end of his beak, just where she landed."""
    st = _set(scene, col, "spring", "spring", seed=6)
    x, y = SPOT
    g = float(earth(0, 0))
    pom = fluff.chick(col)
    drop = Snowdrop(col, (x - 0.005, y, float(earth(x, y))), turn=180, scale=1.02)
    kiss = 0.36 * seconds
    wake = kiss + 0.16

    def pose(t: float) -> Pose:
        h, s = hop(t, wake + 0.18, 0.18, 0.030)
        breath = 0.015 * math.sin(2 * math.pi * t / 2.4)
        return Pose(-0.02, 0, g + h, yaw=0, lean=keys(((0, 9), (kiss, 8), (wake + 0.12, -9), (wake + 0.6, 2)), t), roll=keys(((0, 6), (wake, 5), (wake + 0.5, -6)), t), squash=s * keys(((0, 0.94), (wake, 0.94), (wake + 0.2, 1.0)), t) + breath,
                    look=(x - 0.05, y, g + 0.19), lid=keys(((0, 1.0), (wake, 1.0), (wake + 0.16, 0.0)), t), lift=keys(((0, 0), (wake, 0), (wake + 0.15, 1.0)), t), brow=-0.2, smile=keys(((0, 0.5), (wake, 0.3), (wake + 0.15, 0.0), (wake + 0.9, 0.9)), t),
                    beak=keys(((0, 0.0), (wake, 0.0), (wake + 0.2, 0.5), (seconds, 0.3)), t), wing_l=keys(((wake, 0), (wake + 0.2, 0.5), (wake + 0.6, 0.1)), t), wing_r=keys(((wake, 0), (wake + 0.2, 0.5), (wake + 0.6, 0.1)), t))

    pom.act(scene, frames, fps, pose, blinks=(wake + 0.55, wake + 0.80))
    drop.grow(frames, fps, lambda t: {"up": 1, "leaf": 1, "bud": 1, "open": 0.85, "sway": keys(((0, -10), (kiss, 5.5), (kiss + 0.35, -3), (kiss + 0.8, 0)), t) + 1.2 * math.sin(2.2 * t), "nod": keys(((0, 10), (kiss, -8), (kiss + 0.4, 6), (kiss + 0.9, 0)), t), "glow": 0.9 + 0.9 * math.exp(-abs(t - kiss) * 4)})
    _sparkle(col, fps, seconds, lambda t: Vector((x - 0.065, y, g + 0.17)), 46, spread=0.030, life=1.1)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.50, -0.86, g + 0.25), (0.44, -0.76, g + 0.23), u), "aim": (0.115, 0.0, g + 0.18), "lens": 37, "focus": (0.16, -0.05, g + 0.18), "fstop": 3.0}

    cs.fly(scene, frames, fps, cam, 0.001)
    return st


def _stayed(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The two of them, and then all the others: the whole clearing is full of white flowers."""
    st = _set(scene, col, "spring", "spring", seed=6)
    x, y = SPOT
    g = float(earth(0, 0))
    pom = fluff.chick(col)
    Snowdrop(col, (x - 0.02, y + 0.02, float(earth(x, y))), turn=180, scale=1.02).grow(frames, fps, lambda t: {"open": 0.95, "sway": 2.5 * math.sin(1.9 * t), "nod": 5 * math.sin(2.3 * t), "glow": 1.1})
    rng = np.random.default_rng(14)
    sources = [Snowdrop(col, (0, 0, -50), turn=0, name="far_drop") for _ in range(2)]
    for d in sources:
        d.grow(1, fps, lambda t: {"open": 0.9})
    kit = bpy.data.collections.new("drop_kit")
    for o in list(col.objects):
        top = o
        while top.parent:
            top = top.parent
        if top is sources[0].root:
            col.objects.unlink(o)
            kit.objects.link(o)
    sources[0].root.location = (0, 0, 0)
    made = 0
    while made < 520:
        d, a = 0.40 + 5.2 * rng.random() ** 0.75, rng.uniform(0, 2 * math.pi)
        px, py = 0.1 + d * math.cos(a), d * math.sin(a)
        if (px > 0.30 and -0.62 * px - 0.10 < py < 0.10) or math.sin(3.1 * px + 1.3) * math.sin(2.7 * py) + 0.5 * rng.random() < -0.15:
            continue  # they stand in drifts, and leave our view of him open
        e = bpy.data.objects.new("drop", None)
        e.instance_type, e.instance_collection = "COLLECTION", kit
        e.location, e.rotation_euler, e.scale = (px, py, float(earth(px, py))), (0, 0, rng.uniform(0, 6.28)), (rng.uniform(0.62, 1.05),) * 3
        col.objects.link(e)
        made += 1

    def at(t: float) -> Pose:
        settle = 0.34 * seconds
        cuddle = keys(((0, 0), (settle, 1)), t)
        turn = cs.smooth((t / seconds - 0.60) / 0.16)
        return Pose(0.045 * cuddle, 0.0, g, yaw=4 - 34 * turn, lean=3 + 7 * cuddle - 9 * turn, roll=-9 * cuddle + 14 * turn + 2.0 * math.sin(1.9 * t), squash=1 + 0.014 * math.sin(3 * t), look=(x - 0.06, y, g + 0.19) if t < 0.62 * seconds else (1.5, -1.0, 0.8), lift=0.5 + 0.5 * turn, brow=-0.5 + 0.55 * turn, smile=1.0 - 0.35 * turn, lid=keys(((0, 0), (settle, 0.15), (settle + 0.5, 0.75), (0.66 * seconds, 0.7), (0.74 * seconds, 0.0)), t),
                    beak=keys(((0, 0.25), (settle, 0.1), (0.7 * seconds, 0.1), (0.8 * seconds, 0.6)), t), wing_r=0.45 * cuddle)

    pom.act(scene, frames, fps, at, blinks=(0.9 * seconds,))
    _sparkle(col, fps, seconds, lambda t: Vector((0.1 + 1.4 * math.sin(41.7 * t), 1.3 * math.cos(29.3 * t), g + 0.25 + 0.2 * math.sin(17 * t))), 60, spread=0.15, life=2.4, big=0.9)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(max(0.0, (t / seconds - 0.12) / 0.88))
        return {"pos": cs.mix((0.62, -0.60, g + 0.25), (1.42, -1.16, g + 0.74), u), "aim": cs.mix((0.12, 0.0, g + 0.175), (-0.06, 0.05, g + 0.25), u), "lens": 37 - 3 * u, "focus": (0.12, 0, g + 0.17), "fstop": 2.8}

    cs.fly(scene, frames, fps, cam, 0.0015)
    return st


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "first_snow": _first_snow, "land": _land, "hello": _hello, "dance": _dance, "slide": _slide, "night": _night, "melting": _melting, "shade": _shade, "changing": _changing,
    "waiting": _waiting, "sprout": _sprout, "touch": _touch, "stayed": _stayed,
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown snow story view {view!r}: {sorted(VIEWS)}")
    col = cs.collection(scene, "snowstory")
    fluff.SPEECH.clear()
    fluff.SPEECH.update(spec.get("speech") or {})
    out = VIEWS[view](scene, col, frames / fps, fps, frames)
    scene.view_settings.view_transform = "Khronos PBR Neutral"  # storybook colours: gold stays gold in bright light
    scene.view_settings.look = "None"
    return {"samples": 24, "own_camera": True, "raytrace": False, **{k: v for k, v in out.items() if k in ("exposure", "motion_blur", "raytrace", "samples")}}


BUILDERS = {"snowstory": _build}


def views() -> list[str]:
    return sorted(VIEWS)
