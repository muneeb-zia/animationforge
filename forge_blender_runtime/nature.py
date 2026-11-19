"""Outdoor places for composed sets (bpy): sea, sand, snow, hills, palms, pines, a campfire, the moon, in the toy style.

Every item is chunky rounded shapes in flat bright colours, so it sits with the KayKit props and the toy characters. Water
and fire move with drivers on the frame number: no keys, no baking, and a set stays a pure description.
"""

from __future__ import annotations

import math
import random

import bpy

from forge_blender_runtime.build import trs
from forge_blender_runtime.colors import hex_to_linear

NATURE_ITEMS = ("sea", "palm", "pine", "hills", "mountains", "moon", "stars", "campfire", "tent", "rock", "bush", "mushroom",
                "fence", "pond", "snowman", "umbrella", "sandcastle", "starfish", "shell", "path", "lantern", "balloon_stall",
                "bakery_front", "flowers", "cottage", "fairy_lights", "well", "tree_big", "hilltop", "village", "tufts")


def _driven(o: bpy.types.Object, path: str, index: int, expression: str) -> None:
    fc = o.driver_add(path, index)
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = expression


def _glow(name: str, color: str, strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = hex_to_linear(color)
    bsdf.inputs["Base Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Emission Color"].default_value = (*rgba[:3], 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def _at(item: dict) -> tuple[float, float]:
    at = item.get("at", [0.0, 0.0])
    return float(at[0]), float(at[1])


def sea(kit, item: dict, rng: random.Random) -> None:
    """Water from a shoreline to the horizon; foam lines breathe up and down the sand."""
    y0 = float(item.get("y", 3.2))
    deep, mid = kit.m("glossy", str(item.get("color", "#27B5CF"))), kit.m("glossy", str(item.get("shallow", "#62D8DF")))
    foam = kit.m("cloth", "#FFFFFF")
    kit.obj("sea_deep", lambda pm: pm.box((400, 300, 0.1), trs((0, y0 + 158, -0.03)), deep))
    shallow = kit.obj("sea_shallow", lambda pm: pm.box((400, 9, 0.1), trs((0, y0 + 4.5, -0.02)), mid))
    _driven(shallow, "location", 1, "0.2*sin(frame/24*0.9)")
    for i, (dy, w, rate, ph) in enumerate(((0.0, 0.3, 0.9, 0.0), (1.5, 0.2, 0.7, 2.0), (3.2, 0.14, 1.1, 4.0), (5.6, 0.1, 0.8, 1.0))):
        line = kit.obj(f"foam_{i}", lambda pm, dy=dy, w=w: [
            pm.superellipsoid((rng.uniform(1.1, 2.6), w / 2, 0.018), 0.5, trs((x, y0 + dy, 0.03)), foam, cuts=3)
            for x in range(-14, 15, 3)])
        _driven(line, "location", 1, f"0.28*sin(frame/24*{rate}+{ph})")
        _driven(line, "location", 0, f"0.5*sin(frame/24*{rate * 0.31}+{ph})")


def palm(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    bark, leaf, nut = kit.m("wood", "#A9773F"), kit.m("foliage", str(item.get("color", "#2FAE54"))), kit.m("wood", "#6B4423")
    lean = float(item.get("lean", 0.45)) * (1 if x < 0 else -1)

    def build(pm) -> None:
        last = (x, y, 0.0)
        for i in range(1, 8):
            u = i / 7
            p = (x + lean * u * u * s, y, 3.0 * u * s)
            pm.capsule(last, p, (0.16 - 0.06 * u) * s, bark)
            last = p
        top = last
        for i in range(8):
            a = 2 * math.pi * i / 8
            for j in range(1, 5):
                v = j / 4
                c = (top[0] + math.cos(a) * 1.05 * v * s, top[1] + math.sin(a) * 1.05 * v * s, top[2] + (0.32 * v - 0.75 * v * v) * s)
                pm.superellipsoid((0.27 * s, 0.17 * s * (1.1 - v * 0.6), 0.05 * s), 0.8,
                                  trs(c, rot=(0, 0, math.degrees(a))), leaf, cuts=3)
        for dx, dy in ((0.11, 0.05), (-0.09, 0.08), (0.0, -0.11)):
            pm.sphere(0.1 * s, trs((top[0] + dx * s, top[1] + dy * s, top[2] - 0.08 * s)), nut, seg=10, rings=6)

    kit.obj("palm", build)


def pine(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    bark, green = kit.m("wood", "#7A4F2A"), kit.m("foliage", str(item.get("color", "#1F8A4C")))
    snow = kit.m("cloth", "#F7FBFF") if item.get("snow") else None

    def build(pm) -> None:
        pm.cylinder(0.14 * s, 0.11 * s, 0.7 * s, trs((x, y, 0.35 * s)), bark, seg=10)
        for i, (z, r, h) in enumerate(((0.55, 0.92, 1.05), (1.15, 0.72, 0.95), (1.72, 0.5, 0.85))):
            pm.cylinder(r * s, 0.03, h * s, trs((x, y, (z + h / 2) * s)), green, seg=14)
            if snow is not None:
                pm.cylinder(r * s * 0.46, 0.02, h * s * 0.42, trs((x, y, (z + h * 0.82) * s)), snow, seg=14)
            del i

    kit.obj("pine", build)


def hills(kit, item: dict, rng: random.Random) -> None:
    """A soft horizon: without it a big floor just ends in the sky."""
    y = float(item.get("y", 18.0))
    colors = item.get("colors") or ["#6CC24A", "#58B044", "#7BCB58"]
    mats = [kit.m("foliage", str(c)) for c in colors]

    def build(pm) -> None:
        for i in range(int(item.get("n", 9))):
            x = -44 + i * 11 + rng.uniform(-3, 3)
            r = rng.uniform(7, 12)
            pm.superellipsoid((r, r * 0.7, r * rng.uniform(0.34, 0.5)), 0.95, trs((x, y + rng.uniform(0, 8), -0.4)),
                              mats[i % len(mats)], cuts=6)

    kit.obj("hills", build)


def mountains(kit, item: dict, rng: random.Random) -> None:
    y = float(item.get("y", 40.0))
    rock, snow = kit.m("stone", str(item.get("color", "#8C9BB5"))), kit.m("cloth", "#FFFFFF")

    def build(pm) -> None:
        for i in range(int(item.get("n", 7))):
            x = -60 + i * 20 + rng.uniform(-5, 5)
            h, r = rng.uniform(16, 28), rng.uniform(12, 19)
            yy = y + rng.uniform(0, 14)
            pm.cylinder(r, 0.5, h, trs((x, yy, h / 2)), rock, seg=7)
            pm.cylinder(r * 0.36, 0.4, h * 0.36, trs((x, yy, h * 0.82)), snow, seg=7)

    kit.obj("mountains", build)


def moon(kit, item: dict) -> None:
    x, y = _at(item)
    z = float(item.get("z", 7.0))
    r = float(item.get("size", 0.9))
    glow = _glow("moon", "#FFF3C4", 3.0)
    kit.obj("moon", lambda pm: pm.sphere(r, trs((x, y, z)), glow, seg=24, rings=16))


def stars(kit, item: dict, rng: random.Random) -> None:
    glow = _glow("stars", "#FFFFFF", 5.0)
    y = float(item.get("y", 30.0))

    def build(pm) -> None:
        for _ in range(int(item.get("n", 120))):
            pm.sphere(rng.uniform(0.05, 0.12), trs((rng.uniform(-34, 34), y + rng.uniform(0, 8), rng.uniform(4, 30))), glow, seg=6, rings=4)

    kit.obj("stars", build)


def campfire(kit, item: dict) -> None:
    x, y = _at(item)
    wood, rock = kit.m("wood", "#6B4423"), kit.m("stone", "#9AA0A8")
    fire_a, fire_b = _glow("flame_a", "#FF7A18", 7.0), _glow("flame_b", "#FFD23F", 9.0)

    def base(pm) -> None:
        for i in range(8):
            a = 2 * math.pi * i / 8
            pm.sphere(0.11, trs((x + math.cos(a) * 0.36, y + math.sin(a) * 0.36, 0.08)), rock, seg=10, rings=6)
        for a in (20, 80, 140):
            r = math.radians(a)
            pm.capsule((x - math.cos(r) * 0.3, y - math.sin(r) * 0.3, 0.06), (x + math.cos(r) * 0.3, y + math.sin(r) * 0.3, 0.12), 0.055, wood)

    kit.obj("campfire", base)
    def flame(pm, mat, r: float) -> None:  # a rounded teardrop: fire is soft, a cone looks like a traffic bollard
        for z, k in ((0.0, 1.0), (0.42, 0.72), (0.8, 0.42), (1.08, 0.18)):
            pm.sphere(r * k, trs((0, 0, r * z * 1.25)), mat, seg=12, rings=8)

    outer = kit.obj("flame_outer", lambda pm: flame(pm, fire_a, 0.26))
    inner = kit.obj("flame_inner", lambda pm: flame(pm, fire_b, 0.15))
    for o, rate, base_z in ((outer, 11.0, 1.0), (inner, 17.0, 1.0)):
        if o in kit.objects:  # built at the origin and moved: the footprint it would report is not where it stands
            kit.objects.remove(o)
        o.location = (x, y, 0.2)
        _driven(o, "scale", 2, f"{base_z}+0.2*sin(frame/24*{rate})+0.1*sin(frame/24*{rate * 2.3})")
        _driven(o, "scale", 0, f"1+0.1*sin(frame/24*{rate * 1.3}+1)")
    data = bpy.data.lights.new("campfire_light", "POINT")
    data.energy = float(item.get("power", 90.0))
    data.color = hex_to_linear("#FFB061")[:3]
    data.shadow_soft_size = 0.5
    light = bpy.data.objects.new("campfire_light", data)
    light.location = (x, y, 0.8)
    kit.col.objects.link(light)


def tent(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    cloth, dark = kit.m("cloth", str(item.get("color", "#F97316"))), kit.m("cloth", "#3A2418")

    def build(pm) -> None:  # a real ridge tent: two sloping sides and a dark doorway, not a spike
        for side in (1, -1):
            pm.box((1.28 * s, 1.9 * s, 0.05 * s), trs((x + side * 0.5 * s, y, 0.52 * s), rot=(0, side * 52, 0)), cloth, bevel=0.015)
        pm.cylinder(0.5 * s, 0.02, 0.92 * s, trs((x, y - 0.93 * s, 0.46 * s), rot=(0, 0, 45)), dark, seg=4)

    kit.obj("tent", build)


def rock(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    stone = kit.m("stone", str(item.get("color", "#A8B0B9")))
    kit.obj("rock", lambda pm: (pm.superellipsoid((0.5 * s, 0.4 * s, 0.32 * s), 0.8, trs((x, y, 0.22 * s)), stone, cuts=5),
                                pm.superellipsoid((0.26 * s, 0.24 * s, 0.2 * s), 0.8, trs((x + 0.42 * s, y - 0.12 * s, 0.13 * s)), stone, cuts=4)))


def bush(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    leaf = kit.m("foliage", str(item.get("color", "#3BA55D")))
    berry = kit.m("glossy", str(item.get("berries"))) if item.get("berries") else None

    def build(pm) -> None:
        for dx, dy, dz, r in ((0, 0, 0.36, 0.46), (-0.38, 0.05, 0.27, 0.33), (0.4, 0, 0.26, 0.35), (0.05, 0.12, 0.6, 0.27)):
            pm.sphere(r * s, trs((x + dx * s, y + dy * s, dz * s)), leaf, seg=14, rings=9)
        if berry is not None:
            for dx, dz in ((-0.26, 0.42), (0.1, 0.55), (0.33, 0.33), (-0.05, 0.3), (0.24, 0.5)):
                pm.sphere(0.05 * s, trs((x + dx * s, y - 0.4 * s, dz * s)), berry, seg=8, rings=5)

    kit.obj("bush", build)


def mushroom(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    stem, cap, dot = kit.m("plastic", "#FFF6E5"), kit.m("glossy", str(item.get("color", "#EF4444"))), kit.m("plastic", "#FFFFFF")

    def build(pm) -> None:
        pm.cylinder(0.09 * s, 0.11 * s, 0.26 * s, trs((x, y, 0.13 * s)), stem, seg=12)
        pm.superellipsoid((0.25 * s, 0.25 * s, 0.14 * s), 0.9, trs((x, y, 0.29 * s)), cap, cuts=6)
        for a in range(0, 360, 72):
            r = math.radians(a)
            pm.sphere(0.035 * s, trs((x + math.cos(r) * 0.14 * s, y + math.sin(r) * 0.14 * s, 0.38 * s)), dot, seg=8, rings=5)

    kit.obj("mushroom", build)


def fence(kit, item: dict) -> None:
    x, y = _at(item)
    n = int(item.get("n", 8))
    wood = kit.m("wood", str(item.get("color", "#FFFFFF")))
    gap = float(item.get("gap", 0.46))

    def build(pm) -> None:
        for i in range(n):
            px = x + (i - (n - 1) / 2) * gap
            pm.box((0.14, 0.05, 0.72), trs((px, y, 0.36)), wood, bevel=0.015)
            pm.cylinder(0.072, 0.01, 0.1, trs((px, y, 0.76)), wood, seg=4)
        for z in (0.26, 0.54):
            pm.box((n * gap, 0.035, 0.07), trs((x, y + 0.03, z)), wood)

    kit.obj("fence", build)


def pond(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    water, edge = kit.m("glossy", "#46C4E0"), kit.m("stone", "#B7B2A6")
    kit.obj("pond", lambda pm: (pm.superellipsoid((1.5 * s, 0.9 * s, 0.03), 0.9, trs((x, y, 0.02)), edge, cuts=6),
                                pm.superellipsoid((1.32 * s, 0.76 * s, 0.03), 0.9, trs((x, y, 0.034)), water, cuts=6)))


def snowman(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    snow, coal, carrot, red = kit.m("cloth", "#FFFFFF"), kit.m("glossy", "#1E1A22"), kit.m("plastic", "#F97316"), kit.m("cloth", "#EF4444")

    def build(pm) -> None:
        pm.sphere(0.4 * s, trs((x, y, 0.36 * s)), snow, seg=20, rings=12)
        pm.sphere(0.3 * s, trs((x, y, 0.9 * s)), snow, seg=18, rings=12)
        pm.sphere(0.22 * s, trs((x, y, 1.32 * s)), snow, seg=16, rings=10)
        for dx in (-0.08, 0.08):
            pm.sphere(0.028 * s, trs((x + dx * s, y - 0.2 * s, 1.37 * s)), coal, seg=8, rings=5)
        pm.cylinder(0.04 * s, 0.005, 0.2 * s, trs((x, y - 0.3 * s, 1.31 * s), rot=(90, 0, 0)), carrot, seg=10)
        pm.cylinder(0.24 * s, 0.24 * s, 0.07 * s, trs((x, y, 1.13 * s)), red, seg=16)

    kit.obj("snowman", build)


def umbrella(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    pole, a, b = kit.m("plastic", "#FFFFFF"), kit.m("plastic", str(item.get("color", "#EF4444"))), kit.m("plastic", "#FFFFFF")

    def build(pm) -> None:
        pm.cylinder(0.03 * s, 0.03 * s, 1.9 * s, trs((x, y, 0.95 * s)), pole, seg=8)
        for i in range(8):
            r = math.radians(45 * i)
            pm.superellipsoid((0.6 * s, 0.28 * s, 0.06 * s), 0.9,
                              trs((x + math.cos(r) * 0.5 * s, y + math.sin(r) * 0.5 * s, 1.72 * s), rot=(0, 16, 45 * i)),
                              a if i % 2 else b, cuts=3)

    kit.obj("umbrella", build)


def sandcastle(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    sand, flag = kit.m("stone", "#E8C37E"), kit.m("cloth", str(item.get("color", "#EF4444")))

    def build(pm) -> None:
        pm.box((0.9 * s, 0.7 * s, 0.32 * s), trs((x, y, 0.16 * s)), sand, bevel=0.02)
        for dx, dy in ((-0.4, -0.3), (0.4, -0.3), (-0.4, 0.3), (0.4, 0.3)):
            pm.cylinder(0.16 * s, 0.14 * s, 0.56 * s, trs((x + dx * s, y + dy * s, 0.28 * s)), sand, seg=12)
        pm.cylinder(0.21 * s, 0.17 * s, 0.76 * s, trs((x, y, 0.5 * s)), sand, seg=12)
        pm.box((0.14 * s, 0.01, 0.09 * s), trs((x + 0.07 * s, y, 1.03 * s)), flag)
        pm.cylinder(0.008, 0.008, 0.26 * s, trs((x, y, 1.0 * s)), sand, seg=6)

    kit.obj("sandcastle", build)


def starfish(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    mat = kit.m("plastic", str(item.get("color", "#FB7185")))

    def build(pm) -> None:
        for i in range(5):
            r = math.radians(72 * i + 18)
            pm.capsule((x, y, 0.03), (x + math.cos(r) * 0.17 * s, y + math.sin(r) * 0.17 * s, 0.02), 0.045 * s, mat)

    kit.obj("starfish", build)


def shell(kit, item: dict) -> None:
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    mat = kit.m("glossy", str(item.get("color", "#FFE4D6")))
    kit.obj("shell", lambda pm: pm.superellipsoid((0.11 * s, 0.09 * s, 0.05 * s), 0.8, trs((x, y, 0.04 * s)), mat, cuts=4))


def path(kit, item: dict) -> None:
    """Stepping stones or a dirt track running off into the distance, so the place has somewhere to go."""
    x, y = _at(item)
    mat = kit.m("stone", str(item.get("color", "#E5D3A9")))
    length, width = float(item.get("length", 30.0)), float(item.get("width", 1.5))
    kit.obj("path", lambda pm: pm.superellipsoid((length / 2, width / 2, 0.012), 0.5,
                                                 trs((x, y, 0.012), rot=(0, 0, float(item.get("rot", 0)))), mat, cuts=4))


def lantern(kit, item: dict) -> None:
    x, y = _at(item)
    z = float(item.get("z", 2.2))
    glow = _glow(f"lantern_{item.get('color', 'a')}", str(item.get("color", "#FFD27A")), 1.6)
    string = kit.m("cloth", "#3A2418")
    kit.obj("lantern", lambda pm: (pm.superellipsoid((0.11, 0.11, 0.14), 0.9, trs((x, y, z)), glow, cuts=5),
                                   pm.capsule((x, y, z + 0.13), (x, y, z + 2.5), 0.006, string)))


def balloon_stall(kit, item: dict) -> None:
    """A little stand bristling with balloons."""
    x, y = _at(item)
    wood, stripe, white = kit.m("wood", "#C08A52"), kit.m("plastic", "#EF4444"), kit.m("plastic", "#FFFFFF")
    string = kit.m("cloth", "#E5E7EB")
    colors = ("#3B82F6", "#FACC15", "#22C55E", "#EC4899", "#F97316", "#A855F7", "#14B8A6")

    def build(pm) -> None:
        pm.box((1.5, 0.7, 0.85), trs((x, y, 0.425)), wood, bevel=0.03)
        for dx in (-0.68, 0.68):
            pm.cylinder(0.03, 0.03, 1.5, trs((x + dx, y + 0.28, 1.5)), white, seg=8)
        for i in range(6):
            pm.box((0.28, 0.9, 0.05), trs((x - 0.7 + i * 0.28, y + 0.05, 2.28), rot=(14, 0, 0)), stripe if i % 2 else white)
        for i, c in enumerate(colors):
            bx, by, bz = x - 0.6 + i * 0.2, y + 0.42 + (i % 2) * 0.1, 3.0 + (i % 3) * 0.32
            pm.sphere(0.2, trs((bx, by, bz)), kit.m("glossy", c), seg=14, rings=10)
            pm.capsule((x, y + 0.28, 1.05), (bx, by, bz - 0.2), 0.006, string)

    kit.obj("stall", build)


def bakery_front(kit, item: dict) -> None:
    """A shop front in the back of a street: an awning, a big window, a door."""
    x, y = _at(item)
    wall, trim = kit.m("stone", str(item.get("color", "#FFD6A5"))), kit.m("plastic", "#FFFFFF")
    stripe = kit.m("plastic", str(item.get("awning", "#EC4899")))
    glass, door = kit.m("glossy", "#BFE9FF"), kit.m("wood", "#8B5A2B")

    def build(pm) -> None:
        pm.box((5.2, 0.3, 4.6), trs((x, y, 2.3)), wall)
        pm.box((2.5, 0.08, 1.5), trs((x - 0.9, y - 0.18, 1.5)), glass)
        pm.box((2.7, 0.06, 1.7), trs((x - 0.9, y - 0.14, 1.5)), trim)
        pm.box((1.0, 0.08, 2.2), trs((x + 1.55, y - 0.18, 1.1)), door)
        for i in range(10):
            pm.box((0.52, 1.0, 0.05), trs((x - 2.35 + i * 0.52, y - 0.55, 2.8), rot=(-22, 0, 0)), stripe if i % 2 else trim)

    kit.obj("shopfront", build)


def flowers(kit, item: dict, rng: random.Random) -> None:
    """A loose patch of flowers at ``at``, ``spread`` metres wide."""
    x, y = _at(item)
    w = float(item.get("spread", 2.0))
    stem = kit.m("foliage", "#3E8A3A")
    colors = [kit.m("cloth", c) for c in ("#FB7185", "#FACC15", "#FFFFFF", "#C084FC", "#60A5FA")]
    centre = kit.m("plastic", "#FFD166")

    def build(pm) -> None:
        for i in range(int(item.get("n", 26))):
            px, py = x + rng.uniform(-w, w), y + rng.uniform(-w * 0.4, w * 0.4)
            h = rng.uniform(0.14, 0.3)
            pm.cylinder(0.012, 0.012, h, trs((px, py, h / 2)), stem, seg=6)
            for a in range(0, 360, 72):
                r = math.radians(a)
                pm.sphere(0.042, trs((px + math.cos(r) * 0.05, py, h + math.sin(r) * 0.05)), colors[i % len(colors)], seg=7, rings=4)
            pm.sphere(0.03, trs((px, py - 0.01, h)), centre, seg=7, rings=4)

    kit.obj("flowers", build)


def cottage(kit, item: dict) -> None:
    """Home at night: warm windows, a round door, a chimney with a thread of smoke."""
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    wall, roof, wood = kit.m("stone", str(item.get("color", "#E8C9A0"))), kit.m("cloth", str(item.get("roof", "#B4483B"))), kit.m("wood", "#6B4423")
    pane = _glow("cottage_window", "#FFC96B", float(item.get("window", 5.0)))
    frame = kit.m("wood", "#5B3A1E")
    chim = kit.m("stone", "#8C6A58")

    def build(pm) -> None:
        pm.box((4.4 * s, 3.2 * s, 2.8 * s), trs((x, y + 1.6 * s, 1.4 * s)), wall, bevel=0.06)
        for side in (1, -1):  # the two slopes of a thick cartoon roof
            pm.box((4.9 * s, 2.3 * s, 0.26 * s), trs((x, y + 1.6 * s + side * 0.86 * s, 3.42 * s), rot=(side * -38, 0, 0)), roof, bevel=0.07)
        pm.box((0.62 * s, 0.62 * s, 1.3 * s), trs((x + 1.3 * s, y + 2.3 * s, 3.9 * s)), chim, bevel=0.04)
        pm.box((1.04 * s, 0.1 * s, 1.86 * s), trs((x - 0.2 * s, y - 0.02 * s, 0.93 * s)), wood, bevel=0.05)
        pm.sphere(0.055 * s, trs((x + 0.14 * s, y - 0.1 * s, 0.95 * s)), kit.m("metal", "#E8C25A"), seg=10, rings=6)
        for wx in (-1.45, 1.1):
            pm.box((0.98 * s, 0.08 * s, 0.98 * s), trs((x + wx * s, y - 0.01 * s, 1.55 * s)), pane)
            pm.box((1.14 * s, 0.06 * s, 0.09 * s), trs((x + wx * s, y - 0.06 * s, 2.08 * s)), frame)
            pm.box((1.14 * s, 0.06 * s, 0.09 * s), trs((x + wx * s, y - 0.06 * s, 1.02 * s)), frame)
            pm.box((0.09 * s, 0.06 * s, 1.14 * s), trs((x + (wx - 0.53) * s, y - 0.06 * s, 1.55 * s)), frame)
            pm.box((0.09 * s, 0.06 * s, 1.14 * s), trs((x + (wx + 0.53) * s, y - 0.06 * s, 1.55 * s)), frame)
            pm.box((0.06 * s, 0.05 * s, 1.0 * s), trs((x + wx * s, y - 0.06 * s, 1.55 * s)), frame)
            pm.box((1.0 * s, 0.05 * s, 0.06 * s), trs((x + wx * s, y - 0.06 * s, 1.55 * s)), frame)

    kit.obj("cottage", build)
    for wx in (-1.45, 1.1):
        data = bpy.data.lights.new("window_glow", "POINT")
        data.energy = float(item.get("glow", 45.0))
        data.color = hex_to_linear("#FFB35C")[:3]
        data.shadow_soft_size = 0.5
        lamp = bpy.data.objects.new("window_glow", data)
        lamp.location = (x + wx * s, y - 0.7 * s, 1.5 * s)
        kit.col.objects.link(lamp)


def fairy_lights(kit, item: dict, rng: random.Random) -> None:
    """A string of little warm lights hung between two points, with a real sag."""
    a = [float(v) for v in str(item.get("a", "-3,1.5,2.4")).split(",")]
    b = [float(v) for v in str(item.get("b", "3,1.5,2.4")).split(",")]
    n = int(item.get("n", 14))
    sag = float(item.get("sag", 0.45))
    wire = kit.m("cloth", "#3A2A1E")
    colors = [_glow(f"fairy_{c}", c, 5.5) for c in ("#FFD27A", "#FFE9B0", "#FFB870", "#FBCFE8", "#A7F3D0")]

    def point(u: float) -> tuple[float, float, float]:
        return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u - sag * 4 * u * (1 - u))

    def build(pm) -> None:
        last = point(0.0)
        for i in range(1, 25):
            p = point(i / 24)
            pm.capsule(last, p, 0.007, wire)
            last = p
        for i in range(n):
            p = point((i + 0.5) / n)
            pm.superellipsoid((0.045, 0.045, 0.06), 0.9, trs((p[0], p[1], p[2] - 0.06)), colors[i % len(colors)], cuts=4)

    old = None
    if hasattr(kit, "limb"):
        old = kit.limb
    kit.obj("fairy_lights", build)
    if old is not None:
        kit.limb = old
    power = float(item.get("power", 0.0))
    if power:
        for u in (0.2, 0.5, 0.8):
            p = point(u)
            data = bpy.data.lights.new("fairy_glow", "POINT")
            data.energy = power
            data.color = hex_to_linear("#FFD9A0")[:3]
            data.shadow_soft_size = 0.4
            lamp = bpy.data.objects.new("fairy_glow", data)
            lamp.location = (p[0], p[1], p[2] - 0.15)
            kit.col.objects.link(lamp)


def well(kit, item: dict) -> None:
    x, y = _at(item)
    stone, wood, roof = kit.m("stone", "#8E97A3"), kit.m("wood", "#7A5230"), kit.m("cloth", "#B4483B")

    def build(pm) -> None:
        pm.cylinder(0.42, 0.42, 0.55, trs((x, y, 0.275)), stone, seg=20)
        for dx in (-0.36, 0.36):
            pm.box((0.07, 0.07, 1.1), trs((x + dx, y, 1.05)), wood)
        pm.box((1.0, 0.8, 0.09), trs((x, y - 0.2, 1.6), rot=(-26, 0, 0)), roof, bevel=0.02)
        pm.box((1.0, 0.8, 0.09), trs((x, y + 0.2, 1.6), rot=(26, 0, 0)), roof, bevel=0.02)

    kit.obj("well", build)


def tree_big(kit, item: dict) -> None:
    """A round old tree with a thick trunk and layered crown: something to frame a shot with."""
    x, y = _at(item)
    s = float(item.get("scale", 1.0))
    bark = kit.m("wood", "#4A3323")
    leaf_a, leaf_b, leaf_c = (kit.m("foliage", str(item.get("color", "#1F5A3A"))), kit.m("foliage", "#266B45"), kit.m("foliage", "#174A30"))

    def build(pm) -> None:
        pm.cylinder(0.34 * s, 0.22 * s, 2.6 * s, trs((x, y, 1.3 * s)), bark, seg=14)
        pm.capsule((x, y, 2.2 * s), (x + 0.8 * s, y + 0.1 * s, 3.0 * s), 0.13 * s, bark)
        pm.capsule((x, y, 2.2 * s), (x - 0.75 * s, y - 0.1 * s, 3.1 * s), 0.13 * s, bark)
        for dx, dy, dz, r, m in ((0, 0, 3.7, 1.55, leaf_a), (-1.05, 0.1, 3.3, 1.05, leaf_b), (1.1, -0.1, 3.25, 1.1, leaf_c), (0.3, -0.4, 4.45, 0.95, leaf_b), (-0.5, 0.3, 4.3, 0.85, leaf_c)):
            pm.superellipsoid((r * s, r * s, r * 0.9 * s), 0.92, trs((x + dx * s, y + dy * s, dz * s)), m, cuts=8)

    kit.obj("tree_big", build)


def hilltop(kit, item: dict) -> None:
    """The ground of a hilltop: flat where people stand, then falling away on every side, so the horizon is close and the sky is huge."""
    flat = float(item.get("flat", 6.5))
    grass = kit.m("stone", str(item.get("color", "#2F6B4A")))
    profile = [(0.001, 0.0), (flat * 0.5, 0.0), (flat, -0.03), (flat * 1.5, -0.45), (flat * 2.2, -1.7), (flat * 3.2, -4.2), (flat * 5.0, -9.5), (flat * 8.0, -17.0), (flat * 14.0, -28.0), (flat * 30.0, -40.0)]
    kit.obj("hilltop", lambda pm: pm.lathe(profile, trs(), grass, seg=120))


def tufts(kit, item: dict, rng: random.Random) -> None:
    """Little clumps of grass scattered about, so the ground has something for the eye and the light to catch."""
    x, y = _at(item)
    radius = float(item.get("radius", 7.0))
    colors = [kit.m("cloth", c) for c in ("#2F7A4F", "#256B45", "#3A8A58")]

    def build(pm) -> None:
        for i in range(int(item.get("n", 170))):
            a, r = rng.uniform(0, 6.283), radius * rng.uniform(0.0, 1.0) ** 0.5
            px, py = x + math.cos(a) * r, y + math.sin(a) * r
            for _blade in range(3):
                h = rng.uniform(0.07, 0.16)
                lean = rng.uniform(-22, 22)
                turn = rng.uniform(0, 360)
                pm.cylinder(0.018, 0.002, h, trs((px + rng.uniform(-0.03, 0.03), py + rng.uniform(-0.03, 0.03), h / 2), rot=(lean, 0, turn)), colors[i % 3], seg=5)

    kit.obj("tufts", build)


def village(kit, item: dict, rng: random.Random) -> None:
    """Far below: little warm windows in the dark, the world they are all going home to."""
    x, y = _at(item)
    z = float(item.get("z", -7.5))
    w = float(item.get("spread", 10.0))
    glow_a, glow_b = _glow("village_a", "#FFC96B", 6.0), _glow("village_b", "#FFE3A0", 4.5)

    def build(pm) -> None:
        for i in range(int(item.get("n", 30))):
            px, py = x + rng.uniform(-w, w), y + rng.uniform(-w * 0.5, w * 0.5)
            pm.sphere(rng.uniform(0.05, 0.1), trs((px, py, z + rng.uniform(-0.4, 0.5))), glow_a if i % 3 else glow_b, seg=6, rings=4)

    kit.obj("village", build)


def place(kit, item: dict, rng: random.Random) -> None:
    """A set item validated by forge-blender carries every default field, so a kit's settings live in ``opts``."""
    name = str(item["kit"])
    fn = globals()[name]
    item = {"at": item.get("at", [0.0, 0.0]), "scale": item.get("scale", 1.0), **(item.get("opts") or {})}
    if name in ("sea", "hills", "mountains", "stars", "flowers", "fairy_lights", "village", "tufts"):
        fn(kit, item, rng)
    else:
        fn(kit, item)


__all__ = ["NATURE_ITEMS", "place"]
