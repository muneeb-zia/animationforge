"""Contact shadows indoors: a soft dark patch under each shoe, on the floor or on the rug it stands on.

A room is lit by many soft lights (key, fill, rims, window light, lamps), so none of them casts a shadow a camera can
see at the feet, and the cast looked stood on nothing (reel r1, 30 Nov). A smaller key (3 m -> 0.5 m) changed nothing,
and ambient occlusion (EEVEE's fast GI) speckles the vinyl. So, as toy and game renders do, a painted contact shadow
follows each foot: darkest while the sole is down, gone by the time it is a hand's height up. Outdoors the sun casts
the real one (``outdoorlight``).

``track`` (no bpy) works out where each foot's patch goes; ``stage`` builds and keys the patches in Blender.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from forge_blender_runtime import kinematics as k

STRENGTH = 0.85     # how dark the middle of the patch is while the sole is down (0..1 of black)
FADE = 0.12         # m: a sole this far above the surface has no patch
SPREAD = 1.6        # the patch is this much longer than the shoe, and SPREAD * WIDTH of its length wide
WIDTH = 0.8
LIFT = 0.004        # m above the surface, so the patch never flickers into it
TIPPED = 25.0       # degrees: a body pitched further than this is not standing on its feet
GROUND_TOP = 0.2    # m: what the cast can stand on is below this (the floor, rugs, mats, a low stage)
MIN_AREA = 0.25     # m^2: smaller things (a toy block, a book) are things on the floor, not the floor


def enabled() -> bool:
    """On unless ``FORGE_CONTACT_SHADOWS=off`` (for A/B stills)."""
    import os

    return os.environ.get("FORGE_CONTACT_SHADOWS", "on").strip().lower() not in ("off", "0", "no", "none")


def foot_patch(pose: Any, scale: float) -> dict[str, tuple[float, float, float, float, float]]:
    """Per foot: (x, y, sole height, heading in degrees, shoe length), all in the world."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    out = {}
    for foot, pts in posed.contacts().items():
        heel = k.to_world(pts["heel"], pose.location, pose.yaw, scale)
        toe = k.to_world(pts["toe"], pose.location, pose.yaw, scale)
        dx, dy = toe[0] - heel[0], toe[1] - heel[1]
        out[foot] = ((heel[0] + toe[0]) / 2, (heel[1] + toe[1]) / 2, min(heel[2], toe[2]),
                     math.degrees(math.atan2(dy, dx)), math.hypot(dx, dy))
    return out


def track(poses: Sequence[Any], scale: float) -> dict[str, list[tuple[float, float, float, float, float]]]:
    """Each foot's patch, frame by frame. A toppled body (``pitch``) gets a sole height of infinity: no patch. Headings
    run on past +-180 degrees, so a key never spins the patch the long way round to the next."""
    feet: dict[str, list[tuple[float, float, float, float, float]]] = {}
    for pose in poses:
        tipped = abs(float(getattr(pose, "pitch", 0.0))) > TIPPED
        for foot, (x, y, z, heading, length) in foot_patch(pose, scale).items():
            run = feet.setdefault(foot, [])
            if run:
                heading += 360.0 * round((run[-1][3] - heading) / 360.0)
            run.append((x, y, math.inf if tipped else z, heading, length))
    return feet


def ground_at(surfaces: Iterable[tuple[float, float, float, float, float]], x: float, y: float) -> float:
    """The top of what is under (x, y): the highest surface whose footprint holds it, else the floor (0)."""
    return max([top for x0, y0, x1, y1, top in surfaces if x0 <= x <= x1 and y0 <= y <= y1], default=0.0)


def strength(sole: float, ground: float) -> float:
    """How dark the patch is: full while the sole is down, fading to nothing FADE above the surface."""
    if not math.isfinite(sole):
        return 0.0
    return STRENGTH * min(1.0, max(0.0, 1.0 - (sole - ground) / FADE))


def is_ground(lo: tuple[float, float, float], hi: tuple[float, float, float]) -> bool:
    """A surface the cast stands on: low, big, and the floor itself or sunk into it (a rug), not a thing on it."""
    area = (hi[0] - lo[0]) * (hi[1] - lo[1])
    return hi[2] < GROUND_TOP and area >= MIN_AREA and (lo[2] < -0.005 or hi[2] - lo[2] < 0.03)


# ── Blender ────────────────────────────────────────────


def surfaces(collection: Any) -> list[tuple[float, float, float, float, float]]:
    """(x0, y0, x1, y1, top) of everything in the set the cast can stand on."""
    from mathutils import Vector

    out = []
    for o in collection.all_objects:
        if o.type != "MESH":
            continue
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        lo = (min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))
        hi = (max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))
        if is_ground(lo, hi):
            out.append((lo[0], lo[1], hi[0], hi[1], hi[2]))
    return out


def _material() -> Any:
    import bpy

    mat = bpy.data.materials.get("contact_shadow")
    if mat is not None:
        return mat
    mat = bpy.data.materials.new("contact_shadow")
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"  # dithered left a grain of dark specks round the shoes
    nt = mat.node_tree
    nt.nodes.clear()
    coord = nt.nodes.new("ShaderNodeTexCoord")
    length = nt.nodes.new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    nt.links.new(coord.outputs["Object"], length.inputs[0])
    falloff = nt.nodes.new("ShaderNodeMapRange")  # soft all the way: dark in the middle, nothing at the rim
    falloff.interpolation_type = "SMOOTHSTEP"
    falloff.inputs["From Min"].default_value = 0.15
    falloff.inputs["From Max"].default_value = 1.0
    falloff.inputs["To Min"].default_value = 1.0
    falloff.inputs["To Max"].default_value = 0.0
    nt.links.new(length.outputs["Value"], falloff.inputs["Value"])
    info = nt.nodes.new("ShaderNodeObjectInfo")
    amount = nt.nodes.new("ShaderNodeMath")
    amount.operation = "MULTIPLY"
    nt.links.new(falloff.outputs["Result"], amount.inputs[0])
    nt.links.new(info.outputs["Alpha"], amount.inputs[1])
    clear = nt.nodes.new("ShaderNodeBsdfTransparent")
    black = nt.nodes.new("ShaderNodeEmission")
    black.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(amount.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(clear.outputs["BSDF"], mix.inputs[1])
    nt.links.new(black.outputs["Emission"], mix.inputs[2])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def _disc(name: str) -> Any:
    import bpy

    n = 24
    verts = [(0.0, 0.0, 0.0)] + [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n), 0.0) for i in range(n)]
    faces = [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(_material())
    return mesh


def stage(collection: Any, cid: str, feet: dict[str, list[tuple[float, float, float, float, float]]],
          ground: list[tuple[float, float, float, float, float]], baker: Any) -> int:
    """Two patches for *cid*, keyed every frame. Returns how many frames have a patch showing."""
    import bpy

    shown = 0
    for foot, frames in feet.items():
        obj = bpy.data.objects.new(f"contact_{cid}_{foot}", _disc(f"contact_{cid}_{foot}"))
        obj.visible_shadow = False
        collection.objects.link(obj)
        for i, (x, y, sole, heading, length) in enumerate(frames):
            top = ground_at(ground, x, y)
            alpha = strength(sole, top)
            shown += alpha > 0
            f = i + 1
            baker.vector(obj, "location", f, (x, y, top + LIFT))
            baker.add(obj, "rotation_euler", 2, f, math.radians(heading))
            half = 0.5 * length * SPREAD
            baker.vector(obj, "scale", f, (half, half * WIDTH, 1.0))
            baker.add(obj, "color", 3, f, alpha)
    return shown
