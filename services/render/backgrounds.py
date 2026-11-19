"""Procedural scene backgrounds (environment + time of day + props)."""

from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw

from services.render.characters import hex_rgb, shade

SKY = {
    "morning": ((255, 205, 160), (255, 242, 220)),
    "day": ((120, 190, 255), (225, 244, 255)),
    "evening": ((255, 120, 100), (255, 205, 150)),
    "night": ((14, 18, 52), (66, 62, 120)),
}
WALL = {
    "morning": (250, 226, 196),
    "day": (242, 236, 226),
    "evening": (236, 190, 160),
    "night": (70, 66, 104),
}


def gradient(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    top_a = np.array(top, dtype=np.float32)[None, None, :]
    bot_a = np.array(bottom, dtype=np.float32)[None, None, :]
    arr = (top_a * (1 - t) + bot_a * t) * np.ones((1, w, 1), dtype=np.float32)
    return Image.fromarray(arr.astype(np.uint8))


def _lit(rgb: tuple, tod: str) -> tuple:
    return shade(rgb, {"morning": 1.0, "day": 1.0, "evening": 0.92, "night": 0.55}[tod])


def build_background(
    w: int, h: int, env: str, tod: str, props: list[str], accent: str, ground: float
) -> Image.Image:
    """Return an RGB image (w, h) for the scene.  ``ground`` is the floor y in px."""
    u = min(w, h) / 720
    rnd = random.Random(f"{env}-{tod}")
    acc = hex_rgb(accent)
    sky_t, sky_b = SKY[tod]
    wall = WALL[tod]
    night = tod == "night"
    interior = env in ("cafe", "office", "home", "kitchen", "lab")

    if interior:
        img = gradient(w, h, shade(wall, 1.06), shade(wall, 0.94))
    elif env == "space":
        img = gradient(w, h, (6, 8, 28), (40, 22, 80))
    else:
        img = gradient(w, h, sky_t, sky_b)
    d = ImageDraw.Draw(img, "RGBA")
    gy = int(ground)

    def R(x0, y0, x1, y1, fill, r=0, outline=None, ow=0):
        if r:
            d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=ow)
        else:
            d.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=ow)

    def window(x0, y0, x1, y1):
        R(x0, y0, x1, y1, shade(sky_t, 1.0) + (255,), 6 * u, (90, 80, 80, 255), int(6 * u))
        d.rectangle([x0, (y0 + y1) / 2 - 2 * u, x1, (y0 + y1) / 2 + 2 * u], fill=(90, 80, 80, 255))
        d.rectangle([(x0 + x1) / 2 - 2 * u, y0, (x0 + x1) / 2 + 2 * u, y1], fill=(90, 80, 80, 255))

    if env == "cafe":
        # brick-tinted wall band + window + counter + lamps + shelf
        R(0, 0, w, gy, shade(acc, 1.5) + (40,))
        window(w * 0.06, h * 0.12, w * 0.30, h * 0.50)
        R(w * 0.58, h * 0.14, w * 0.94, h * 0.18, (110, 80, 60, 255))
        for i in range(5):
            cx = w * (0.62 + i * 0.07)
            R(cx, h * 0.10, cx + 22 * u, h * 0.14, (245, 240, 230, 255), 4 * u)
        for i in range(3):
            lx = w * (0.38 + i * 0.12)
            d.line([lx, 0, lx, h * 0.14], fill=(60, 50, 45, 255), width=max(2, int(3 * u)))
            d.pieslice([lx - 26 * u, h * 0.12, lx + 26 * u, h * 0.12 + 52 * u], 180, 360,
                       fill=acc + (255,))
            d.ellipse([lx - 9 * u, h * 0.15, lx + 9 * u, h * 0.15 + 18 * u], fill=(255, 240, 180, 255))
        R(w * 0.48, h * 0.50, w * 1.02, gy - 6 * u, (120, 82, 58, 255), 8 * u)
        R(w * 0.48, h * 0.50, w * 1.02, h * 0.53, (150, 108, 80, 255), 6 * u)
        R(w * 0.66, h * 0.36, w * 0.80, h * 0.50, (60, 64, 72, 255), 10 * u)  # coffee machine
        R(w * 0.68, h * 0.40, w * 0.78, h * 0.44, (220, 90, 60, 255), 4 * u)
        R(w * 0.70, h * 0.46, w * 0.76, h * 0.50, (240, 240, 240, 255), 3 * u)
    elif env == "office":
        window(w * 0.05, h * 0.10, w * 0.40, h * 0.52)
        window(w * 0.45, h * 0.10, w * 0.80, h * 0.52)
        for i in range(4):
            cx = w * (0.1 + i * 0.22)
            R(cx, 0, cx + 90 * u, 8 * u, (255, 255, 240, 255))
        R(w * 0.60, h * 0.55, w * 1.0, gy - 8 * u, (150, 120, 90, 255), 6 * u)
        R(w * 0.72, h * 0.42, w * 0.88, h * 0.55, (50, 55, 62, 255), 6 * u)
        R(w * 0.73, h * 0.43, w * 0.87, h * 0.54, acc + (255,), 4 * u)
    elif env == "home":
        window(w * 0.55, h * 0.10, w * 0.88, h * 0.50)
        R(w * 0.06, h * 0.18, w * 0.18, h * 0.38, (255, 255, 255, 255), 4 * u, (130, 100, 80, 255), int(5 * u))
        R(w * 0.08, h * 0.21, w * 0.16, h * 0.35, acc + (255,))
        R(w * 0.14, h * 0.50, w * 0.52, gy - 4 * u, shade(acc, 0.8) + (255,), 28 * u)  # sofa
        R(w * 0.14, h * 0.42, w * 0.52, h * 0.52, shade(acc, 0.7) + (255,), 24 * u)
    elif env == "kitchen":
        cab, top, steel = (127, 168, 160, 255), (200, 155, 109, 255), (214, 218, 223, 255)
        for ty in np.arange(h * 0.30, h * 0.54, 16 * u):  # tiled backsplash
            d.line([0, ty, w, ty], fill=(205, 214, 212, 255), width=1)
        for i in range(4):  # wall cabinets, leaving room for the window and the hood
            cx = w * (0.02 + i * 0.13) if i < 2 else w * (0.55 + (i - 2) * 0.13)
            R(cx, h * 0.08, cx + w * 0.12, h * 0.28, cab, 6 * u)
            R(cx + w * 0.095, h * 0.20, cx + w * 0.10, h * 0.25, (201, 162, 90, 255))
        window(w * 0.30, h * 0.10, w * 0.44, h * 0.32)
        R(w * 0.455, h * 0.14, w * 0.545, h * 0.22, steel, 4 * u)  # range hood
        R(w * 0.485, 0, w * 0.515, h * 0.14, steel)
        R(0, h * 0.54, w * 0.82, gy - 4 * u, cab, 6 * u)  # base cabinets
        R(0, h * 0.53, w * 0.82, h * 0.56, top, 4 * u)
        R(w * 0.45, h * 0.53, w * 0.55, gy - 4 * u, steel, 4 * u)  # cooker
        R(w * 0.47, h * 0.60, w * 0.53, h * 0.74, (35, 41, 49, 255), 4 * u)
        d.ellipse([w * 0.462, h * 0.523, w * 0.498, h * 0.535], fill=(255, 90, 31, 255))  # lit burner
        R(w * 0.463, h * 0.46, w * 0.497, h * 0.53, (184, 190, 198, 255), 4 * u)  # pot
        d.ellipse([w * 0.463, h * 0.45, w * 0.497, h * 0.47], fill=(224, 122, 46, 255))
        R(w * 0.84, h * 0.20, w * 0.96, gy - 4 * u, (233, 237, 240, 255), 10 * u)  # fridge
        R(w * 0.85, h * 0.44, w * 0.95, h * 0.445, (154, 161, 168, 255))
    elif env == "lab":
        for i in range(3):
            cx = w * (0.08 + i * 0.3)
            R(cx, h * 0.14, cx + w * 0.2, h * 0.40, (30, 40, 56, 255), 8 * u, (150, 160, 170, 255), int(4 * u))
            for j in range(4):
                bx = cx + (14 + j * 26) * u
                R(bx, h * 0.36 - (20 + (j * 37 + i * 11) % 60) * u, bx + 14 * u, h * 0.36,
                  acc + (230,), 3 * u)
        R(w * 0.50, h * 0.52, w * 1.02, gy - 6 * u, (200, 205, 210, 255), 6 * u)
        for i in range(3):
            bx = w * (0.56 + i * 0.12)
            d.polygon([(bx, h * 0.52), (bx + 40 * u, h * 0.52), (bx + 55 * u, h * 0.40), (bx - 15 * u, h * 0.40)],
                      fill=(120, 220, 200, 200))
    elif env in ("street", "city"):
        if night:
            for _ in range(40):
                d.ellipse([(x := rnd.random() * w), (y := rnd.random() * h * 0.3), x + 3 * u, y + 3 * u],
                          fill=(255, 255, 255, 200))
        for _layer, (base, hf) in enumerate(((shade(sky_b, 0.82), 0.40), (_lit((105, 110, 130), tod), 0.55))):
            x = -20.0
            while x < w:
                bw = rnd.uniform(70, 150) * u
                bh = rnd.uniform(0.2, hf) * h
                R(x, gy - bh, x + bw, gy, base + (255,))
                for wy in np.arange(gy - bh + 18 * u, gy - 24 * u, 36 * u):
                    for wx in np.arange(x + 12 * u, x + bw - 18 * u, 30 * u):
                        lit = rnd.random() < (0.55 if night else 0.2)
                        d.rectangle([wx, wy, wx + 14 * u, wy + 18 * u],
                                    fill=(255, 220, 130, 255) if lit else shade(base, 1.25) + (255,))
                x += bw + rnd.uniform(0, 12) * u
        if env == "street":
            R(0, gy - 20 * u, w, h, _lit((90, 92, 100), tod) + (255,))
            for x in np.arange(0, w, 130 * u):
                R(x, gy + (h - gy) * 0.45, x + 70 * u, gy + (h - gy) * 0.45 + 8 * u, (240, 240, 230, 255))
            for lx in (w * 0.15, w * 0.62):
                R(lx, gy - 250 * u, lx + 8 * u, gy - 20 * u, (50, 50, 60, 255))
                d.ellipse([lx - 14 * u, gy - 272 * u, lx + 22 * u, gy - 240 * u], fill=(255, 235, 150, 255))
    elif env == "park":
        sx = w * 0.82 if not night else w * 0.2
        d.ellipse([sx - 55 * u, h * 0.1, sx + 55 * u, h * 0.1 + 110 * u],
                  fill=(255, 238, 150, 255) if not night else (240, 240, 255, 255))
        for cx, cy, s in ((0.2, 0.18, 1.0), (0.55, 0.12, 0.7), (0.4, 0.25, 0.6)):
            if not night:
                for dx in (-40, 0, 45):
                    d.ellipse([w * cx + (dx - 50) * u * s, h * cy, w * cx + (dx + 50) * u * s, h * cy + 55 * u * s],
                              fill=(255, 255, 255, 230))
        d.ellipse([-w * 0.2, gy - 150 * u, w * 0.6, gy + 120 * u], fill=_lit((120, 190, 110), tod) + (255,))
        d.ellipse([w * 0.3, gy - 110 * u, w * 1.3, gy + 130 * u], fill=_lit((95, 170, 100), tod) + (255,))
        for tx in (0.1, 0.5, 0.9):
            R(w * tx, gy - 190 * u, w * tx + 18 * u, gy - 30 * u, (110, 80, 55, 255))
            d.ellipse([w * tx - 55 * u, gy - 330 * u, w * tx + 75 * u, gy - 160 * u], fill=_lit((70, 150, 80), tod) + (255,))
    elif env == "space":
        for _ in range(160):
            x, y, r = rnd.random() * w, rnd.random() * h * 0.8, rnd.random() * 2.5 * u + 0.5
            d.ellipse([x, y, x + r, y + r], fill=(255, 255, 255, int(120 + rnd.random() * 135)))
        px, py, pr = w * 0.75, h * 0.28, 120 * u
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=shade(acc, 0.9) + (255,))
        d.ellipse([px - pr * 0.6, py - pr * 0.7, px + pr * 0.1, py - pr * 0.1], fill=shade(acc, 1.25) + (120,))
        d.arc([px - pr * 1.7, py - pr * 0.35, px + pr * 1.7, py + pr * 0.35], 0, 360,
              fill=(255, 255, 255, 160), width=max(2, int(6 * u)))
        d.ellipse([w * 0.12, h * 0.18, w * 0.12 + 50 * u, h * 0.18 + 50 * u], fill=(200, 200, 215, 255))
    else:  # generic — soft bokeh
        for _ in range(14):
            x, y, r = rnd.random() * w, rnd.random() * gy, (40 + rnd.random() * 110) * u
            d.ellipse([x - r, y - r, x + r, y + r], fill=acc + (28,))

    # floor
    if env == "space":
        floor = (36, 38, 60)
    elif env in ("park",):
        floor = _lit((98, 168, 92), tod)
    elif env == "street":
        floor = None
    elif env == "city":
        floor = _lit((80, 84, 96), tod)
    else:
        floor = _lit(shade(wall, 0.74), tod) if interior else _lit((190, 180, 170), tod)
    if floor:
        R(0, gy, w, h, floor + (255,))
        d.rectangle([0, gy, w, gy + 5 * u], fill=shade(floor, 0.8) + (255,))
        if env in ("space", "lab", "office", "cafe", "home", "kitchen"):
            for x in np.arange(-w, w * 2, 140 * u):
                d.line([w / 2 + (x - w / 2) * 1.0, gy, w / 2 + (x - w / 2) * 1.9, h],
                       fill=shade(floor, 0.88) + (255,), width=max(1, int(2 * u)))

    _draw_props(d, props, w, h, gy, u, acc, tod)
    # gentle vignette
    return _vignette(img, 0.28 if night else 0.16)


def _draw_props(d: ImageDraw.ImageDraw, props: list[str], w: int, h: int, gy: float, u: float,
                acc: tuple, tod: str) -> None:
    slots = [0.06, 0.94, 0.30, 0.72, 0.46, 0.14]
    for slot, prop in zip(slots, props[:6], strict=False):
        p = prop.lower()
        x = w * slot
        if any(k in p for k in ("plant", "flower", "tree")):
            d.rounded_rectangle([x - 22 * u, gy - 44 * u, x + 22 * u, gy + 4 * u], 6 * u, fill=(190, 110, 80, 255))
            for ang in (-40, -15, 15, 40):
                a = math.radians(ang)
                d.line([x, gy - 44 * u, x + math.sin(a) * 70 * u, gy - 44 * u - math.cos(a) * 80 * u],
                       fill=(60, 150, 80, 255), width=max(3, int(12 * u)))
        elif any(k in p for k in ("lamp", "light")):
            d.rectangle([x - 3 * u, gy - 150 * u, x + 3 * u, gy], fill=(70, 70, 80, 255))
            d.polygon([(x - 28 * u, gy - 150 * u), (x + 28 * u, gy - 150 * u), (x + 16 * u, gy - 190 * u),
                       (x - 16 * u, gy - 190 * u)], fill=acc + (255,))
        elif any(k in p for k in ("box", "crate", "package", "gift")):
            d.rounded_rectangle([x - 36 * u, gy - 56 * u, x + 36 * u, gy + 2 * u], 4 * u, fill=(190, 150, 100, 255),
                                outline=(140, 105, 70, 255), width=max(2, int(3 * u)))
            d.rectangle([x - 5 * u, gy - 56 * u, x + 5 * u, gy + 2 * u], fill=acc + (255,))
        elif any(k in p for k in ("clock",)):
            d.ellipse([x - 28 * u, gy - 260 * u, x + 28 * u, gy - 204 * u], fill=(255, 255, 255, 255),
                      outline=(60, 60, 70, 255), width=max(2, int(4 * u)))
            d.line([x, gy - 232 * u, x, gy - 252 * u], fill=(40, 40, 50, 255), width=max(2, int(3 * u)))
            d.line([x, gy - 232 * u, x + 14 * u, gy - 226 * u], fill=(40, 40, 50, 255), width=max(2, int(3 * u)))
        elif any(k in p for k in ("cup", "coffee", "mug")):
            d.rounded_rectangle([x - 20 * u, gy - 36 * u, x + 20 * u, gy + 2 * u], 6 * u, fill=(250, 250, 250, 255),
                                outline=(150, 150, 150, 255), width=max(2, int(3 * u)))
            d.rectangle([x - 20 * u, gy - 22 * u, x + 20 * u, gy - 14 * u], fill=acc + (255,))
        elif any(k in p for k in ("laptop", "computer", "screen", "monitor")):
            d.rounded_rectangle([x - 40 * u, gy - 76 * u, x + 40 * u, gy - 20 * u], 5 * u, fill=(40, 44, 52, 255))
            d.rectangle([x - 34 * u, gy - 70 * u, x + 34 * u, gy - 26 * u], fill=acc + (255,))
            d.rounded_rectangle([x - 50 * u, gy - 20 * u, x + 50 * u, gy - 8 * u], 4 * u, fill=(110, 112, 120, 255))
        elif any(k in p for k in ("ball", "balloon")):
            d.ellipse([x - 28 * u, gy - 160 * u, x + 28 * u, gy - 104 * u], fill=acc + (255,))
            d.line([x, gy - 104 * u, x, gy], fill=(90, 90, 90, 255), width=max(1, int(2 * u)))
        elif any(k in p for k in ("book", "shelf")):
            for j, c in enumerate(((200, 80, 70), (70, 120, 200), (230, 190, 70))):
                d.rectangle([x + j * 22 * u - 30 * u, gy - 58 * u, x + j * 22 * u - 12 * u, gy], fill=c + (255,))
        elif any(k in p for k in ("table", "desk", "counter")):
            d.rounded_rectangle([x - 70 * u, gy - 70 * u, x + 70 * u, gy - 56 * u], 5 * u, fill=(150, 110, 80, 255))
            for lx in (-60, 56):
                d.rectangle([x + lx * u, gy - 56 * u, x + (lx + 8) * u, gy], fill=(120, 88, 62, 255))


def _vignette(img: Image.Image, strength: float) -> Image.Image:
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    f = 1 - strength * np.clip(r - 0.55, 0, 1) ** 1.5
    arr = np.asarray(img, dtype=np.float32) * f[:, :, None]
    return Image.fromarray(arr.astype(np.uint8))
