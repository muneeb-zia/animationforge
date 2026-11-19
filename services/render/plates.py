"""A painted plate that moves like a filmed shot.

One picture plus its depth map is enough for a real camera move: near things slide further than far things, so the
plate reads as a place and not a slideshow. On top of that the plate gets the things that never hold still in a filmed
scene: drifting cloud, moving water, rain, spray, a lamp that flickers, lightning.

A shot's ``doc`` (all optional but ``image``):

    zoom [a, b], pan [[x0, y0], [x1, y1]] (fractions of the frame), parallax (fraction of the frame), dolly, focus (0 far, 1 near),
    sky_drift (fraction of the frame per second, cloud only), water {"from": y, "to": y, "left": x, "amount": px}, shake (px),
    fx [{"kind": "rain" | "snow" | "dust" | "embers" | "mist", "amount": 1.0}], flicker (0-1), flash [seconds...], dim (0-1 darkens the shot)
"""

from __future__ import annotations

import subprocess
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ENGINE = 3  # bump when this file changes what it draws: it is part of every rendered shot's cache key
DOC_KEYS = {"kind", "image", "seconds", "zoom", "pan", "parallax", "dolly", "focus", "sky_drift", "water", "shake", "fx", "flicker", "flash", "dim", "motion", "motion_seed"}
FX_KINDS = {"rain", "snow", "dust", "embers", "mist"}
SPECKLE_LIMIT = 1.2  # good plates measured 0.36-0.95, the one that broke up into glitter 1.43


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
        n = int({"rain": 420, "snow": 420, "dust": 150, "embers": 90}[kind] * amount)
        self.x, self.y = rng.uniform(0, w, n), rng.uniform(0, h, n)
        self.near = rng.uniform(0.25, 1.0, n)
        self.phase = rng.uniform(0, 6.28, n)

    def draw(self, t: float, layer: np.ndarray) -> None:
        w, h = self.w, self.h
        if self.kind == "rain":
            x = (self.x + 520 * t * self.near) % w
            y = (self.y + 2300 * t * self.near) % h
            for px, py, n in zip(x, y, self.near, strict=True):
                cv2.line(layer, (int(px), int(py)), (int(px - 9 * n), int(py - 42 * n)), float(0.12 + 0.34 * n), 1, cv2.LINE_AA)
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


class _Weather:
    """Mist, falling things and lightning over a finished frame: the same layer for a filmed plate and for a generated clip."""

    def __init__(self, doc: dict[str, Any], w: int, h: int, seed: int, rng: np.random.Generator) -> None:
        fx = doc.get("fx", [])
        self.w, self.h = w, h
        self.effects = [(_Streaks(f["kind"], float(f.get("amount", 1.0)), w, h, seed + i), f) for i, f in enumerate(fx) if f["kind"] != "mist"]
        self.mists = [f for f in fx if f["kind"] == "mist"]
        self.fog = cv2.GaussianBlur(_noise(rng, w * 2, h, 240) * 0.34 + _noise(rng, w * 2, h, 110) * 0.12, (0, 0), 44) + 0.5 if self.mists else None  # wide and low in contrast: a sharp-edged veil reads as blotches
        self.flashes = [float(t) for t in doc.get("flash", [])]
        self.yy = np.repeat(np.arange(h, dtype=np.float32)[:, None] - (h - 1) / 2, w, axis=1)

    def apply(self, frame: np.ndarray, t: float) -> np.ndarray:
        """``frame`` is float BGR, 0 to 1."""
        for fx in self.mists:
            scroll = int((t * 90 * float(fx.get("speed", 1.0))) % self.w)
            layer = self.fog[:, scroll:scroll + self.w]
            low = _smooth(self.yy, -0.1 * self.h, 0.5 * self.h) if fx.get("low", True) else 1.0
            veil = _smooth(layer, 0.12, 0.88) * low * float(fx.get("amount", 0.5))
            frame = frame * (1 - veil[..., None]) + veil[..., None] * np.array([0.72, 0.7, 0.68], np.float32)
        for streaks, fx in self.effects:
            layer = np.zeros((self.h, self.w), np.float32)
            streaks.draw(t, layer)
            if streaks.kind in ("snow", "dust"):
                layer = cv2.GaussianBlur(layer, (0, 0), 1.3)
            tint = np.array([0.45, 0.72, 1.0], np.float32) if streaks.kind == "embers" else np.array([1.0, 0.97, 0.92], np.float32)
            frame = np.clip(frame + layer[..., None] * tint * float(fx.get("gain", 0.42)), 0.0, 1.0)
        for at in self.flashes:
            if t >= at:
                k = np.exp(-(t - at) / 0.1) + 0.45 * np.exp(-max(0.0, t - at - 0.14) / 0.08) * (t > at + 0.14)
                frame = np.clip(frame + k * 0.75 * np.array([1.0, 0.92, 0.84], np.float32) * (0.35 + frame), 0.0, 1.0)
        return frame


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
    weather = _Weather(doc, w, h, seed, rng)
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
        cx, cy = float(src_w / 2 + (px * w + jolt[0]) * base), float(src_h / 2 + (py * h + jolt[1]) * base)  # plain floats: cv2.remap refuses float64 maps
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
            amount = float(water.get("amount", 5.0)) * base
            on_x, on_y = map_x / src_w, map_y / src_h  # fractions of the painted picture, so the ripple stays on the sea while the camera moves
            start = float(water.get("from", 0.55))
            mask = _smooth(on_y, start, start + 0.12)  # keep this off anything solid: a hull or a railing melts under it
            if "to" in water:
                mask = mask * (1.0 - _smooth(on_y, float(water["to"]) - 0.08, float(water["to"])))
            if "left" in water:
                mask = mask * _smooth(on_x, float(water["left"]), float(water["left"]) + 0.1)
            shift = int(70 * t * base)
            map_x = map_x + np.roll(cv2.resize(field_x, (w, h)), shift, axis=1) * mask * amount
            map_y = map_y + np.roll(cv2.resize(field_y, (w, h)), int(shift * 0.6), axis=0) * mask * amount * 0.7
        frame = cv2.remap(img, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255.0
        light = dim * (1.0 + flicker * (0.5 * np.sin(t * 13.0 + 1.0) + 0.3 * np.sin(t * 29.0) + 0.2 * np.sin(t * 57.0 + 2.0)))
        frame *= light
        frame = weather.apply(frame, t)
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


CLIP_LEAD = 2  # the first frames of a generated clip come out in a slightly different colour


def _lab_stats(frame: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
    return np.concatenate([lab.reshape(-1, 3).mean(axis=0), lab.reshape(-1, 3).std(axis=0)])


CLIP_DOC_KEYS = {"fx", "flash"}  # what a generated clip can still take: it brings its own camera, so moves and ripples do not apply


def finish_clip(clip: Path, reference: Path, out: Path, seconds: float, fps: float, size: tuple[int, int], ffmpeg: str, doc: dict[str, Any] | None = None) -> int:
    """A generated clip, made to sit with the painted shots. Its colour is pulled back to the plate's, because the model drifts brighter as a clip goes on.
    ``doc`` may add the plates' weather on top (``fx``, ``flash`` in seconds)."""
    w, h = size
    want = max(1, int(round(seconds * fps)))
    cap = cv2.VideoCapture(str(clip))
    frames: list[np.ndarray] = []
    while len(frames) < want + CLIP_LEAD and (grabbed := cap.read())[0]:
        frames.append(grabbed[1])
    cap.release()
    if not frames:
        raise ValueError(f"no frames in {clip}")
    frames = frames[min(CLIP_LEAD, max(0, len(frames) - 1)):][:want]
    plate = cv2.imread(str(reference), cv2.IMREAD_COLOR)
    if plate is None:
        raise FileNotFoundError(reference)
    target = _lab_stats(cv2.resize(plate, (frames[0].shape[1], frames[0].shape[0]), interpolation=cv2.INTER_AREA))
    stats = np.stack([_lab_stats(f) for f in frames])
    window = min(9, len(frames) | 1)
    kernel = np.ones(window, np.float32) / window  # slow changes only: the correction must not flicker
    pad = window // 2
    smooth = np.stack([np.convolve(np.pad(stats[:, c], pad, mode="edge"), kernel, mode="valid") for c in range(6)], axis=1)
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32) - (w - 1) / 2, np.arange(h, dtype=np.float32) - (h - 1) / 2)
    edge = 1.0 - 0.34 * _smooth(np.sqrt((xx / (w / 2)) ** 2 + (yy / (h / 2)) ** 2), 0.75, 1.5)
    seed = zlib.crc32(clip.name.encode()) % 100000
    rng = np.random.default_rng(seed)
    grain = rng.standard_normal((h, w)).astype(np.float32)
    weather = _Weather(doc or {}, w, h, seed, rng)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(want):
        frame = frames[min(i, len(frames) - 1)]  # a clip that came out short holds its last frame
        now = smooth[min(i, len(frames) - 1)]
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        gain = np.clip(target[3:] / np.maximum(now[3:], 1.0), 0.7, 1.4)
        lab = (lab - now[:3]) * gain + target[:3]
        graded = cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)
        soft = cv2.GaussianBlur(graded, (0, 0), 0.6)  # takes out the model's fine mesh pattern before it is enlarged
        big = cv2.resize(soft, (w, h), interpolation=cv2.INTER_LANCZOS4)
        big = cv2.addWeighted(big, 1.45, cv2.GaussianBlur(big, (0, 0), 1.8), -0.45, 0).astype(np.float32) / 255.0
        big = weather.apply(big, i / fps)
        big = big * edge[..., None] + np.roll(grain, i * 137, axis=0)[..., None] * 0.012
        proc.stdin.write((np.clip(big, 0.0, 1.0) * 255).astype(np.uint8).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")
    return want


def lay_weather(clip: Path, out: Path, fps: float, doc: dict[str, Any], ffmpeg: str) -> int:
    """The plates' weather (``fx``, ``flash`` in seconds) over any finished clip, a 3D shot say. Nothing else about it changes."""
    cap = cv2.VideoCapture(str(clip))
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if not w or not h:
        cap.release()
        raise ValueError(f"cannot read {clip}")
    seed = zlib.crc32(clip.name.encode()) % 100000
    weather = _Weather(doc, w, h, seed, np.random.default_rng(seed))
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    n = 0
    while (grabbed := cap.read())[0]:
        frame = weather.apply(grabbed[1].astype(np.float32) / 255.0, n / fps)
        proc.stdin.write((np.clip(frame, 0.0, 1.0) * 255).astype(np.uint8).tobytes())
        n += 1
    cap.release()
    proc.stdin.close()
    if proc.wait() != 0 or not n:
        raise RuntimeError(f"ffmpeg failed for {out}")
    return n


TAKE_TINT = 8.0     # colour cast against the plate: the worst of 12 good takes was 4.1, the one that blew up 38
TAKE_SPREAD = 3.0    # how much wider the colours spread than the plate's: good at most 1.96, blown up 12.8
TAKE_DETAIL = 0.6    # fine detail left, against the plate: good never under 0.62 (a storm), melted or blown up 0.10 to 0.36, a soft smeared boat 0.51
TAKE_LIKENESS = 0.5  # correlation with the plate's picture: good never under 0.77, blown up -0.87
# A smooth new shape that the picture never had: Wan 2.2 floated pale blue orbs over Roanoke's trees (2026-11-15). On a
# 136 x 240 grid, a patch brighter (L +25) and of another colour (ab +14) than the plate there; an orb is solid and evenly
# lit, while spray, surf, a walking man and flags are ragged, textured or small. Measured on 45 takes of 3 Shorts: the orb
# takes 125-616 cells (texture read inside the edge); no good take had a solid, even shape of 120 cells.
BLOB_GRID = (136, 240)
BLOB_CELLS = 120
BLOB_SOLIDITY = 0.9
BLOB_TEXTURE = 8.0
# Doubts: a take the checks keep but a person should look at. Wan 2.2 once broke an island into 16 px blocks and sideways
# streaks (2026-11-19) and every refusal above passed it: stripes add fine detail instead of taking it away. On 94 takes of
# ten Shorts, two numbers stood out for it without refusing a good take: the spread of its colours (2.40; good takes at
# most 1.68 here, 1.96 in the first study) and how much its rows ripple against the picture's (3.16; its milder twin
# 2.64; good takes at most 2.49). The margins are too thin to refuse a take on, which costs a nine-minute retake, and
# wide enough to ask a person, which costs a glance at the takes review.
DOUBT_SPREAD = 2.0
DOUBT_RIPPLE = 2.6
RIPPLE_SIGMA = 6.0   # rows: a ripple finer than this is a stripe, coarser is the picture's own shading
RIPPLE_FLOOR = 0.05  # a plate with almost no ripple of its own (a smooth sky) counts as this much


def ripple(image: np.ndarray) -> float:
    """How much the rows' brightness ripples against its own smooth course: horizontal stripes and scan lines."""
    rows = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32).mean(axis=1).reshape(-1, 1)
    smooth = cv2.GaussianBlur(rows, (1, 0), RIPPLE_SIGMA)
    return float(np.sqrt(((rows - smooth) ** 2).mean()))


def frames_at(clip: Path, fractions: Sequence[float], folder: Path) -> list[Path]:
    """PNG stills of *clip* at each fraction of its length, written to *folder*."""
    cap = cv2.VideoCapture(str(clip))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    out: list[Path] = []
    for i, f in enumerate(fractions):
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(max(0, n - 1), int(round(f * (n - 1)))))
        ok, image = cap.read()
        if not ok:
            cap.release()
            raise ValueError(f"no frame at {f:.2f} of {clip}")
        path = folder / f"frame_{i:02d}.png"
        cv2.imwrite(str(path), image)
        out.append(path)
    cap.release()
    return out


def measure_take(clip: Path, reference: Path) -> dict[str, Any]:
    """Did a generated clip stay the picture it was made from? This finds takes that blew up or melted. A ship that grows a new sail passes, so the director still looks."""
    cap = cv2.VideoCapture(str(clip))
    frames: list[np.ndarray] = []
    while (grabbed := cap.read())[0]:
        frames.append(grabbed[1])
    cap.release()
    if not frames:
        raise ValueError(f"no frames in {clip}")
    lead = min(CLIP_LEAD, len(frames) - 1)
    frames = frames[lead:]
    plate = cv2.imread(str(reference), cv2.IMREAD_COLOR)
    if plate is None:
        raise FileNotFoundError(reference)
    plate = cv2.resize(plate, (frames[0].shape[1], frames[0].shape[0]), interpolation=cv2.INTER_AREA)

    def overview(image: np.ndarray) -> np.ndarray:
        small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (68, 120), interpolation=cv2.INTER_AREA).astype(np.float32)
        small = cv2.GaussianBlur(small, (0, 0), 1.5)
        return small - small.mean()

    def detail_of(image: np.ndarray) -> float:
        return float(cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())

    def blob_grid(image: np.ndarray, blur: float) -> np.ndarray:
        small = cv2.resize(image, BLOB_GRID, interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32), (0, 0), blur)

    def largest_blob(frame: np.ndarray, ref: np.ndarray) -> int:
        """Cells of the largest smooth, evenly lit shape in *frame* that the picture did not have there (0: none)."""
        lab, sharp = blob_grid(frame, 1.0), blob_grid(frame, 0.01)
        new = ((np.hypot(lab[..., 1] - ref[..., 1], lab[..., 2] - ref[..., 2]) > 14) & (lab[..., 0] - ref[..., 0] > 25)).astype(np.uint8)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(new, connectivity=8)
        best = 0
        for k in range(1, n):
            area = int(stats[k, cv2.CC_STAT_AREA])
            if area < BLOB_CELLS or area <= best:
                continue
            inside = (labels == k).astype(np.uint8)
            contours, _ = cv2.findContours(inside, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            hull = cv2.convexHull(max(contours, key=cv2.contourArea))
            core = cv2.erode(inside, np.ones((3, 3), np.uint8)) > 0  # its edge holds the background it sits on
            if core.sum() < 8:
                continue
            if area / max(cv2.contourArea(hull), 1.0) >= BLOB_SOLIDITY and float(sharp[..., 0][core].std()) <= BLOB_TEXTURE:
                best = area
        return best

    want = overview(plate)
    plate_lab = cv2.cvtColor(plate, cv2.COLOR_BGR2LAB).astype(np.float32)
    plate_detail = max(detail_of(plate), 1.0)
    plate_spread = max(float(plate_lab[..., 1:].std()), 1.0)
    plate_blob = blob_grid(plate, 1.0)
    plate_ripple = max(ripple(plate), RIPPLE_FLOOR)
    ripples = [ripple(frame) / plate_ripple for frame in frames[::3]]  # every third frame, as the study measured it
    likeness, tint, spread, detail, blobs = [], [], [], [], []
    for frame in frames:
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        got = overview(frame)
        likeness.append(float((got * want).sum() / max(float(np.sqrt((got * got).sum() * (want * want).sum())), 1e-6)))
        tint.append(float(np.hypot(lab[..., 1].mean() - plate_lab[..., 1].mean(), lab[..., 2].mean() - plate_lab[..., 2].mean())))
        spread.append(float(lab[..., 1:].std()) / plate_spread)
        detail.append(detail_of(frame) / plate_detail)
        blobs.append(largest_blob(frame, plate_blob))
    worst = {"likeness": min(likeness), "tint": max(tint), "spread": max(spread), "detail": min(detail), "blob": max(blobs)}
    notes = []
    if worst["blob"]:
        notes.append(f"a smooth new shape appeared ({worst['blob']} cells, frame {lead + blobs.index(worst['blob'])}): an orb or a ghost object")
    if worst["tint"] > TAKE_TINT or worst["spread"] > TAKE_SPREAD:
        notes.append("blew up: its colours left the picture")
    if worst["detail"] < TAKE_DETAIL:
        notes.append("melted: the picture's fine detail is gone")
    if worst["likeness"] < TAKE_LIKENESS:
        notes.append("no longer looks like its picture")
    badness = max(worst["tint"] / TAKE_TINT, worst["spread"] / TAKE_SPREAD, TAKE_DETAIL / max(worst["detail"], 0.01), (1.0 - worst["likeness"]) / (1.0 - TAKE_LIKENESS),
                  worst["blob"] / BLOB_CELLS)
    worst["ripple"] = max(ripples)
    doubts = []
    if not notes and worst["ripple"] >= DOUBT_RIPPLE:
        doubts.append(f"stripes: its rows ripple {worst['ripple']:.1f} times the picture's; look for horizontal streaks or blocks")
    if not notes and worst["spread"] >= DOUBT_SPREAD:
        doubts.append(f"colours spread {worst['spread']:.1f} times the picture's; look for streaks or smears")
    return {"name": clip.stem, "frames": len(frames), **{k: round(v, 3) for k, v in worst.items()}, "badness": round(badness, 3), "notes": notes,
            "doubts": doubts}


def measure(image: Path, depth: Path | None) -> dict[str, Any]:
    """What numbers can say about a plate. A dark, moody plate is fine: only the extremes get a note."""
    colour = cv2.imread(str(image), cv2.IMREAD_COLOR)
    if colour is None:
        raise FileNotFoundError(image)
    colour = cv2.resize(colour, (540, int(540 * colour.shape[0] / colour.shape[1])), interpolation=cv2.INTER_AREA)
    img = cv2.cvtColor(colour, cv2.COLOR_BGR2GRAY)
    mean, black, white = float(img.mean()), float((img < 6).mean()), float((img > 250).mean())
    detail = float(cv2.Laplacian(img, cv2.CV_32F).var())
    chroma = cv2.cvtColor(colour, cv2.COLOR_BGR2LAB).astype(np.float32)[..., 1:]
    speckle = float(np.abs(chroma - cv2.GaussianBlur(chroma, (0, 0), 3)).mean())
    spread = None
    if depth is not None and depth.is_file():
        d = cv2.imread(str(depth), cv2.IMREAD_GRAYSCALE)
        spread = float(np.percentile(d, 95) - np.percentile(d, 5)) / 255.0
    notes = []
    if mean < 18 or black > 0.45:
        notes.append("nearly black")
    if white > 0.2:
        notes.append("blown out")
    if detail < 25:
        notes.append("soft or flat")
    if speckle > SPECKLE_LIMIT:
        notes.append("glitter: the model broke up into coloured specks")
    if spread is not None and spread < 0.2:
        notes.append("flat depth: parallax will not show")
    return {"name": image.stem, "mean": round(mean, 1), "black": round(black, 3), "white": round(white, 3), "detail": round(detail, 1), "speckle": round(speckle, 2), "depth_spread": None if spread is None else round(spread, 2), "notes": notes}


def sheet(images: list[Path], out: Path, cols: int, width: int) -> None:
    """Every plate at one size with its name on it, so a bad one can be named."""
    tiles = []
    for path in images:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            raise FileNotFoundError(path)
        img = cv2.resize(img, (width, int(width * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)
        cv2.rectangle(img, (0, 0), (width, 24), (0, 0, 0), -1)
        cv2.putText(img, path.stem[:32], (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(img)
    height = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, height - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    blank = np.zeros_like(tiles[0])
    rows = [np.hstack(tiles[i:i + cols] + [blank] * max(0, i + cols - len(tiles))) for i in range(0, len(tiles), cols)]
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])
