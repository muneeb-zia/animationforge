"""The 2D layer of a kids' film: stickers, words, thought bubbles, bursts and confetti, drawn in code on the finished video.

Composited after the render, like the captions, so the colours stay exactly as drawn (no film-look grade), and changing
a sticker never re-renders a shot. Everything is our own drawing, so there is no asset licence to track.

An overlay is ``{"kind", "t0", "t1", "track": [[t, x, y], ...], "text", "icon", "scale"}`` with x, y as shares of the
frame (y down). ``services.render.overlays`` works the track out from where a character's head is on screen.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FRAME_FX = ("punch", "shake", "whip", "fade")  # move the whole picture
KINDS = ("heart", "star", "sparkle", "question", "exclaim", "idea", "note", "sweat", "zzz", "check", "cross", "thought",
         "speech", "word", "counter", "year", "hearts_burst", "stars_burst", "confetti", "ball", "cookie", "balloon", "impact",
         "dust", "speed_lines", *FRAME_FX)
ICONS = ("heart", "star", "question", "idea", "ball", "cookie", "note", "check", "cross", "balloon")
PARTICLES = ("hearts_burst", "stars_burst", "confetti", "dust", "speed_lines", *FRAME_FX)
OUTLINE = (40, 24, 56, 255)
WHITE = (255, 255, 255, 255)
CONFETTI = ((255, 89, 94), (255, 202, 58), (138, 201, 38), (25, 130, 196), (106, 76, 147), (255, 146, 200), (72, 202, 228))
POP_IN, FADE_OUT = 0.22, 0.18
SS = 3  # sprites are drawn three times larger and scaled down


def _heart_pts(cx: float, cy: float, s: float) -> list[tuple[float, float]]:
    pts = []
    for i in range(64):
        a = i / 64 * 2 * math.pi
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts.append((cx + x / 17 * s, cy - y / 17 * s))
    return pts


def _star_pts(cx: float, cy: float, r: float, n: int = 5, inner: float = 0.48) -> list[tuple[float, float]]:
    return [(cx + (r if i % 2 == 0 else r * inner) * math.cos(math.radians(-90 + i * 180 / n)),
             cy + (r if i % 2 == 0 else r * inner) * math.sin(math.radians(-90 + i * 180 / n))) for i in range(2 * n)]


def _outlined(d: ImageDraw.ImageDraw, pts: list[tuple[float, float]], fill, w: int) -> None:
    d.line([*pts, pts[0], pts[1]], fill=OUTLINE, width=w * 2, joint="curve")
    d.polygon(pts, fill=fill)


def _text_fit(d: ImageDraw.ImageDraw, text: str, font_path: Path, width: float, start: int) -> ImageFont.FreeTypeFont:
    size = start
    while size > 14:
        font = ImageFont.truetype(str(font_path), size)
        if d.textlength(text, font=font) <= width:
            return font
        size -= 3
    return ImageFont.truetype(str(font_path), size)


def _icon(kind: str, s: int, font_path: Path) -> Image.Image:
    """One symbol on a transparent square of side *s* (already at the supersampled size)."""
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = s / 2
    w = max(3, s // 22)
    if kind == "heart":
        _outlined(d, _heart_pts(c, c, s * 0.4), (255, 66, 110, 255), w)
        d.ellipse([c - s * 0.2, c - s * 0.24, c - s * 0.08, c - s * 0.14], fill=(255, 215, 225, 255))
    elif kind == "star":
        _outlined(d, _star_pts(c, c, s * 0.42), (255, 205, 40, 255), w)
    elif kind == "impact":  # the comic-book "BAM" burst
        _outlined(d, _star_pts(c, c, s * 0.47, n=11, inner=0.62), (255, 138, 40, 255), w)
        d.polygon(_star_pts(c, c, s * 0.33, n=11, inner=0.62), fill=(255, 226, 80, 255))
    elif kind == "sparkle":
        for cx, cy, r in ((c, c, 0.34), (c + s * 0.27, c - s * 0.24, 0.13), (c - s * 0.25, c + s * 0.24, 0.11)):
            _outlined(d, _star_pts(cx, cy, s * r, n=4, inner=0.26), (255, 228, 92, 255), max(2, w // 2))
    elif kind in ("question", "exclaim"):
        font = ImageFont.truetype(str(font_path), int(s * 0.82))
        ch = "?" if kind == "question" else "!"
        fill = (72, 170, 255, 255) if kind == "question" else (255, 96, 70, 255)
        bbox = d.textbbox((0, 0), ch, font=font)
        d.text((c - (bbox[0] + bbox[2]) / 2, c - (bbox[1] + bbox[3]) / 2), ch, font=font, fill=fill, stroke_width=w,
               stroke_fill=OUTLINE)
    elif kind == "idea":
        r = s * 0.27
        d.ellipse([c - r - w, c - r - s * 0.1 - w, c + r + w, c + r - s * 0.1 + w], fill=OUTLINE)
        d.ellipse([c - r, c - r - s * 0.1, c + r, c + r - s * 0.1], fill=(255, 226, 80, 255))
        d.rectangle([c - s * 0.1, c + s * 0.14, c + s * 0.1, c + s * 0.3], fill=OUTLINE)
        d.rectangle([c - s * 0.075, c + s * 0.17, c + s * 0.075, c + s * 0.27], fill=(180, 186, 200, 255))
        for a in (-150, -115, -90, -65, -30):
            x0, y0 = c + math.cos(math.radians(a)) * s * 0.33, c - s * 0.1 + math.sin(math.radians(a)) * s * 0.33
            x1, y1 = c + math.cos(math.radians(a)) * s * 0.44, c - s * 0.1 + math.sin(math.radians(a)) * s * 0.44
            d.line([x0, y0, x1, y1], fill=(255, 196, 40, 255), width=w)
    elif kind == "note":
        d.ellipse([s * 0.2, s * 0.6, s * 0.46, s * 0.82], fill=(120, 90, 240, 255), outline=OUTLINE, width=w // 2 + 1)
        d.rectangle([s * 0.41, s * 0.2, s * 0.47, s * 0.7], fill=OUTLINE)
        d.polygon([(s * 0.47, s * 0.2), (s * 0.78, s * 0.3), (s * 0.78, s * 0.44), (s * 0.47, s * 0.34)], fill=OUTLINE)
    elif kind == "sweat":
        r = s * 0.24
        d.polygon([(c, c - s * 0.4), (c - r, c + s * 0.05), (c + r, c + s * 0.05)], fill=(112, 196, 255, 255))
        d.ellipse([c - r, c - r + s * 0.08, c + r, c + r + s * 0.08], fill=(112, 196, 255, 255), outline=OUTLINE)
    elif kind == "zzz":
        font = ImageFont.truetype(str(font_path), int(s * 0.46))
        d.text((s * 0.12, s * 0.42), "Z", font=font, fill=(150, 170, 255, 255), stroke_width=w // 2, stroke_fill=OUTLINE)
        font2 = ImageFont.truetype(str(font_path), int(s * 0.32))
        d.text((s * 0.5, s * 0.22), "Z", font=font2, fill=(150, 170, 255, 255), stroke_width=w // 2, stroke_fill=OUTLINE)
    elif kind == "check":
        d.line([(s * 0.2, s * 0.54), (s * 0.42, s * 0.76), (s * 0.82, s * 0.26)], fill=OUTLINE, width=w * 5, joint="curve")
        d.line([(s * 0.2, s * 0.54), (s * 0.42, s * 0.76), (s * 0.82, s * 0.26)], fill=(90, 210, 90, 255), width=w * 3, joint="curve")
    elif kind == "cross":
        for a, b in (((s * 0.24, s * 0.24), (s * 0.76, s * 0.76)), ((s * 0.76, s * 0.24), (s * 0.24, s * 0.76))):
            d.line([a, b], fill=OUTLINE, width=w * 5)
            d.line([a, b], fill=(255, 84, 84, 255), width=w * 3)
    elif kind == "ball":
        r = s * 0.38
        d.ellipse([c - r - w, c - r - w, c + r + w, c + r + w], fill=OUTLINE)
        d.ellipse([c - r, c - r, c + r, c + r], fill=(240, 62, 62, 255))
        d.arc([c - r, c - r * 0.42, c + r, c + r * 0.42], 0, 180, fill=(255, 255, 255, 255), width=w)
        d.ellipse([c - r * 0.55, c - r * 0.65, c - r * 0.15, c - r * 0.3], fill=(255, 175, 175, 255))
    elif kind == "cookie":
        r = s * 0.38
        d.ellipse([c - r - w, c - r - w, c + r + w, c + r + w], fill=OUTLINE)
        d.ellipse([c - r, c - r, c + r, c + r], fill=(222, 160, 92, 255))
        for dx, dy in ((-0.15, -0.15), (0.14, -0.08), (-0.05, 0.1), (0.18, 0.17), (-0.2, 0.17)):
            d.ellipse([c + dx * s - s * 0.04, c + dy * s - s * 0.04, c + dx * s + s * 0.04, c + dy * s + s * 0.04],
                      fill=(92, 52, 28, 255))
    elif kind == "balloon":
        r = s * 0.28
        d.ellipse([c - r - w, c - r - s * 0.14 - w, c + r + w, c + r * 1.2 - s * 0.14 + w], fill=OUTLINE)
        d.ellipse([c - r, c - r - s * 0.14, c + r, c + r * 1.2 - s * 0.14], fill=(255, 92, 170, 255))
        d.line([(c, c + r * 1.2 - s * 0.14), (c + s * 0.05, s * 0.96)], fill=OUTLINE, width=w // 2 + 1)
    return img


@lru_cache(maxsize=64)
def sprite(kind: str, text: str, icon: str, size: int, font_path_str: str) -> Image.Image:
    """The finished sticker at its display size (largest side about *size* px)."""
    font_path = Path(font_path_str)
    s = size * SS
    if kind in ("word", "counter", "year"):
        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        font = _text_fit(probe, text, font_path, s * 1.9, int(s * 0.58))
        stroke = max(4, font.size // 8)
        box = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
        w, h = box[2] - box[0] + 12, box[3] - box[1] + 12
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fill = {"counter": (255, 214, 64, 255), "year": (255, 244, 224, 255)}.get(kind, (255, 112, 90, 255))
        ImageDraw.Draw(img).text((6 - box[0], 6 - box[1]), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=OUTLINE)
    elif kind in ("thought", "speech"):
        w, h = int(s * 1.5), int(s * 1.25)
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        lw = max(4, s // 40)
        body = (0, 0, w - 1, int(h * 0.8))
        d.ellipse(body, fill=OUTLINE)
        inset = lw * 2
        d.ellipse((inset, inset, w - 1 - inset, int(h * 0.8) - inset), fill=WHITE)
        if kind == "thought":
            for cx, cy, r in ((0.22, 0.86, 0.075), (0.11, 0.97, 0.042)):
                x, y, rr = w * cx, h * cy, h * r
                d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=WHITE, outline=OUTLINE, width=lw)
        else:
            d.polygon([(w * 0.2, h * 0.68), (w * 0.34, h * 0.76), (w * 0.12, h * 0.98)], fill=OUTLINE)
            d.polygon([(w * 0.23, h * 0.69), (w * 0.31, h * 0.74), (w * 0.16, h * 0.9)], fill=WHITE)
        if text:
            font = _text_fit(d, text, font_path, w * 0.74, int(h * 0.3))
            box = d.textbbox((0, 0), text, font=font)
            d.text(((w - box[0] - box[2]) / 2, h * 0.4 - (box[1] + box[3]) / 2), text, font=font, fill=OUTLINE)
        elif icon in ICONS:
            art = _icon(icon, int(h * 0.62), font_path)
            img.alpha_composite(art, ((w - art.width) // 2, int(h * 0.09)))
    else:
        img = _icon(kind, s, font_path)
    return img.resize((max(1, img.width // SS), max(1, img.height // SS)), Image.LANCZOS)


def track_at(track: Sequence[Sequence[float]], t: float) -> tuple[float, float]:
    """Where an overlay is at *t*: straight lines between the track's samples."""
    if t <= track[0][0]:
        return float(track[0][1]), float(track[0][2])
    for a, b in zip(track, track[1:], strict=False):
        if a[0] <= t <= b[0]:
            u = (t - a[0]) / max(1e-6, b[0] - a[0])
            return a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u
    return float(track[-1][1]), float(track[-1][2])


def _back_ease(u: float) -> float:
    c1 = 1.70158
    return 1 + (c1 + 1) * (u - 1) ** 3 + c1 * (u - 1) ** 2


def pop_state(t: float, t0: float, t1: float) -> tuple[float, float]:
    """(scale, alpha): pops in with an overshoot, fades out at the end."""
    if not t0 <= t < t1:
        return 0.0, 0.0
    u = (t - t0) / POP_IN
    scale = _back_ease(min(1.0, u))
    alpha = min(1.0, u * 4)
    left = t1 - t
    if left < FADE_OUT:
        alpha *= left / FADE_OUT
    return max(0.05, scale), max(0.0, alpha)


def _paste(frame: Image.Image, piece: Image.Image, cx: float, cy: float, alpha: float = 1.0) -> None:
    if alpha < 0.995:
        piece = piece.copy()
        piece.putalpha(piece.getchannel("A").point(lambda v, a=alpha: int(v * a)))
    x, y = int(cx - piece.width / 2), int(cy - piece.height / 2)
    left, top = max(0, -x), max(0, -y)
    right, bottom = min(piece.width, frame.width - x), min(piece.height, frame.height - y)
    if right <= left or bottom <= top:
        return
    if (left, top, right, bottom) != (0, 0, piece.width, piece.height):
        piece = piece.crop((left, top, right, bottom))
    frame.alpha_composite(piece, (x + left, y + top))


def _confetti(frame: Image.Image, o: Mapping[str, Any], t: float) -> None:
    rng = random.Random(int(o["t0"] * 1000) + 7)
    w, h = frame.size
    d = ImageDraw.Draw(frame, "RGBA")
    u = t - float(o["t0"])
    left = float(o["t1"]) - t
    alpha = int(255 * min(1.0, left / 0.5))
    size = w * 0.016 * float(o.get("scale") or 1.0)
    for _ in range(int(150 * float(o.get("density") or 1.0))):
        x0, delay, speed, drift, spin, phase = (rng.random(), rng.random() * 0.9, 0.34 + rng.random() * 0.34,
                                                rng.uniform(-0.05, 0.05), 3 + rng.random() * 6, rng.random() * 6.28)
        col = CONFETTI[rng.randrange(len(CONFETTI))]
        v = u - delay
        if v < 0:
            continue
        y = (-0.05 + speed * v) * h
        if y > h * 1.05:
            continue
        x = (x0 + drift * math.sin(v * 2.4 + phase)) * w
        k = abs(math.cos(v * spin + phase))
        a, b = size, size * (0.25 + 0.75 * k)
        ang = phase + v * 1.7
        ca, sa = math.cos(ang), math.sin(ang)
        d.polygon([(x + sx * a * ca - sy * b * sa, y + sx * a * sa + sy * b * ca)
                   for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], fill=(*col, alpha))


def _burst(frame: Image.Image, o: Mapping[str, Any], t: float, font: str, base: int) -> None:
    kind = "heart" if o["kind"] == "hearts_burst" else "star"
    cx, cy = track_at(o["track"], t)
    rng = random.Random(int(float(o["t0"]) * 1000) + 3)
    u = t - float(o["t0"])
    dur = float(o["t1"]) - float(o["t0"])
    w, h = frame.size
    for _ in range(9):
        ang = rng.uniform(-math.pi, 0.15)
        speed = rng.uniform(0.11, 0.24)
        size = int(base * rng.uniform(0.32, 0.6))
        delay = rng.random() * 0.12
        v = u - delay
        if v <= 0:
            continue
        x = cx * w + math.cos(ang) * speed * w * v * 1.9
        y = cy * h + math.sin(ang) * speed * w * v * 1.9 + 0.06 * h * v * v
        scale, alpha = pop_state(t, float(o["t0"]) + delay, float(o["t0"]) + dur)
        s = max(4, int(size * scale))
        art = sprite(kind, "", "", s - s % 2 + 2, font)
        _paste(frame, art, x, y, alpha)


def _punch(frame: Image.Image, u: float, amount: float) -> Image.Image:
    """A snap zoom onto the action that eases back: a whole-picture accent that needs no re-render."""
    zoom = 1.0 + amount * (u / 0.18 if u < 0.18 else (1.0 - (u - 0.18) / 0.82) ** 2)
    w, h = frame.size
    cw, ch = int(w / zoom), int(h / zoom)
    box = ((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch)
    return frame.crop(box).resize((w, h), Image.BILINEAR)


def _shake(frame: Image.Image, u: float, amount: float, t: float) -> Image.Image:
    """A decaying camera shake on an impact; slightly zoomed in, so the edges never show."""
    w, h = frame.size
    decay = (1.0 - u) ** 2
    dx = amount * w * 0.03 * decay * math.sin(t * 61.0)
    dy = amount * w * 0.03 * decay * math.cos(t * 47.0)
    zoom = 1.0 + 0.05 * amount
    cw, ch = w / zoom, h / zoom
    left, top = (w - cw) / 2 + dx, (h - ch) / 2 + dy
    return frame.transform((w, h), Image.AFFINE, (cw / w, 0, left, 0, ch / h, top), Image.BILINEAR)


def _whip(frame: Image.Image, weight: float) -> Image.Image:
    """A whip pan: a sideways smear, strongest at the cut. It carries the eye from one place to the next."""
    a = np.asarray(frame.convert("RGB"), dtype=np.float32)
    step = int(frame.width * 0.035 * weight)
    if step < 1:
        return frame
    n = 7
    out = sum(np.roll(a, i * step, axis=1) for i in range(n)) / n
    return Image.fromarray(out.astype(np.uint8), "RGB").convert("RGBA")


def _speed_lines(frame: Image.Image, o: Mapping[str, Any], t: float) -> None:
    """White streaks rushing past. They change every other frame, never as a flash."""
    w, h = frame.size
    cx, cy = track_at(o["track"], t)
    rng = random.Random(int(t * 12) * 31 + 5)
    d = ImageDraw.Draw(frame, "RGBA")
    left = float(o["t1"]) - t
    alpha = int(120 * min(1.0, left / 0.2, (t - float(o["t0"])) / 0.08 + 0.2))
    for _ in range(26):
        ang = rng.uniform(0, 2 * math.pi)
        r0 = rng.uniform(0.36, 0.5) * h
        r1 = r0 + rng.uniform(0.2, 0.5) * h
        wd = rng.uniform(0.004, 0.012) * h
        x0, y0 = cx * w + math.cos(ang) * r0, cy * h + math.sin(ang) * r0 * 0.9
        x1, y1 = cx * w + math.cos(ang) * r1, cy * h + math.sin(ang) * r1 * 0.9
        nx, ny = -math.sin(ang) * wd, math.cos(ang) * wd
        d.polygon([(x0, y0), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny)], fill=(255, 255, 255, alpha))


def _dust(frame: Image.Image, o: Mapping[str, Any], t: float) -> None:
    """Puffs where someone lands or skids."""
    w, h = frame.size
    cx, cy = track_at(o["track"], t)
    u = (t - float(o["t0"])) / max(0.01, float(o["t1"]) - float(o["t0"]))
    rng = random.Random(int(float(o["t0"]) * 1000) + 11)
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    for _ in range(8):
        ang = rng.uniform(math.pi, 2 * math.pi)
        dist = rng.uniform(0.04, 0.17) * w * (0.3 + u)
        r = rng.uniform(0.02, 0.05) * w * (0.5 + u * 1.2)
        x, y = cx * w + math.cos(ang) * dist * 1.4, cy * h + math.sin(ang) * dist * 0.45
        a = int(215 * (1 - u) ** 1.3)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(246, 238, 222, a))
    frame.alpha_composite(layer)


def draw_overlays(frame: Image.Image, overlays: Sequence[Mapping[str, Any]], t: float, font_path: Path) -> Image.Image:
    """Everything active at *t*, on *frame*. Returns the frame: picture moves (zoom, shake, whip) replace it."""
    w, h = frame.size
    base = int(w * 0.21)
    font = str(font_path)
    for o in overlays:
        t0, t1 = float(o["t0"]), float(o["t1"])
        if t0 <= t < t1 and o["kind"] in FRAME_FX:
            u = (t - t0) / max(0.01, t1 - t0)
            amount = float(o.get("scale") or 1.0)
            if o["kind"] == "punch":
                frame = _punch(frame, u, 0.14 * amount)
            elif o["kind"] == "shake":
                frame = _shake(frame, u, amount, t)
            elif o["kind"] == "fade":  # down to black, gently at both ends
                k = u * u * (3 - 2 * u)
                alpha = frame.getchannel("A")
                frame = Image.blend(frame.convert("RGB"), Image.new("RGB", frame.size, (0, 0, 0)), k).convert("RGBA")
                frame.putalpha(alpha)
            else:
                frame = _whip(frame, amount * (1.0 - abs(2 * u - 1.0)))
    for o in overlays:
        t0, t1 = float(o["t0"]), float(o["t1"])
        if not t0 <= t < t1:
            continue
        kind = str(o["kind"])
        if kind in FRAME_FX:
            continue
        if kind == "speed_lines":
            _speed_lines(frame, o, t)
            continue
        if kind == "dust":
            _dust(frame, o, t)
            continue
        if kind == "confetti":
            _confetti(frame, o, t)
            continue
        if kind in ("hearts_burst", "stars_burst"):
            _burst(frame, o, t, font, base)
            continue
        x, y = track_at(o["track"], t)
        scale, alpha = (1.0, 1.0) if kind == "year" else pop_state(t, t0, t1)  # a running date changes several times a second
        size = int(base * float(o.get("scale") or 1.0))
        art = sprite(kind, str(o.get("text") or ""), str(o.get("icon") or ""), size, font)
        k = max(0.05, scale)
        if abs(k - 1.0) > 0.01:
            art = art.resize((max(1, int(art.width * k)), max(1, int(art.height * k))), Image.BILINEAR)
        bob = math.sin((t - t0) * 5.0) * 0.006 * h if kind not in ("word", "counter", "year") else 0.0
        rise = (t - t0) * 0.02 * h if kind in ("counter", "heart", "note", "zzz", "sparkle", "star", "balloon") else 0.0
        _paste(frame, art, x * w, y * h + bob - rise, alpha)
    return frame


__all__ = ["FRAME_FX", "ICONS", "KINDS", "draw_overlays", "pop_state", "sprite", "track_at"]
