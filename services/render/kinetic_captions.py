"""Burned-in kinetic captions for Shorts: the big bold caption at the top that tells the story.

Each caption is drawn once (upper case, white fill, a thick dark outline, a soft drop shadow) in a free display font
(Luckiest Guy, Apache-2.0), then composited onto the film frame by frame: it *pops* in (scale overshoot, "ease out
back") and fades out over the last few frames of its beat. Pure Pillow + the bundled FFmpeg; the audio is copied.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

POP_IN = 0.22      # seconds of the pop-in
POP_OUT = 0.12     # seconds of the fade-out
TOP = 0.10         # caption centre-top, as a share of the frame height (inside the top third)
MAX_WIDTH = 0.90   # of the frame width
FILL = (255, 255, 255, 255)
OUTLINE = (32, 18, 54, 255)
SHADOW = (0, 0, 0, 150)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = f"{line} {w}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def render_caption(text: str, frame_w: int, font_path: Path) -> Image.Image:
    """The caption as an RGBA image (scale 1), at most 90 % of the frame wide and 3 lines tall."""
    text = text.strip().upper()
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    size = int(frame_w * 0.12)
    while True:
        font = ImageFont.truetype(str(font_path), size)
        lines = _wrap(probe, text, font, int(frame_w * MAX_WIDTH))
        widest = max(probe.textlength(ln, font=font) for ln in lines)
        if (len(lines) <= 3 and widest <= frame_w * MAX_WIDTH) or size <= 28:
            break
        size -= 4
    stroke = max(3, size // 9)
    gap = int(size * 0.12)
    heights = [font.getbbox(ln)[3] - font.getbbox(ln)[1] for ln in lines]
    w = int(widest) + 4 * stroke + 16
    h = sum(heights) + gap * (len(lines) - 1) + 4 * stroke + 24
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(shadow)
    y = 2 * stroke + 4
    for ln, lh in zip(lines, heights, strict=True):
        x = (w - probe.textlength(ln, font=font)) / 2
        top = y - font.getbbox(ln)[1]
        ds.text((x, top + size * 0.08), ln, font=font, fill=SHADOW, stroke_width=stroke, stroke_fill=SHADOW)
        d.text((x, top), ln, font=font, fill=FILL, stroke_width=stroke, stroke_fill=OUTLINE)
        y += lh + gap
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(2, size // 14)))
    return Image.alpha_composite(shadow, img)


def _ease_out_back(u: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2


def caption_state(t: float, start: float, end: float) -> tuple[float, float]:
    """(scale, alpha) of a caption shown from *start* to *end* at time *t* (0 alpha = not drawn)."""
    if t < start or t >= end:
        return 0.0, 0.0
    u = (t - start) / POP_IN
    scale = _ease_out_back(min(1.0, u)) if u < 1 else 1.0
    alpha = min(1.0, u * 3)
    left = end - t
    if left < POP_OUT:
        k = left / POP_OUT
        scale *= 0.85 + 0.15 * k
        alpha *= k
    return max(0.05, scale), max(0.0, min(1.0, alpha))


def _frames(path: Path, ffmpeg: str, w: int, h: int) -> Iterator[bytes]:
    proc = subprocess.Popen([ffmpeg, "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE)
    assert proc.stdout is not None
    n = w * h * 3
    try:
        while True:
            buf = proc.stdout.read(n)
            if len(buf) < n:
                return
            yield buf
    finally:
        proc.stdout.close()
        proc.wait()


def burn(video_in: Path, video_out: Path, captions: Sequence[dict[str, Any]], font_path: Path, *, ffmpeg: str,
         width: int, height: int, fps: float, crf: int = 18,
         overlays: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """Composite *captions* (``{"text", "start", "end"}``) and *overlays* (``stickers``) onto *video_in*; the audio is
    copied unchanged."""
    from services.render.stickers import draw_overlays

    art = [(render_caption(c["text"], width, font_path), float(c["start"]), float(c["end"]))
           for c in captions if str(c.get("text") or "").strip()]
    enc = subprocess.Popen(
        [ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
         "-r", str(fps), "-i", "-", "-i", str(video_in), "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264",
         "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
         str(video_out)], stdin=subprocess.PIPE)
    assert enc.stdin is not None
    frames = 0
    cache: dict[tuple[int, int], Image.Image] = {}
    try:
        for i, buf in enumerate(_frames(video_in, ffmpeg, width, height)):
            t = i / fps
            frame = None
            if any(float(o["t0"]) <= t < float(o["t1"]) for o in overlays):
                frame = Image.frombytes("RGB", (width, height), buf).convert("RGBA")
                frame = draw_overlays(frame, overlays, t, font_path)
            for k, (img, start, end) in enumerate(art):
                scale, alpha = caption_state(t, start, end)
                if alpha <= 0:
                    continue
                if frame is None:
                    frame = Image.frombytes("RGB", (width, height), buf).convert("RGBA")
                key = (k, round(scale * 100))
                if key not in cache:
                    cache[key] = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                                            Image.LANCZOS)
                    if len(cache) > 400:
                        cache.clear()
                piece = cache[key]
                if alpha < 1:
                    piece = piece.copy()
                    piece.putalpha(piece.getchannel("A").point(lambda a, al=alpha: int(a * al)))
                x = (width - piece.width) // 2
                y = int(height * TOP + img.height / 2 - piece.height / 2)
                frame.alpha_composite(piece, (x, max(0, y)))
            enc.stdin.write(frame.convert("RGB").tobytes() if frame is not None else buf)
            frames += 1
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed while burning captions ({enc.returncode})")
    return {"path": str(video_out), "frames": frames, "captions": len(art), "overlays": len(overlays)}


__all__ = ["burn", "caption_state", "render_caption"]
