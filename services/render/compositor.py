"""Frame compositor: timeline -> animated frames -> H.264 video.

The *timeline* is a plain JSON-serialisable dict produced by the shot planner:

    {fps, width, height, duration, title,
     characters: {id: identity}, scenes: {id: {...}},
     shots: [{id, scene_id, start, duration, camera, placements, lines, caption}]}
"""

from __future__ import annotations

import math
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from services.motion.vocabulary import PROCEDURAL, procedural_for
from services.render.backgrounds import build_background
from services.render.characters import Identity, Pose, draw_character, draw_shadow, hex_rgb
from services.render.ffmpeg import ffmpeg_exe
from services.render.fonts import get_font

SLOT_X = {"left": 0.27, "center": 0.5, "right": 0.73}
GROUND = 0.75


def _ease_out(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


class Renderer:
    """Stateful frame renderer with background caching."""

    def __init__(self, timeline: dict[str, Any], supersample: float = 1.5) -> None:
        self.tl = timeline
        self.W = int(timeline["width"]) // 2 * 2
        self.H = int(timeline["height"]) // 2 * 2
        self.fps = int(timeline["fps"])
        self.ss = supersample
        self.rw, self.rh = int(self.W * self.ss), int(self.H * self.ss)
        self.u = min(self.rw, self.rh) / 720
        self.ground = self.rh * GROUND
        self.idents = {k: Identity(**v) for k, v in timeline["characters"].items()}
        self._bg: dict[str, Image.Image] = {}
        self._subs: dict[tuple, Image.Image] = {}

    # ── background ─────────────────────────────────────
    def background(self, scene_id: str) -> Image.Image:
        if scene_id not in self._bg:
            sc = self.tl["scenes"][scene_id]
            self._bg[scene_id] = build_background(
                self.rw, self.rh, sc["environment"], sc["time_of_day"], sc.get("props", []),
                sc.get("accent", "#FFD166"), self.ground,
            ).convert("RGBA")
        return self._bg[scene_id]

    # ── shot lookup ────────────────────────────────────
    def shot_at(self, t: float) -> dict[str, Any]:
        for s in self.tl["shots"]:
            if s["start"] <= t < s["start"] + s["duration"]:
                return s
        return self.tl["shots"][-1]

    # ── poses ──────────────────────────────────────────
    def _slots(self, shot: dict[str, Any]) -> dict[str, float]:
        pls = shot["placements"]
        used: dict[str, list[str]] = {}
        for p in pls:
            used.setdefault(p["position"], []).append(p["character_id"])
        xs: dict[str, float] = {}
        for pos, ids in used.items():
            base = SLOT_X[pos]
            for i, cid in enumerate(ids):
                spread = (i - (len(ids) - 1) / 2) * 0.2
                xs[cid] = min(max(base + spread, 0.18), 0.82)
        # keep them from overlapping
        order = sorted(xs, key=lambda c: xs[c])
        for a, b in zip(order, order[1:], strict=False):
            if xs[b] - xs[a] < 0.2:
                xs[b] = xs[a] + 0.2
        return xs

    def pose(self, shot: dict[str, Any], pl: dict[str, Any], t: float, target: float,
             n_chars: int, rank: int) -> Pose:
        ident = self.idents[pl["character_id"]]
        seed = ident.seed
        dur = shot["duration"]
        po = Pose(ground=self.ground, emotion=pl["emotion"])
        po.bob = math.sin(2 * math.pi * t * 0.9 + seed) * 3.5
        po.blink = ((t * 1000 + seed * 37) % 3300) < 130
        tx = target * self.rw
        po.x = tx
        speaking = any(
            ln["character_id"] == ident.id and ln["start"] <= t <= ln["end"] for ln in shot["lines"]
        )
        if speaking:
            po.mouth = 0.25 + 0.75 * abs(math.sin(t * 13 + seed))
        po.arm_l = 12 + math.sin(t * 1.8 + seed) * 4
        po.arm_r = 12 + math.cos(t * 1.8 + seed) * 4
        if n_chars > 1:
            po.look = 0.7 if tx < self.rw / 2 else -0.7

        act = pl["action"] if pl["action"] in PROCEDURAL else procedural_for(pl["action"])  # 2D repertoire
        if act == "walk_in":
            wd = max(0.8, min(1.6, dur * 0.45))
            p = t / wd
            if p < 1:
                from_left = target < 0.5
                start = -0.16 if from_left else 1.16
                po.x = (start + (target - start) * _ease_out(p)) * self.rw
                po.step = math.sin(t * 11)
                po.arm_l = 12 + po.step * 28
                po.arm_r = 12 - po.step * 28
                po.bob = abs(math.sin(t * 11)) * 5
        elif act == "wave":
            po.arm_r = 150 + math.sin(t * 9) * 22
            po.emotion = pl["emotion"] if pl["emotion"] != "neutral" else "happy"
        elif act == "jump":
            po.lift = abs(math.sin(t * 4.2 + seed)) * 55
            po.arm_l = po.arm_r = 120
            po.squash = 1.0 - 0.06 * (1 - po.lift / 55)
        elif act == "celebrate":
            po.lift = abs(math.sin(t * 5)) * 38
            po.arm_l = 150 + math.sin(t * 8) * 18
            po.arm_r = 150 - math.sin(t * 8) * 18
            if po.emotion == "neutral":
                po.emotion = "excited"
        elif act == "think":
            po.arm_r = 75
            po.tilt = 10
            po.look = -0.8
        elif act == "talk" and speaking:
            po.arm_r = 30 + math.sin(t * 4 + seed) * 20
        return po

    # ── frame ──────────────────────────────────────────
    def frame(self, t: float) -> Image.Image:
        t = min(max(t, 0.0), self.tl["duration"] - 1e-6)
        shot = self.shot_at(t)
        lt = t - shot["start"]
        base = self.background(shot["scene_id"]).copy()
        slots = self._slots(shot)
        order = sorted(shot["placements"], key=lambda p: slots[p["character_id"]])
        poses = [
            self.pose(shot, pl, lt, slots[pl["character_id"]], len(order), i)
            for i, pl in enumerate(order)
        ]
        shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        for po in poses:
            draw_shadow(sd, po, self.u)
        base = Image.alpha_composite(base, shadow).convert("RGB")
        d = ImageDraw.Draw(base)
        for pl, po in zip(order, poses, strict=True):
            draw_character(d, self.idents[pl["character_id"]], po, self.u * 1.0)

        img = self._camera(base, shot["camera"], lt / shot["duration"])
        img = self._overlays(img, shot, t, lt)
        return img

    def _camera(self, img: Image.Image, move: str, p: float) -> Image.Image:
        zoom, off = 1.0, 0.0
        if move == "push_in":
            zoom = 1.0 + 0.12 * p
        elif move == "pull_out":
            zoom = 1.12 - 0.12 * p
        elif move == "pan_left":
            zoom, off = 1.1, 0.03 - 0.06 * p
        elif move == "pan_right":
            zoom, off = 1.1, -0.03 + 0.06 * p
        cw, ch = self.rw / zoom, self.rh / zoom
        cx = self.rw / 2 + off * self.rw
        x0 = min(max(cx - cw / 2, 0), self.rw - cw)
        y0 = min(max(self.rh * 0.52 - ch / 2, 0), self.rh - ch)
        return img.resize((self.W, self.H), Image.LANCZOS if self.ss > 1 or zoom > 1.0 else Image.BILINEAR,
                          box=(x0, y0, x0 + cw, y0 + ch))

    # ── overlays: subtitles, title, fades ──────────────
    def _overlays(self, img: Image.Image, shot: dict[str, Any], t: float, lt: float) -> Image.Image:
        text = ""
        who = ""
        for ln in shot["lines"]:
            if ln["start"] <= lt <= ln["end"] + 0.15:
                text, who = ln["text"], ln.get("name", "")
        if not text and shot.get("caption"):
            text = shot["caption"]
        if text:
            sub = self._subtitle(text, who)
            img = img.convert("RGBA")
            img.alpha_composite(sub, ((self.W - sub.width) // 2, int(self.H * 0.97) - sub.height))
            img = img.convert("RGB")

        title = self.tl.get("title") or ""
        if title and t < 2.2:
            a = min(1.0, t / 0.4, (2.2 - t) / 0.4)
            if a > 0:
                f = get_font(max(14, int(self.H * 0.06)), True)
                ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
                od = ImageDraw.Draw(ov)
                x, y = int(self.W * 0.05), int(self.H * 0.07)
                col = hex_rgb(self.tl.get("brand_color", "#FFD166"))
                od.text((x + 2, y + 2), title, font=f, fill=(0, 0, 0, int(140 * a)))
                od.text((x, y), title, font=f, fill=col + (int(255 * a),))
                img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")

        fade = 1.0
        if t < 0.4:
            fade = t / 0.4
        tail = self.tl["duration"] - t
        if tail < 0.5:
            fade = min(fade, tail / 0.5)
        if fade < 1.0:
            img = Image.blend(Image.new("RGB", img.size, (0, 0, 0)), img, max(fade, 0.0))
        return img

    def _subtitle(self, text: str, who: str) -> Image.Image:
        key = (text, who, self.W, self.H)
        if key in self._subs:
            return self._subs[key]
        size = max(12, int(self.H * 0.042))
        f = get_font(size, True)
        maxw = int(self.W * 0.82)
        words, lines, cur = text.split(), [], ""
        probe = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        for w in words:
            trial = f"{cur} {w}".strip()
            if probe.textlength(trial, font=f) <= maxw or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        pad = int(size * 0.6)
        lh = int(size * 1.25)
        tw = max(int(probe.textlength(line, font=f)) for line in lines)
        extra = int(size * 1.0) if who else 0
        img = Image.new("RGBA", (tw + pad * 2, lh * len(lines) + pad * 2 + extra), (0, 0, 0, 0))
        dd = ImageDraw.Draw(img)
        dd.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=pad, fill=(10, 10, 20, 170))
        y = pad
        if who:
            dd.text((pad, y), who.upper(), font=get_font(int(size * 0.62), True), fill=(255, 209, 102, 255))
            y += extra
        for line in lines:
            dd.text((pad, y), line, font=f, fill=(255, 255, 255, 255))
            y += lh
        self._subs[key] = img
        return img


def render_video(
    timeline: dict[str, Any],
    out_path: Path,
    *,
    supersample: float = 1.5,
    crf: int = 20,
    preset: str = "veryfast",
    audio_path: Path | None = None,
    progress: Callable[[float], None] | None = None,
) -> Path:
    """Render the full timeline to an H.264 MP4 (optionally muxing an audio track)."""
    r = Renderer(timeline, supersample)
    n = max(1, round(timeline["duration"] * r.fps))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{r.W}x{r.H}", "-r", str(r.fps), "-i", "-",
    ]
    if audio_path:
        cmd += ["-i", str(audio_path)]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if audio_path:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)  # noqa: S603
    assert proc.stdin is not None
    try:
        for i in range(n):
            proc.stdin.write(r.frame(i / r.fps).tobytes())
            if progress and i % 6 == 0:
                progress((i + 1) / n)
        proc.stdin.close()
        err = proc.stderr.read() if proc.stderr else b""
        code = proc.wait(timeout=600)
    except Exception:
        proc.kill()
        raise
    if code != 0:
        from core.errors import ProviderInvocationError

        raise ProviderInvocationError(f"ffmpeg encode failed: {err.decode('utf-8', 'replace')[-500:]}")
    if progress:
        progress(1.0)
    return out_path


def render_still(timeline: dict[str, Any], t: float, out_path: Path, supersample: float = 1.5) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Renderer(timeline, supersample).frame(t).save(out_path)
    return out_path
