"""forge-plates MCP server: a painted plate and its depth map become a filmed shot.

Tools: health, depth_maps, render_plate, finish_clip, lay_weather, plate_still, check_plates, check_take, plate_sheet, photo_plate, film_clip.

Painting belongs to forge-comfy (``paint_plates``); this server makes the pictures move. The depth model runs in its own process.

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import os
import time
from pathlib import Path
from typing import Any

import anyio
from mcp.server.mcpserver import Context

from core.hardware import worker_tier
from forge_servers.common.errors import guard, invalid
from forge_servers.common.ffmpeg import ffmpeg_exe
from forge_servers.common.runtime import envelope, make_server, safe_path
from forge_servers.plates import depth as depth_engine
from services.render import archive
from services.render import plates as engine

SERVER_VERSION = "0.1.0"
VERSION = f"{SERVER_VERSION}+plates-{engine.ENGINE}+depth-anything-v2-small"
MAX_IMAGES = 80
MAX_SECONDS = 30.0
app = make_server("forge-plates", VERSION, "Painted plates become filmed shots: depth maps, camera moves, weather and light.")


def _images(paths: list[str], argument: str = "images") -> list[Path]:
    if not 1 <= len(paths) <= MAX_IMAGES:
        raise invalid(f"{argument} must hold 1-{MAX_IMAGES} files")
    return [safe_path(p, must_exist=True, argument=f"{argument}.{i}") for i, p in enumerate(paths)]


def _shot_args(seconds: float, fps: float, width: int, height: int) -> tuple[int, int]:
    if not 0 < seconds <= MAX_SECONDS:
        raise invalid(f"seconds must be above 0 and at most {MAX_SECONDS:g}")
    if not 1 <= fps <= 60:
        raise invalid("fps must be between 1 and 60")
    if not (64 <= width <= 2160 and 64 <= height <= 3840) or width % 2 or height % 2:
        raise invalid("width and height must be even, up to 2160 x 3840")
    return width, height


def _check_doc(doc: dict[str, Any]) -> None:
    unknown = sorted(set(doc) - engine.DOC_KEYS)
    if unknown:
        raise invalid(f"unknown plate setting(s) {', '.join(unknown)}; valid: {', '.join(sorted(engine.DOC_KEYS))}")
    bad = [f.get("kind") for f in doc.get("fx", []) if f.get("kind") not in engine.FX_KINDS]
    if bad:
        raise invalid(f"unknown fx {bad}; valid: {', '.join(sorted(engine.FX_KINDS))}")


@app.tool()
@guard
async def health() -> dict[str, Any]:
    state = depth_engine.status()
    return {"status": "healthy" if state["available"] else "degraded", "pid": os.getpid(), "provider_version": VERSION, "tier": worker_tier().name,
            "engines": {"depth": state, "ffmpeg": {"path": ffmpeg_exe()}}}


@app.tool()
@guard
async def depth_maps(ctx: Context, images: list[str]) -> dict[str, Any]:
    """Write ``<name>_depth.png`` (white is near) next to each picture. A picture repainted since its depth map was made gets a new one by itself."""
    files = _images(images)
    todo = [f for f in files if depth_engine.stale(f)]
    t0 = time.perf_counter()
    if todo:
        await ctx.report_progress(0.05, 1.0, f"depth for {len(todo)} picture(s)")
        await anyio.to_thread.run_sync(lambda: depth_engine.run(todo))
    return envelope({}, VERSION, {"seconds": round(time.perf_counter() - t0, 2), "made": len(todo)}, made=[f.name for f in todo],
                    files={f.stem: str(depth_engine.depth_path(f)) for f in files})


@app.tool()
@guard
async def render_plate(ctx: Context, image: str, out_path: str, seconds: float, doc: dict[str, Any] | None = None, fps: float = 24.0, width: int = 1080, height: int = 1920) -> dict[str, Any]:
    """Film one plate: camera move on its depth, then weather and light. ``doc`` is described in services.render.plates."""
    src = safe_path(image, must_exist=True, argument="image")
    out = safe_path(out_path, argument="out_path")
    size = _shot_args(seconds, fps, width, height)
    settings = dict(doc or {})
    _check_doc(settings)
    t0 = time.perf_counter()
    await ctx.report_progress(0.05, 1.0, f"filming {src.stem}")
    await anyio.to_thread.run_sync(lambda: engine.render_plate(src, depth_engine.depth_path(src), out, seconds, fps, size, settings, ffmpeg_exe()))
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 2)}, path=str(out), duration=seconds)


@app.tool()
@guard
async def finish_clip(ctx: Context, clip: str, image: str, out_path: str, seconds: float, fps: float = 24.0, width: int = 1080, height: int = 1920, doc: dict[str, Any] | None = None) -> dict[str, Any]:
    """Make a generated clip sit with the painted shots: full size, the plate's colour held steady, the same grain and vignette, cut to exactly ``seconds``.
    ``doc`` may lay the plates' weather on top: ``fx`` and ``flash`` (seconds), as in render_plate."""
    src = safe_path(clip, must_exist=True, argument="clip")
    plate = safe_path(image, must_exist=True, argument="image")
    out = safe_path(out_path, argument="out_path")
    size = _shot_args(seconds, fps, width, height)
    settings = dict(doc or {})
    _check_doc(settings)
    if (moving := sorted(set(settings) - engine.CLIP_DOC_KEYS)):
        raise invalid(f"a generated clip brings its own camera, so it takes only {', '.join(sorted(engine.CLIP_DOC_KEYS))}, not {', '.join(moving)}")
    t0 = time.perf_counter()
    await ctx.report_progress(0.05, 1.0, f"finishing {src.stem}")
    frames = await anyio.to_thread.run_sync(lambda: engine.finish_clip(src, plate, out, seconds, fps, size, ffmpeg_exe(), settings))
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 2)}, path=str(out), duration=seconds, frames=frames)


@app.tool()
@guard
async def lay_weather(ctx: Context, clip: str, out_path: str, doc: dict[str, Any], fps: float = 24.0) -> dict[str, Any]:
    """Lay the plates' weather over any finished clip (a 3D shot, say): ``doc`` takes ``fx`` and ``flash`` (seconds), as in render_plate."""
    src = safe_path(clip, must_exist=True, argument="clip")
    out = safe_path(out_path, argument="out_path")
    if not 1 <= fps <= 60:
        raise invalid("fps must be between 1 and 60")
    settings = dict(doc or {})
    _check_doc(settings)
    if (other := sorted(set(settings) - engine.CLIP_DOC_KEYS)) or not settings:
        raise invalid(f"doc takes {', '.join(sorted(engine.CLIP_DOC_KEYS))} and at least one of them, not {', '.join(other) or 'nothing'}")
    t0 = time.perf_counter()
    await ctx.report_progress(0.05, 1.0, f"weather on {src.stem}")
    frames = await anyio.to_thread.run_sync(lambda: engine.lay_weather(src, out, fps, settings, ffmpeg_exe()))
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 2)}, path=str(out), frames=frames)


@app.tool()
@guard
async def photo_plate(photo: str, out_path: str, centre: list[float] | None = None, zoom: float = 1.0, width: int = 1080, height: int = 1920) -> dict[str, Any]:
    """A real photograph from the archive (``assets_library/archive``) cropped into a plate, to be filmed like a painted one. ``centre``: what the
    crop is centred on, as fractions of the photo; ``zoom``: 1 keeps as much as the shape allows. ``enlarged`` over about 1.6 will look soft."""
    size = _shot_args(1.0, 24.0, width, height)
    out = safe_path(out_path, argument="out_path")
    cx, cy = centre or (0.5, 0.5)
    try:
        src = archive.archive_file(photo)
        made = await anyio.to_thread.run_sync(lambda: archive.photo_plate(src, out, size, (float(cx), float(cy)), float(zoom)))
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    return envelope({"path": str(out)}, VERSION, made, path=str(out), **made)


@app.tool()
@guard
async def film_clip(film: str, out_path: str, start: float, seconds: float, frame: list[float] | None = None, speed: float = 1.0, fps: float = 24.0, width: int = 1080,
                    height: int = 1920) -> dict[str, Any]:
    """Real film from the archive, ``seconds`` from ``start``, framed for a phone over a blurred copy of itself. ``frame``: left, top, right, bottom of
    the picture inside the file (0-1), to leave out black bars."""
    size = _shot_args(seconds, fps, width, height)
    out = safe_path(out_path, argument="out_path")
    box = [float(v) for v in frame or (0.0, 0.0, 1.0, 1.0)]
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1) or not 0.2 <= speed <= 4 or start < 0:
        raise invalid("frame must be left, top, right, bottom between 0 and 1; speed 0.2 to 4; start 0 or later")
    try:
        src = archive.archive_file(film)
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    frames = await anyio.to_thread.run_sync(lambda: archive.film_clip(src, out, start, seconds, ffmpeg_exe(), size, fps, (box[0], box[1], box[2], box[3]), speed))
    return envelope({"path": str(out)}, VERSION, {"frames": frames}, path=str(out), frames=frames)


@app.tool()
@guard
async def plate_still(image: str, out_path: str, seconds: float, doc: dict[str, Any] | None = None, at: float = 0.6, fps: float = 24.0, width: int = 1080, height: int = 1920) -> dict[str, Any]:
    """One frame of a plate's shot, ``at`` a fraction of the way through, to look at before filming it."""
    if not 0.0 <= at <= 1.0:
        raise invalid("at must be between 0 and 1")
    src = safe_path(image, must_exist=True, argument="image")
    out = safe_path(out_path, argument="out_path")
    size = _shot_args(seconds, fps, width, height)
    settings = dict(doc or {})
    _check_doc(settings)
    await anyio.to_thread.run_sync(lambda: engine.plate_still(src, depth_engine.depth_path(src), out, seconds, fps, size, settings, at))
    return envelope({"path": str(out)}, VERSION, {}, path=str(out))


@app.tool()
@guard
async def check_plates(images: list[str]) -> dict[str, Any]:
    """Measure what can be measured in each plate: too dark, blown out, flat, or too little depth to move. Passing says nothing about whether it looks right."""
    files = _images(images)
    rows = await anyio.to_thread.run_sync(lambda: [engine.measure(f, depth_engine.depth_path(f)) for f in files])
    return envelope({}, VERSION, {"plates": len(rows)}, plates=rows, flagged=[r["name"] for r in rows if r["notes"]])


@app.tool()
@guard
async def check_take(clip: str, image: str) -> dict[str, Any]:
    """Did a generated clip stay the picture it was made from? ``notes`` refuse a take that blew up, melted or grew a smooth new
    shape. ``doubts`` keep it but ask a person to look: stripes or smeared colours too faint to refuse on. A ship that grows a new
    sail still passes, so look at the shot as well."""
    src = safe_path(clip, must_exist=True, argument="clip")
    plate = safe_path(image, must_exist=True, argument="image")
    row = await anyio.to_thread.run_sync(lambda: engine.measure_take(src, plate))
    return envelope({}, VERSION, {"frames": row["frames"]}, **row)


@app.tool()
@guard
async def look_for_people(clip: str, at: list[float] | None = None) -> dict[str, Any]:
    """Did a person walk into a shot that has none? The picture critic (Qwen3-VL-2B) looks at frames of ``clip`` at the
    fractions ``at`` (default the middle and the end). Wan once walked a man into Flight 19's empty ocean; the whole-picture
    checks of ``check_take`` passed him. ``available`` is false when the critic is not installed: then nothing was looked at."""
    import tempfile

    from services.review import critic

    src = safe_path(clip, must_exist=True, argument="clip")
    where = [float(x) for x in (at or [0.5, 0.97])]
    if not where or len(where) > 6 or not all(0.0 <= x <= 1.0 for x in where):
        raise invalid("at must hold 1-6 fractions between 0 and 1")
    if not critic.available():
        return envelope({}, VERSION, {}, available=False, people=False, frames=[])
    with tempfile.TemporaryDirectory() as tmp:
        stills = await anyio.to_thread.run_sync(lambda: engine.frames_at(src, where, Path(tmp)))
        t0 = time.perf_counter()
        seen = await anyio.to_thread.run_sync(lambda: critic.people_in(stills))
    frames = [{"at": a, "people": p} for a, p in zip(where, seen, strict=True)]
    return envelope({}, VERSION, {"seconds": round(time.perf_counter() - t0, 1)}, available=True, people=any(seen), frames=frames)


@app.tool()
@guard
async def plate_sheet(images: list[str], out_path: str, cols: int = 6, width: int = 300) -> dict[str, Any]:
    """Every plate on one labelled sheet, for the director to look at."""
    if not 1 <= cols <= 12 or not 80 <= width <= 800:
        raise invalid("cols must be 1-12 and width 80-800")
    files = _images(images)
    out = safe_path(out_path, argument="out_path")
    await anyio.to_thread.run_sync(lambda: engine.sheet(files, out, cols, width))
    return envelope({"path": str(out)}, VERSION, {"plates": len(files)}, path=str(out))


__all__ = ["app", "VERSION"]
