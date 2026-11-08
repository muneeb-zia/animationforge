"""Procedural character art.

Characters are drawn from a locked ``identity`` (kind, colours, accessories, skin,
hair) so the same character looks identical in every shot — consistency by
construction.  All geometry is in "design units" where a character stands ~340
units tall; ``u`` converts design units to pixels.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any

from PIL import ImageDraw

SKIN_TONES = ["#F5CBA7", "#E0A97C", "#C68642", "#8D5524", "#FDDDC3"]
HAIR_COLORS = ["#2B1B12", "#5B3A29", "#B5651D", "#1C1C1C", "#D9A441"]


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def shade(rgb: tuple[int, int, int], f: float) -> tuple[int, int, int]:
    """f<1 darkens, f>1 lightens toward white."""
    if f <= 1:
        return tuple(int(c * f) for c in rgb)  # type: ignore[return-value]
    k = f - 1
    return tuple(int(c + (255 - c) * k) for c in rgb)  # type: ignore[return-value]


def _hue_shift(h: str, degrees: float) -> str:
    import colorsys

    r, g, b = (c / 255 for c in hex_rgb(h))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    r2, g2, b2 = colorsys.hls_to_rgb((hue + degrees / 360) % 1.0, light, max(sat, 0.35) if sat > 0.05 else sat)
    return "#{:02X}{:02X}{:02X}".format(round(r2 * 255), round(g2 * 255), round(b2 * 255))


def luminance(h: str) -> float:
    r, g, b = hex_rgb(h)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def ensure_readable(primary: str, secondary: str, accent: str, kind: str) -> tuple[str, str, str]:
    """Guarantee usable contrast so faces/details never vanish (LLM palettes can be muddy)."""
    # secondary must differ from primary
    if abs(luminance(secondary) - luminance(primary)) < 0.15:
        secondary = _to_hex(shade(hex_rgb(secondary), 0.45 if luminance(primary) > 0.4 else 1.9))
    # accent drives robot eyes/mouth on a dark screen and highlights elsewhere: must be bright & distinct
    need_bright = kind == "robot"
    if (need_bright and luminance(accent) < 0.55) or abs(luminance(accent) - luminance(primary)) < 0.12:
        accent = "#FFD166" if luminance(primary) < 0.7 else "#2B2D42"
        if need_bright and luminance(accent) < 0.55:
            accent = "#FFD166"
    return primary, secondary, accent


@dataclass
class Identity:
    """Locked, serialisable look of one character (written to identity.json)."""

    id: str
    name: str
    kind: str
    primary: str
    secondary: str
    accent: str
    skin: str
    hair: str
    hair_style: int
    accessories: list[str] = field(default_factory=list)
    seed: int = 0
    age: str = "adult"        # child | teen | adult | elder (services.story.people)
    build: str = "average"    # slim | average | heavy
    gender: str = "neutral"   # male | female | neutral
    design: dict[str, Any] = field(default_factory=dict)  # toy characters (forge_blender_runtime.toonplan)

    def to_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        if not d["design"]:  # absent when unused: older identities and their render cache keys stay as they were
            d.pop("design")
        return d


def make_identity(char: dict[str, Any], variant: int = 0) -> Identity:
    """Build the locked identity for a storyboard character.

    ``variant`` 0 is the LLM-specified design; 1 and 2 are alternate concepts the
    user can pick from (rotated palette / different hair & accessory flavour).
    """
    digest = int(hashlib.sha256(char["id"].encode()).hexdigest(), 16)
    c = char.get("colors", {})
    primary, secondary, accent = (
        c.get("primary", "#FF7A00"),
        c.get("secondary", "#2B2D42"),
        c.get("accent", "#FFD166"),
    )
    if variant in (1, 2):  # alternate concepts: hue-shifted siblings of the brief's colour
        primary = _hue_shift(primary, 38 if variant == 1 else -52)
        accent = _hue_shift(accent, 38 if variant == 1 else -52)
    primary, secondary, accent = ensure_readable(primary, secondary, accent, char.get("kind", "human"))
    acc = [a.lower() for a in char.get("accessories", [])]
    from services.story.people import body_plan

    plan = body_plan(char)
    age, gender = plan["age"], plan["gender"]
    hair = HAIR_COLORS[(digest >> 7 + variant) % len(HAIR_COLORS)]
    styles = HAIR_BY[(gender if gender in ("male", "female") else "neutral", age)]
    hair_style = styles[((digest >> 11) + variant) % len(styles)]
    if age == "elder":
        hair = GREY_HAIR[(digest >> 5 + variant) % len(GREY_HAIR)]
        if gender == "female" and not any("glass" in a for a in acc):
            acc.append("glasses")
    if gender == "male" and age in ("adult", "elder") and (plan["beard"] or plan["scruffy"]) \
            and not any("beard" in a for a in acc):
        acc.append("beard")
    if plan["scruffy"] and not any("coat" in a for a in acc):
        acc.append("coat")
    return Identity(
        id=char["id"],
        name=char.get("name", char["id"]),
        kind=char.get("kind", "human"),
        primary=primary,
        secondary=secondary,
        accent=accent,
        skin=SKIN_TONES[(digest >> 3) % len(SKIN_TONES)],
        hair=hair,
        hair_style=hair_style,
        accessories=acc[:6],
        seed=digest % 10_000,
        age=age,
        build=plan["build"],
        gender=gender,
        design=dict(char.get("design") or {}),
    )


GREY_HAIR = ["#D8D8D4", "#BFC2C6", "#ECEAE4", "#A9ADB2"]
# 3D hair styles (forge_blender_runtime.characters): 0 side volume, 1 top bun, 2 swept fringe, 3 long, 4 bob,
# 5 balding. The 2D renderer draws 0-2 and treats the rest as plain short hair.
HAIR_BY = {
    ("female", "child"): (3, 4), ("female", "teen"): (3, 4), ("female", "adult"): (3, 4, 1), ("female", "elder"): (1, 4),
    ("male", "child"): (2, 0), ("male", "teen"): (2, 0), ("male", "adult"): (0, 2), ("male", "elder"): (5, 0),
    ("neutral", "child"): (2, 0), ("neutral", "teen"): (2, 0, 4), ("neutral", "adult"): (0, 1, 2),
    ("neutral", "elder"): (5, 1),
}


@dataclass
class Pose:
    x: float = 0.0  # pixel x of the feet centre
    ground: float = 0.0  # pixel y of the ground
    lift: float = 0.0  # design units above ground (jumps)
    bob: float = 0.0  # design units, breathing
    squash: float = 1.0
    arm_l: float = 12.0  # degrees from hanging-down, positive = away from body
    arm_r: float = 12.0
    step: float = 0.0  # -1..1 walking phase
    mouth: float = 0.0  # 0..1 open amount
    blink: bool = False
    emotion: str = "neutral"
    look: float = 0.0  # -1..1 pupil direction
    tilt: float = 0.0  # head tilt, design units horizontal shift
    flip: bool = False  # face left


def _has(identity: Identity, *words: str) -> bool:
    return any(w in a for a in identity.accessories for w in words)


def draw_shadow(draw: ImageDraw.ImageDraw, pose: Pose, u: float) -> None:
    """Soft contact shadow; draw onto an RGBA overlay before the characters."""
    w = 72 * (1 - min(pose.lift, 120) / 260)
    draw.ellipse([pose.x - w * u, pose.ground - 10 * u, pose.x + w * u, pose.ground + 10 * u],
                 fill=(0, 0, 0, 70))


def draw_character(draw: ImageDraw.ImageDraw, ident: Identity, pose: Pose, u: float) -> None:
    """Draw *ident* at *pose*.  u = pixels per design unit."""
    pri, sec, acc = hex_rgb(ident.primary), hex_rgb(ident.secondary), hex_rgb(ident.accent)
    flip = -1 if pose.flip else 1
    sq = pose.squash

    def X(v: float) -> float:
        return pose.x + flip * v * u

    def Y(v: float) -> float:
        """design y (negative up from feet) -> pixel."""
        return pose.ground - pose.lift * u + v * u * sq

    def ell(cx: float, cy: float, rx: float, ry: float, fill: Any, outline: Any = None, w: int = 0):
        draw.ellipse([X(cx) - rx * u, Y(cy) - ry * u * sq, X(cx) + rx * u, Y(cy) + ry * u * sq],
                     fill=fill, outline=outline, width=w)

    def rr(cx: float, cy: float, w: float, h: float, r: float, fill: Any, outline: Any = None, ow: int = 0):
        draw.rounded_rectangle(
            [X(cx) - w / 2 * u, Y(cy) - h / 2 * u * sq, X(cx) + w / 2 * u, Y(cy) + h / 2 * u * sq],
            radius=max(1, r * u), fill=fill, outline=outline, width=ow)

    def limb(x1: float, y1: float, x2: float, y2: float, width: float, col: Any):
        draw.line([X(x1), Y(y1), X(x2), Y(y2)], fill=col, width=max(2, int(width * u)))
        r = width * u / 2
        for px, py in ((X(x1), Y(y1)), (X(x2), Y(y2))):
            draw.ellipse([px - r, py - r, px + r, py + r], fill=col)

    outline = shade(sec, 0.55)
    bob = pose.bob
    leg_col = sec if ident.kind != "creature" else shade(pri, 0.85)

    # ── legs ──
    for side in (-1, 1):
        sw = pose.step * side
        top = -78 + bob
        foot_y = -4 - max(0.0, sw) * 14
        foot_x = side * 24 + sw * 14
        limb(side * 24, top, foot_x, foot_y, 26, leg_col)
        # shoe
        ell(foot_x + flip * 0, foot_y + 2, 20, 9, shade(sec, 0.7))

    # ── tail / ears behind body (creature) ──
    if ident.kind == "creature":
        limb(-48, -110 + bob, -92, -150 + bob + math.sin(pose.step * 2) * 8, 18, shade(pri, 0.85))

    # ── back arm ──
    shoulder_y = -172 + bob
    def arm(side: int, angle: float, col: Any) -> None:
        a = math.radians(angle)
        sx = side * 56
        ex = sx + side * math.sin(a) * 86
        ey = shoulder_y + math.cos(a) * 86
        limb(sx, shoulder_y, ex, ey, 22, col)
        hand = shade(pri, 1.0) if ident.kind == "robot" else (
            hex_rgb(ident.skin) if ident.kind == "human" else shade(pri, 0.9))
        ell(ex, ey, 14, 14, hand, outline, 2)

    arm(-1, pose.arm_l, shade(pri, 0.85) if ident.kind != "human" else shade(pri, 0.85))

    # ── body ──
    if ident.kind == "robot":
        rr(0, -128 + bob, 118, 124, 22, pri, outline, 3)
        rr(0, -128 + bob, 76, 64, 12, shade(sec, 0.9), outline, 2)
        ell(0, -128 + bob, 13, 13, acc)
        for i in (-1, 1):
            ell(i * 26, -150 + bob, 5, 5, shade(acc, 0.8))
    elif ident.kind == "creature":
        ell(0, -122 + bob, 66, 70, pri, outline, 3)
        ell(0, -112 + bob, 40, 46, shade(pri, 1.45))
    else:  # human
        rr(0, -128 + bob, 112, 126, 26, pri, outline, 3)
        if _has(ident, "apron"):
            rr(0, -112 + bob, 80, 92, 14, acc, outline, 2)
            rr(0, -150 + bob, 30, 14, 6, shade(acc, 0.8))
        if _has(ident, "tie", "bow"):
            draw.polygon([(X(0), Y(-186 + bob)), (X(-13), Y(-166 + bob)), (X(0), Y(-96 + bob)),
                          (X(13), Y(-166 + bob))], fill=acc)
        if _has(ident, "scarf"):
            rr(0, -186 + bob, 90, 22, 10, acc, outline, 2)
        # collar
        draw.polygon([(X(-18), Y(-188 + bob)), (X(18), Y(-188 + bob)), (X(0), Y(-166 + bob))],
                     fill=shade(pri, 1.35))

    # ── head ──
    hx = pose.tilt
    hy = -258 + bob
    if ident.kind == "robot":
        limb(hx, hy - 54, hx, hy - 84, 6, shade(sec, 1.2))
        ell(hx, hy - 90, 9, 9, acc, outline, 2)
        for s in (-1, 1):
            rr(hx + s * 80, hy, 14, 40, 6, shade(pri, 0.8), outline, 2)
        rr(hx, hy, 150, 118, 30, pri, outline, 3)
        rr(hx, hy + 2, 124, 88, 20, shade(sec, 0.55), outline, 2)
        eye_col = acc
    elif ident.kind == "creature":
        for s in (-1, 1):
            ell(hx + s * 44, hy - 56, 20, 26, pri, outline, 3)
            ell(hx + s * 44, hy - 56, 11, 15, shade(pri, 1.5))
        ell(hx, hy, 76, 70, pri, outline, 3)
        ell(hx, hy + 22, 36, 26, shade(pri, 1.5))
        ell(hx, hy + 10, 10, 7, shade(sec, 0.6))  # nose
        eye_col = (255, 255, 255)
    else:
        skin = hex_rgb(ident.skin)
        hair = hex_rgb(ident.hair)
        # hair back
        if ident.hair_style == 2:
            ell(hx, hy - 4, 74, 72, hair, outline, 2)
        ell(hx, hy, 66, 70, skin, outline, 3)
        # hair front
        if ident.hair_style == 0:
            draw.pieslice([X(hx - 70) , Y(hy - 76), X(hx + 70), Y(hy + 40)], 180, 360, fill=hair)
        elif ident.hair_style == 1:
            draw.pieslice([X(hx - 70), Y(hy - 80), X(hx + 70), Y(hy + 20)], 180, 360, fill=hair)
            ell(hx + 40, hy - 62, 22, 18, hair)
        else:
            draw.pieslice([X(hx - 72), Y(hy - 80), X(hx + 72), Y(hy + 10)], 180, 360, fill=hair)
        for s in (-1, 1):
            ell(hx + s * 66, hy + 6, 10, 14, skin, outline, 2)
        # cheeks
        for s in (-1, 1):
            ell(hx + s * 38, hy + 24, 11, 7, shade(skin, 0.88))
        eye_col = (255, 255, 255)
        if _has(ident, "hat", "cap", "beanie"):
            rr(hx, hy - 62, 150, 26, 12, acc, outline, 2)
            rr(hx, hy - 82, 96, 40, 16, shade(acc, 0.85), outline, 2)

    # ── face ──
    ey = hy - 6 if ident.kind != "robot" else hy - 4
    ex = 24 if ident.kind != "robot" else 28
    look = pose.look * 4
    emo = pose.emotion
    for s in (-1, 1):
        cx = hx + s * ex
        if ident.kind == "robot":
            h = 6 if pose.blink else (28 if emo != "surprised" else 36)
            w = 26 if emo != "surprised" else 22
            rr(cx + look, ey, w, h, 8, eye_col)
        else:
            if pose.blink:
                limb(cx - 11, ey, cx + 11, ey, 4, (40, 30, 30))
            else:
                big = 15 if emo in ("surprised", "excited") else 12
                ell(cx, ey, big, big + 3, (255, 255, 255), (40, 30, 30), 2)
                ell(cx + look, ey + 1, big * 0.55, big * 0.7, (35, 25, 30))
                ell(cx + look + 3, ey - 3, 3, 3, (255, 255, 255))
        # brows
        if ident.kind != "robot" and emo in ("sad", "surprised", "excited"):
            by = ey - 26 - (6 if emo != "sad" else 0)
            off = 5 if emo == "sad" else 0
            limb(cx + s * 11, by + off, cx - s * 11, by - off, 4, outline)

    # mouth
    my = hy + (34 if ident.kind != "robot" else 26)
    mouth_col = (60, 25, 35) if ident.kind != "robot" else acc
    open_h = pose.mouth * 22 + (6 if emo in ("excited", "surprised") else 0)
    if emo == "surprised" and pose.mouth < 0.2:
        ell(hx, my + 2, 9, 11, mouth_col)
    elif open_h > 3:
        w = 26 if emo != "sad" else 18
        ell(hx, my, w, open_h / 2 + 3, mouth_col)
        if ident.kind != "robot":
            ell(hx, my + open_h / 4, w * 0.55, open_h / 4 + 1, (225, 90, 110))
    elif emo in ("happy", "excited"):
        draw.arc([X(hx - 24), Y(my - 18), X(hx + 24), Y(my + 14)], 15, 165, fill=mouth_col,
                 width=max(2, int(5 * u)))
    elif emo == "sad":
        draw.arc([X(hx - 20), Y(my - 2), X(hx + 20), Y(my + 24)], 200, 340, fill=mouth_col,
                 width=max(2, int(5 * u)))
    else:
        limb(hx - 14, my + 4, hx + 14, my + 4, 5, mouth_col)

    # glasses
    if _has(ident, "glasses", "specs") and ident.kind != "robot":
        for s in (-1, 1):
            cx = hx + s * ex
            draw.ellipse([X(cx) - 20 * u, Y(ey) - 17 * u, X(cx) + 20 * u, Y(ey) + 17 * u],
                         outline=(30, 30, 40), width=max(2, int(4 * u)))
        limb(hx - 8, ey, hx + 8, ey, 4, (30, 30, 40))

    # ── front arm ──
    arm(1, pose.arm_r, pri if ident.kind != "creature" else shade(pri, 0.95))
