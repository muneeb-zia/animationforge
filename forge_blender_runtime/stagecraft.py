"""Story objects on stage (bpy): build each object the shot's business handles and bake where it is on every frame.

The pure-Python side (``business``) decides where an object is; this module only builds it (the object library's
CC0 model when the story's noun has one, else a built-in prop, else a recognisable stand-in such as coins or a
letter), sizes it so it reads on screen, and bakes the track. A dropped liquid container also gets its spill: a
puddle that spreads where it lands and a crown of droplets.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import bpy
from mathutils import Vector

from forge_blender_runtime import business, styles
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.environments import Kit, _import_model, build_held
from forge_blender_runtime.motion import Pose, smoothstep
from forge_blender_runtime.propwords import classify
from forge_blender_runtime.rig import PROFILE

# An object is shown at a size the audience can read: a coin at true size is a pixel. Longest side, metres.
ONE_HAND = (0.16, 0.42)
TWO_HANDS = (0.3, 0.55)


def _words(name: str) -> set[str]:
    return set(business._words(name))


def _stand_in(kit: Kit, name: str, accent: str) -> bpy.types.Object:
    """A recognisable stand-in for an object nothing else can build: money, a flower, a letter, a gift."""
    w = _words(name)
    m = kit.m
    if w & {"coin", "money", "cash", "dollar", "change", "penny", "pound", "euro", "rupee", "tip", "wallet", "purse"}:
        gold, note = m("metal", "#E9B83A"), m("cloth", "#7FB069")
        return kit.obj("coins", lambda pm: (
            [pm.cylinder(0.045, 0.045, 0.012, trs((dx, dy, 0.006 + 0.013 * i)), gold, seg=20)
             for i, (dx, dy) in enumerate(((0, 0), (0.004, 0.002), (-0.003, 0.003), (0.002, -0.003)))],
            pm.box((0.16, 0.075, 0.006), trs((0.03, 0.05, 0.003), rot=(0, 0, 18)), note)))
    if w & {"flower", "rose", "tulip", "bouquet", "daisy"}:
        stem, bloom, centre = m("foliage", "#3E8A3A"), m("cloth", accent), m("plastic", "#FFD166")
        return kit.obj("flower", lambda pm: (
            pm.cylinder(0.008, 0.008, 0.3, trs((0, 0, 0.15)), stem, seg=8),
            [pm.sphere(0.035, trs((math.cos(a) * 0.035, math.sin(a) * 0.035, 0.32)), bloom, seg=12, rings=6)
             for a in (0, 1.26, 2.51, 3.77, 5.03)],
            pm.sphere(0.025, trs((0, 0, 0.325)), centre, seg=12, rings=6)))
    if w & {"letter", "envelope", "card", "note", "paper", "map", "ticket", "photo", "photograph", "drawing"}:
        paper = m("cloth", "#F5F0E4")
        return kit.obj("letter", lambda pm: pm.box((0.22, 0.15, 0.008), trs((0, 0, 0.004)), paper))
    if w & {"gift", "present", "package", "parcel"}:
        box, ribbon = m("plastic", accent), m("cloth", "#FFFFFF")
        return kit.obj("gift", lambda pm: (pm.box((0.3, 0.3, 0.24), trs((0, 0, 0.12)), box, bevel=0.01),
                                           pm.box((0.31, 0.05, 0.245), trs((0, 0, 0.122)), ribbon),
                                           pm.box((0.05, 0.31, 0.245), trs((0, 0, 0.122)), ribbon)))
    if w & {"key", "keys"}:
        brass = m("metal", "#D8B04A")
        return kit.obj("key", lambda pm: (pm.torus(0.03, 0.01, trs((0, 0, 0.0), rot=(90, 0, 0)), brass),
                                          pm.box((0.11, 0.012, 0.02), trs((0.08, 0, 0)), brass)))
    box = m("plastic", accent)
    return kit.obj("thing", lambda pm: pm.box((0.22, 0.16, 0.14), trs((0, 0, 0.07)), box, bevel=0.02))


def build_object(kit: Kit, name: str, model: Mapping[str, Any] | None, accent: str,
                 two: bool) -> tuple[bpy.types.Object, float]:
    """(wrapper empty centred on the object, half its height). The wrapper is what gets animated."""
    root = _import_model(kit, f"story_{name}"[:40], dict(model), (0.0, 0.0, 0.0)) if model else None
    if root is None:
        kind = classify(name)
        root = build_held(kit, kind) if kind else None
    if root is None:
        root = _stand_in(kit, name, accent)
    bpy.context.view_layer.update()
    meshes = [o for o in [root, *root.children_recursive] if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box] or [Vector((0, 0, 0))]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    side = max(hi - lo) or 0.2
    low, high = TWO_HANDS if two else ONE_HAND
    s = min(high, max(low, side)) / side
    if PROFILE == "toon":
        s *= 0.72 if two else 1.35  # a ball fits between short arms; a cookie is a hero: cartoon-big, so a phone shows it
    wrapper = bpy.data.objects.new(f"obj_{name}"[:60], None)
    kit.col.objects.link(wrapper)
    centre = (lo + hi) / 2
    root.parent = wrapper
    root.location = root.location - centre
    wrapper.scale = (s, s, s)
    if PROFILE == "toon" and not model and classify(name) == "cookie":  # the round side faces the child: edge-on it is a plank
        root.rotation_euler = (math.radians(80), 0.0, 0.0)
    for o in meshes:  # carried story objects are not set dressing: no footprint, no collision box
        if o in kit.objects:
            kit.objects.remove(o)
        if kit.style == "toon":
            styles.add_outline(o, 0.012)
    return wrapper, (hi.z - lo.z) / 2 * s


def _spill(kit: Kit, baker: Baker, color: str, t_land: float, point: tuple, *, fps: float, frames: int,
           seed: int) -> None:
    """A puddle spreading from where a liquid container landed, and a crown of droplets."""
    liquid = kit.m("glossy", color)
    pm = PartMesh()
    pm.cylinder(1.0, 1.0, 0.012, trs((0, 0, 0)), liquid, seg=40)
    for dx, dy, r in ((0.55, 0.3, 0.42), (-0.5, 0.42, 0.36), (0.1, -0.6, 0.4), (-0.35, -0.4, 0.3)):  # lobes
        pm.cylinder(r, r, 0.012, trs((dx, dy, 0)), liquid, seg=24)
    puddle = pm.to_object("spill", kit.col)
    puddle.location = (point[0], point[1], 0.007)
    f_land = 1 + t_land * fps
    for i in range(frames):
        f = 1 + i
        t = i / fps
        u = smoothstep((t - t_land) / 0.8) if t >= t_land else 0.0
        r = 0.48 * (u ** 0.6)
        baker.vector(puddle, "scale", f, (max(r, 1e-4), max(r * 0.8, 1e-4), 1.0 if u > 0 else 1e-4))
    for j, (vx, vy, vz) in enumerate(business.droplets(point, n=9, seed=seed)):
        dm = PartMesh()
        dm.sphere(0.025 + 0.008 * (j % 3), trs(), liquid, seg=10, rings=6)
        drop = dm.to_object(f"droplet_{j}", kit.col)
        for i in range(frames):
            f = 1 + i
            u = i / fps - t_land
            if u < 0:
                baker.vector(drop, "location", f, (point[0], point[1], -1.0))
                baker.vector(drop, "scale", f, (1e-4, 1e-4, 1e-4))
                continue
            z = 0.06 + vz * u - 0.5 * business.G * u * u
            alive = z > 0.0
            baker.vector(drop, "location", f, (point[0] + vx * u * 0.55, point[1] + vy * u * 0.55, max(z, 0.0)))
            k = 1.0 if alive else 1e-4
            baker.vector(drop, "scale", f, (k, k, k))
    del f_land


def stage_objects(spec: Mapping[str, Any], *, poses: Mapping[str, Sequence[Pose]], scales: Mapping[str, float],
                  holds: Mapping[str, Sequence[Sequence[Any]]], style: str, collection: bpy.types.Collection,
                  baker: Baker, fps: float, frames: int) -> list[dict[str, Any]]:
    """Build and bake every object of ``spec["objects"]``. Returns one row per object for the job report."""
    env = spec.get("environment", {})
    models = env.get("model_paths") or {}
    accent = env.get("accent", "#FFD166")
    kit = Kit(style, collection)
    report = []
    for n, obj in enumerate(spec.get("objects", [])):
        name = obj["name"]
        two = bool(obj.get("two_hands"))
        wrapper, half = build_object(kit, name, models.get(name), accent, two)
        doc = {**obj, "half_h": half}
        track = business.object_frames(doc, poses, scales, fps=fps, frames=frames, holds=holds)
        for i, (loc, rot) in enumerate(track):
            baker.vector(wrapper, "location", 1 + i, loc)
            baker.vector(wrapper, "rotation_euler", 1 + i, rot)
        stand = business.stand_height(doc, half)
        if stand > 0:  # a small side table under an object that waits at hand height
            rest = business.rest_point(doc, half)
            kit.table(rest[0], rest[1] + 0.04, r=0.2, h=stand - 0.025)
        landed = business.landing(doc, track, fps)
        if landed is not None and obj.get("liquid"):
            _spill(kit, baker, obj["liquid"], landed[0], landed[1], fps=fps, frames=frames, seed=n)
        report.append({"name": name, "events": [e["do"] for e in obj.get("events", [])],
                       "model": bool(models.get(name)), "stand": round(stand, 3),
                       "spill": bool(landed and obj.get("liquid"))})
    return report
