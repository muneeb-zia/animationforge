"""Real photographs and real film in a documentary Short: a photo cropped into a plate, a piece of film framed for a phone.

The originals live in ``assets_library/archive`` (scripts/fetch_archive.py installs them from config/archive.json, each with
its credit). Nothing is painted over or invented: a photo is cropped and resized, a film clip is cut, resized and framed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

from core.config import get_settings

SUFFIXES = {".jpg", ".jpeg", ".png", ".mp4"}


def archive_root() -> Path:
    return Path(get_settings().asset_library) / "archive"


def archive_file(name: str) -> Path:
    """A file of the archive by its short name (``apollo/as17-137-20979.jpg``). Nothing outside the archive can be named."""
    root = archive_root().resolve()
    path = (root / name).resolve()
    if root not in path.parents or path.suffix.lower() not in SUFFIXES:
        raise ValueError(f"{name!r} is not a file of the archive")
    if not path.is_file():
        raise FileNotFoundError(2, "not in the archive: run scripts/fetch_archive.py", str(path))
    return path


def crop_box(size: tuple[int, int], shape: tuple[int, int], centre: tuple[float, float] = (0.5, 0.5), zoom: float = 1.0) -> tuple[int, int, int, int]:
    """The largest box of *shape*'s proportions inside a picture, ``zoom`` times smaller, as near *centre* as the edges allow."""
    w, h = size
    if zoom < 1 or not all(0 <= c <= 1 for c in centre):
        raise ValueError("zoom must be 1 or more and centre inside the picture (0-1)")
    k = min(w / shape[0], h / shape[1]) / zoom
    bw, bh = shape[0] * k, shape[1] * k
    x = min(max(centre[0] * w - bw / 2, 0), w - bw)
    y = min(max(centre[1] * h - bh / 2, 0), h - bh)
    return round(x), round(y), round(x + bw), round(y + bh)


def photo_plate(photo: Path, out: Path, size: tuple[int, int] = (1080, 1920), centre: tuple[float, float] = (0.5, 0.5), zoom: float = 1.0) -> dict[str, float]:
    """A real photograph as a plate. Returns how far it was enlarged, so a soft one is known before it is filmed."""
    with Image.open(photo) as opened:
        im = opened.convert("RGB")
        box = crop_box(im.size, size, centre, zoom)
        out.parent.mkdir(parents=True, exist_ok=True)
        im.crop(box).resize(size, Image.Resampling.LANCZOS).save(out)
    return {"enlarged": round(size[0] / (box[2] - box[0]), 2)}


def film_filter(size: tuple[int, int], fps: float, seconds: float, frame: tuple[float, float, float, float], speed: float = 1.0, y: float = 0.44, grow: float = 0.05) -> str:
    """The ffmpeg graph: the film's own frame (``frame``: left, top, right, bottom as fractions, to cut off black bars) across the
    full width with a slow push in, over a dark blurred copy of itself, so nothing is stretched and nothing important is cut."""
    w, h = size
    x0, y0, x1, y1 = frame
    crop = f"crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f}"
    n = max(1, round(seconds * fps))
    return (f"[0:v]setpts=PTS/{speed:g},{crop},fps={fps:g},setsar=1,split[a][b];"
            f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},gblur=sigma=90,eq=brightness=-0.34:contrast=0.35:saturation=0.5[back];"
            f"[b]scale={w * 2}:-2:flags=lanczos,zoompan=z='1+{grow:g}*on/{n}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d=1:s={w}x{{fh}}:fps={fps:g}[front];"
            f"[back][front]overlay=0:H*{y:g}-h/2:shortest=1,format=yuv420p[v]")


def film_clip(film: Path, out: Path, start: float, seconds: float, ffmpeg: str, size: tuple[int, int] = (1080, 1920), fps: float = 24.0,
              frame: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0), speed: float = 1.0) -> int:
    """``seconds`` of real film from ``start``, framed for a phone. Returns the frames written."""
    import cv2

    cap = cv2.VideoCapture(str(film))
    fw, fh = cap.get(cv2.CAP_PROP_FRAME_WIDTH) * (frame[2] - frame[0]), cap.get(cv2.CAP_PROP_FRAME_HEIGHT) * (frame[3] - frame[1])
    cap.release()
    if not fw or not fh:
        raise ValueError(f"cannot read {film.name}")
    front = int(size[0] * fh / fw / 2) * 2
    n = max(1, round(seconds * fps))
    out.parent.mkdir(parents=True, exist_ok=True)
    graph = film_filter(size, fps, seconds, frame, speed).replace("{fh}", str(front))
    cmd = [ffmpeg, "-y", "-v", "error", "-ss", f"{start:g}", "-t", f"{seconds * speed + 1:g}", "-i", str(film), "-filter_complex", graph, "-map", "[v]", "-frames:v", str(n),
           "-an", "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", str(out)]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if done.returncode:
        raise RuntimeError(f"ffmpeg could not frame {film.name}: {done.stderr[-400:]}")
    return n
