"""Environments (bpy): storyboard scene (template, time of day, props) -> a dressed, lit 3D set.

Layout rules shared by every template, so any storyboard composes well:
* the acting area is x in [-2.3, 2.3], y in [-1.5, 1.0]: nothing is placed there (props never block faces);
* set dressing lives behind (y > 1.4) or at the frame edges (|x| > 3);
* storyboard props are matched to builders by keyword and placed in free "feature slots"; anything we have
  no builder for is reported back (``unmapped``) instead of being silently faked.

Lighting is a three-point setup (warm key, cool fill, strong rim) tuned per time of day; exteriors add a
sun. The world uses a Poly Haven CC0 HDRI for lighting/reflections when the asset library has one, while
camera rays see our own stylised sky — realistic light, art-directed backgrounds.
"""

from __future__ import annotations

import math
import random

import bpy
from mathutils import Vector

from forge_blender_runtime import styles
from forge_blender_runtime.build import PartMesh, trs
from forge_blender_runtime.colors import adjust, hex_to_linear, paint
from forge_blender_runtime.outdoorlight import GROUND_TOP, balance
from forge_blender_runtime.propwords import TABLETOP, classify
from forge_blender_runtime.rig import PROFILE

INTERIOR = {"cafe", "office", "home", "kitchen", "lab", "generic"}

SKY = {  # (horizon, zenith)
    "morning": ("#FBD9B5", "#8FB8E8"),
    "day": ("#CFE6FA", "#5B9BE0"),
    "evening": ("#F7A86B", "#5A4E8C"),
    "night": ("#1E2A4A", "#070B18"),
}
KEY = {"morning": ("#FFE0B8", 700), "day": ("#FFF4E6", 850), "evening": ("#FFB27A", 650), "night": ("#9FB4F5", 175)}
FILL = {"morning": ("#C9DCFF", 220), "day": ("#D6E6FF", 260), "evening": ("#9FB4FF", 200), "night": ("#4A5E9A", 80)}
RIM = {"morning": ("#FFF0D8", 520), "day": ("#FFFFFF", 600), "evening": ("#8CB4FF", 760), "night": ("#7FA2FF", 380)}
SUN = {"morning": (2.4, 18, "#FFD9A8"), "day": (3.4, 52, "#FFF6E8"), "evening": (2.2, 9, "#FF9C5C"),
       "night": (0.15, 40, "#9FB6FF")}


TOY_COLORS = {
    # kitchen
    "#CDB89A": "#FFD8A8", "#A89478": "#F4B57A", "#FBF1E1": "#FFF2B3", "#F3F7F6": "#E4FAFF", "#C9D2D0": "#A8E3EE",
    "#7FA8A0": "#26C6B8", "#C89B6D": "#FFAF45",
    # home
    "#A9764E": "#E8A35F", "#F4D9C6": "#BDE3FF",
    # park
    "#D8C9A6": "#FFE7AE", "#4C9A43": "#45B84C", "#3D8040": "#2F9F52", "#447F3B": "#38A852", "#6FA36A": "#79C96A",
    "#6B4A2F": "#9A6235", "#4F9A45": "#389A2E", "#7DBA5C": "#4CAB38",
    # street
    "#B9B6B0": "#F2E6CC", "#8F8C86": "#F0C987", "#3A3C40": "#6F7BA3", "#A8A49C": "#EADBBE",
}


class Kit:
    """Builds named objects from primitives with style-aware materials."""

    def __init__(self, style: str, collection: bpy.types.Collection) -> None:
        self.style = style
        self.col = collection
        self.objects: list[bpy.types.Object] = []
        # Set by templates: free worktop spots (x, y, z) for small story props, and the prop kinds the set
        # already shows (a kitchen has a stove and a pot: a story's "soup pot" is that pot, not a second one).
        self.surfaces: list[tuple[float, float, float]] = []
        self.provides: set[str] = set()
        self.hero_table = False  # a prep table stands between the characters (story objects on it)

    def c(self, color: str) -> str:
        """The colour a surface really gets: the toy characters' sets are candy-bright (``TOY_COLORS``), and no surface
        is brighter than real paint (``paint``)."""
        return paint(TOY_COLORS.get(color.upper(), color) if self.style == "vinyl_toy" and PROFILE == "toon" else color)

    def m(self, kind: str, color: str):
        return styles.material(self.style, kind, self.c(color))

    def obj(self, name: str, build) -> bpy.types.Object:
        pm = PartMesh()
        build(pm)
        o = pm.to_object(name, self.col)
        self.objects.append(o)
        return o

    # reusable props ------------------------------------------------------
    def plant(self, x: float, y: float, s: float = 1.0, pot: str = "#C8643B") -> None:
        leaf = self.m("foliage", "#4E9A4A")
        leaf2 = self.m("foliage", "#3B7D3E")
        self.obj("plant", lambda pm: (
            pm.cylinder(0.2 * s, 0.15 * s, 0.38 * s, trs((x, y, 0.19 * s)), self.m("plastic", pot)),
            [pm.sphere(r * s, trs((x + dx * s, y + dy * s, z * s)), leaf if i % 2 else leaf2, seg=16, rings=8)
             for i, (dx, dy, z, r) in enumerate(((0, 0, 0.7, 0.26), (0.15, 0.05, 0.92, 0.2), (-0.14, -0.03, 0.95, 0.19),
                                                 (0.02, 0.06, 1.15, 0.17)))]))

    def table(self, x: float, y: float, top: str = "#9A6A44", r: float = 0.45, h: float = 0.75) -> None:
        wood = self.m("wood", top)
        metal = self.m("metal", "#3A3A40")
        self.obj("table", lambda pm: (pm.cylinder(r, r, 0.05, trs((x, y, h)), wood, seg=32),
                                      pm.cylinder(0.04, 0.04, h, trs((x, y, h / 2)), metal, seg=12),
                                      pm.cylinder(0.22, 0.26, 0.03, trs((x, y, 0.015)), metal, seg=24)))

    def chair(self, x: float, y: float, rot: float, color: str) -> None:
        mat = self.m("plastic", color)
        leg = self.m("metal", "#3A3A40")
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))

        def p(dx, dy, z):
            return (x + dx * c - dy * s, y + dx * s + dy * c, z)

        def build(pm):
            pm.box((0.42, 0.42, 0.05), trs(p(0, 0, 0.46), rot=(0, 0, rot)), mat, bevel=0.02)
            pm.box((0.42, 0.05, 0.42), trs(p(0, 0.19, 0.7), rot=(0, 0, rot)), mat, bevel=0.02)
            for dx, dy in ((0.17, 0.17), (-0.17, 0.17), (0.17, -0.17), (-0.17, -0.17)):
                pm.cylinder(0.018, 0.018, 0.46, trs(p(dx, dy, 0.23)), leg, seg=8)
        self.obj("chair", build)

    def lamp_pendant(self, x: float, y: float, z: float, warm: str) -> None:
        shade = self.m("metal", "#2E3A3A")
        bulb = self.m("emit", warm)
        self.obj("pendant", lambda pm: (pm.cylinder(0.006, 0.006, 3.5 - z, trs((x, y, z + (3.5 - z) / 2)), shade, seg=6),
                                        pm.cylinder(0.05, 0.2, 0.18, trs((x, y, z)), shade, seg=24),
                                        pm.sphere(0.06, trs((x, y, z - 0.08)), bulb, seg=12, rings=6)))

    def window(self, x: float, y: float, z: float, w: float, h: float, glass: str, frame: str = "#F4F1EA") -> None:
        fm = self.m("wood", frame)
        gm = self.m("screen", glass)
        self.obj("window", lambda pm: (pm.box((w + 0.12, 0.08, h + 0.12), trs((x, y + 0.02, z)), fm, bevel=0.01, segments=2),
                                       pm.box((w, 0.04, h), trs((x, y - 0.03, z)), gm),
                                       pm.box((0.05, 0.06, h), trs((x, y - 0.05, z)), fm),
                                       pm.box((w, 0.06, 0.05), trs((x, y - 0.05, z)), fm)))

    def screen_desk(self, x: float, y: float, screen: str) -> None:
        wood = self.m("wood", "#C9A27A")
        dark = self.m("plastic", "#24262C")
        scr = self.m("screen", screen)
        self.obj("desk", lambda pm: (pm.box((1.4, 0.7, 0.05), trs((x, y, 0.74)), wood, bevel=0.01, segments=2),
                                     [pm.box((0.05, 0.65, 0.72), trs((x + sx * 0.65, y, 0.36)), wood) for sx in (1, -1)],
                                     pm.box((0.62, 0.04, 0.38), trs((x, y + 0.12, 1.06)), dark, bevel=0.01, segments=2),
                                     pm.box((0.56, 0.01, 0.32), trs((x, y + 0.095, 1.06)), scr),
                                     pm.box((0.06, 0.06, 0.16), trs((x, y + 0.14, 0.84)), dark)))

    def tree(self, x: float, y: float, s: float = 1.0) -> None:
        bark = self.m("wood", "#6B4A2F")
        g1, g2 = self.m("foliage", "#4C9A43"), self.m("foliage", "#3D8040")
        self.obj("tree", lambda pm: (pm.cylinder(0.12 * s, 0.17 * s, 2.2 * s, trs((x, y, 1.1 * s)), bark, seg=12),
                                     pm.sphere(1.0 * s, trs((x, y, 2.7 * s)), g1, seg=20, rings=12),
                                     pm.sphere(0.7 * s, trs((x + 0.6 * s, y + 0.2, 2.3 * s)), g2, seg=16, rings=8),
                                     pm.sphere(0.65 * s, trs((x - 0.55 * s, y - 0.1, 2.4 * s)), g2, seg=16, rings=8)))

    def clouds(self, rng: random.Random) -> None:
        """Puffy white clouds far behind the set: a blue gradient alone reads as a backdrop."""
        white = self.m("cloth", "#FFFFFF").copy()  # glows softly: a cloud is the brightest thing in the picture
        bsdf = next((n for n in white.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:  # the toon style's cel material is flat white already (styles._toon)
            bsdf.inputs["Emission Color"].default_value = (1.0, 1.0, 1.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 1.7

        def puff(pm: PartMesh, x: float, y: float, z: float, s: float) -> None:
            for dx, dz, r in ((0, 0, 1.0), (-1.1, -0.18, 0.72), (1.15, -0.2, 0.78), (0.45, 0.42, 0.72), (-0.55, 0.3, 0.6)):
                pm.sphere(r * s, trs((x + dx * s, y, z + dz * s), scale=(1.0, 0.7, 0.72)), white, seg=14, rings=8)

        def build(pm: PartMesh) -> None:
            x = 0.0
            for _ in range(11):  # along the horizon
                x, y, z = rng.uniform(-42, 42), rng.uniform(46, 62), rng.uniform(9, 30)
                puff(pm, x, y, z, rng.uniform(2.6, 5.2))
            # then 9 higher and bigger: a tall frame from a child's eye looks up, and with clouds no higher than 30 m its
            # top third was empty blue (reel r3, 30 Nov). Their own generator: the set's draws after the clouds (the
            # flower bed) stay where the golden layouts recorded them
            high = random.Random(round(x * 1e6))
            for _ in range(9):
                puff(pm, high.uniform(-38, 38), high.uniform(46, 62), high.uniform(30, 52), high.uniform(3.4, 6.4))

        self.obj("clouds", build)

    def flower_bed(self, rng: random.Random) -> None:
        """Flowers behind the actors, and flat daisies in the grass in front. Nothing with height stands between the
        camera and the actors: a close-up's camera is less than two metres away, and a flower there fills the lens."""
        cols = ("#FF5A8A", "#FFD23F", "#FF7A45", "#C77DFF", "#FFFFFF")
        stem = self.m("foliage", "#2FBF55")
        centre = self.m("plastic", "#FFB703")

        def build(pm: PartMesh) -> None:
            for i in range(40):
                x, y = rng.uniform(-4.2, 4.2), rng.uniform(0.9, 3.2)
                s = rng.uniform(0.7, 1.15)
                h = 0.15 * s
                petal = self.m("plastic", cols[i % len(cols)])
                pm.cylinder(0.012, 0.012, h, trs((x, y, h / 2)), stem, seg=6)
                for k in range(5):
                    a = k / 5 * 2 * math.pi
                    pm.sphere(0.04 * s, trs((x + math.cos(a) * 0.048 * s, y + math.sin(a) * 0.03 * s, h)), petal, seg=8, rings=5)
                pm.sphere(0.028 * s, trs((x, y - 0.006, h + 0.012)), centre, seg=8, rings=5)
            flats = [self.m("plastic", c) for c in ("#FFFFFF", "#FFFFFF", "#FFD23F", "#FF8FB1")]
            for i in range(130):
                x, y = rng.uniform(-3.5, 3.5), rng.uniform(-3.8, 0.7)
                r = rng.uniform(0.04, 0.07)
                pm.cylinder(r, r, 0.008, trs((x, y, 0.006)), flats[i % len(flats)], seg=10)
                pm.cylinder(r * 0.42, r * 0.42, 0.012, trs((x, y, 0.009)), centre, seg=8)
            blades = [self.m("foliage", c) for c in ("#2FBF55", "#58D66D", "#23A84A")]
            for i in range(230):  # low tufts: too short to reach a close-up's lens, enough to make the ground a place
                x, y = rng.uniform(-4.0, 4.0), rng.uniform(-4.0, 1.0)
                for k in range(3):
                    h = rng.uniform(0.05, 0.1)
                    pm.cylinder(0.018, 0.002, h, trs((x + (k - 1) * 0.022, y + rng.uniform(-0.01, 0.01), h / 2)),
                                blades[(i + k) % 3], seg=5)

        self.obj("flowers", build)

    def playground(self) -> None:
        """A slide and a swing in candy colours behind the acting area, so a park reads as a place children play."""
        red, blue, yellow, steel = self.m("plastic", "#FF5A5F"), self.m("plastic", "#3A86FF"), self.m("plastic", "#FFD23F"), self.m("metal", "#D7DEE8")

        def slide(pm, x=-3.9, y=3.3):
            pm.box((1.0, 0.1, 2.2), trs((x, y + 0.8, 1.1)), blue, bevel=0.04)
            for dx in (-0.35, 0.35):
                pm.cylinder(0.05, 0.05, 2.2, trs((x + dx, y + 0.72, 1.1)), red, seg=12)
            for z in (0.5, 1.0, 1.5):
                pm.cylinder(0.035, 0.035, 0.7, trs((x, y + 0.72, z), rot=(0, 90, 0)), yellow, seg=10)
            pm.box((0.85, 2.9, 0.08), trs((x, y - 0.55, 1.1), rot=(38, 0, 0)), yellow, bevel=0.03)
            for dx in (-0.45, 0.45):
                pm.box((0.08, 2.95, 0.2), trs((x + dx, y - 0.55, 1.17), rot=(38, 0, 0)), red, bevel=0.03)

        def swing(pm, x=3.9, y=3.5):
            for dx in (-1.4, 1.4):
                for dy in (-0.5, 0.5):
                    pm.cylinder(0.06, 0.06, 2.75, trs((x + dx, y + dy * 0.9, 1.33), rot=(dy * 20, 0, 0)), red, seg=12)
            pm.cylinder(0.065, 0.065, 3.0, trs((x, y, 2.6), rot=(0, 90, 0)), blue, seg=14)
            for sx in (-0.65, 0.65):
                for dx in (-0.22, 0.22):
                    pm.cylinder(0.012, 0.012, 2.0, trs((x + sx + dx, y, 1.6)), steel, seg=6)
                pm.box((0.6, 0.26, 0.05), trs((x + sx, y, 0.6)), yellow, bevel=0.015)

        self.obj("slide", slide)
        self.obj("swing", swing)

    def bench(self, x: float, y: float) -> None:
        wood = self.m("wood", "#A0683F")
        metal = self.m("metal", "#2F3236")
        self.obj("bench", lambda pm: ([pm.box((1.6, 0.09, 0.04), trs((x, y - 0.1 + 0.11 * i, 0.46)), wood, bevel=0.01, segments=2)
                                       for i in range(3)],
                                      pm.box((1.6, 0.04, 0.3), trs((x, y + 0.22, 0.72), rot=(-12, 0, 0)), wood, bevel=0.01, segments=2),
                                      [pm.box((0.05, 0.4, 0.46), trs((x + sx * 0.7, y, 0.23)), metal) for sx in (1, -1)]))

    def street_lamp(self, x: float, y: float, lit: bool) -> None:
        metal = self.m("metal", "#2B2F36")
        glow = self.m("emit" if lit else "plastic", "#FFE2A8")
        self.obj("street_lamp", lambda pm: (pm.cylinder(0.06, 0.08, 3.6, trs((x, y, 1.8)), metal, seg=12),
                                            pm.box((0.5, 0.08, 0.08), trs((x - 0.2, y, 3.6)), metal),
                                            pm.sphere(0.16, trs((x - 0.42, y, 3.48), scale=(1, 1, 0.7)), glow, seg=16, rings=8)))

    def building(self, x: float, y: float, w: float, d: float, h: float, wall: str, lit: bool) -> None:
        mat = _brick_windows(self.style, wall, lit)
        roof = self.m("stone", adjust(wall, light=0.75))
        self.obj("building", lambda pm: (pm.box((w, d, h), trs((x, y, h / 2)), mat),
                                         pm.box((w + 0.1, d + 0.1, 0.15), trs((x, y, h + 0.07)), roof)))

    def car(self, x: float, y: float, color: str) -> None:
        body = self.m("metal", color)
        glass = self.m("glossy", "#20303F")
        tyre = self.m("rubber", "#1A1A1C")
        self.obj("car", lambda pm: (pm.box((2.1, 0.95, 0.5), trs((x, y, 0.55)), body, bevel=0.15),
                                    pm.box((1.2, 0.85, 0.42), trs((x - 0.1, y, 0.98)), glass, bevel=0.14),
                                    [pm.cylinder(0.27, 0.27, 0.18, trs((x + dx, y + dy, 0.28), rot=(90, 0, 0)), tyre)
                                     for dx in (0.68, -0.68) for dy in (0.45, -0.45)]))

    def shelf(self, x: float, y: float, z: float, rng: random.Random) -> None:
        wood = self.m("wood", "#8A5A3A")
        colors = ("#C0392B", "#2E86AB", "#F4D35E", "#3C9D5D", "#8E5EA2", "#EE964B")

        def build(pm):
            pm.box((1.5, 0.3, 0.04), trs((x, y, z)), wood)
            cx = x - 0.65
            while cx < x + 0.65:
                w = 0.05 + rng.random() * 0.05
                h = 0.22 + rng.random() * 0.12
                pm.box((w, 0.22, h), trs((cx + w / 2, y, z + 0.02 + h / 2)), self.m("cloth", colors[rng.randrange(6)]))
                cx += w + 0.008
        self.obj("shelf", build)

    def cup(self, x: float, y: float, z: float) -> None:
        self.obj("cup", lambda pm: pm.cylinder(0.045, 0.038, 0.1, trs((x, y, z + 0.05)), self.m("plastic", "#FAF7F0"),
                                                 seg=16))

    def sign(self, x: float, y: float, z: float, color: str) -> None:
        board = self.m("plastic", "#2B2D33")
        ink = self.m("emit", color)
        self.obj("sign", lambda pm: (pm.box((1.2, 0.05, 0.7), trs((x, y, z)), board, bevel=0.02, segments=2),
                                     [pm.box((0.75 - 0.2 * (i % 2), 0.01, 0.045), trs((x - 0.1 * (i % 2), y - 0.03, z + 0.2 - i * 0.13)), ink)
                                      for i in range(4)]))

    def flask(self, x: float, y: float, z: float, liquid: str) -> None:
        glass = self.m("glass", "#DDEFFF")
        liq = self.m("emit", liquid)
        self.obj("flask", lambda pm: (pm.sphere(0.09, trs((x, y, z + 0.09)), glass, seg=16, rings=8),
                                      pm.cylinder(0.025, 0.025, 0.12, trs((x, y, z + 0.22)), glass, seg=10),
                                      pm.sphere(0.07, trs((x, y, z + 0.075), scale=(1, 1, 0.7)), liq, seg=14, rings=7)))

    def sofa(self, x: float, y: float, color: str) -> None:
        fabric = self.m("cloth", color)
        self.obj("sofa", lambda pm: (pm.box((2.2, 0.9, 0.42), trs((x, y, 0.3)), fabric, bevel=0.08),
                                     pm.box((2.2, 0.25, 0.6), trs((x, y + 0.36, 0.72)), fabric, bevel=0.1),
                                     [pm.box((0.25, 0.9, 0.62), trs((x + sx * 1.05, y, 0.42)), fabric, bevel=0.1) for sx in (1, -1)]))

    # kitchen and food (Demo-quality sprint) --------------------------------
    def cabinet(self, x0: float, x1: float, y: float, color: str, top: str, handle: str = "#C9A25A",
                depth: float = 0.62, h: float = 0.9) -> None:
        """A run of base cabinets from x0 to x1 (front face at y - depth/2) with a worktop and door handles."""
        body = self.m("wood", color)
        slab = self.m("wood", top)
        brass = self.m("metal", handle)
        w = x1 - x0
        n = max(1, round(w / 0.6))
        dw = w / n

        def build(pm):
            pm.box((w, depth, h - 0.04), trs(((x0 + x1) / 2, y, (h - 0.04) / 2)), body, bevel=0.01, segments=2)
            pm.box((w + 0.04, depth + 0.05, 0.04), trs(((x0 + x1) / 2, y - 0.02, h - 0.02)), slab, bevel=0.008,
                   segments=2)
            for i in range(n):
                cx = x0 + dw * (i + 0.5)
                pm.box((dw - 0.03, 0.02, h - 0.16), trs((cx, y - depth / 2 - 0.005, (h - 0.04) / 2)), body,
                       bevel=0.008, segments=2)
                pm.box((0.12, 0.025, 0.018), trs((cx, y - depth / 2 - 0.025, h - 0.18)), brass, bevel=0.005)
        self.obj("counter", build)
        self.surfaces.extend((cx, y - 0.08, h) for cx in (x0 + dw * (i + 0.5) for i in range(n)) if w >= 0.5)

    def wall_cabinets(self, x0: float, x1: float, y: float, z: float, color: str, handle: str = "#C9A25A") -> None:
        body = self.m("wood", color)
        brass = self.m("metal", handle)
        w = x1 - x0
        n = max(1, round(w / 0.55))
        dw = w / n

        def build(pm):
            pm.box((w, 0.34, 0.72), trs(((x0 + x1) / 2, y, z)), body, bevel=0.01, segments=2)
            for i in range(n):
                cx = x0 + dw * (i + 0.5)
                pm.box((dw - 0.03, 0.02, 0.62), trs((cx, y - 0.175, z)), body, bevel=0.008, segments=2)
                pm.box((0.018, 0.025, 0.12), trs((cx + (dw / 2 - 0.08) * (1 if i % 2 else -1), y - 0.195, z - 0.22)),
                       brass, bevel=0.005)
        self.obj("wall_cabinets", build)

    def stove(self, x: float, y: float, lit: bool = True) -> tuple[float, float, float]:
        """A freestanding cooker; returns the (x, y, z) of the front-left burner, where a pot goes."""
        steel = self.m("metal", "#D6DADF")
        top = self.m("glossy", "#15171A")
        door = self.m("glossy", "#232931")
        ring = self.m("metal", "#3A3D42")
        glow = self.m("emit", "#FF5A1F")

        def build(pm):
            pm.box((0.86, 0.62, 0.88), trs((x, y, 0.44)), steel, bevel=0.015, segments=2)
            pm.box((0.86, 0.62, 0.03), trs((x, y, 0.905)), top, bevel=0.005)
            pm.box((0.64, 0.02, 0.44), trs((x, y - 0.32, 0.42)), door, bevel=0.01, segments=2)
            pm.cylinder(0.012, 0.012, 0.56, trs((x, y - 0.355, 0.7), rot=(0, 90, 0)), ring, seg=10)
            for i in range(4):
                pm.cylinder(0.025, 0.025, 0.03, trs((x - 0.27 + i * 0.18, y - 0.325, 0.82), rot=(90, 0, 0)), ring, seg=12)
            for bx in (-0.2, 0.2):
                for by in (-0.14, 0.14):
                    pm.cylinder(0.1, 0.1, 0.01, trs((x + bx, y + by, 0.925)), ring, seg=24)
            if lit:
                pm.cylinder(0.075, 0.075, 0.012, trs((x - 0.2, y - 0.14, 0.927)), glow, seg=24)
        self.obj("stove", build)
        return x - 0.2, y - 0.14, 0.93

    def pot(self, x: float, y: float, z: float, soup: str = "#E07A2E") -> None:
        steel = self.m("metal", "#B8BEC6")
        food = self.m("cloth", soup)
        self.obj("pot", lambda pm: (pm.cylinder(0.17, 0.16, 0.2, trs((x, y, z + 0.1)), steel, seg=28),
                                    pm.cylinder(0.155, 0.155, 0.01, trs((x, y, z + 0.175)), food, seg=28),
                                    [pm.box((0.06, 0.03, 0.025), trs((x + sx * 0.2, y, z + 0.17)), steel, bevel=0.008)
                                     for sx in (1, -1)]))

    def pan(self, x: float, y: float, z: float) -> None:
        iron = self.m("metal", "#2C2E33")
        grip = self.m("plastic", "#1C1C1E")
        self.obj("pan", lambda pm: (pm.cylinder(0.15, 0.13, 0.045, trs((x, y, z + 0.022)), iron, seg=28),
                                    pm.box((0.24, 0.03, 0.02), trs((x + 0.27, y, z + 0.04)), grip, bevel=0.008)))

    def bowl(self, x: float, y: float, z: float, color: str = "#F6F1E7", food: str = "#E07A2E") -> None:
        ceramic = self.m("glossy", color)
        fill = self.m("cloth", food)
        self.obj("bowl", lambda pm: (pm.cylinder(0.065, 0.11, 0.075, trs((x, y, z + 0.037)), ceramic, seg=24),
                                     pm.cylinder(0.098, 0.098, 0.008, trs((x, y, z + 0.068)), fill, seg=24)))

    def plate(self, x: float, y: float, z: float, color: str = "#F6F1E7") -> None:
        self.obj("plate", lambda pm: pm.cylinder(0.13, 0.1, 0.018, trs((x, y, z + 0.009)), self.m("glossy", color), seg=28))

    def utensil(self, x: float, y: float, z: float) -> None:
        steel = self.m("metal", "#C4C9CF")
        self.obj("utensil", lambda pm: (pm.box((0.2, 0.018, 0.008), trs((x - 0.04, y, z + 0.006), rot=(0, 0, 20)), steel),
                                        pm.sphere(0.035, trs((x + 0.08, y + 0.03, z + 0.01), scale=(1.3, 1, 0.3)), steel,
                                                  seg=14, rings=7)))

    def cake(self, x: float, y: float, z: float, accent: str) -> None:
        sponge = self.m("cloth", "#F3D9A4")
        icing = self.m("glossy", "#FFF4F4")
        cherry = self.m("glossy", "#D7263D")
        self.obj("cake", lambda pm: (pm.cylinder(0.14, 0.14, 0.012, trs((x, y, z + 0.006)), self.m("glossy", "#FFFFFF"), seg=28),
                                     pm.cylinder(0.11, 0.11, 0.1, trs((x, y, z + 0.062)), sponge, seg=28),
                                     pm.cylinder(0.113, 0.113, 0.025, trs((x, y, z + 0.11)), icing, seg=28),
                                     pm.box((0.22, 0.004, 0.012), trs((x, y - 0.111, z + 0.07)), self.m("plastic", accent)),
                                     pm.sphere(0.022, trs((x, y, z + 0.14)), cherry, seg=12, rings=6)))

    def cookie(self, x: float, y: float, z: float) -> None:
        """A big chocolate-chip cookie, sized to read in a Short (a hand-held hero object, not a crumb)."""
        dough = self.m("cloth", "#D9A15B")
        chip = self.m("glossy", "#3B2116")
        chips = [(0.03, 0.02), (-0.035, 0.025), (0.0, -0.035), (-0.02, -0.01), (0.04, -0.02), (0.012, 0.045)]
        self.obj("cookie", lambda pm: (pm.cylinder(0.08, 0.078, 0.022, trs((x, y, z + 0.011)), dough, seg=32),
                                       *[pm.sphere(0.011, trs((x + cx, y + cy, z + 0.022), scale=(1, 1, 0.6)), chip,
                                                   seg=10, rings=5) for cx, cy in chips]))

    def bread(self, x: float, y: float, z: float) -> None:
        crust = self.m("cloth", "#C98B4A")
        self.obj("bread", lambda pm: (pm.box((0.36, 0.24, 0.02), trs((x, y, z + 0.01)), self.m("wood", "#B88A5A"), bevel=0.006),
                                      pm.sphere(0.12, trs((x, y, z + 0.06), scale=(1.4, 0.75, 0.55)), crust, seg=20, rings=10)))

    def fruit(self, x: float, y: float, z: float) -> None:
        colors = ("#D7263D", "#F4A300", "#7DB43B", "#E4572E")
        self.obj("fruit", lambda pm: (pm.cylinder(0.07, 0.14, 0.06, trs((x, y, z + 0.03)), self.m("glossy", "#F6F1E7"), seg=24),
                                      [pm.sphere(0.045, trs((x + dx, y + dy, z + 0.09)), self.m("glossy", colors[i]), seg=14, rings=7)
                                       for i, (dx, dy) in enumerate(((-0.05, 0.0), (0.05, 0.01), (0.0, 0.05), (0.01, -0.05)))]))

    def bottle(self, x: float, y: float, z: float, color: str) -> None:
        glass = self.m("glossy", color)
        self.obj("bottle", lambda pm: (pm.cylinder(0.04, 0.04, 0.2, trs((x, y, z + 0.1)), glass, seg=16),
                                       pm.cylinder(0.04, 0.015, 0.06, trs((x, y, z + 0.23)), glass, seg=16),
                                       pm.cylinder(0.017, 0.017, 0.03, trs((x, y, z + 0.275)), self.m("plastic", "#222222"), seg=10)))

    def box_prop(self, x: float, y: float, accent: str, s: float = 0.5) -> None:
        card = self.m("cloth", "#C49A6C")
        tape = self.m("plastic", accent)
        self.obj("box", lambda pm: (pm.box((s, s * 0.8, s * 0.7), trs((x, y, s * 0.35)), card, bevel=0.01, segments=2),
                                    pm.box((0.07, s * 0.8 + 0.004, 0.004), trs((x, y, s * 0.7 + 0.001)), tape)))

    def ball(self, x: float, y: float, accent: str) -> None:
        self.obj("ball", lambda pm: pm.sphere(0.16, trs((x, y, 0.16)), self.m("glossy", accent), seg=24, rings=12))

    def prep_table(self, x: float, y: float, w: float = 1.5, d: float = 0.75, h: float = 0.78) -> None:
        """A sturdy table the story's objects stand on, between the characters where the camera sees it."""
        top = self.m("wood", "#B98A55")
        leg = self.m("wood", "#7A5632")
        self.obj("prep_table", lambda pm: (
            pm.box((w, d, 0.06), trs((x, y, h)), top, bevel=0.012, segments=2),
            [pm.box((0.07, 0.07, h), trs((x + sx * (w / 2 - 0.08), y + sy * (d / 2 - 0.08), h / 2)), leg)
             for sx in (1, -1) for sy in (1, -1)],
            pm.box((w - 0.2, d - 0.2, 0.03), trs((x, y, 0.2)), leg)))

    def phone(self, x: float, y: float, z: float) -> None:
        body = self.m("plastic", "#1D1F24")
        screen = self.m("screen", "#8FD0FF")
        self.obj("phone", lambda pm: (pm.box((0.075, 0.012, 0.15), trs((x, y, z + 0.075)), body, bevel=0.01),
                                      pm.box((0.062, 0.004, 0.13), trs((x, y - 0.007, z + 0.075)), screen)))

    def fridge(self, x: float, y: float) -> None:
        body = self.m("glossy", "#E9EDF0")
        line = self.m("plastic", "#9AA1A8")
        steel = self.m("metal", "#B9BEC4")
        self.obj("fridge", lambda pm: (pm.box((0.8, 0.7, 1.86), trs((x, y, 0.93)), body, bevel=0.04, segments=3),
                                       pm.box((0.8, 0.01, 0.015), trs((x, y - 0.355, 1.25)), line),
                                       [pm.box((0.025, 0.035, h), trs((x - 0.3, y - 0.37, z)), steel, bevel=0.008)
                                        for z, h in ((1.55, 0.36), (0.85, 0.5))]))

    def sink(self, x: float, y: float, z: float) -> None:
        steel = self.m("metal", "#A7AFB7")
        self.obj("sink", lambda pm: (pm.box((0.62, 0.42, 0.012), trs((x, y, z + 0.006)), steel, bevel=0.004),
                                     pm.box((0.5, 0.32, 0.01), trs((x, y, z + 0.013)), self.m("metal", "#6F767D")),
                                     pm.cylinder(0.018, 0.018, 0.32, trs((x, y + 0.24, z + 0.16)), steel, seg=10),
                                     pm.cylinder(0.016, 0.016, 0.18, trs((x, y + 0.16, z + 0.31), rot=(90, 0, 0)), steel, seg=10)))


def _brick_windows(style: str, wall: str, lit: bool) -> bpy.types.Material:
    """Building facade: Blender's Brick texture used as a window grid (bricks = panes, mortar = wall)."""
    key = (style, "facade", wall, lit)
    if key in styles._CACHE:
        return styles._CACHE[key]
    mat = bpy.data.materials.new(f"facade_{wall.lstrip('#')}_{int(lit)}")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 2.4          # ~0.4 m panes: reads as windows, not giant tiles
    brick.inputs["Mortar Size"].default_value = 0.2    # wide wall between windows
    brick.inputs["Bias"].default_value = 0.3           # -1 = only Color1, +1 = only Color2: ~a third lit
    brick.inputs["Brick Width"].default_value = 0.8
    brick.inputs["Row Height"].default_value = 1.0
    wall_dark = adjust(wall, light=0.55 if lit else 0.9)
    brick.inputs["Color1"].default_value = hex_to_linear("#FFD98A" if lit else "#B9D3E8")
    brick.inputs["Color2"].default_value = hex_to_linear("#1B2230" if lit else "#8FB0CB")
    brick.inputs["Mortar"].default_value = hex_to_linear(wall_dark)
    mapping = nt.nodes.new("ShaderNodeMapping")  # facades span X/Z; Brick reads X/Y -> rotate 90° about X
    mapping.inputs["Rotation"].default_value = (math.radians(90), 0.0, 0.0)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.6
    if lit:  # only lit panes glow: the glow is the pane colour's brightness, so dark panes and walls stay dark
        lum = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(brick.outputs["Color"], lum.inputs["Color"])
        gate = nt.nodes.new("ShaderNodeMath")
        gate.operation = "GREATER_THAN"
        gate.inputs[1].default_value = 0.35
        inv = nt.nodes.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(brick.outputs["Fac"], inv.inputs[1])
        both = nt.nodes.new("ShaderNodeMath")
        both.operation = "MULTIPLY"
        nt.links.new(lum.outputs["Val"], gate.inputs[0])
        nt.links.new(gate.outputs[0], both.inputs[0])
        nt.links.new(inv.outputs[0], both.inputs[1])
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 3.0
        nt.links.new(both.outputs[0], mul.inputs[0])
        nt.links.new(brick.outputs["Color"], bsdf.inputs["Emission Color"])
        nt.links.new(mul.outputs[0], bsdf.inputs["Emission Strength"])
    styles._CACHE[key] = mat
    return mat


# ── floors, walls, world ────────────────────────────────


def _floor(kit: Kit, color: str, kind: str = "wood", planks: bool = False) -> None:
    if planks:
        mat = bpy.data.materials.new("floor_planks")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        coord = nt.nodes.new("ShaderNodeTexCoord")
        brick = nt.nodes.new("ShaderNodeTexBrick")
        brick.inputs["Scale"].default_value = 1.0
        brick.inputs["Brick Width"].default_value = 1.6
        brick.inputs["Row Height"].default_value = 0.16
        brick.inputs["Mortar Size"].default_value = 0.008
        brick.inputs["Color1"].default_value = hex_to_linear(color)
        brick.inputs["Color2"].default_value = hex_to_linear(adjust(color, light=0.85))
        brick.inputs["Mortar"].default_value = hex_to_linear(adjust(color, light=0.55))
        nt.links.new(coord.outputs["Object"], brick.inputs["Vector"])
        nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.85 if PROFILE == "toon" else 0.45
        if kit.style == "toon":
            mat = kit.m("wood", color)
    else:
        mat = kit.m(kind, color)
    kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), mat))


def _walls(kit: Kit, color: str, trim: str | None = None, y: float = 3.4, material: bpy.types.Material | None = None) -> None:
    wall = material or kit.m("stone", color)
    kit.obj("back_wall", lambda pm: pm.box((22, 0.2, 7), trs((0, y + 0.1, 3.5)), wall))
    kit.obj("side_walls", lambda pm: [pm.box((0.2, 14, 7), trs((sx * 8.5, y - 6, 3.5)), wall) for sx in (1, -1)])
    if trim:
        t = kit.m("wood", trim)
        kit.obj("wainscot", lambda pm: pm.box((22, 0.08, 1.0), trs((0, y - 0.02, 0.5)), t))


def _world(scene: bpy.types.Scene, time_of_day: str, hdri: str | None, interior: bool, style: str, sky_light: float = 1.0) -> None:
    """*sky_light*: how much the sky lights the set (the HDRI's share), a set mood's ``"sky"``."""
    world = bpy.data.worlds.new("forge_world")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    horizon, zenith = SKY[time_of_day]
    if style == "vinyl_toy" and time_of_day in ("morning", "day"):  # a saturated cartoon-blue sky
        horizon, zenith = ("#D4F1FF", "#4DB2FF") if PROFILE == "toon" else ("#BFE6FF", "#2F8BEA")
    # camera rays: stylised gradient sky
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_to_linear(horizon)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_to_linear(zenith)
    nt.links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    sky = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(ramp.outputs["Color"], sky.inputs["Color"])
    sky.inputs["Strength"].default_value = 2.2 if style == "vinyl_toy" and PROFILE == "toon" else 1.0
    if time_of_day == "night":
        stars = nt.nodes.new("ShaderNodeTexVoronoi")
        stars.inputs["Scale"].default_value = 180.0
        thresh = nt.nodes.new("ShaderNodeMath")
        thresh.operation = "LESS_THAN"
        thresh.inputs[1].default_value = 0.035
        add = nt.nodes.new("ShaderNodeMix")
        add.data_type = "RGBA"
        add.blend_type = "ADD"
        nt.links.new(coord.outputs["Generated"], stars.inputs["Vector"])
        nt.links.new(stars.outputs["Distance"], thresh.inputs[0])
        nt.links.new(thresh.outputs[0], add.inputs["Factor"])
        nt.links.new(ramp.outputs["Color"], add.inputs["A"])
        add.inputs["B"].default_value = (0.9, 0.9, 1.0, 1.0)
        nt.links.new(add.outputs["Result"], sky.inputs["Color"])
    # lighting rays: HDRI if we have one, else the sky colour
    light = nt.nodes.new("ShaderNodeBackground")
    strength = {"morning": 0.5, "day": 0.65, "evening": 0.35, "night": 0.05}[time_of_day] * (0.6 if interior else 1.0)
    if style == "toon":
        strength *= 1.4
    elif style == "vinyl_toy":
        strength *= 1.6
    light.inputs["Strength"].default_value = strength * sky_light
    if hdri:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri, check_existing=True)
        nt.links.new(env.outputs["Color"], light.inputs["Color"])
    else:
        light.inputs["Color"].default_value = hex_to_linear(adjust(zenith, light=1.3, sat=0.5))
    path = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(light.outputs["Background"], mix.inputs[1])
    nt.links.new(sky.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def _area(name: str, loc, target, color: str, power: float, size: float, collection) -> bpy.types.Object:
    data = bpy.data.lights.new(name, "AREA")
    data.energy = power
    data.color = hex_to_linear(color)[:3]
    data.size = size
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    direction = Vector(target) - Vector(loc)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    collection.objects.link(obj)
    return obj


def _off_the_ground(lights: list[bpy.types.Object], collection: bpy.types.Collection) -> int:
    """Rims light the actors, not the ground, so the sun's shadows show (``outdoorlight``). Returns how many objects
    the rims now skip (0 when this Blender has no light linking)."""
    if "light_linking" not in bpy.types.Object.bl_rna.properties:
        return 0
    ground = bpy.data.collections.new("rim_ground_shade")
    for o in collection.objects:
        if o.type == "MESH" and max((o.matrix_world @ Vector(c)).z for c in o.bound_box) < GROUND_TOP:
            ground.objects.link(o)
    if not len(ground.objects):
        return 0
    for light in lights:
        light.light_linking.receiver_collection = ground
    for link in ground.collection_objects:
        link.light_linking.link_state = "EXCLUDE"
    return len(ground.objects)


# A room at night is lit by its lamps, not the moon: warm key and fill, the cool night only in the rim (the window),
# and a practical lamp over the story's objects. (A real night film came out dark and blue; the clock was lost.)
NIGHT_INTERIOR = {"key": ("#FFC488", 620), "fill": ("#FFD9AE", 230), "practical": ("#FFB46B", 260)}


def _lights(time_of_day: str, interior: bool, style: str, collection, mood: dict | None = None) -> None:
    """*mood*: a set's own balance (after ``outdoorlight.balance``), ``{"key": 0.6, "fill": 0.4, "rim": 1.4, "sun": 0.5,
    "key_color": "#AFC4FF", "fill_color": ...}``; outdoors also ``sun_elevation``, ``sun_azimuth`` (degrees),
    ``sun_color``, ``sun_soft`` (the sun's angular size, degrees) and ``sky`` (read by ``_world``)."""
    mood = mood or {}
    k = 1.25 if style == "toon" else 1.45 if style == "vinyl_toy" else 1.0  # kids' Shorts are high-key
    kc, kp = KEY[time_of_day]
    fc, fp = FILL[time_of_day]
    rc, rp = RIM[time_of_day]
    if interior and time_of_day == "night":
        (kc, kp), (fc, fp) = NIGHT_INTERIOR["key"], NIGHT_INTERIOR["fill"]
        pc, pp = NIGHT_INTERIOR["practical"]
        _point("practical", (0.0, 1.1, 2.3), pc, pp * k, collection)
    if style == "vinyl_toy":  # a warm sunny key
        kc = adjust(kc, light=1.0, sat=1.2) if kc else kc
        if time_of_day == "night" and not interior:  # storybook night: the sky is dark, the faces are not
            kc, kp, fc, fp = "#CFDAFF", kp * 3.2, "#FFC89A", fp * 4.5
    kc, fc, rc = str(mood.get("key_color", kc)), str(mood.get("fill_color", fc)), str(mood.get("rim_color", rc))
    _area("key", (-3.4, -3.8, 4.4), (0, 0, 1.0), kc, kp * k * float(mood.get("key", 1.0)), 3.0, collection)
    _area("fill", (4.2, -3.2, 2.4), (0, 0, 1.0), fc, fp * k * (1.5 if style == "toon" else 1.0) * float(mood.get("fill", 1.0)), 4.0, collection)
    rims = [_area("rim", (2.2, 3.0, 3.6), (0, 0, 1.2), rc, rp * float(mood.get("rim", 1.0)), 1.6, collection),
            _area("rim2", (-2.6, 2.8, 3.2), (0, 0, 1.2), rc, rp * 0.6 * float(mood.get("rim", 1.0)), 1.4, collection)]
    if not interior:  # indoors it changed the rooms by next to nothing (the key and window lights shape them)
        _off_the_ground(rims, collection)
        strength, elevation, color = SUN[time_of_day]
        sun_up = float(mood.get("sun_elevation", elevation))
        data = bpy.data.lights.new("sun", "SUN")
        data.energy = strength * float(mood.get("sun", 1.0))
        data.color = hex_to_linear(str(mood.get("sun_color", color)))[:3]
        data.angle = math.radians(float(mood.get("sun_soft", 3.0)))
        sun = bpy.data.objects.new("sun", data)
        sun.rotation_euler = (math.radians(90 - sun_up), 0.0, math.radians(float(mood.get("sun_azimuth", -35))))
        collection.objects.link(sun)


def _point(name: str, loc, color: str, power: float, collection) -> None:
    data = bpy.data.lights.new(name, "POINT")
    data.energy = power
    data.color = hex_to_linear(color)[:3]
    data.shadow_soft_size = 0.15
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    collection.objects.link(obj)


# ── templates ───────────────────────────────────────────


def _cafe(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    _floor(kit, "#8B5A3C", planks=True)
    _walls(kit, "#F1E2C4", trim="#6B4226")
    glass = "#FFE9C2" if tod == "evening" else "#CFE8FF" if tod != "night" else "#1C2846"
    kit.window(3.6, 3.32, 1.9, 2.4, 1.6, glass)
    counter = kit.m("wood", "#7A4A2C")
    top = kit.m("stone", "#E8E1D5")
    kit.obj("counter", lambda pm: (pm.box((3.6, 0.7, 1.0), trs((-1.6, 2.4, 0.5)), counter, bevel=0.03),
                                   pm.box((3.75, 0.8, 0.06), trs((-1.6, 2.4, 1.03)), top, bevel=0.01, segments=2)))
    machine = kit.m("metal", "#C9CCD1")
    kit.obj("coffee_machine", lambda pm: (pm.box((0.6, 0.45, 0.55), trs((-2.3, 2.55, 1.34)), machine, bevel=0.04),
                                          pm.box((0.5, 0.05, 0.12), trs((-2.3, 2.3, 1.5)), kit.m("plastic", accent), bevel=0.01, segments=2),
                                          pm.cylinder(0.03, 0.03, 0.1, trs((-2.3, 2.28, 1.17)), kit.m("metal", "#3A3A40"), seg=10)))
    for i in range(4):
        kit.cup(-1.1 + i * 0.18, 2.45, 1.06)
    kit.sign(-1.6, 3.28, 2.5, accent)
    warm = "#FFD08A"
    for x in (-2.0, 0.0, 2.0):
        kit.lamp_pendant(x, 1.6, 2.65, warm)
        _point(f"pendant_{x}", (x, 1.6, 2.45), warm, 60 if tod != "night" else 120, kit.col)
    kit.table(4.1, 2.2, r=0.4)
    kit.chair(4.1, 2.9, 180, accent)
    kit.chair(-4.6, 2.2, 90, accent)
    kit.table(-4.1, 2.5, r=0.4)
    kit.plant(5.0, 2.7, 1.1)
    kit.plant(-5.3, 2.6, 0.9, pot="#E0B04A")
    kit.shelf(1.4, 3.15, 2.3, rng)
    kit.provides |= {"sign", "plant", "shelf"}   # already in the set: a story's "menu" or "plant" is this one


def _office(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    _floor(kit, "#6E7F99", kind="cloth")
    _walls(kit, "#E9EDF2")
    city = "#9CC7EE" if tod in ("day", "morning") else "#F2B680" if tod == "evening" else "#203055"
    kit.window(-2.8, 3.32, 1.8, 3.4, 1.8, city, frame="#D8DCE2")
    kit.window(2.8, 3.32, 1.8, 3.4, 1.8, city, frame="#D8DCE2")
    kit.screen_desk(-2.6, 2.4, "#9FD3FF")
    kit.screen_desk(2.6, 2.4, "#B9F5D0")
    kit.chair(-2.6, 1.8, 0, "#30343C")
    kit.chair(2.6, 1.8, 0, "#30343C")
    board = kit.m("plastic", "#FAFAFA")
    kit.obj("whiteboard", lambda pm: (pm.box((1.6, 0.04, 1.0), trs((0.0, 3.26, 1.7)), board, bevel=0.01, segments=2),
                                      [pm.box((0.9 - i * 0.2, 0.01, 0.03), trs((-0.2 + i * 0.05, 3.23, 1.95 - i * 0.18)),
                                              kit.m("plastic", accent if i == 0 else "#5A6475")) for i in range(4)]))
    kit.plant(4.6, 2.4, 1.2)
    kit.plant(-4.6, 2.4, 1.0, pot="#5A6475")
    panel = kit.m("emit", "#F4F7FF")
    kit.obj("ceiling_lights", lambda pm: [pm.box((1.2, 0.4, 0.03), trs((x, 1.2, 3.6)), panel) for x in (-2.5, 0, 2.5)])
    kit.provides |= {"plant", "desk"}


def _home(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    _floor(kit, "#A9764E", planks=True)
    _walls(kit, "#F4D9C6", trim="#FFFFFF")
    sky = "#CFE8FF" if tod in ("day", "morning") else "#F6B784" if tod == "evening" else "#1A2440"
    kit.window(-3.2, 3.32, 1.8, 1.8, 1.5, sky)
    curtain = kit.m("cloth", accent)
    kit.obj("curtains", lambda pm: [pm.box((0.35, 0.08, 2.0), trs((-3.2 + sx * 1.15, 3.2, 1.75)), curtain, bevel=0.03)
                                    for sx in (1, -1)])
    kit.sofa(1.2, 2.5, adjust(accent, light=0.8, sat=0.7))
    rug = kit.m("cloth", adjust(accent, light=1.25, sat=0.5))
    kit.obj("rug", lambda pm: pm.cylinder(1.9, 1.9, 0.015, trs((0, 0.2, 0.008), scale=(1.3, 1.0, 1.0)), rug, seg=48))
    lamp = kit.m("emit", "#FFE2B0")
    kit.obj("floor_lamp", lambda pm: (pm.cylinder(0.025, 0.025, 1.6, trs((3.2, 2.6, 0.8)), kit.m("metal", "#30302F"), seg=8),
                                      pm.cylinder(0.25, 0.16, 0.32, trs((3.2, 2.6, 1.7)), lamp, seg=24)))
    _point("lamp", (3.2, 2.6, 1.6), "#FFD39A", 80 if tod != "night" else 160, kit.col)
    kit.shelf(-4.4, 3.15, 1.2, rng)
    kit.shelf(-4.4, 3.15, 1.75, rng)
    frame = kit.m("wood", "#3E2C22")
    art = kit.m("plastic", adjust(accent, light=1.1))
    kit.obj("picture", lambda pm: (pm.box((0.9, 0.04, 0.65), trs((1.2, 3.28, 2.1)), frame),
                                   pm.box((0.78, 0.03, 0.53), trs((1.2, 3.25, 2.1)), art)))
    kit.plant(4.6, 2.8, 1.0)
    kit.provides |= {"plant", "sofa", "shelf", "lamp"}


def _tiles(kit: Kit, name: str, color: str, size: float, grout: str) -> bpy.types.Material:
    """Square tiles (Blender's Brick texture with no row offset). The toon look keeps flat colour."""
    if kit.style == "toon":
        return kit.m("stone", color)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (math.radians(90), 0.0, 0.0) if name.startswith("wall") else (0, 0, 0)
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Brick Width"].default_value = size
    brick.inputs["Row Height"].default_value = size
    brick.inputs["Mortar Size"].default_value = 0.006
    color, grout = kit.c(color), kit.c(grout)
    brick.inputs["Color1"].default_value = hex_to_linear(color)
    brick.inputs["Color2"].default_value = hex_to_linear(adjust(color, light=0.93))
    brick.inputs["Mortar"].default_value = hex_to_linear(grout)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.3
    return mat


KITCHEN_WALL = 2.6  # kitchen back wall: worktops end 2 m behind the marks, close enough to cook at


def _kitchen(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    """A home kitchen: cabinets along the back wall, a cooker with a pot on a lit burner (centre, so it shows
    between two actors), sink under a window, fridge at the right edge, wall cabinets, utensils, pendants."""
    floor = _tiles(kit, "floor_tiles", "#CDB89A", 0.5, "#A89478")
    kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), floor))
    _walls(kit, "#FBF1E1", y=KITCHEN_WALL)
    splash = _tiles(kit, "wall_tiles", "#F3F7F6", 0.15, "#C9D2D0")
    kit.obj("backsplash", lambda pm: pm.box((8.1, 0.03, 0.72), trs((-0.9, KITCHEN_WALL - 0.015, 1.28)), splash))
    cab, top = "#7FA8A0", "#C89B6D"
    y = KITCHEN_WALL - 0.31  # cabinets stand against the back wall
    kit.cabinet(-4.9, -0.45, y, cab, top)
    kit.cabinet(0.45, 3.1, y, cab, top)
    kit.stove(0.0, y, lit=True)
    kit.pot(-0.2, y - 0.14, 0.93)
    kit.pan(0.2, y + 0.14, 0.93)
    steel = kit.m("metal", "#C7CCD2")
    kit.obj("range_hood", lambda pm: (pm.box((0.95, 0.5, 0.14), trs((0.0, KITCHEN_WALL - 0.25, 2.02)), steel, bevel=0.02, segments=2),
                                      pm.box((0.36, 0.3, 1.2), trs((0.0, KITCHEN_WALL - 0.15, 2.69)), steel, bevel=0.01, segments=2)))
    sky = "#CFE8FF" if tod in ("day", "morning") else "#F6B784" if tod == "evening" else "#1A2440"
    kit.window(-2.45, KITCHEN_WALL - 0.08, 1.95, 1.3, 0.95, sky)
    kit.sink(-2.45, y - 0.02, 0.9)
    kit.wall_cabinets(-4.9, -3.3, KITCHEN_WALL - 0.18, 2.05, cab)
    kit.wall_cabinets(-1.6, -0.6, KITCHEN_WALL - 0.18, 2.05, cab)
    kit.wall_cabinets(0.6, 3.1, KITCHEN_WALL - 0.18, 2.05, cab)
    kit.fridge(3.55, KITCHEN_WALL - 0.38)
    # utensil rail between worktop and wall cabinets, with a ladle and a spatula
    kit.obj("utensil_rail", lambda pm: (pm.cylinder(0.01, 0.01, 0.9, trs((1.8, KITCHEN_WALL - 0.06, 1.52), rot=(0, 90, 0)), steel, seg=8),
                                        pm.cylinder(0.008, 0.008, 0.3, trs((1.55, KITCHEN_WALL - 0.07, 1.36)), steel, seg=8),
                                        pm.sphere(0.04, trs((1.55, KITCHEN_WALL - 0.09, 1.2), scale=(1, 1, 0.5)), steel, seg=12, rings=6),
                                        pm.cylinder(0.008, 0.008, 0.26, trs((1.85, KITCHEN_WALL - 0.07, 1.38)), kit.m("wood", "#8A5A3A"), seg=8),
                                        pm.box((0.08, 0.01, 0.1), trs((1.85, KITCHEN_WALL - 0.07, 1.22)), kit.m("plastic", "#2C2E33"))))
    board = kit.m("wood", "#B98A55")
    kit.obj("cutting_board", lambda pm: (pm.box((0.44, 0.28, 0.025), trs((2.35, y - 0.11, 0.913)), board, bevel=0.008),
                                         pm.sphere(0.04, trs((2.25, y - 0.11, 0.96)), kit.m("glossy", "#D7263D"), seg=12, rings=6),
                                         pm.cylinder(0.018, 0.008, 0.16, trs((2.45, y - 0.13, 0.94), rot=(90, 0, 70)),
                                                     kit.m("glossy", "#F08A24"), seg=10)))
    for i, c in enumerate(("#B5462F", "#E8B53C", "#5E8C3A")):
        kit.bottle(-4.45 + i * 0.13, y + 0.09, 0.9, c)
    warm = "#FFD08A"
    for x in (-1.6, 1.6):
        kit.lamp_pendant(x, 1.2, 2.7, warm)
        _point(f"pendant_{x}", (x, 1.2, 2.5), warm, 70 if tod != "night" else 130, kit.col)
    _point("burner_glow", (-0.2, y - 0.3, 1.05), "#FF7A3D", 12, kit.col)
    kit.plant(-5.4, KITCHEN_WALL - 0.6, 1.0)
    # worktop spots for story props: not in the sink, on the cutting board or among the bottles; centre first,
    # where the camera always sees them
    taken = ((-2.45, 0.5), (2.35, 0.35), (-4.3, 0.35))
    kit.surfaces[:] = sorted((s for s in kit.surfaces if all(abs(s[0] - ox) > r for ox, r in taken)),
                             key=lambda s: abs(s[0]))
    kit.provides |= {"stove", "pot", "pan", "sink", "fridge"}


def _street(kit: Kit, tod: str, accent: str, rng: random.Random, tall: bool = False) -> None:
    lit = tod in ("evening", "night")
    dim = {"night": 0.38, "evening": 0.8}.get(tod, 1.0)  # paving darkens with the light, not just the sky
    walk = adjust("#B9B6B0", light=dim)
    kit.obj("sidewalk", lambda pm: pm.box((60, 6, 0.12), trs((0, -1.5, -0.06)), kit.m("stone", walk)))
    kit.obj("road", lambda pm: (pm.box((60, 5, 0.1), trs((0, 4.0, -0.1)), kit.m("stone", adjust("#3A3C40", light=dim))),
                                [pm.box((1.4, 0.15, 0.01), trs((x, 4.0, -0.045)), kit.m("plastic", "#F2F0E6"))
                                 for x in range(-14, 15, 3)]))
    kit.obj("curb", lambda pm: pm.box((60, 0.25, 0.18), trs((0, 1.5, -0.03)), kit.m("stone", adjust("#8F8C86", light=dim))))
    kit.obj("far_walk", lambda pm: pm.box((60, 3, 0.12), trs((0, 8.0, -0.06)), kit.m("stone", adjust("#A8A49C", light=dim))))
    palette = ["#D98E73", "#E6C27A", "#9DB4C0", "#C97B84", "#A3B18A", "#E0A96D"]
    x = -16.0
    while x < 16:
        w = 3.2 + rng.random() * 2.5
        h = (6 + rng.random() * 9) * (2.2 if tall else 1.0)
        kit.building(x + w / 2, 11.0 + rng.random() * 1.5, w, 4.0, h, palette[rng.randrange(len(palette))], lit)
        x += w + 0.25
    if tall:  # distant skyline
        for i in range(14):
            h = 25 + rng.random() * 40
            kit.building(-40 + i * 6.5, 40 + rng.random() * 10, 5.5, 5.0, h, "#7C8BA6", lit)
    for sx in (1, -1):
        kit.street_lamp(sx * 3.4, 2.35, lit)
        if lit:
            _point(f"street_{sx}", (sx * 3.4 - 0.42, 2.35, 3.35), "#FFD9A0", 400, kit.col)
    kit.tree(-5.6, 0.8, 0.8)
    kit.tree(6.0, 0.6, 0.85)
    kit.car(4.6, 3.3, accent)
    kit.car(-7.5, 4.8, "#5B7DB1")


def _park(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    grass = _grass(kit)
    kit.obj("ground", lambda pm: pm.box((80, 80, 0.1), trs((0, 0, -0.05)), grass))
    toy = kit.style == "vinyl_toy" and PROFILE == "toon"
    if not toy:
        kit.obj("path", lambda pm: pm.box((60, 2.6, 0.02), trs((0, -0.3, 0.0)), kit.m("stone", "#D8C9A6")))
    for x, y, s in ((-4.5, 3.5, 1.2), (4.8, 4.2, 1.35), (-8.5, 7.0, 1.6), (0.8, 9.5, 1.8), (9.0, 8.5, 1.5),
                    (-13, 12, 2.0), (13, 13, 2.1)):
        kit.tree(x, y, s)
    bush = kit.m("foliage", "#447F3B")
    for x in (-6.2, -3.0, 2.6, 6.4, 8.0):  # one object per bush: a single mesh's box would cover the whole row
        r, y = 0.5 + rng.random() * 0.3, 2.2 + rng.random()
        kit.obj("bush", lambda pm, x=x, r=r, y=y: pm.sphere(r, trs((x, y, 0.3)), bush, seg=16, rings=8))
    kit.bench(3.3, 1.6)
    kit.street_lamp(-3.6, 2.4, tod in ("evening", "night"))
    hills = kit.m("foliage", "#6FA36A")
    kit.obj("hills", lambda pm: [pm.sphere(1.0, trs((x, 45, -6), scale=(28, 10, 14)), hills, seg=24, rings=12)
                                 for x in (-30, 10, 45)])
    if toy:
        kit.playground()
        kit.clouds(rng)
        kit.flower_bed(rng)
    flower_cols = ("#F25F5C", "#FFE066", "#F7A1C4", "#FFFFFF")
    kit.obj("flowers", lambda pm: [pm.sphere(0.06, trs((rng.uniform(-8, 8), rng.uniform(1.5, 4.5), 0.08)),
                                             kit.m("plastic", flower_cols[i % 4]), seg=8, rings=4) for i in range(60)])


def _grass(kit: Kit) -> bpy.types.Material:
    if kit.style == "toon":
        return kit.m("foliage", "#6DB85F")
    mat = bpy.data.materials.new("grass")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = hex_to_linear(kit.c("#4F9A45"))
    ramp.color_ramp.elements[1].color = hex_to_linear(kit.c("#7DBA5C"))
    fac = noise.outputs["Fac"]
    if kit.style == "vinyl_toy" and PROFILE == "toon":  # patches in metres, like a mown lawn, not a flat sheet
        coords = nt.nodes.new("ShaderNodeTexCoord").outputs["Object"]
        fine = nt.nodes.new("ShaderNodeTexNoise")
        fine.inputs["Scale"].default_value = 7.0
        nt.links.new(coords, noise.inputs["Vector"])
        nt.links.new(coords, fine.inputs["Vector"])
        noise.inputs["Scale"].default_value = 0.8
        weak = nt.nodes.new("ShaderNodeMath")
        weak.operation = "MULTIPLY"
        weak.inputs[1].default_value = 0.4
        nt.links.new(fine.outputs["Fac"], weak.inputs[0])
        both = nt.nodes.new("ShaderNodeMath")
        both.operation = "ADD"
        nt.links.new(noise.outputs["Fac"], both.inputs[0])
        nt.links.new(weak.outputs[0], both.inputs[1])
        fac = both.outputs[0]
        ramp.color_ramp.elements[0].position = 0.5
        ramp.color_ramp.elements[1].position = 0.86
    nt.links.new(fac, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.85
    return mat


def _space(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    deck = kit.m("metal", "#4B5566")
    glow = kit.m("emit", accent)
    kit.obj("deck", lambda pm: (pm.cylinder(6.5, 6.5, 0.2, trs((0, 1.0, -0.1)), deck, seg=64),
                                pm.torus(6.5, 0.04, trs((0, 1.0, 0.0)), glow, seg=96, ring=8),
                                [pm.box((12.5, 0.03, 0.005), trs((0, 1.0 + y, 0.002)), glow) for y in (-2.5, 0.0, 2.5)]))
    console = kit.m("plastic", "#2A3140")
    kit.obj("consoles", lambda pm: [(pm.box((1.4, 0.6, 0.9), trs((x, 3.6, 0.45), rot=(0, 0, rz)), console, bevel=0.05),
                                     pm.box((1.2, 0.02, 0.4), trs((x, 3.28, 0.95), rot=(-30, 0, rz)), kit.m("screen", "#7FD6FF")))
                                    for x, rz in ((-2.4, 12), (0, 0), (2.4, -12))])
    planet = kit.m("screen", "#B8693A")  # nothing lights a planet in space: it glows on its own
    kit.obj("planet", lambda pm: (pm.sphere(9.0, trs((14, 60, 10)), planet, seg=48, rings=24),
                                  pm.torus(14.0, 0.5, trs((14, 60, 10), rot=(70, 10, 0), scale=(1, 1, 0.08)),
                                           kit.m("screen", "#C9A57E"), seg=96, ring=6)))
    moon = kit.m("screen", "#9EA3B0")
    kit.obj("moon", lambda pm: pm.sphere(2.5, trs((-18, 70, 18)), moon, seg=32, rings=16))
    _point("deck_glow", (0, 1.0, 0.4), accent, 150, kit.col)


def _lab(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    tiles = bpy.data.materials.new("lab_tiles")
    tiles.use_nodes = True
    nt = tiles.node_tree
    chk = nt.nodes.new("ShaderNodeTexChecker")
    chk.inputs["Scale"].default_value = 18.0
    chk.inputs["Color1"].default_value = hex_to_linear("#EEF2F5")
    chk.inputs["Color2"].default_value = hex_to_linear("#D5DEE6")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["Object"], chk.inputs["Vector"])
    nt.links.new(chk.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.3
    floor = tiles if kit.style != "toon" else kit.m("stone", "#E6ECF0")
    kit.obj("floor", lambda pm: pm.box((60, 60, 0.1), trs((0, 0, -0.05)), floor))
    _walls(kit, "#DDE8EE")
    bench = kit.m("plastic", "#F8FAFB")
    top = kit.m("stone", "#2E3B44")
    for x in (-2.6, 2.6):
        kit.obj("lab_bench", lambda pm, x=x: (pm.box((1.8, 0.7, 0.85), trs((x, 2.3, 0.425)), bench, bevel=0.02),
                                              pm.box((1.9, 0.78, 0.05), trs((x, 2.3, 0.875)), top)))
    for i, liquid in enumerate(("#4FE3C1", "#FF6B9A", "#FFD24F", "#7AA8FF", "#4FE3C1", "#FF6B9A")):
        kit.flask(-3.3 + (i % 3) * 0.35 + (5.2 if i >= 3 else 0), 2.3, 0.9, liquid)
    kit.obj("monitors", lambda pm: [pm.box((1.1, 0.04, 0.65), trs((x, 3.27, 2.0)), kit.m("screen", "#8EE6FF"))
                                    for x in (-1.5, 1.5)])
    panel = kit.m("emit", "#F4FAFF")
    kit.obj("ceiling_lights", lambda pm: [pm.box((1.6, 0.4, 0.03), trs((x, 1.0, 3.6)), panel) for x in (-2.2, 2.2)])
    kit.plant(4.8, 2.6, 0.9, pot="#E0E6EA")


def _generic(kit: Kit, tod: str, accent: str, rng: random.Random) -> None:
    """A studio cyclorama: floor curving seamlessly into the back wall, tinted by the brand accent."""
    tint = adjust(accent, light=1.35, sat=0.45)
    mat = kit.m("stone", tint)

    def build(pm):
        pm.box((40, 8, 0.1), trs((0, -1.0, -0.05)), mat)
        r = 3.0
        for i in range(12):
            a0, a1 = math.pi / 2 * i / 12, math.pi / 2 * (i + 1) / 12
            y = 3.0 + r * math.sin((a0 + a1) / 2)
            z = r - r * math.cos((a0 + a1) / 2)
            pm.box((40, r * (a1 - a0) * 1.02, 0.1), trs((0, y, z), rot=(math.degrees((a0 + a1) / 2), 0, 0)), mat)
        pm.box((40, 0.1, 10), trs((0, 3.0 + r, r + 5)), mat)
    kit.obj("cyclorama", build)


TEMPLATES = {"cafe": _cafe, "office": _office, "home": _home, "kitchen": _kitchen, "street": _street,
             "city": lambda k, t, a, r: _street(k, t, a, r, tall=True), "park": _park, "space": _space,
             "lab": _lab, "generic": _generic}

# Floor spots for story props, tried in order; a spot already covered by the template's dressing is skipped.
# Nothing may stand in the entrance corridor: characters walk in from either side along a diagonal that ends on their
# mark (y runs from about 1.0 at the frame edge to 0), so side dressing keeps to y >= 2.0 (tests/integration:
# test_a_character_can_walk_in_from_either_side_without_touching_the_set).
SLOTS = [(-3.4, 2.3), (3.4, 2.3), (-4.9, 2.1), (4.9, 2.1), (0.0, 2.9), (-1.6, 2.9), (-3.6, 3.0), (3.6, 3.0),
         (-5.6, 2.4), (5.6, 2.4),
         # later spots (tried last, so earlier placements never move): between the side dressing and the back
         (-2.2, 2.4), (2.2, 2.4), (1.6, 2.9), (-2.4, 3.6), (2.4, 3.6), (-1.4, 3.9), (1.4, 3.9)]
# Footprint radius of each floor kind (m) and where it really stands relative to its slot.
FOOTPRINT = {"car": 1.15, "sofa": 1.15, "bench": 0.85, "desk": 0.75, "tree": 0.4, "fridge": 0.55, "stove": 0.55}
OFFSET = {"car": lambda x, y: (x * 1.4, y + 2.4), "desk": lambda x, y: (x, y + 0.3), "sofa": lambda x, y: (x, y + 0.4),
          "shelf": lambda x, y: (x, y + 0.4), "tree": lambda x, y: (x, y + 1.0), "sign": lambda x, y: (x, y + 0.3)}


def _footprints(kit: Kit) -> list[tuple[float, float, float, float]]:
    """Floor rectangles (x0, y0, x1, y1) of everything standing on the floor (rugs, pendants and wall art excluded)."""
    rects = []
    for o in kit.objects:
        if o.name.split(".")[0] in STRUCTURAL + GROUND_COVER:
            continue
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        z0, z1 = min(p.z for p in pts), max(p.z for p in pts)
        if z1 < 0.05 or z0 > 1.2:
            continue
        rects.append((min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts)))
    return rects


def _clear(x: float, y: float, r: float, rects) -> bool:
    for x0, y0, x1, y1 in rects:
        dx = max(x0 - x, 0.0, x - x1)
        dy = max(y0 - y, 0.0, y - y1)
        if dx * dx + dy * dy < r * r:
            return False
    return True


def _tabletop(kit: Kit, kind: str, x: float, y: float, z: float, accent: str) -> None:
    if kind == "cup":
        kit.cup(x, y, z)
    elif kind == "bowl":
        kit.bowl(x, y, z)
    elif kind == "plate":
        kit.plate(x, y, z)
    elif kind == "utensil":
        kit.utensil(x, y, z)
    elif kind == "pan":
        kit.pan(x - 0.1, y, z)
    elif kind == "pot":
        kit.pot(x, y, z)
    elif kind == "cake":
        kit.cake(x, y, z, accent)
    elif kind == "cookie":
        kit.cookie(x, y, z)
    elif kind == "bread":
        kit.bread(x, y, z)
    elif kind == "fruit":
        kit.fruit(x, y, z)
    elif kind == "bottle":
        kit.bottle(x, y, z, accent)
    elif kind == "flask":
        kit.flask(x, y, z, accent)


def _floor_prop(kit: Kit, kind: str, x: float, y: float, accent: str, rng: random.Random) -> None:
    if kind == "plant":
        kit.plant(x, y)
    elif kind == "table":
        kit.table(x, y, r=0.38)
    elif kind == "chair":
        kit.chair(x, y, 180 if x > 0 else 0, accent)
    elif kind == "lamp":
        kit.street_lamp(x, y, True)
    elif kind == "desk":
        kit.screen_desk(x, y, "#9FD3FF")
    elif kind == "sofa":
        kit.sofa(x, y, accent)
    elif kind == "shelf":
        kit.shelf(x, y, 1.0, rng)
    elif kind == "tree":
        kit.tree(x, y, 0.8)
    elif kind == "bench":
        kit.bench(x, y)
    elif kind == "sign":
        kit.sign(x, y, 1.2, accent)
    elif kind == "car":
        kit.car(x, y, accent)
    elif kind == "box":
        kit.box_prop(x, y, accent)
    elif kind == "ball":
        kit.ball(x, y, accent)
    elif kind == "fridge":
        kit.fridge(x, y)
    elif kind == "stove":
        kit.stove(x, y, lit=False)
    elif kind == "sink":
        kit.cabinet(x - 0.4, x + 0.4, y, "#D8D2C4", "#E8E1D5")
        kit.surfaces.pop()
        kit.sink(x, y - 0.02, 0.9)


def build_held(kit: Kit, kind: str) -> bpy.types.Object | None:
    """An in-hand prop of *kind*, built at the origin (the caller parents it to a hand bone)."""
    builders = {
        "utensil": lambda: kit.utensil(0, 0, 0), "bowl": lambda: kit.bowl(0, 0, 0), "plate": lambda: kit.plate(0, 0, 0),
        "cup": lambda: kit.cup(0, 0, 0), "cake": lambda: kit.cake(0, 0, 0, "#FF6B9D"), "bread": lambda: kit.bread(0, 0, 0),
        "cookie": lambda: kit.cookie(0, 0, 0),
        "fruit": lambda: kit.fruit(0, 0, 0), "bottle": lambda: kit.bottle(0, 0, 0, "#E8B53C"),
        "box": lambda: kit.box_prop(0, 0, "#FFD166", 0.3), "ball": lambda: kit.ball(0, 0, "#FF6B6B"),
        "phone": lambda: kit.phone(0, 0, 0),
    }
    build = builders.get(kind)
    if build is None:
        return None
    before = len(kit.objects)
    build()
    return kit.objects[-1] if len(kit.objects) > before else None


TABLE_MAX_H = 0.6   # a model this small (height, and footprint side below) stands on a table, not the floor
TABLE_MAX_SIDE = 0.75
HERO_MIN_SIDE = 0.3  # story objects smaller than this are scaled up to it (an apple at true size is a few pixels)
HERO_MAX_GAIN = 2.2


def _model_size(model: dict) -> tuple[float, float, float]:
    w, d, h = (list(model.get("dims_m") or []) + [0.3, 0.3, 0.3])[:3]
    return float(w), float(d), float(h)


def _on_table(model: dict) -> bool:
    w, d, h = _model_size(model)
    return h <= TABLE_MAX_H and max(w, d) <= TABLE_MAX_SIDE


def _xy_box(o: bpy.types.Object) -> tuple[float, float, float, float]:
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts)


def _one_variant(meshes: list[bpy.types.Object]) -> list[bpy.types.Object]:
    """Library files often hold several variants of the object side by side (clean and worn). Group the parts whose
    floor boxes touch; when the groups are copies of one another (same size), keep the one nearest the origin and
    delete the rest. A chess set (pieces stand on the board) or a tea set (cups differ from the pot) is untouched."""
    boxes = {o.name: _xy_box(o) for o in meshes}
    parent = {o.name: o.name for o in meshes}

    def root(n: str) -> str:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    eps = 0.01
    for i, a in enumerate(meshes):
        for b in meshes[i + 1:]:
            p, q = boxes[a.name], boxes[b.name]
            if p[0] <= q[2] + eps and q[0] <= p[2] + eps and p[1] <= q[3] + eps and q[1] <= p[3] + eps:
                parent[root(a.name)] = root(b.name)
    groups: dict[str, list[bpy.types.Object]] = {}
    for o in meshes:
        groups.setdefault(root(o.name), []).append(o)
    if len(groups) < 2:
        return meshes

    def extent(g):
        bs = [boxes[o.name] for o in g]
        x0, y0, x1, y1 = min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)
        return x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2

    sized = sorted(groups.values(), key=lambda g: -(extent(g)[0] * extent(g)[1]))
    w0, d0, _, _ = extent(sized[0])
    copies = [g for g in sized if abs(extent(g)[0] - w0) <= 0.15 * w0 + 0.01 and abs(extent(g)[1] - d0) <= 0.15 * d0 + 0.01]
    if len(copies) < 2:
        return meshes
    keep = min(copies, key=lambda g: extent(g)[2] ** 2 + extent(g)[3] ** 2)
    drop = [o for g in copies if g is not keep for o in g]
    kept = [o for o in meshes if all(o is not d for d in drop)]
    for o in drop:
        bpy.data.objects.remove(o, do_unlink=True)
    return kept


def _import_model(kit: Kit, name: str, model: dict, loc: tuple[float, float, float]) -> bpy.types.Object | None:
    """A CC0 glTF from the object library, grounded with its footprint centred on *loc* (bottom at loc's z).

    Its meshes join ``kit.objects``, so footprints, collision boxes and toon outlines treat it like any built prop."""
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=model["gltf"])
    except Exception as exc:  # a broken file must not break the set
        print(f"[forge] model {name!r} failed to import: {exc}")
        return None
    new = [o for o in bpy.data.objects if o not in before]
    if not new:
        return None
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        kit.col.objects.link(o)
    root = bpy.data.objects.new(f"model_{name}", None)
    kit.col.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    meshes = _one_variant([o for o in new if o.type == "MESH"])
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    if not pts:
        return None
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    side = max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z) or 1.0
    gain = 1.0
    w, d, h = _model_size(model)
    real = max(w, d, h)
    if real and not 0.5 < side / real < 2.0:  # units disagree with the publisher's size: trust the published one
        gain = real / side
    if real and real < HERO_MIN_SIDE:
        gain *= min(HERO_MAX_GAIN, HERO_MIN_SIDE / real)
    root.scale = (gain, gain, gain)
    centre = (lo + hi) / 2
    root.location = (loc[0] - centre.x * gain, loc[1] - centre.y * gain, loc[2] - lo.z * gain)
    bpy.context.view_layer.update()
    for o in meshes:
        o.name = f"prop_{name}"[:60]
        kit.objects.append(o)
    return root


HELD_SIDE = (0.3, 0.55)  # a carried story object keeps its real size within this range (m): a duck, a ukulele


def holdable(model: dict) -> bool:
    """Small enough to carry in one hand: the same objects that stand on a table (not the treasure chest itself)."""
    return _on_table(model)


def build_held_model(kit: Kit, name: str, model: dict) -> bpy.types.Object | None:
    """A story object from the library, centred on the origin at hand size (the caller parents it to a hand bone)."""
    root = _import_model(kit, f"held_{name}", model, (0.0, 0.0, 0.0))
    if root is None:
        return None
    meshes = [o for o in root.children_recursive if o.type == "MESH"]
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    side = max(hi - lo) or 1.0
    real = max(_model_size(model))
    k = min(HELD_SIDE[1], max(HELD_SIDE[0], real)) / side
    centre = (lo + hi) / 2
    root.scale = tuple(v * k for v in root.scale)
    root.location = tuple((root.location[i] - centre[i]) * k for i in range(3))
    for o in meshes:  # carried, not standing in the set: no footprint
        if o in kit.objects:
            kit.objects.remove(o)
    return root


def _hero_table(kit: Kit, props: list[str], models: dict | None = None) -> None:
    """When the story's objects include anything that stands on a table, put a prep table between the characters
    (behind the acting area) and let the first objects land on it, where the camera sees them."""
    models = models or {}
    small = any(p in models and _on_table(models[p]) and classify(p) not in kit.provides for p in props)
    if not small and not any(classify(p) in TABLETOP and classify(p) not in kit.provides for p in props):
        return
    if not _clear(0.0, 1.45, 0.4, _footprints(kit)):
        return
    kit.prep_table(0.0, 1.45)
    kit.hero_table = True
    kit.surfaces[:0] = [(-0.5, 1.45, 0.81), (0.0, 1.45, 0.81), (0.5, 1.45, 0.81), (-0.25, 1.3, 0.81), (0.25, 1.3, 0.81)]


def _place_model(kit: Kit, raw: str, model: dict) -> bool:
    """A library model on the hero table / a worktop when it is small, else on a free floor spot."""
    if _on_table(model):
        if kit.surfaces:
            x, y, z = kit.surfaces.pop(0)
            return _import_model(kit, raw, model, (x, y, z)) is not None
        rects = _footprints(kit)
        spot = next(((x, y) for x, y in SLOTS if _clear(x, y, 0.5, rects)), None)
        if spot is None:
            return False
        kit.table(spot[0], spot[1], r=0.38)
        return _import_model(kit, raw, model, (spot[0], spot[1], 0.775)) is not None
    w, d, _h = _model_size(model)
    r = max(w, d) / 2 + 0.1
    rects = _footprints(kit)
    behind_table = kit.hero_table  # the centre slots stand right behind it: an object there would be hidden
    spot = next(((x, y) for x, y in SLOTS
                 if not (behind_table and abs(x) < 1.3) and _clear(x, y + r * 0.5, r, rects)), None)
    if spot is None:
        return False
    return _import_model(kit, raw, model, (spot[0], spot[1] + r * 0.5, 0.0)) is not None


HERO_SPOT = (0.0, 0.75)  # between the characters' marks, behind their line: the camera frames it with them
HERO_MAX_H = 1.0         # low enough never to hide a face; narrow enough to leave both walk-in paths free
HERO_MAX_SIDE = 1.3


def _hero_object(kit: Kit, props: list[str], models: dict) -> str | None:
    """The story's first object, when it is a floor-standing library model (a treasure chest, a guitar case, a
    barrel), stands at the centre of the shot instead of with the set dressing: it is what the story is about."""
    if not props or props[0] not in models:
        return None
    raw = props[0]
    kind = classify(raw)
    if (kind is not None and kind in kit.provides) or _on_table(models[raw]):
        return None
    w, d, h = _model_size(models[raw])
    if h > HERO_MAX_H or max(w, d) > HERO_MAX_SIDE:
        return None
    if not _clear(HERO_SPOT[0], HERO_SPOT[1], max(w, d) / 2, _footprints(kit)):
        return None
    return raw if _import_model(kit, raw, models[raw], (HERO_SPOT[0], HERO_SPOT[1], 0.0)) is not None else None


def _feature_props(kit: Kit, props: list[str], accent: str, rng: random.Random,
                   models: dict | None = None) -> tuple[list[str], list[str]]:
    """Place the storyboard's props. Returns (placed, unmapped): ``unmapped`` lists every prop that is NOT on
    screen — no builder for it, or no free spot left — so the pipeline can tell the user.

    *models* maps a prop to an installed CC0 model (``{"gltf": path, "dims_m": [w, d, h]}``, found by the object
    library for whatever the story names); it wins over the built-in builders, which remain the offline fallback."""
    placed, unmapped = [], []
    models = models or {}
    hero = _hero_object(kit, props, models)
    if hero:
        placed.append(hero)
    _hero_table(kit, [p for p in props[:8] if p != hero], models)
    for raw in props[:8]:
        if raw == hero:
            continue
        kind = classify(raw)
        if kind is not None and kind in kit.provides:  # the set already shows one (the kitchen's pot is the soup pot)
            placed.append(raw)
            continue
        if raw in models and _place_model(kit, raw, models[raw]):
            placed.append(raw)
            continue
        if kind is None:
            unmapped.append(raw)
            continue
        if kind in TABLETOP and kit.surfaces:
            x, y, z = kit.surfaces.pop(0)
            _tabletop(kit, kind, x, y, z, accent)
            placed.append(raw)
            continue
        rects = _footprints(kit)
        r = FOOTPRINT.get(kind, 0.5)
        spot = next(((x, y) for x, y in SLOTS
                     if _clear(*OFFSET.get(kind, lambda a, b: (a, b))(x, y), r, rects)), None)
        if spot is None:
            unmapped.append(raw)
            continue
        x, y = OFFSET.get(kind, lambda a, b: (a, b))(*spot)
        if kind in TABLETOP:
            kit.table(x, y, r=0.38)
            _tabletop(kit, kind, x, y, 0.775, accent)
        else:
            _floor_prop(kit, kind, x, y, accent, rng)
        placed.append(raw)
    return placed, unmapped


# The shell of a set — never an obstacle a character can walk into (and never outlined as a prop).
# Scattered low cover (one mesh spread over the lawn): props may stand among it, so it claims no floor space.
# Grass tufts are the same: one mesh over metres of lawn, measured as one 6 m block the check said everyone walked through
# it (E5's garden in the test reel, 2026-11-24).
GROUND_COVER = ("flowers", "tufts")
STRUCTURAL = ("floor", "ground", "stands", "spectator", "flowers", "tufts", "clouds", "sign", "shape_box", "back_wall", "side_walls", "backsplash", "road", "sidewalk", "far_walk", "hills", "cyclorama", "path")


def _obstacles(kit: Kit, obstacles: list[dict]) -> None:
    """Director-placed blockers: plain boxes at exact spots (IR props with a transform)."""
    wood = kit.m("wood", "#8A6D4B")
    for o in obstacles:
        x, y, z = o["loc"]
        w, d, h = o["size"]
        kit.obj(o["name"], lambda pm, x=x, y=y, z=z, w=w, d=d, h=h: pm.box((w, d, h), trs((x, y, z + h / 2)), wood,
                                                                             bevel=min(0.03, w / 6, d / 6, h / 6)))


def set_layout(env: dict, collection: bpy.types.Collection) -> dict:
    """The dressing of a set as world-space boxes, for the previs collision report (no lights, no world, no render).

    Built by the very same template and feature-prop code a render uses, so the footprints cannot drift from
    what is actually on screen. Returns ``{"objects": [{"name", "min", "max"}], "props_unmapped": [...]}``."""
    template = env.get("template") if env.get("template") in TEMPLATES else "generic"
    tod = env.get("time_of_day") if env.get("time_of_day") in SKY else "day"
    accent = env.get("accent") or "#FFD166"
    rng = random.Random(f"{template}:{env.get('id', '')}")
    kit = Kit("pixar_like", collection)
    if env.get("set"):
        from forge_blender_runtime import compose

        compose.build_set(kit, env["set"], tod, accent, rng)
    else:
        TEMPLATES[template](kit, tod, accent, rng)
    _placed, unmapped = _feature_props(kit, list(env.get("props") or []), accent, rng, env.get("model_paths"))
    _obstacles(kit, list(env.get("obstacles") or []))
    from forge_blender_runtime.footprint import bands_of

    depsgraph = bpy.context.evaluated_depsgraph_get()
    boxes = []
    for o in kit.objects:
        if o.name.split(".")[0] in STRUCTURAL:
            continue
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        box = {"name": o.name.split(".")[0],
               "min": [round(min(p[i] for p in pts), 4) for i in range(3)],
               "max": [round(max(p[i] for p in pts), 4) for i in range(3)]}
        tris = _world_triangles(o, depsgraph)
        if tris:  # the mesh's own outline, band by band (forge_blender_runtime/footprint.py); the box stays for the animatic
            box["bands"] = bands_of(tris)
        boxes.append(box)
    return {"template": template, "objects": boxes, "props_unmapped": unmapped}


def _world_triangles(o: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> list[tuple[tuple[float, float, float], ...]]:
    """Every triangle of an object's evaluated mesh (modifiers applied), in world space; none for a non-mesh."""
    if o.type != "MESH":
        return []
    ev = o.evaluated_get(depsgraph)
    mesh = ev.to_mesh()
    try:
        mesh.calc_loop_triangles()
        m = o.matrix_world
        verts = [tuple(m @ v.co) for v in mesh.vertices]
        return [tuple(verts[i] for i in t.vertices) for t in mesh.loop_triangles]
    finally:
        ev.to_mesh_clear()


def build_environment(scene: bpy.types.Scene, env: dict, style: str, collection: bpy.types.Collection,
                      hdri: str | None = None) -> dict:
    template = env.get("template") if env.get("template") in TEMPLATES else "generic"
    tod = env.get("time_of_day") if env.get("time_of_day") in SKY else "day"
    accent = env.get("accent") or "#FFD166"
    rng = random.Random(f"{template}:{env.get('id', '')}")
    kit = Kit(style, collection)
    composed = env.get("set")
    if composed:
        from forge_blender_runtime import compose

        compose.build_set(kit, composed, tod, accent, rng)
        template = "custom"
    else:
        TEMPLATES[template](kit, tod, accent, rng)
    placed, unmapped = _feature_props(kit, list(env.get("props") or []), accent, rng, env.get("model_paths"))
    _obstacles(kit, list(env.get("obstacles") or []))
    interior = bool(composed.get("walls")) if composed else template in INTERIOR
    mood = balance(str(tod), interior, style, (composed or {}).get("mood") if isinstance(composed, dict) else None)
    _world(scene, tod, hdri, interior, style, float(mood.get("sky", 1.0)))
    _lights(tod, interior, style, collection, mood)
    if composed and interior:
        from forge_blender_runtime import roomlight

        roomlight.apply(scene, composed, str(tod), collection)
    if style == "toon":
        for o in kit.objects:
            if o.name.split(".")[0] not in STRUCTURAL:
                styles.add_outline(o, 0.018)
    return {"template": template, "time_of_day": tod, "props_placed": placed, "props_unmapped": unmapped,
            "objects": len(kit.objects), "interior": interior}
