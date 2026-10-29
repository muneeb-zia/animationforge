"""forge-previs MCP server (architecture §6.4, §10, Phase 5): fast 3D animatics, rendered by Godot.

Tools: health, render_previs.

``render_previs`` takes a compiled previs (``services.previs.compile``: ``previs.json`` + ``tracks.bin``), plays it in
Godot 4 with the Compatibility renderer (low VRAM, runs on a 4 GB laptop GPU), and encodes the PNG sequence to an
MP4 — a rough, timed, captioned preview of the film's blocking, camera and overlaps in seconds, where the real
render takes minutes. The compiler, not Godot, decides everything that moves (see ``forge_godot_runtime/main.gd``).

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import json
import os
import shutil
import tempfile
import time
from functools import cache
from pathlib import Path
from typing import Any

import anyio
from mcp.server.mcpserver import Context

from core.godot import find_godot
from core.hardware import worker_tier
from forge_servers.common.errors import guard, invalid
from forge_servers.common.ffmpeg import run_ffmpeg
from forge_servers.common.runtime import envelope, make_server, safe_path
from forge_servers.previs import runner
from forge_servers.previs.schemas import PrevisDoc, check_tracks
from services.render.ffmpeg import probe_duration

SERVER_VERSION = "0.1.0"


@cache
def godot_tag() -> str:
    info = find_godot()
    return f"godot-{info.version}" if info.supported else "godot-unavailable"


def runtime_fingerprint() -> str:
    import hashlib

    h = hashlib.sha256()
    for name in ("main.gd", "main.tscn", "project.godot.tmpl"):
        h.update((runner.RUNTIME_DIR / name).read_bytes())
    return h.hexdigest()[:10]


def version() -> str:
    # the player script is part of the version: changing how an animatic looks must not serve cached old ones
    return f"{SERVER_VERSION}+{godot_tag()}+rt-{runtime_fingerprint()}"


VERSION = version()
app = make_server("forge-previs", VERSION, "Fast 3D animatics (previs) rendered by Godot 4.")


@app.tool()
@guard
async def health() -> dict[str, Any]:
    info = find_godot()
    return {"status": "healthy" if info.supported else "unhealthy", "pid": os.getpid(), "provider_version": VERSION,
            "tier": worker_tier().name,
            "engines": {"godot": {"available": info.supported, "version": info.version,
                                  "path": str(info.path) if info.path else None, "reason": info.reason}}}


@app.tool()
@guard
async def render_previs(ctx: Context, previs_path: str, tracks_path: str, out_path: str,
                        crf: int = 24) -> dict[str, Any]:
    """Render a compiled previs (scene JSON + float32 tracks) to an MP4 animatic."""
    doc_path = safe_path(previs_path, must_exist=True, argument="previs_path")
    bin_path = safe_path(tracks_path, must_exist=True, argument="tracks_path")
    out = safe_path(out_path, argument="out_path")
    if not 10 <= crf <= 40:
        raise invalid("crf must be between 10 and 40")
    try:
        raw = json.loads(doc_path.read_text(encoding="utf-8"))
        doc = PrevisDoc.model_validate(raw)
    except (ValueError, OSError) as exc:
        raise invalid(f"previs.json is not a valid previs document: {str(exc)[:300]}") from exc
    problem = check_tracks(doc, raw, bin_path.stat().st_size)
    if problem:
        raise invalid(problem)
    width, height = doc.width // 2 * 2, doc.height // 2 * 2  # H.264 4:2:0 needs even dimensions
    frames_dir = Path(tempfile.mkdtemp(prefix="forge-previs-frames-"))

    async def report(done: int, total: int) -> None:
        if total:
            await ctx.report_progress(0.9 * done / total, 1.0, f"previs {done}/{total}")

    try:
        t0 = time.perf_counter()
        result = await runner.render_frames(
            doc_path=doc_path, tracks_path=bin_path, frames_dir=frames_dir, width=width, height=height,
            fps=doc.fps, frames=doc.frames, timeout_s=max(120.0, doc.frames * 0.25 + 90.0), progress=report)
        made = len(list(frames_dir.glob("f*.png")))
        if made < doc.frames:
            raise invalid(f"Godot wrote {made} of {doc.frames} frames")
        out.parent.mkdir(parents=True, exist_ok=True)
        t_render = time.perf_counter() - t0
        await ctx.report_progress(0.93, 1.0, "encoding previs")

        def encode() -> float:
            run_ffmpeg(["-framerate", str(doc.fps), "-i", str(frames_dir / "f%08d.png"), "-frames:v",
                        str(doc.frames), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
                        "-preset", "veryfast", "-movflags", "+faststart", str(out)])
            return probe_duration(str(out))

        duration = await anyio.to_thread.run_sync(encode)
        metrics = {"seconds": round(time.perf_counter() - t0, 3), "render_seconds": round(t_render, 3),
                   "frames": doc.frames, "fps": doc.fps, "width": width, "height": height,
                   "overlaps": len(raw.get("overlaps", [])), "godot": result["godot"],
                   "frames_per_second": round(doc.frames / max(t_render, 1e-3), 1)}
        return envelope({"path": str(out)}, VERSION, metrics, path=str(out), duration=duration,
                        frames=doc.frames, engine="godot-previs")
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)
