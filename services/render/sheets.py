"""Character concept / expression sheets and scene concept images."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from services.render.backgrounds import build_background, gradient
from services.render.characters import Identity, Pose, draw_character, draw_shadow
from services.render.fonts import get_font


def _character_tile(ident: Identity, w: int, h: int, emotion: str = "happy", scale: float = 2.0) -> Image.Image:
    big = Image.new("RGBA", (int(w * scale), int(h * scale)), (0, 0, 0, 0))
    u = big.height / 450
    pose = Pose(x=big.width / 2, ground=big.height * 0.9, emotion=emotion, arm_l=18, arm_r=18)
    sh = Image.new("RGBA", big.size, (0, 0, 0, 0))
    draw_shadow(ImageDraw.Draw(sh), pose, u)
    rgb = Image.new("RGB", big.size, (245, 242, 236))
    rgb.paste(Image.alpha_composite(Image.new("RGBA", big.size, (245, 242, 236, 255)), sh).convert("RGB"))
    draw_character(ImageDraw.Draw(rgb), ident, pose, u)
    return rgb.resize((w, h), Image.LANCZOS)


def concept_sheet(variants: list[Identity], out: Path, label: str = "") -> Path:
    """Side-by-side concept variants of a single character (``label`` is kept for API symmetry)."""
    tw, th = 300, 420
    img = Image.new("RGB", (tw * len(variants), th + 56), (245, 242, 236))
    d = ImageDraw.Draw(img)
    for i, ident in enumerate(variants):
        img.paste(_character_tile(ident, tw, th), (i * tw, 56))
        d.text((i * tw + 14, 14), f"Option {i + 1}", font=get_font(22, True), fill=(40, 40, 50))
        for j, col in enumerate((ident.primary, ident.secondary, ident.accent)):
            d.ellipse([i * tw + tw - 100 + j * 28, 16, i * tw + tw - 78 + j * 28, 38], fill=col, outline=(60, 60, 60))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def expression_sheet(ident: Identity, out: Path) -> Path:
    """Row of the locked character in each emotion (acts as the turnaround/expression reference)."""
    emos = ["neutral", "happy", "excited", "surprised", "sad"]
    tw, th = 220, 330
    img = Image.new("RGB", (tw * len(emos), th + 44), (245, 242, 236))
    d = ImageDraw.Draw(img)
    for i, e in enumerate(emos):
        img.paste(_character_tile(ident, tw, th, e), (i * tw, 44))
        d.text((i * tw + 12, 12), e.capitalize(), font=get_font(18, True), fill=(40, 40, 50))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def scene_concept(scene: dict[str, Any], accent: str, out: Path, size: tuple[int, int] = (768, 432)) -> Path:
    w, h = size
    img = build_background(w, h, scene["environment"], scene["time_of_day"], scene.get("props", []),
                           accent, h * 0.75)
    d = ImageDraw.Draw(img, "RGBA")
    f = get_font(22, True)
    label = scene.get("name", "")
    tw = d.textlength(label, font=f)
    d.rounded_rectangle([14, 14, 14 + tw + 24, 54], radius=10, fill=(10, 10, 20, 170))
    d.text((26, 20), label, font=f, fill=(255, 255, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


__all__ = ["concept_sheet", "expression_sheet", "gradient", "scene_concept"]
