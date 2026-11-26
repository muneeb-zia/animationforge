"""Colour helpers (pure Python). Blender material colours are *linear*; brand/IR colours are sRGB hex."""

from __future__ import annotations

import colorsys


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_srgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255


def hex_to_linear(h: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    r, g, b = hex_to_srgb(h)
    return srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), alpha


def adjust(h: str, *, light: float = 1.0, sat: float = 1.0) -> str:
    """Scale lightness and saturation of a hex colour (used for shoes, darker trims, outlines)."""
    r, g, b = hex_to_srgb(h)
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    r2, g2, b2 = colorsys.hls_to_rgb(hh, max(0.0, min(1.0, ll * light)), max(0.0, min(1.0, ss * sat)))
    return f"#{round(r2 * 255):02X}{round(g2 * 255):02X}{round(b2 * 255):02X}"


def luminance(h: str) -> float:
    r, g, b = hex_to_srgb(h)
    return 0.2126 * srgb_to_linear(r) + 0.7152 * srgb_to_linear(g) + 0.0722 * srgb_to_linear(b)


PAINT_MAX = 235  # the brightest a set surface's colour channel may be (0-255): white paint reflects about 80-85% of light,
                 # not all of it. At 255 the white trim and cabinets were already on the edge of clipping under the studio
                 # lights (0.75% of the toy kitchen blown out) and the new window light pushed them over (2-4%)


def paint(color: str) -> str:
    """*color* scaled down, hue kept, so that no channel is brighter than ``PAINT_MAX``."""
    raw = color.lstrip("#")
    if len(raw) != 6:
        return color
    rgb = [int(raw[i:i + 2], 16) for i in (0, 2, 4)]
    top = max(rgb)
    if top <= PAINT_MAX:
        return color
    return "#" + "".join(f"{round(v * PAINT_MAX / top):02X}" for v in rgb)
