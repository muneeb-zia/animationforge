"""A painted plate that moves like a filmed shot.

One picture plus its depth map is enough for a real camera move: near things slide further than far things, so the
plate reads as a place and not a slideshow. On top of that the plate gets the things that never hold still in a filmed
scene: drifting cloud, moving water, rain, spray, a lamp that flickers, lightning.

A shot's ``doc`` (all optional but ``image``):

    zoom [a, b], pan [[x0, y0], [x1, y1]] (fractions of the frame), parallax (fraction of the frame), dolly, focus (0 far, 1 near),
    sky_drift (fraction of the frame per second, cloud only), water {"from": y, "amount": px}, shake (px),
    fx [{"kind": "rain" | "snow" | "dust" | "embers" | "mist", "amount": 1.0}], flicker (0-1), flash [seconds...], dim (0-1 darkens the shot)
"""

from __future__ import annotations

import subprocess
import zlib
from pathlib import Path
from typing import Any

import cv2
import numpy as np


def _ease(u: float) -> float:
    return u * u * (3 - 2 * u)


def _smooth(x: np.ndarray, a: float, b: float) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _noise(rng: np.random.Generator, w: int, h: int, cell: int) -> np.ndarray:
    """Soft random field, -1 to 1, tiling, a little bigger than the frame so it can be scrolled."""
    small = rng.standard_normal((max(2, h // cell), max(2, w // cell))).astype(np.float32)
    out = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(out / 1.6, -1.0, 1.0)


class _Streaks:
    """Rain, snow, dust or embers: points that fall or rise, wrapping round the frame."""

    def __init__(self, kind: str, amount: float, w: int, h: int, seed: int) -> None:
        self.kind, self.w, self.h = kind, w, h
        rng = np.random.default_rng(seed)
        n = int({"rain": 900, "snow": 420, "dust": 150, "embers": 90}[kind] * amount)
        self.x, self.y = rng.uniform(0, w, n), rng.uniform(0, h, n)
        self.near = rng.uniform(0.25, 1.0, n)
        self.phase = rng.uniform(0, 6.28, n)

    def draw(self, t: float, layer: np.ndarray) -> None:
        w, h = self.w, self.h
        if self.kind == "rain":
            x = (self.x + 520 * t * self.near) % w
            y = (self.y + 2300 * t * self.near) % h
            for px, py, n in zip(x, y, self.near, strict=True):
                cv2.line(layer, (int(px), int(py)), (int(px - 15 * n), int(py - 66 * n)), float(0.22 + 0.5 * n), 1 + int(n > 0.8), cv2.LINE_AA)
            return
        if self.kind == "snow":
            x = (self.x + 150 * t * self.near + 26 * np.sin(t * 1.4 + self.phase)) % w
            y = (self.y + 260 * t * self.near) % h
            size = 1 + 3 * self.near
            bright = 0.35 + 0.55 * self.near
        elif self.kind == "dust":
            x = (self.x + 14 * t * self.near + 12 * np.sin(t * 0.7 + self.phase)) % w
            y = (self.y - 10 * t * self.near + 9 * np.cos(t * 0.5 + self.phase)) % h
            size = 1 + 2 * self.near
            bright = 0.12 + 0.28 * self.near * (0.6 + 0.4 * np.sin(t * 1.5 + self.phase))
        else:
            x = (self.x + 40 * np.sin(t * 1.1 + self.phase)) % w
            y = (self.y - 260 * t * self.near) % h
            size = 1 + 2 * self.near
            bright = 0.5 + 0.5 * self.near
        for px, py, s, b in zip(x, y, size, bright, strict=True):
            cv2.circle(layer, (int(px), int(py)), int(s), float(b), -1, cv2.LINE_AA)


def plate_frames(image: Path, depth: Path | None, seconds: float, fps: float, size: tuple[int, int], doc: dict[str, Any], only: float | None = None) -> Any:
    """Yield BGR frames. ``only``: just the one frame at that fraction of the shot."""
    w, h = size
    img = cv2.imread(str(image), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(image)
    # Everything is sampled from a plate well above frame size, so the push-in stays sharp.
    grow = max(w * 1.3 / img.shape[1], h * 1.3 / img.shape[0], 1.0)
    img = cv2.resize(img, None, fx=grow, fy=grow, interpolation=cv2.INTER_LANCZOS4)
    blur = cv2.GaussianBlur(img, (0, 0), 1.4)
    img = cv2.addWeighted(img, 1.5, blur, -0.5, 0)
    src_h, src_w = img.shape[:2]
    if depth is not None and depth.is_file():
        d = cv2.imread(str(depth), cv2.IMREAD_GRAYSCALE)
        d = cv2.resize(d, (src_w, src_h), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
        d = cv2.GaussianBlur(d, (0, 0), max(src_w, src_h) / 220)  # soft edges stretch instead of tearing
    else:
        d = np.full((src_h, src_w), 0.5, np.float32)
    n = max(1, int(round(seconds * fps)))
    z0, z1 = doc.get("zoom", [1.06, 1.16])
    pan = doc.get("pan", [[0.0, 0.0], [0.0, 0.0]])
    par = float(doc.get("parallax", 0.03)) * w
    dolly = float(doc.get("dolly", 0.1))
    focus = float(doc.get("focus", 0.5))
    base = min(src_w / w, src_h / h)
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32) - (w - 1) / 2, np.arange(h, dtype=np.float32) - (h - 1) / 2)
    seed = zlib.crc32(image.name.encode()) % 100000
    rng = np.random.default_rng(seed)
    drift = float(doc.get("sky_drift", 0.0)) * w
    sky = _smooth(1.0 - d, 0.72, 0.97) if drift else None  # far away only: Depth Anything calls near 1
    water = doc.get("water")
    field_x = _noise(rng, src_w, src_h, 34) if water else None
    field_y = _noise(rng, src_w, src_h, 22) if water else None
    grain = rng.standard_normal((h, w)).astype(np.float32)
    v = 1.0 - 0.34 * _smooth(np.sqrt((xx / (w / 2)) ** 2 + (yy / (h / 2)) ** 2), 0.75, 1.5)
    effects = [(_Streaks(f["kind"], float(f.get("amount", 1.0)), w, h, seed + i), f) for i, f in enumerate(doc.get("fx", [])) if f["kind"] != "mist"]
    mists = [f for f in doc.get("fx", []) if f["kind"] == "mist"]
    fog = _noise(rng, w * 2, h, 90) * 0.5 + _noise(rng, w * 2, h, 26) * 0.25 + 0.5 if mists else None
    flashes = [float(t) for t in doc.get("flash", [])]
    flicker = float(doc.get("flicker", 0.0))
    dim = 1.0 - float(doc.get("dim", 0.0))
    shake = float(doc.get("shake", 0.0))
    wanted = range(n) if only is None else [int(round(only * (n - 1)))]
    for f in wanted:
        t = f / fps
        u = _ease(f / max(1, n - 1))
        z = z0 + (z1 - z0) * u
        px, py = pan[0][0] + (pan[1][0] - pan[0][0]) * u, pan[0][1] + (pan[1][1] - pan[0][1]) * u
        sway = u - 0.5
        jolt = shake * np.array([np.sin(t * 37.0 + 1.0) + 0.6 * np.sin(t * 91.0), np.cos(t * 41.0) + 0.6 * np.sin(t * 73.0 + 2.0)]) if shake else np.zeros(2)
        cx, cy = src_w / 2 + (px * w + jolt[0]) * base, src_h / 2 + (py * h + jolt[1]) * base
        sx, sy = xx / z, yy / z
        for _ in range(2):  # depth has to be read where the ray actually lands
            near = cv2.remap(d, cx + sx * base, cy + sy * base, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) - focus
            scale = 1.0 / (1.0 + dolly * sway * near)
            sx = xx / z * scale - par * sway * near / z
            sy = yy / z * scale
        map_x, map_y = cx + sx * base, cy + sy * base
        if sky is not None:
            local = cv2.remap(sky, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            map_x = map_x + local * drift * base * t
        if water:
            from_y = float(water.get("from", 0.55)) * h - h / 2
            amount = float(water.get("amount", 5.0)) * base
            mask = _smooth(yy, from_y, from_y + h * 0.12)
            shift = int(70 * t * base)
            map_x = map_x + np.roll(cv2.resize(field_x, (w, h)), shift, axis=1) * mask * amount
            map_y = map_y + np.roll(cv2.resize(field_y, (w, h)), int(shift * 0.6), axis=0) * mask * amount * 0.7
        frame = cv2.remap(img, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255.0
        light = dim * (1.0 + flicker * (0.5 * np.sin(t * 13.0 + 1.0) + 0.3 * np.sin(t * 29.0) + 0.2 * np.sin(t * 57.0 + 2.0)))
        frame *= light
        for fx in mists:
            scroll = int((t * 90 * float(fx.get("speed", 1.0))) % w)
            layer = fog[:, scroll:scroll + w]
            low = _smooth(yy, -0.1 * h, 0.5 * h) if fx.get("low", True) else 1.0
            veil = np.clip((layer - 0.42) * 2.2, 0.0, 1.0) * low * float(fx.get("amount", 0.5))
            frame = frame * (1 - veil[..., None]) + veil[..., None] * np.array([0.72, 0.7, 0.68], np.float32)
        for streaks, fx in effects:
            layer = np.zeros((h, w), np.float32)
            streaks.draw(t, layer)
            if streaks.kind in ("snow", "dust"):
                layer = cv2.GaussianBlur(layer, (0, 0), 1.3)
            tint = np.array([0.45, 0.72, 1.0], np.float32) if streaks.kind == "embers" else np.array([1.0, 0.97, 0.92], np.float32)
            frame = np.clip(frame + layer[..., None] * tint * float(fx.get("gain", 0.42)), 0.0, 1.0)
        for at in flashes:
            if t >= at:
                k = np.exp(-(t - at) / 0.1) + 0.45 * np.exp(-max(0.0, t - at - 0.14) / 0.08) * (t > at + 0.14)
                frame = np.clip(frame + k * 0.75 * np.array([1.0, 0.92, 0.84], np.float32) * (0.35 + frame), 0.0, 1.0)
        frame = frame * v[..., None]
        frame = frame + (np.roll(grain, f * 137, axis=0)[..., None] * 0.012)
        yield (np.clip(frame, 0.0, 1.0) * 255).astype(np.uint8)


def render_plate(image: Path, depth: Path | None, out: Path, seconds: float, fps: float, size: tuple[int, int], doc: dict[str, Any], ffmpeg: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h = size
    cmd = [ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for frame in plate_frames(image, depth, seconds, fps, size, doc):
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")


def plate_still(image: Path, depth: Path | None, out: Path, seconds: float, fps: float, size: tuple[int, int], doc: dict[str, Any], at: float) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    frame = next(iter(plate_frames(image, depth, seconds, fps, size, doc, only=at)))
    cv2.imwrite(str(out), frame)
