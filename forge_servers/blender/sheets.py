"""Compose Blender renders into the review sheets the approval gates show (labels, swatches, grids)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from services.render.fonts import get_font

BG = (245, 242, 236)
INK = (40, 40, 50)


def concept_sheet(render: Path, variants: list[dict], out: Path) -> Path:
    """A label bar with "Option N" and the colour swatches above the 3D render of all options."""
    img = Image.open(render).convert("RGB")
    n = len(variants)
    bar = 56
    sheet = Image.new("RGB", (img.width, img.height + bar), BG)
    sheet.paste(img, (0, bar))
    d = ImageDraw.Draw(sheet)
    col_w = img.width / n
    for i, v in enumerate(variants):
        x0 = int(i * col_w)
        d.text((x0 + 14, 14), f"Option {i + 1}", font=get_font(22, True), fill=INK)
        for j, key in enumerate(("primary", "secondary", "accent")):
            x = int(x0 + col_w - 100 + j * 28)
            d.ellipse([x, 16, x + 22, 38], fill=v.get(key, "#888888"), outline=(60, 60, 60))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def grid(tiles: list[Path], labels: list[str], out: Path, columns: int) -> Path:
    imgs = [Image.open(p).convert("RGB") for p in tiles]
    tw, th = imgs[0].size
    bar = 40
    rows = (len(imgs) + columns - 1) // columns
    sheet = Image.new("RGB", (tw * min(columns, len(imgs)), (th + bar) * rows), BG)
    d = ImageDraw.Draw(sheet)
    for i, (im, label) in enumerate(zip(imgs, labels, strict=True)):
        x, y = (i % columns) * tw, (i // columns) * (th + bar)
        sheet.paste(im, (x, y + bar))
        d.text((x + 12, y + 9), label, font=get_font(18, True), fill=INK)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def label(image: Path, text: str) -> None:
    """Scene concept label (same look as the 2D renderer's)."""
    if not text:
        return
    img = Image.open(image).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    f = get_font(22, True)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([14, 14, 14 + tw + 24, 54], radius=10, fill=(10, 10, 20, 170))
    d.text((26, 20), text, font=f, fill=(255, 255, 255))
    img.save(image)
