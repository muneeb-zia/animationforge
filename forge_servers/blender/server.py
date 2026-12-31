"""forge-blender MCP server (architecture §6.2, §8, §10): the 3D production renderer.

Tools: health, render_shot, render_playblast, shot_still, concept_sheet, expression_sheet, build_environment,
environment_layout, build_character, render_vehicle_shot, render_doc_shot.

Each tool validates its input, writes one job document and runs one headless Blender process with the
``forge_blender_runtime`` compiler (``runner.run_job``). Frame sequences are encoded here with FFmpeg, so a
shot comes back as an MP4 the assembly server can join.

Tool argument names match the 2D renderer's payloads where both serve a capability (``variants``,
``identity``, ``scene``, ``accent``, ``out_path``), and 3D-only inputs have their own names (``shot3d``), so
the gateway can hand the same payload to either engine: if Blender is missing, the call simply falls back.

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import os
import shutil
import tempfile
import time
from functools import cache
from pathlib import Path
from typing import Any, Literal

import anyio
from mcp.server.mcpserver import Context

from core.blender import find_blender
from core.hardware import worker_tier
from forge_blender_runtime import RUNTIME_VERSION
from forge_blender_runtime.rig import PROFILE
from forge_servers.blender import assets, sheets
from forge_servers.blender.runner import run_job
from forge_servers.blender.schemas import EnvironmentSpec, Identity, ShotSpec, Style, VehicleSpec
from forge_servers.common.errors import guard, invalid
from forge_servers.common.ffmpeg import run_ffmpeg
from forge_servers.common.runtime import envelope, make_server, safe_path
from services.render.ffmpeg import probe_duration

SERVER_VERSION = "0.1.0"
EMOTIONS = ["neutral", "happy", "excited", "surprised", "sad", "angry"]
MAX_PIXELS = 3840 * 2160


@cache
def blender_tag() -> str:
    info = find_blender()
    return f"blender-{info.version}" if info.supported else "blender-unavailable"


def version() -> str:
    # The asset fingerprint is part of the version: installing an HDRI must not serve renders made without it.
    return f"{SERVER_VERSION}+{blender_tag()}+rt-{RUNTIME_VERSION}+assets-{assets.fingerprint()}"


VERSION = version()
app = make_server("forge-blender", VERSION, "Headless Blender 3D: characters, sets, shots (Eevee).")
if PROFILE == "toon":  # the painted faces are generated, not downloaded (Blender's Python has no Pillow)
    from services.render.face_atlas import ensure_atlases

    ensure_atlases(assets.library_root())


def _resolution(resolution: list[int]) -> tuple[int, int]:
    if len(resolution) != 2:
        raise invalid("resolution must be [width, height]")
    w, h = int(resolution[0]), int(resolution[1])
    if not (64 <= w <= 3840 and 64 <= h <= 3840) or w * h > MAX_PIXELS:
        raise invalid("resolution must be between 64x64 and 3840x2160")
    return w // 2 * 2, h // 2 * 2  # H.264 4:2:0 needs even dimensions


def _hdri_asset(env: dict) -> dict | None:
    template = "home" if (env.get("set") or {}).get("walls") else env.get("template", "generic")  # lit like a room
    return assets.pick_hdri(template, env.get("time_of_day", "day"))


def _hdri(env: dict) -> str | None:
    pick = _hdri_asset(env)
    return pick["abs_path"] if pick else None


def _with_models(env: dict) -> dict:
    """The runtime environment with the story-object models resolved to installed files (``model_paths``), and a
    composed set's library props resolved through the index (a request can never name a file itself)."""
    if env.get("models"):
        env["model_paths"], _ = assets.model_paths(env["models"])
    if env.get("set"):
        assets.resolve_set(env["set"])
    return env


def _assets_used(env: dict) -> list[dict]:
    """Bill of materials for LICENSES.json: every library asset that went into the pixels."""
    pick = _hdri_asset(env)
    used = [{"id": pick["id"], "license": pick["license"]}] if pick else []
    return used + assets.model_paths(env.get("models") or {})[1] + assets.set_assets(env.get("set"))


async def _progress(ctx: Context | None, span: tuple[float, float], label: str):
    lo, hi = span

    async def report(done: int, total: int) -> None:
        if ctx is not None and total:
            await ctx.report_progress(lo + (hi - lo) * done / total, 1.0, f"{label} {done}/{total}")
    return report


@app.tool()
@guard
async def health() -> dict[str, Any]:
    info = find_blender()
    return {"status": "healthy" if info.supported else "unhealthy", "pid": os.getpid(),
            "provider_version": VERSION, "tier": worker_tier().name,
            "engines": {"blender": {"available": info.supported, "version": info.version,
                                    "path": str(info.path) if info.path else None, "reason": info.reason}},
            "assets": {"fingerprint": assets.fingerprint(), "count": len(assets.manifest().get("assets", []))}}


async def _render(ctx: Context | None, shot: ShotSpec, out: Path, *, quality: str, fps: int, size: tuple[int, int],
                  crf: int, preset: str, blend_path: str | None) -> dict[str, Any]:
    spec = shot.runtime()
    _with_models(spec["environment"])
    tmp = Path(tempfile.mkdtemp(prefix="forge-frames-"))
    try:
        job = {"kind": "shot", "shot": spec, "fps": fps, "resolution": list(size), "quality": quality,
               "frames_dir": str(tmp), "hdri": _hdri(spec["environment"])}
        if blend_path:
            job["blend_path"] = str(safe_path(blend_path, argument="blend_path"))
        t0 = time.perf_counter()
        result = await run_job(job, progress=await _progress(ctx, (0.0, 0.92), f"rendering {shot.id}"))
        out.parent.mkdir(parents=True, exist_ok=True)

        def encode() -> float:
            run_ffmpeg(["-framerate", str(fps), "-start_number", str(result["frame_start"]),
                        "-i", str(tmp / "f_%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
                        "-preset", preset, "-movflags", "+faststart", str(out)])
            return probe_duration(str(out))

        if ctx is not None:
            await ctx.report_progress(0.94, 1.0, f"encoding {shot.id}")
        duration = await anyio.to_thread.run_sync(encode)
        metrics = {"seconds": round(time.perf_counter() - t0, 3), "frames": result["frames"],
                   "render_seconds": result.get("render_seconds"), "build_seconds": result.get("build_seconds"),
                   "seconds_per_frame": round(result.get("render_seconds", 0) / max(1, result["frames"]), 3),
                   "props_unmapped": result.get("environment", {}).get("props_unmapped", []),
                   "accessories_unmapped": result.get("accessories_unmapped", {}),
                   "hdri": bool(job["hdri"]), "quality": quality}
        return envelope({"path": str(out)}, VERSION, metrics, path=str(out), duration=duration,
                        frames=result["frames"], engine="blender-eevee",
                        assets_used=_assets_used(spec["environment"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.tool()
@guard
async def render_shot(ctx: Context, shot3d: ShotSpec, out_path: str, quality: Literal["final", "preview"] = "final",
                      fps: int = 24, resolution: list[int] | None = None, crf: int = 18,
                      blend_path: str | None = None) -> dict[str, Any]:
    """Render one IR shot to an MP4 (Eevee). ``blend_path`` additionally saves the scene for artists."""
    if not 1 <= fps <= 60 or not 0 <= crf <= 40:
        raise invalid("fps must be 1-60 and crf 0-40")
    out = safe_path(out_path, argument="out_path")
    return await _render(ctx, shot3d, out, quality=quality, fps=fps, size=_resolution(resolution or [1280, 720]),
                         crf=crf, preset="medium", blend_path=blend_path)


@app.tool()
@guard
async def render_doc_shot(ctx: Context, doc: dict[str, Any], out_path: str, quality: Literal["final", "preview"] = "final", fps: int = 24,
                          resolution: list[int] | None = None, crf: int = 16, still_at: float | None = None) -> dict[str, Any]:
    """Render one faceless documentary shot to an MP4 (Eevee), graded with bloom, vignette and film grain, or one still to a PNG with ``still_at``.

    ``doc``: ``{"kind": "forest" | "porch" | "paper" | "comet" | "black_hole" | "saucer" | "diagram" | "sea" | "globe" | "barograph" | "sun" | "aurora" | "telegraph" | "strata" | "capsite" | "gears" | "seabed", "seconds": 5.0, "camera": [{"t", "pos", "aim", "lens"}, ...]}``
    and what that kind takes (``forge_blender_runtime.docshots``): a forest's ``blast_at``, ``state``, ``fireball``, ``winters``. ``grade``: ``"soft"``
    for a bright picture with hardly any vignette or grain."""
    from services.render.grade import GRADES

    if not 1 <= fps <= 60 or not 0 <= crf <= 40:
        raise invalid("fps must be 1-60 and crf 0-40")
    if not doc.get("kind") or not (doc.get("camera") or doc.get("view")) or float(doc.get("seconds") or 0) <= 0:
        raise invalid("doc needs kind, seconds and a camera (or a named view of a world that has them)")
    grade = str(doc.get("grade") or "documentary")
    if grade not in GRADES:
        raise invalid(f"grade must be one of {', '.join(GRADES)}")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    size = _resolution(resolution or [720, 1280])
    tmp = Path(tempfile.mkdtemp(prefix="forge-doc-"))
    try:
        job: dict[str, Any] = {"kind": "doc", "doc": doc, "fps": fps, "resolution": list(size), "quality": quality, "frames_dir": str(tmp)}
        if still_at is not None:
            job.update(still_path=str(out), t=float(still_at))
        t0 = time.perf_counter()
        result = await run_job(job, progress=await _progress(ctx, (0.0, 0.92), "rendering documentary shot"))
        if still_at is not None:
            return envelope({"path": str(out)}, SERVER_VERSION, {"render_seconds": round(time.perf_counter() - t0, 1)}, path=str(out), doc=result.get("doc"))

        def encode() -> float:
            run_ffmpeg(["-framerate", str(fps), "-start_number", str(result["frame_start"]), "-i", str(tmp / "f_%04d.png"), "-vf", GRADES[grade],
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf), "-preset", "medium" if quality == "final" else "veryfast",
                        "-movflags", "+faststart", str(out)])
            return probe_duration(str(out))

        await ctx.report_progress(0.94, 1.0, "encoding")
        duration = await anyio.to_thread.run_sync(encode)
        return envelope({"path": str(out)}, SERVER_VERSION, {"render_seconds": round(time.perf_counter() - t0, 1)}, path=str(out), duration=duration, doc=result.get("doc"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.tool()
@guard
async def render_vehicle_shot(ctx: Context, vehicle: VehicleSpec, out_path: str,
                              quality: Literal["final", "preview"] = "final", fps: int = 24,
                              resolution: list[int] | None = None, crf: int = 18,
                              blend_path: str | None = None) -> dict[str, Any]:
    """Render a vehicle shot (a procedural car drifting, racing or cruising on a mountain road) to an MP4 (Eevee).

    Frames are rendered by one headless Blender process and encoded here, like ``render_shot``."""
    if not 1 <= fps <= 60 or not 0 <= crf <= 40:
        raise invalid("fps must be 1-60 and crf 0-40")
    out = safe_path(out_path, argument="out_path")
    size = _resolution(resolution or [1280, 720])
    spec = vehicle.runtime()
    car_credit: list[dict[str, Any]] = []
    for slot, path_key in (("car_model", "car_model_path"), ("rival_model", "rival_model_path")):
        if spec.get(slot):
            spec[path_key], car_cfg = assets.car_model(spec[slot])
            car_credit.append({"id": f"car-{spec[slot]}", "license": {
                "class": "permissive", "spdx": car_cfg.get("license", "unknown"), "engine": f"{car_cfg.get('title', spec[slot])} by "
                f"{car_cfg.get('author', 'unknown')} ({car_cfg.get('url', 'no source recorded')})"}})
    tmp = Path(tempfile.mkdtemp(prefix="forge-vehicle-"))
    try:
        hdri = assets.pick_hdri("street", spec["time_of_day"])
        job: dict[str, Any] = {"kind": "vehicle", "vehicle": spec, "fps": fps, "resolution": list(size),
                               "quality": quality, "frames_dir": str(tmp), "hdri": hdri["abs_path"] if hdri else None}
        if blend_path:
            job["blend_path"] = str(safe_path(blend_path, argument="blend_path"))
        t0 = time.perf_counter()
        result = await run_job(job, progress=await _progress(ctx, (0.0, 0.92), "rendering vehicle shot"))
        out.parent.mkdir(parents=True, exist_ok=True)

        def encode() -> float:
            run_ffmpeg(["-framerate", str(fps), "-start_number", str(result["frame_start"]),
                        "-i", str(tmp / "f_%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
                        "-preset", "medium" if quality == "final" else "veryfast", "-movflags", "+faststart", str(out)])
            return probe_duration(str(out))

        await ctx.report_progress(0.94, 1.0, "encoding")
        duration = await anyio.to_thread.run_sync(encode)
        vinfo = result.get("vehicle", {})
        metrics = {"seconds": round(time.perf_counter() - t0, 3), "frames": result["frames"],
                   "render_seconds": result.get("render_seconds"), "build_seconds": result.get("build_seconds"),
                   "seconds_per_frame": round(result.get("render_seconds", 0) / max(1, result["frames"]), 3),
                   "road_m": result.get("road_m"), "corners": result.get("corners"), "puffs": vinfo.get("puffs"),
                   "skid_marks": vinfo.get("skid_marks"), "cameras": vinfo.get("cameras"), "quality": quality}
        return envelope({"path": str(out)}, VERSION, metrics, path=str(out), duration=duration,
                        frames=result["frames"], engine="blender-eevee",
                        assets_used=[*([{"id": hdri["id"], "license": hdri["license"]}] if hdri else []), *car_credit])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.tool()
@guard
async def render_playblast(ctx: Context, shot3d: ShotSpec, out_path: str, fps: int = 12,
                           resolution: list[int] | None = None) -> dict[str, Any]:
    """Fast low-sample preview of one shot (the preview gate)."""
    if not 1 <= fps <= 30:
        raise invalid("fps must be 1-30")
    out = safe_path(out_path, argument="out_path")
    return await _render(ctx, shot3d, out, quality="preview", fps=fps, size=_resolution(resolution or [640, 360]),
                         crf=26, preset="veryfast", blend_path=None)


@app.tool()
@guard
async def shot_still(shot3d: ShotSpec, t_local: float, out_path: str, resolution: list[int] | None = None) -> dict[str, Any]:
    """One frame of a shot at *t_local* seconds into it (storyboard stills)."""
    if not 0 <= t_local <= shot3d.duration_s:
        raise invalid("t_local must lie inside the shot")
    out = safe_path(out_path, argument="out_path")
    spec = shot3d.runtime()
    _with_models(spec["environment"])
    size = _resolution(resolution or [640, 360])
    result = await run_job({"kind": "shot", "shot": spec, "fps": 24, "resolution": list(size), "quality": "preview",
                            "t": t_local, "still_path": str(out), "hdri": _hdri(spec["environment"])})
    return envelope({"path": str(out)}, VERSION, {"seconds": result["seconds"]}, path=str(out))


@app.tool()
@guard
async def concept_sheet(variants: list[Identity], out_path: str, label: str = "",
                        style: Style = "pixar_like") -> dict[str, Any]:
    """The character options side by side in 3D, with option labels and colour swatches."""
    if not 1 <= len(variants) <= 4:
        raise invalid("variants must hold 1-4 identities")
    out = safe_path(out_path, argument="out_path")
    with tempfile.TemporaryDirectory(prefix="forge-sheet-") as tmp:
        render = Path(tmp) / "render.png"
        result = await run_job({"kind": "concept_sheet", "style": style, "out_path": str(render),
                                "variants": [v.model_dump() for v in variants], "resolution": [300 * len(variants), 420]})
        sheets.concept_sheet(render, [v.model_dump() for v in variants], out)
    return envelope({"path": str(out)}, VERSION, {"seconds": result["seconds"]}, path=str(out))


@app.tool()
@guard
async def expression_sheet(identity: Identity, out_path: str, style: Style = "pixar_like") -> dict[str, Any]:
    """Head close-ups of the locked character in each emotion (the expression reference)."""
    out = safe_path(out_path, argument="out_path")
    with tempfile.TemporaryDirectory(prefix="forge-expr-") as tmp:
        tiles = [Path(tmp) / f"{e}.png" for e in EMOTIONS]
        result = await run_job({"kind": "expressions", "style": style, "identity": identity.model_dump(),
                                "emotions": EMOTIONS, "out_paths": [str(t) for t in tiles], "resolution": [260, 300]})
        sheets.grid(tiles, [e.capitalize() for e in EMOTIONS], out, columns=len(EMOTIONS))
    return envelope({"path": str(out)}, VERSION, {"seconds": result["seconds"]}, path=str(out))


@app.tool()
@guard
async def environment_layout(scene: EnvironmentSpec) -> dict[str, Any]:
    """Where everything in a set stands, as world-space boxes (for previs collision checks); renders nothing."""
    env = _with_models(scene.runtime())
    result = await run_job({"kind": "environment_layout", "environment": env})
    return envelope({}, VERSION, {"objects": len(result["objects"]), "seconds": result["seconds"]},
                    template=result["template"], objects=result["objects"], props_unmapped=result["props_unmapped"])


@app.tool()
@guard
async def build_environment(scene: EnvironmentSpec, out_path: str, accent: str = "#FFD166",
                            style: Style = "pixar_like", blend_path: str | None = None) -> dict[str, Any]:
    """Build a set and render its establishing view (scene concept); optionally save the .blend."""
    out = safe_path(out_path, argument="out_path")
    env = _with_models(scene.runtime())
    if accent.startswith("#") and len(accent) == 7:
        env["accent"] = accent
    job: dict[str, Any] = {"kind": "environment", "style": style, "environment": env, "out_path": str(out),
                           "resolution": [768, 432], "hdri": _hdri(env)}
    if blend_path:
        job["blend_path"] = str(safe_path(blend_path, argument="blend_path"))
    result = await run_job(job)
    sheets.label(out, scene.name)
    outputs = {"path": str(out), **({"blend": job["blend_path"]} if blend_path else {})}
    return envelope(outputs, VERSION, {"seconds": result["seconds"],
                                       "props_unmapped": result.get("props_unmapped", [])}, path=str(out))


@app.tool()
@guard
async def build_character(identity: Identity, out_path: str, style: Style = "pixar_like",
                          glb_path: str | None = None, blend_path: str | None = None) -> dict[str, Any]:
    """Rigged 3D character: turnaround sheet (front, 3/4, side, back) + optional .glb (web viewer) and .blend."""
    if not identity.id:
        raise invalid("identity.id is required")
    out = safe_path(out_path, argument="out_path")
    with tempfile.TemporaryDirectory(prefix="forge-char-") as tmp:
        views = [Path(tmp) / f"{n}.png" for n in ("front", "three_quarter", "side", "back")]
        job: dict[str, Any] = {"kind": "character", "style": style, "identity": identity.model_dump(),
                               "view_paths": [str(v) for v in views], "resolution": [320, 420]}
        if glb_path:
            job["glb_path"] = str(safe_path(glb_path, argument="glb_path"))
        if blend_path:
            job["blend_path"] = str(safe_path(blend_path, argument="blend_path"))
        result = await run_job(job)
        sheets.grid(views, ["Front", "3/4", "Side", "Back"], out, columns=4)
    outputs = {"path": str(out)}
    for key in ("glb_path", "blend_path"):
        if job.get(key):
            outputs[key.removesuffix("_path")] = job[key]
    return envelope(outputs, VERSION, {"seconds": result["seconds"], "bones": len(result.get("bones", [])),
                                       "accessories_unmapped": result.get("accessories_unmapped", [])},
                    path=str(out), skeleton=result.get("bones", []))
