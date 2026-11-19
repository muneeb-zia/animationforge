"""Paint the toy characters' face atlases in code (Pillow): our own drawing, so there is no asset licence to track.

One atlas per layer (``forge_blender_runtime.toonface``). A cell is one complete drawing on a transparent background,
in face coordinates: u runs left to right on the picture, v top to bottom, the eyes on v = 0.44, the mouth on v = 0.73.
Cells are painted at four times their size and scaled down, then the colour under transparent pixels is filled in, so a
Blender texture lookup never blends a dark fringe into the skin.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from forge_blender_runtime.toonface import (
    ATLAS_DIR,
    ATLAS_VERSION,
    BROWS,
    CELL_PX,
    DECALS,
    EXPRESSIONS,
    EXTRAS,
    EYES,
    GRID,
    LAYERS,
    MOUTHS,
)

SS = 4
SIZE = CELL_PX * SS
INK = (43, 28, 24, 255)
WHITE = (255, 255, 255, 255)
SCLERA = (255, 253, 248, 255)
IRIS = (38, 26, 30, 255)
MOUTH_DARK = (112, 24, 44, 255)
TONGUE = (240, 104, 118, 255)
TEETH = (255, 252, 245, 255)
BLUSH = (255, 96, 110, 118)
WATER = (120, 200, 255, 255)
WATER_LIGHT = (205, 240, 255, 255)
ANGER = (230, 46, 46, 255)
EYE_L, EYE_R, EYE_V = 0.31, 0.69, 0.44   # L = the left of the picture
MOUTH_V = 0.735


class Cell:
    def __init__(self) -> None:
        self.img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    @staticmethod
    def p(u: float, v: float) -> tuple[float, float]:
        return u * SIZE, v * SIZE

    def oval(self, u: float, v: float, ru: float, rv: float, fill, rot: float = 0.0) -> None:
        if abs(rot) < 1e-3:
            self.d.ellipse([*self.p(u - ru, v - rv), *self.p(u + ru, v + rv)], fill=fill)
            return
        self.poly([(u + ru * math.cos(a) * math.cos(rot) - rv * math.sin(a) * math.sin(rot),
                    v + ru * math.cos(a) * math.sin(rot) + rv * math.sin(a) * math.cos(rot))
                   for a in np.linspace(0, 2 * math.pi, 80, endpoint=False)], fill)

    def poly(self, pts: Sequence[tuple[float, float]], fill) -> None:
        self.d.polygon([self.p(u, v) for u, v in pts], fill=fill)

    def stroke(self, pts: Sequence[tuple[float, float]], width: float, fill=INK) -> None:
        w = int(width * SIZE)
        scr = [self.p(u, v) for u, v in pts]
        self.d.line(scr, fill=fill, width=w, joint="curve")
        for x, y in scr:
            self.d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=fill)

    def arc(self, u: float, v: float, ru: float, rv: float, a0: float, a1: float, width: float, fill=INK) -> None:
        """An arc from angle a0 to a1 (degrees, 0 = right, 90 = down the picture)."""
        self.stroke([(u + ru * math.cos(math.radians(a)), v + rv * math.sin(math.radians(a)))
                     for a in np.linspace(a0, a1, 40)], width, fill)

    def clear_above(self, u0: float, v0: float, u1: float, v1: float, u: float, v: float, ru: float, rv: float) -> None:
        """Erase what lies above the line (u0, v0)-(u1, v1) within one eye's box: a lid cutting into the eye."""
        if u0 > u1:  # always left to right, or the box crosses itself
            u0, v0, u1, v1 = u1, v1, u0, v0
        box = [(u - ru - 0.03, v - rv - 0.03), (u + ru + 0.03, v - rv - 0.03), (u1, v1), (u0, v0)]
        mask = Image.new("L", self.img.size, 0)
        ImageDraw.Draw(mask).polygon([self.p(a, b) for a, b in box], fill=255)
        empty = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        self.img.paste(empty, (0, 0), mask)

    def finish(self) -> Image.Image:
        return self.img


# ── eyes ────────────────────────────────────────────────


def _eye(c: Cell, u: float, v: float = EYE_V, *, ru: float = 0.135, rv: float = 0.165, du: float = 0.0, dv: float = 0.0,
         iris: float = 0.82, glint: bool = True) -> None:
    """A big white eye with a large dark iris and two glints: the iris fills most of it, which is what reads as cute."""
    c.oval(u, v, ru + 0.012, rv + 0.012, INK)
    c.oval(u, v, ru, rv, SCLERA)
    ir, iv = ru * iris, rv * iris
    iu, ivv = u + du * ru, v + dv * rv
    c.oval(iu, ivv, ir, iv, IRIS)
    if glint:
        c.oval(iu - ir * 0.32, ivv - iv * 0.40, ir * 0.36, iv * 0.36, WHITE)
        c.oval(iu + ir * 0.34, ivv + iv * 0.38, ir * 0.17, iv * 0.17, WHITE)


def _pair(c: Cell, **kw) -> None:
    _eye(c, EYE_L, **kw)
    _eye(c, EYE_R, **kw)


def _heart(c: Cell, u: float, v: float, s: float, fill) -> None:
    pts = []
    for a in np.linspace(0, 2 * math.pi, 90):
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts.append((u + x / 16 * s, v - y / 16 * s))
    c.poly(pts, fill)


def _star(c: Cell, u: float, v: float, r: float, fill, points: int = 5, inner: float = 0.45, rot: float = -90) -> None:
    pts = []
    for i in range(points * 2):
        a = math.radians(rot + i * 180 / points)
        k = r if i % 2 == 0 else r * inner
        pts.append((u + k * math.cos(a), v + k * math.sin(a)))
    c.poly(pts, fill)


def eyes_cell(name: str) -> Image.Image:
    c = Cell()
    if name == "open":
        _pair(c)
    elif name == "look_left":
        _pair(c, du=-0.17)
    elif name == "look_right":
        _pair(c, du=0.17)
    elif name == "look_up":
        _pair(c, dv=-0.17)
    elif name == "look_down":
        _pair(c, dv=0.17)
    elif name == "big":
        _pair(c, ru=0.155, rv=0.188, iris=0.86)
        for u in (EYE_L, EYE_R):
            c.oval(u + 0.05, EYE_V - 0.08, 0.018, 0.018, WHITE)
    elif name == "wide":  # shock: a big white eye, a tiny pupil
        _pair(c, ru=0.155, rv=0.188, iris=0.32, glint=False)
    elif name == "happy":  # arcs like upside-down smiles
        for u in (EYE_L, EYE_R):
            c.arc(u, EYE_V + 0.03, 0.105, 0.105, 195, 345, 0.032)
    elif name == "closed":
        for u in (EYE_L, EYE_R):
            c.stroke([(u - 0.1, EYE_V), (u + 0.1, EYE_V)], 0.03)
    elif name == "content":
        for u in (EYE_L, EYE_R):
            c.arc(u, EYE_V - 0.03, 0.1, 0.075, 15, 165, 0.03)
    elif name == "blink":  # the lid on its way down: never a dark oval, which reads as sunglasses for two frames
        for u in (EYE_L, EYE_R):
            c.arc(u, EYE_V - 0.02, 0.105, 0.05, 15, 165, 0.034)
    elif name == "half":
        _pair(c)
        for u in (EYE_L, EYE_R):
            c.clear_above(u - 0.15, EYE_V - 0.015, u + 0.15, EYE_V - 0.015, u, EYE_V, 0.13, 0.16)
            c.stroke([(u - 0.13, EYE_V - 0.015), (u + 0.13, EYE_V - 0.015)], 0.028)
    elif name == "squint":
        for u, s in ((EYE_L, 1), (EYE_R, -1)):
            c.stroke([(u - s * 0.09, EYE_V - 0.075), (u + s * 0.08, EYE_V), (u - s * 0.09, EYE_V + 0.075)], 0.032)
    elif name == "wink":
        _eye(c, EYE_L)
        c.arc(EYE_R, EYE_V + 0.03, 0.105, 0.105, 195, 345, 0.032)
    elif name == "sad":
        _pair(c, dv=0.12)
        for u, s in ((EYE_L, 1), (EYE_R, -1)):
            c.clear_above(u - 0.15 * s, EYE_V - 0.03, u + 0.15 * s, EYE_V - 0.12, u, EYE_V, 0.13, 0.16)
            c.stroke([(u - 0.125 * s, EYE_V - 0.04), (u + 0.1 * s, EYE_V - 0.12)], 0.026)
    elif name == "teary":
        _pair(c, ru=0.14, rv=0.172, iris=0.86, dv=0.06)
        for u in (EYE_L, EYE_R):  # water pooling along the lower lid
            c.oval(u, EYE_V + 0.1, 0.098, 0.04, WATER)
            c.oval(u - 0.03, EYE_V + 0.09, 0.03, 0.012, WATER_LIGHT)
    elif name == "angry":
        _pair(c, dv=0.1, iris=0.75)
        for u, s in ((EYE_L, 1), (EYE_R, -1)):
            c.clear_above(u - 0.15 * s, EYE_V - 0.12, u + 0.15 * s, EYE_V - 0.015, u, EYE_V, 0.13, 0.16)
            c.stroke([(u - 0.125 * s, EYE_V - 0.105), (u + 0.12 * s, EYE_V - 0.02)], 0.03)
    elif name == "determined":
        _pair(c, dv=0.06, iris=0.82)
        for u, s in ((EYE_L, 1), (EYE_R, -1)):
            c.clear_above(u - 0.15 * s, EYE_V - 0.08, u + 0.15 * s, EYE_V - 0.045, u, EYE_V, 0.13, 0.16)
            c.stroke([(u - 0.125 * s, EYE_V - 0.078), (u + 0.12 * s, EYE_V - 0.05)], 0.028)
    elif name == "sneaky":
        _pair(c, du=0.2)
        for u in (EYE_L, EYE_R):
            c.clear_above(u - 0.15, EYE_V - 0.03, u + 0.15, EYE_V - 0.03, u, EYE_V, 0.13, 0.16)
            c.stroke([(u - 0.13, EYE_V - 0.03), (u + 0.13, EYE_V - 0.03)], 0.028)
    elif name == "heart":
        for u in (EYE_L, EYE_R):
            _heart(c, u, EYE_V, 0.135, (255, 54, 96, 255))
            c.oval(u - 0.05, EYE_V - 0.045, 0.024, 0.018, WHITE)
    elif name == "star":
        for u in (EYE_L, EYE_R):
            _star(c, u, EYE_V, 0.16, (255, 196, 30, 255), inner=0.5)
            c.oval(u - 0.03, EYE_V - 0.035, 0.02, 0.02, WHITE)
    elif name == "dizzy":
        for u in (EYE_L, EYE_R):
            pts = [(u + (0.012 + 0.0032 * a) * math.cos(math.radians(a * 12)),
                    EYE_V + (0.012 + 0.0032 * a) * math.sin(math.radians(a * 12))) for a in range(0, 34)]
            c.stroke(pts, 0.022)
    elif name == "cross":
        for u in (EYE_L, EYE_R):
            c.stroke([(u - 0.085, EYE_V - 0.085), (u + 0.085, EYE_V + 0.085)], 0.034)
            c.stroke([(u + 0.085, EYE_V - 0.085), (u - 0.085, EYE_V + 0.085)], 0.034)
    return c.finish()


# ── brows (the ink colour is replaced by the character's brow colour in the shader) ──


def brows_cell(name: str) -> Image.Image:
    c = Cell()
    v = 0.235
    for u, s in ((EYE_L, 1), (EYE_R, -1)):  # s = 1: the left of the picture, whose inner end points right
        inner, outer = u + s * 0.095, u - s * 0.095
        if name == "neutral":
            c.stroke([(outer, v + 0.008), (u, v - 0.012), (inner, v + 0.008)], 0.034)
        elif name == "soft":
            c.stroke([(outer, v + 0.016), (u, v - 0.012), (inner, v + 0.012)], 0.028)
        elif name == "up":
            c.stroke([(outer, v - 0.018), (u, v - 0.044), (inner, v - 0.022)], 0.034)
        elif name == "high":
            c.stroke([(outer, v - 0.048), (u, v - 0.082), (inner, v - 0.052)], 0.036)
        elif name == "sad":
            c.stroke([(outer, v + 0.052), (u, v + 0.012), (inner, v - 0.036)], 0.034)
        elif name == "angry":
            c.stroke([(outer, v - 0.042), (u, v + 0.012), (inner, v + 0.066)], 0.042)
        elif name == "worried":
            c.stroke([(outer, v + 0.028), (u, v - 0.024), (inner, v - 0.05)], 0.032)
        elif name == "skeptical":
            if s == 1:
                c.stroke([(outer, v - 0.05), (u, v - 0.078), (inner, v - 0.052)], 0.034)
            else:
                c.stroke([(outer, v + 0.024), (u, v + 0.03), (inner, v + 0.044)], 0.036)
        elif name == "flat":
            c.stroke([(outer, v + 0.022), (inner, v + 0.022)], 0.034)
    return c.finish()


# ── mouths ──────────────────────────────────────────────


def _open_mouth(c: Cell, u: float, v: float, ru: float, rv: float, *, teeth: bool = True, tongue: bool = True,
                top_flat: bool = False) -> None:
    """A filled mouth with teeth along the top and a tongue at the bottom, clipped to the mouth's own shape."""
    layer = Cell()
    if top_flat:  # a D on its side: the big laugh
        pts = [(u - ru, v - rv * 0.6), (u + ru, v - rv * 0.6)]
        pts += [(u + ru * math.cos(a), v - rv * 0.6 + rv * 1.6 * math.sin(a)) for a in np.linspace(0, math.pi, 50)]
        layer.poly(pts, MOUTH_DARK)
    else:
        layer.oval(u, v, ru, rv, MOUTH_DARK)
    mask = layer.img.getchannel("A")
    if tongue:
        layer.oval(u, v + rv * 0.72, ru * 0.62, rv * 0.48, TONGUE)
    if teeth:
        top = v - rv * (0.62 if top_flat else 1.0)
        layer.d.rectangle([*Cell.p(u - ru, top - 0.02), *Cell.p(u + ru, top + rv * 0.34)], fill=TEETH)
    layer.img.putalpha(mask)
    outline = mask.filter(ImageFilter.MaxFilter(int(0.016 * SIZE) | 1))
    c.img.paste(Image.new("RGBA", c.img.size, INK), (0, 0), outline)
    c.img.alpha_composite(layer.img)


def mouth_cell(name: str) -> Image.Image:
    c = Cell()
    u, v = 0.5, MOUTH_V
    if name == "v_a":
        c.stroke([(u - 0.075, v), (u + 0.075, v)], 0.028)
    elif name == "v_b":
        _open_mouth(c, u, v, 0.1, 0.04, tongue=False)
    elif name == "v_c":
        _open_mouth(c, u, v, 0.1, 0.07)
    elif name == "v_d":
        _open_mouth(c, u, v + 0.012, 0.115, 0.105)
    elif name == "v_e":
        _open_mouth(c, u, v, 0.078, 0.075, teeth=False)
    elif name == "v_f":
        _open_mouth(c, u, v, 0.044, 0.05, teeth=False, tongue=False)
    elif name == "v_g":
        _open_mouth(c, u, v, 0.09, 0.03, tongue=False)
    elif name == "v_h":
        _open_mouth(c, u, v, 0.095, 0.07, teeth=False)
    elif name == "v_x":
        c.arc(u, v - 0.055, 0.082, 0.062, 28, 152, 0.026)
    elif name == "smile":
        c.arc(u, v - 0.09, 0.135, 0.1, 22, 158, 0.03)
    elif name == "smile_soft":
        c.arc(u, v - 0.055, 0.082, 0.062, 28, 152, 0.026)
    elif name == "big_smile":
        _open_mouth(c, u, v - 0.012, 0.145, 0.09, top_flat=True)
    elif name == "grin":
        layer = Cell()  # a crescent of teeth: a box of teeth under wide eyes reads as a grimace
        w, top = 0.15, v - 0.042
        pts = [(u + w * math.cos(a), top + 0.098 * math.sin(a)) for a in np.linspace(0, math.pi, 50)]
        pts += [(u - w + 2 * w * i / 20, top + 0.014 * math.sin(math.pi * i / 20)) for i in range(21)]
        layer.poly(pts, TEETH)
        outline = layer.img.getchannel("A").filter(ImageFilter.MaxFilter(int(0.016 * SIZE) | 1))
        c.img.paste(Image.new("RGBA", c.img.size, INK), (0, 0), outline)
        c.img.alpha_composite(layer.img)
    elif name == "laugh":
        _open_mouth(c, u, v - 0.015, 0.175, 0.125, top_flat=True)
    elif name == "smirk":
        c.stroke([(u - 0.08, v + 0.015), (u + 0.01, v + 0.018), (u + 0.09, v - 0.022), (u + 0.115, v - 0.05)], 0.028)
    elif name == "o_small":
        _open_mouth(c, u, v + 0.005, 0.042, 0.05, teeth=False, tongue=False)
    elif name == "o_big":
        _open_mouth(c, u, v + 0.012, 0.085, 0.105, teeth=False)
    elif name == "frown":
        c.arc(u, v + 0.07, 0.11, 0.08, 205, 335, 0.03)
    elif name == "pout":
        c.arc(u, v + 0.035, 0.05, 0.036, 200, 340, 0.028)
    elif name == "wobble":
        c.stroke([(u - 0.11 + 0.22 * i / 24, v + 0.02 * math.sin(i * 0.8)) for i in range(25)], 0.024)
    elif name == "open_sad":
        _open_mouth(c, u, v + 0.012, 0.105, 0.065, teeth=False)
    elif name == "wail":
        _open_mouth(c, u, v + 0.012, 0.14, 0.118)
    elif name == "gritted":
        layer_w, layer_h = 0.135, 0.052
        c.d.rounded_rectangle([*Cell.p(u - layer_w, v - layer_h), *Cell.p(u + layer_w, v + layer_h)],
                              radius=int(0.026 * SIZE), fill=TEETH, outline=INK, width=int(0.016 * SIZE))
        for du in (-0.09, -0.045, 0.0, 0.045, 0.09):
            c.stroke([(u + du, v - layer_h + 0.01), (u + du, v + layer_h - 0.01)], 0.008, (165, 160, 156, 255))
        c.stroke([(u - layer_w + 0.012, v), (u + layer_w - 0.012, v)], 0.008, (165, 160, 156, 255))
    elif name == "tongue_out":
        c.oval(u, v + 0.05, 0.05, 0.062, TONGUE)
        c.stroke([(u, v + 0.015), (u, v + 0.08)], 0.008, (205, 72, 90, 255))
        c.arc(u, v + 0.05, 0.11, 0.07, 205, 335, 0.028)
    elif name == "flat":
        c.stroke([(u - 0.09, v), (u + 0.09, v)], 0.028)
    elif name == "chew":  # cheeks full: a small squashed mouth off centre
        c.arc(u + 0.05, v - 0.03, 0.07, 0.05, 25, 155, 0.028)
        c.arc(u - 0.1, v + 0.002, 0.03, 0.03, 80, 280, 0.018)
    elif name == "yum":
        c.arc(u, v - 0.06, 0.115, 0.08, 22, 158, 0.03)
        c.oval(u + 0.058, v + 0.022, 0.044, 0.036, TONGUE)
    return c.finish()


# ── extras ──────────────────────────────────────────────


def _drop(c: Cell, u: float, v: float, s: float) -> None:
    c.oval(u, v + s * 0.35, s * 0.62, s * 0.62, WATER)
    c.poly([(u, v - s), (u - s * 0.55, v + s * 0.16), (u + s * 0.55, v + s * 0.16)], WATER)
    c.oval(u - s * 0.18, v + s * 0.32, s * 0.16, s * 0.2, WATER_LIGHT)


def extras_cell(name: str) -> Image.Image:
    c = Cell()
    if name in ("blush", "blush_big"):
        big = name == "blush_big"
        for u in (0.185, 0.815):
            c.oval(u, 0.635, 0.098 if big else 0.08, 0.05 if big else 0.04, BLUSH)
        if big:
            for u in (0.185, 0.815):
                for du in (-0.04, 0.0, 0.04):
                    c.stroke([(u + du + 0.012, 0.615), (u + du - 0.012, 0.655)], 0.01, (222, 62, 80, 200))
    elif name == "sweat":
        _drop(c, 0.86, 0.2, 0.05)
    elif name == "sweat_big":
        _drop(c, 0.86, 0.17, 0.066)
        _drop(c, 0.14, 0.25, 0.042)
    elif name == "tears":
        for u in (EYE_L + 0.03, EYE_R - 0.03):
            _drop(c, u, 0.64, 0.04)
    elif name == "streams":
        for u in (EYE_L, EYE_R):
            c.poly([(u - 0.05, 0.56), (u + 0.05, 0.56), (u + 0.07, 0.98), (u - 0.07, 0.98)], WATER)
            c.stroke([(u - 0.02, 0.58), (u - 0.03, 0.96)], 0.012, WATER_LIGHT)
    elif name == "anger":  # the classic cross-shaped vein mark
        for rot in (0, 90, 180, 270):
            a = math.radians(rot)
            cx, cy = 0.845, 0.145
            ca, sa = math.cos(a), math.sin(a)

            def tr(x: float, y: float, cx=cx, cy=cy, ca=ca, sa=sa) -> tuple[float, float]:
                return cx + x * ca - y * sa, cy + x * sa + y * ca

            c.stroke([tr(0.02, -0.075), tr(0.02, -0.02), tr(0.075, -0.02)], 0.024, ANGER)
    elif name == "sparkle":
        _star(c, 0.13, 0.22, 0.062, (255, 214, 60, 255), points=4, inner=0.28)
        _star(c, 0.87, 0.3, 0.046, (255, 214, 60, 255), points=4, inner=0.28)
        _star(c, 0.82, 0.13, 0.028, (255, 240, 170, 255), points=4, inner=0.28)
    elif name == "gloom":
        for u in np.linspace(0.27, 0.73, 6):
            c.stroke([(float(u), 0.02), (float(u), 0.13)], 0.018, (92, 80, 150, 225))
    elif name == "shine":
        c.oval(0.2, 0.62, 0.04, 0.022, (255, 255, 255, 140))
        c.oval(0.8, 0.62, 0.04, 0.022, (255, 255, 255, 140))
    return c.finish()


# ── decals: what belongs to the character ──────────────


def _lashes(c: Cell) -> None:
    for u, s in ((EYE_L, -1), (EYE_R, 1)):  # outward of each eye
        for du, dv, tip_u, tip_v in ((0.1, -0.1, 0.15, -0.14), (0.125, -0.06, 0.18, -0.08)):
            c.stroke([(u + s * du, EYE_V + dv), (u + s * tip_u, EYE_V + tip_v)], 0.018)


def _freckles(c: Cell) -> None:
    for u in (0.185, 0.815):
        for du, dv in ((-0.034, -0.005), (0.0, 0.022), (0.034, -0.005)):
            c.oval(u + du, 0.62 + dv, 0.009, 0.009, (176, 104, 72, 215))


def _wrinkles(c: Cell) -> None:
    line = (140, 96, 76, 150)
    c.stroke([(0.34, 0.075), (0.66, 0.075)], 0.011, line)
    c.stroke([(0.39, 0.115), (0.61, 0.115)], 0.011, line)
    for u, s in ((0.13, -1), (0.87, 1)):
        c.stroke([(u, 0.43), (u + s * 0.045, 0.40)], 0.01, line)
        c.stroke([(u, 0.455), (u + s * 0.05, 0.46)], 0.01, line)
    for u, s in ((0.34, -1), (0.66, 1)):
        c.arc(u + s * 0.01, 0.67, 0.035, 0.05, -60 if s == 1 else 120, 60 if s == 1 else 240, 0.01, line)


def decal_cell(name: str) -> Image.Image:
    c = Cell()
    if name in ("lashes", "lashes_freckles", "lashes_wrinkles"):
        _lashes(c)
    if name in ("freckles", "lashes_freckles"):
        _freckles(c)
    if name in ("wrinkles", "lashes_wrinkles"):
        _wrinkles(c)
    if name == "muzzle":  # a pup's pale muzzle, under the mouth layer
        c.oval(0.5, 0.74, 0.27, 0.205, (255, 246, 230, 255))
    if name == "stubble":
        c.oval(0.5, 0.84, 0.38, 0.165, (70, 54, 54, 62))
    return c.finish()


PAINTERS: dict[str, Callable[[str], Image.Image]] = {"eyes": eyes_cell, "brows": brows_cell, "mouth": mouth_cell,
                                                     "extras": extras_cell, "decal": decal_cell}


def _defringe(img: Image.Image) -> Image.Image:
    """Scale premultiplied (no dark halo), then give transparent pixels the colour of what they border."""
    a = np.asarray(img, dtype=np.float32) / 255.0
    alpha = a[..., 3:4]
    small = Image.fromarray((np.concatenate([a[..., :3] * alpha, alpha], axis=-1) * 255).astype(np.uint8), "RGBA")
    small = small.resize((CELL_PX, CELL_PX), Image.LANCZOS)
    b = np.asarray(small, dtype=np.float32) / 255.0
    al = b[..., 3:4]
    rgb = np.where(al > 1e-3, b[..., :3] / np.maximum(al, 1e-3), 0.0)
    out = np.concatenate([np.clip(rgb, 0, 1), al], axis=-1)
    filled = (al[..., 0] > 0.01)
    for _ in range(6):  # grow the colour outwards, under the transparent pixels
        grown = out[..., :3].copy()
        weight = filled.astype(np.float32)
        acc = np.zeros_like(grown)
        cnt = np.zeros(filled.shape, dtype=np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            acc += np.roll(np.roll(out[..., :3] * weight[..., None], dy, 0), dx, 1)
            cnt += np.roll(np.roll(weight, dy, 0), dx, 1)
        new = (~filled) & (cnt > 0)
        grown[new] = acc[new] / cnt[new][..., None]
        out[..., :3] = grown
        filled = filled | new
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def build_atlas(layer: str) -> Image.Image:
    cols, rows = GRID[layer]
    names = LAYERS[layer]
    if len(names) > cols * rows:
        raise ValueError(f"{layer}: {len(names)} cells do not fit {cols}x{rows}")
    sheet = Image.new("RGBA", (cols * CELL_PX, rows * CELL_PX), (0, 0, 0, 0))
    for i, name in enumerate(names):
        sheet.paste(_defringe(PAINTERS[layer](name)), ((i % cols) * CELL_PX, (i // cols) * CELL_PX))
    return sheet


def atlas_dir(library: Path) -> Path:
    return Path(library) / ATLAS_DIR / f"v{ATLAS_VERSION}"


def ensure_atlases(library: Path) -> Path:
    """The painted atlases of this version, painted now if they are not there yet (they are a pure function of code)."""
    out = atlas_dir(library)
    if all((out / f"{layer}.png").is_file() for layer in LAYERS):
        return out
    out.mkdir(parents=True, exist_ok=True)
    for layer in LAYERS:
        tmp = out / f"{layer}.tmp.png"
        build_atlas(layer).save(tmp)
        tmp.replace(out / f"{layer}.png")
    return out


__all__ = ["BROWS", "DECALS", "EXPRESSIONS", "EXTRAS", "EYES", "MOUTHS", "atlas_dir", "build_atlas", "ensure_atlases"]
