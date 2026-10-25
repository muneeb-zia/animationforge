"""Image post-processing for forge-comfy (pure Pillow + NumPy; no GPU, fully deterministic).

* ``extract_palette`` turns a generated concept image into the three colours the 3D character is built from
  (primary = outfit/body, secondary = trousers/trim, accent = highlights). This is what makes "the chosen concept
  drives the character's material colours" literally true.
* ``make_tileable`` makes a generated texture repeat without a visible seam.
* ``option_sheet`` / ``stack`` compose the review images shown at the approval gates.
"""

from __future__ import annotations

import colorsys
import io
from collections.abc import Sequence
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from services.render.fonts import get_font

BAR = 56
BG = (245, 242, 236)
INK = (40, 40, 50)
_BG_DISTANCE = 38.0       # RGB distance from the background colour below which a pixel is "background"
_MERGE_DISTANCE = 42.0    # clusters closer than this are the same colour in different light
_MIN_FOREGROUND = 0.004   # fraction of pixels; below this the image has no subject worth reading


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(rgb: Sequence[float] | np.ndarray) -> str:
    r, g, b = (max(0, min(255, round(c))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _hls(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    return colorsys.rgb_to_hls(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255)


def _from_hls(h: float, light: float, sat: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, light)), max(0.0, min(1.0, sat)))
    return rgb_hex((r * 255, g * 255, b * 255))


def _looks_like_skin(rgb: tuple[float, float, float]) -> bool:
    h, light, sat = _hls(rgb)
    return 8 / 360 <= h <= 45 / 360 and 0.18 <= sat <= 0.7 and 0.38 <= light <= 0.88


# ── palette ─────────────────────────────────────────────


def _clusters(pixels: np.ndarray) -> list[tuple[Any, int]]:
    """Dominant colours of an (N, 3) pixel list as ``(rgb, count)``, close shades merged."""
    strip = Image.fromarray(pixels.astype("uint8").reshape(1, -1, 3), "RGB")
    q = strip.quantize(colors=12, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal: Any = q.getpalette() or []
    counts: Any = q.getcolors() or []
    found: list[tuple[Any, int]] = [(np.array(pal[int(i) * 3:int(i) * 3 + 3], dtype=float), int(n)) for n, i in counts]
    found.sort(key=lambda c: (-c[1], tuple(c[0])))  # deterministic order
    merged: list[tuple[Any, int]] = []
    for rgb, n in found:
        for i, (m_rgb, m_n) in enumerate(merged):
            if np.linalg.norm(rgb - m_rgb) < _MERGE_DISTANCE:
                merged[i] = ((m_rgb * m_n + rgb * n) / (m_n + n), m_n + n)
                break
        else:
            merged.append((rgb, n))
    return merged


def _derive(primary: str) -> tuple[str, str]:
    """A secondary (darker or lighter) and an accent (warmer/cooler) when the picture has fewer than 3 colours."""
    h, light, sat = _hls(hex_rgb(primary))
    secondary = _from_hls(h, light * 0.45 if light > 0.35 else light * 1.9 + 0.1, sat * 0.9)
    accent = _from_hls(h + 40 / 360, 0.6 if light < 0.7 else 0.4, max(sat, 0.65))
    return secondary, accent


def extract_palette(img: Image.Image) -> dict[str, object]:
    """``{"primary", "secondary", "accent", "swatches"}`` (hex) of the subject, ignoring the backdrop."""
    small = img.convert("RGB")
    small.thumbnail((160, 160), Image.Resampling.BOX)
    a = np.asarray(small, dtype=float)
    ring = np.concatenate([a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3), a[:, :4].reshape(-1, 3),
                           a[:, -4:].reshape(-1, 3)])
    backdrop = np.median(ring, axis=0)
    fg = a[np.linalg.norm(a - backdrop, axis=2) > _BG_DISTANCE]
    if len(fg) < _MIN_FOREGROUND * a.shape[0] * a.shape[1]:
        mean_hex = rgb_hex(a.reshape(-1, 3).mean(axis=0))
        mean_secondary, mean_accent = _derive(mean_hex)
        return {"primary": mean_hex, "secondary": mean_secondary, "accent": mean_accent, "swatches": [mean_hex]}

    clusters = _clusters(fg)
    total = sum(n for _, n in clusters)

    def weight(c: tuple[np.ndarray, int]) -> float:
        rgb, n = c
        h, light, sat = _hls(tuple(rgb))
        w = (n / total) * (0.35 + sat)
        if light < 0.10:
            w *= 0.35          # outlines and shadows are dark but not the character's colour
        if _looks_like_skin(tuple(rgb)):
            w *= 0.3           # skin is rarely the outfit; the identity keeps its own skin tone
        return w

    ranked = sorted(clusters, key=lambda c: (-weight(c), tuple(c[0])))
    primary = ranked[0]
    rest = ranked[1:]

    def far(c: tuple[np.ndarray, int], others: list[np.ndarray]) -> float:
        return min(1.0, min(float(np.linalg.norm(c[0] - o)) for o in others) / 90.0)

    secondary = max(rest, key=lambda c: (weight(c) * far(c, [primary[0]]), tuple(-c[0])), default=None)
    rest = [c for c in rest if secondary is None or c is not secondary]

    def accent_score(c: tuple[np.ndarray, int]) -> float:
        h, light, sat = _hls(tuple(c[0]))
        return (sat + 0.2) * (c[1] / total) ** 0.5 * far(c, [primary[0], secondary[0]] if secondary else [primary[0]])

    accent = max(rest, key=lambda c: (accent_score(c), tuple(-c[0])), default=None)

    p_hex = rgb_hex(tuple(primary[0]))
    d_secondary, d_accent = _derive(p_hex)
    s_hex = rgb_hex(tuple(secondary[0])) if secondary is not None and far(secondary, [primary[0]]) > 0.3 else d_secondary
    a_hex = rgb_hex(tuple(accent[0])) if accent is not None and accent_score(accent) > 0.02 else d_accent
    swatches = [rgb_hex(tuple(c[0])) for c in ranked[:6]]
    return {"primary": p_hex, "secondary": s_hex, "accent": a_hex, "swatches": swatches}


# ── seamless tiling ─────────────────────────────────────


def _window(n: int, blend: float) -> np.ndarray:
    """1.0 in the middle, easing to 0.0 at both ends over ``blend`` of the length."""
    edge = np.minimum(np.arange(n), np.arange(n)[::-1]).astype(float)
    t = np.clip(edge / max(1.0, blend * n), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _blend_axis(a: np.ndarray, axis: int, blend: float) -> np.ndarray:
    n = a.shape[axis]
    w = _window(n, blend)
    shape = [1, 1, 1]
    shape[axis] = n
    m = w.reshape(shape)
    return a * m + np.roll(a, n // 2, axis=axis) * (1 - m)


def make_tileable(img: Image.Image, blend: float = 0.35) -> Image.Image:
    """Cross-fade the picture with a copy rolled by half its size, one axis at a time.

    The rolled copy has its seam in the middle and a continuous wrap-around at its edges; blending it in near the
    original's edges makes opposite edges continuous, while the interior stays the original picture. The two axes
    must be done in turn: a single 2-D blend lets the rolled copy's seam show through where the two ramps overlap.
    """
    a = np.asarray(img.convert("RGB"), dtype=float)
    out = _blend_axis(_blend_axis(a, 1, blend), 0, blend)
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype("uint8"), "RGB")


# ── sheets ──────────────────────────────────────────────


def _fit(img: Image.Image, cell: int) -> Image.Image:
    img = img.convert("RGB")
    scale = min(cell / img.width, cell / img.height)
    resized = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.LANCZOS)
    tile = Image.new("RGB", (cell, cell), BG)
    tile.paste(resized, ((cell - resized.width) // 2, (cell - resized.height) // 2))
    return tile


def option_sheet(images: list[Image.Image], palettes: list[dict[str, object]], cell: int = 256) -> Image.Image:
    """Row of option images under a label bar ("Option N" + the three palette colours), like the 2D/3D sheets."""
    sheet = Image.new("RGB", (cell * len(images), cell + BAR), BG)
    d = ImageDraw.Draw(sheet)
    for i, (img, pal) in enumerate(zip(images, palettes, strict=True)):
        sheet.paste(_fit(img, cell), (i * cell, BAR))
        d.text((i * cell + 14, 14), f"Option {i + 1}", font=get_font(22, True), fill=INK)
        for j, key in enumerate(("primary", "secondary", "accent")):
            x = i * cell + cell - 100 + j * 28
            d.ellipse([x, 16, x + 22, 38], fill=str(pal[key]), outline=(60, 60, 60))
    return sheet


def stack(images: list[Image.Image]) -> Image.Image:
    """Vertical stack at the widest image's width (each scaled to fit, aspect kept)."""
    width = max(i.width for i in images)
    parts = [i.convert("RGB") if i.width == width else
             i.convert("RGB").resize((width, round(i.height * width / i.width)), Image.Resampling.LANCZOS)
             for i in images]
    out = Image.new("RGB", (width, sum(p.height for p in parts)), BG)
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height
    return out


def png_bytes(img: Image.Image) -> bytes:
    """PNG with no metadata and a fixed compression level: equal pixels give equal bytes on every platform."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", compress_level=6)
    return buf.getvalue()
