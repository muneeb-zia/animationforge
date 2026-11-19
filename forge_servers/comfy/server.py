"""forge-comfy MCP server (architecture §6.3, §10): AI images through ComfyUI.

Tools: health, list_workflows, run_workflow, concept_art, turnaround, texture, background, restyle_frames, paint_plates, upscale_plate, animate_plate.

The server never lets a caller send an arbitrary ComfyUI graph. Every tool picks a versioned workflow template
(``workflows/*.json``), fills its typed, bounded parameters, checks the weights it needs against the licence policy,
and only then talks to the engine (``process.ComfyRuntime``: a supervised ComfyUI child process, or an external one).

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import contextlib
import hashlib
import io
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

import anyio
import numpy as np
from mcp.server.mcpserver import Context
from PIL import Image

from core.comfy import find_comfyui
from core.config import get_settings
from core.hardware import Tier, worker_tier
from forge_servers.comfy import imaging, prompts
from forge_servers.comfy.catalog import Catalog, Workflow
from forge_servers.comfy.client import ComfyError
from forge_servers.comfy.process import ComfyRuntime, to_tool_error
from forge_servers.common.errors import ForgeToolError, guard, invalid
from forge_servers.common.ffmpeg import run_ffmpeg
from forge_servers.common.runtime import envelope, make_server, safe_path

SERVER_VERSION = "0.1.0"
WORKFLOWS = Path(__file__).resolve().parent / "workflows"
CATALOG = Catalog.load(WORKFLOWS)  # a malformed workflow fails the server at start, not mid-render
MAX_OPTIONS = 4
JOB_TIMEOUT_S = 420.0  # one image; a 4 GB laptop needs 20-60 s, a first call also loads the weights


def _engine_version() -> str:
    if get_settings().comfyui_url:
        return "external"
    install = find_comfyui()
    return install.version if install else "unavailable"


VERSION = f"{SERVER_VERSION}+comfyui-{_engine_version()}+wf-{CATALOG.fingerprint()}"
app = make_server("forge-comfy", VERSION, "AI images (concept art, textures, backgrounds) via ComfyUI workflows.")
runtime = ComfyRuntime()


def _free_policy() -> bool:
    mode = get_settings().comfy_free_after_job.strip().lower()
    return worker_tier() <= Tier.T1 if mode == "auto" else mode in ("1", "true", "yes", "on")


@contextlib.asynccontextmanager
async def _gpu_scope():  # noqa: ANN202
    """On small GPUs hand the VRAM back after the tool call: Blender shares the card (see forge_gateway.gpu)."""
    try:
        yield
    finally:
        if _free_policy() and runtime.status()["running"]:
            with contextlib.suppress(Exception):
                client = await runtime.client()
                await client.free()


async def _frames(ctx: Context | None, workflow_id: str, params: dict[str, Any], *, span: tuple[float, float] = (0.0, 1.0),
                  label: str = "", timeout: float = JOB_TIMEOUT_S) -> tuple[list[bytes], Workflow, list[dict[str, Any]]]:
    """Validate -> check licences and weights -> run on the engine -> every image it made."""
    wf = CATALOG.get(workflow_id)
    tier = worker_tier()
    commercial = get_settings().commercial_mode
    wf.check_licenses(commercial_mode=commercial)  # first: a refusal must not be masked by "wrong tier"
    wf.require_tier(tier)
    used = wf.check_models(commercial_mode=commercial)
    graph = wf.instantiate(params, tier=tier)
    lo, hi = span

    async def report(fraction: float, message: str) -> None:
        if ctx is not None:
            await ctx.report_progress(lo + (hi - lo) * fraction, 1.0, f"{label} {message}".strip())

    client = await runtime.client()
    try:
        images = await client.run(graph, progress=report, timeout=timeout)
    except ComfyError as exc:
        raise to_tool_error(exc) from exc
    return [i.data for i in images], wf, used


async def _generate(ctx: Context | None, workflow_id: str, params: dict[str, Any], *, span: tuple[float, float] = (0.0, 1.0),
                    label: str = "", timeout: float = JOB_TIMEOUT_S) -> tuple[Image.Image, Workflow, list[dict[str, Any]]]:
    """The first image of a workflow, post-processed."""
    frames, wf, used = await _frames(ctx, workflow_id, params, span=span, label=label, timeout=timeout)
    img = Image.open(io.BytesIO(frames[0])).convert("RGB")
    if "tileable" in wf.post:
        img = imaging.make_tileable(img)
    return img, wf, used


def _seam(img: Image.Image) -> float:
    a = np.asarray(img.convert("RGB"), dtype=float)
    return round(float((np.abs(a[:, 0] - a[:, -1]).mean() + np.abs(a[0] - a[-1]).mean()) / 2), 2)


def _write(img: Image.Image, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(imaging.png_bytes(img))  # bytes, not text: identical on every OS (constraint C6)


def _style(style: str) -> str:
    if style not in prompts.STYLES:
        raise invalid(f"style must be one of {', '.join(prompts.STYLES)}")
    return style


def _models(used: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"id": m["id"], "title": m["title"], "license_class": m["effective_class"]} for m in used]


@app.tool()
@guard
async def health() -> dict[str, Any]:
    st = runtime.status()
    tier = worker_tier()
    commercial = get_settings().commercial_mode
    rows = CATALOG.describe(tier=tier, commercial_mode=commercial)
    usable = [r["id"] for r in rows if r["available"]]
    if not st["installed"]:
        status = "unhealthy"
    elif not usable:
        status = "degraded"
    else:
        status = "healthy"
    return {"status": status, "pid": os.getpid(), "provider_version": VERSION, "tier": tier.name,
            "engines": {"comfyui": st}, "workflows": {"available": usable,
                                                      "unavailable": {r["id"]: r["reason"] for r in rows if not r["available"]}}}


@app.tool()
@guard
async def list_workflows() -> dict[str, Any]:
    """Every workflow with its parameters and whether it can run on this machine (tier, licence, weights)."""
    return {"workflows": CATALOG.describe(tier=worker_tier(), commercial_mode=get_settings().commercial_mode),
            "catalog": CATALOG.fingerprint()}


@app.tool()
@guard
async def run_workflow(ctx: Context, workflow: str, out_path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run any catalogued workflow with its typed parameters; the first image is written to ``out_path``."""
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    async with _gpu_scope():
        img, wf, used = await _generate(ctx, workflow, dict(params or {}), label=workflow)
    _write(img, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)}, path=str(out),
                    width=img.width, height=img.height, workflow=f"{wf.id}@{wf.version}", models=_models(used))


@app.tool()
@guard
async def concept_art(ctx: Context, prompt: str, out_path: str, seeds: list[int] | None = None, style: str = "pixar_like",
                      workflow: str = "concept_art_sd15", width: int = 512, height: int = 512, steps: int = 22,
                      cfg: float = 7.0) -> dict[str, Any]:
    """Several concept options for one subject (one seed each), as a labelled sheet plus each option's palette.

    The palette (primary / secondary / accent) is read from each option's own image, so choosing an option at the
    character gate can set the 3D character's colours exactly.
    """
    seeds = [0, 1, 2] if seeds is None else list(seeds)  # an explicit empty list is an error, not 'use the default'
    if not 1 <= len(seeds) <= MAX_OPTIONS:
        raise invalid(f"seeds must hold 1-{MAX_OPTIONS} values")
    style = _style(style)
    positive, negative = prompts.compose("character", prompt, style)
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    images: list[Image.Image] = []
    options: list[dict[str, Any]] = []
    used: list[dict[str, Any]] = []
    wf = None
    async with _gpu_scope():
        for i, seed in enumerate(seeds):
            img, wf, used = await _generate(
                ctx, workflow, {"prompt": positive, "negative": negative, "seed": seed, "width": width, "height": height,
                                "steps": steps, "cfg": cfg},
                span=(i / len(seeds), (i + 1) / len(seeds)), label=f"option {i + 1}/{len(seeds)}")
            pal = imaging.extract_palette(img)
            images.append(img)
            options.append({"seed": seed, "palette": {k: pal[k] for k in ("primary", "secondary", "accent")},
                            "swatches": pal["swatches"]})
    assert wf is not None
    _write(imaging.option_sheet(images, [o["palette"] for o in options], cell=max(256, min(width, 384))), out)
    seconds = round(time.perf_counter() - t0, 3)
    return envelope({"path": str(out)}, VERSION, {"seconds": seconds, "images": len(seeds),
                                                  "seconds_per_image": round(seconds / len(seeds), 3)},
                    path=str(out), options=options, prompt=positive, workflow=f"{wf.id}@{wf.version}", models=_models(used))


@app.tool()
@guard
async def turnaround(ctx: Context, prompt: str, out_path: str, seed: int = 0, style: str = "pixar_like") -> dict[str, Any]:
    """EXPERIMENTAL front/side/back character sheet. SD 1.5 alone does not keep a character identical across views."""
    positive, negative = prompts.compose("turnaround", prompt, _style(style))
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    async with _gpu_scope():
        img, wf, used = await _generate(ctx, "turnaround_sd15", {"prompt": positive, "negative": negative, "seed": seed},
                                        label="turnaround")
    _write(img, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)}, path=str(out),
                    width=img.width, height=img.height, workflow=f"{wf.id}@{wf.version}", experimental=True,
                    models=_models(used))


@app.tool()
@guard
async def texture(ctx: Context, prompt: str, out_path: str, seed: int = 0, size: int = 512) -> dict[str, Any]:
    """A seamless square texture (e.g. 'weathered red brick wall', 'knitted wool'). ``seam_before``/``seam_after``
    are the mean edge mismatch (0-255) so the effect of the tiling step is measurable."""
    positive, negative = prompts.compose("texture", prompt, "pixar_like")
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    async with _gpu_scope():
        img, wf, used = await _generate(ctx, "texture_tileable_sd15", {
            "prompt": positive, "negative": negative, "seed": seed, "width": size, "height": size}, label="texture")
    _write(img, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3), "seam_after": _seam(img)},
                    path=str(out), width=img.width, height=img.height, workflow=f"{wf.id}@{wf.version}", models=_models(used))


@app.tool()
@guard
async def background(ctx: Context, prompt: str, out_path: str, seed: int = 0, style: str = "pixar_like", width: int = 768,
                     height: int = 432) -> dict[str, Any]:
    """A painted backdrop (no people), 16:9 by default."""
    positive, negative = prompts.compose("background", prompt, _style(style))
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    async with _gpu_scope():
        img, wf, used = await _generate(ctx, "background_sd15", {
            "prompt": positive, "negative": negative, "seed": seed, "width": width, "height": height}, label="background")
    _write(img, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)}, path=str(out),
                    width=img.width, height=img.height, workflow=f"{wf.id}@{wf.version}", models=_models(used))


@app.tool()
@guard
async def restyle_frames(ctx: Context, image_path: str, prompt: str, out_path: str, seed: int = 0, denoise: float = 0.55,
                         control_strength: float = 0.8, style: str = "pixar_like") -> dict[str, Any]:
    """Re-paint one rendered frame, keeping its edges (Canny ControlNet). Needs tier T2 and the ControlNet weights."""
    src = safe_path(image_path, must_exist=True, argument="image_path")
    out = safe_path(out_path, argument="out_path")
    positive, negative = prompts.compose("character", prompt, _style(style))
    data = src.read_bytes()
    t0 = time.perf_counter()
    async with _gpu_scope():
        wf = CATALOG.get("restyle_controlnet_sd15")
        wf.check_licenses(commercial_mode=get_settings().commercial_mode)  # fail before uploading anything
        wf.require_tier(worker_tier())
        wf.check_models(commercial_mode=get_settings().commercial_mode)
        client = await runtime.client()
        try:
            name = await client.upload_image(f"forge_{hashlib.sha256(data).hexdigest()[:16]}.png", data)
        except ComfyError as exc:
            raise to_tool_error(exc) from exc
        img, wf, used = await _generate(ctx, "restyle_controlnet_sd15", {
            "prompt": positive, "negative": negative, "seed": seed, "image": name, "denoise": denoise,
            "control_strength": control_strength}, label="restyle")
    _write(img, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)}, path=str(out),
                    width=img.width, height=img.height, workflow=f"{wf.id}@{wf.version}", experimental=True,
                    models=_models(used))


PLATE_TIMEOUT_S = 900.0  # a first plate also loads about 10 GB of weights
MAX_PLATES = 60
_PLATE_NAME = re.compile(r"[a-z0-9_]{1,48}")


def _plate_stamp(text: str, seed: int, steps: int, size: tuple[int, int], upscale: bool, refine: float = 0.0, engine: str = "z_image") -> str:
    parts = [text, seed, steps, size, upscale] + ([round(refine, 3)] if refine else [])  # plates painted before refine keep their stamp
    if engine != "z_image":  # likewise plates painted before there was a choice of engine
        parts.append(engine)
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()[:16]


# R&D 2026-11-15, the same hard prompts on both: Z-Image Turbo drew the better aircraft (formation, airfield, flying boat),
# FLUX.2 [klein] 4B the better period ships and the one single-engine plane Z-Image kept doubling. A plate names its engine.
PLATE_ENGINES = {"z_image": ("plate_z_image", 8), "flux2_klein": ("plate_flux2_klein", 4)}


async def _upscale(ctx: Context | None, img: Image.Image, width: int, height: int, *, span: tuple[float, float], label: str) -> Image.Image:
    data = imaging.png_bytes(img)
    client = await runtime.client()
    try:
        name = await client.upload_image(f"forge_{hashlib.sha256(data).hexdigest()[:16]}.png", data)
    except ComfyError as exc:
        raise to_tool_error(exc) from exc
    big, _, _ = await _generate(ctx, "plate_upscale", {"image": name, "width": width, "height": height}, span=span, label=label, timeout=PLATE_TIMEOUT_S)
    return big


async def _refine(ctx: Context | None, img: Image.Image, prompt: str, seed: int, denoise: float, out: tuple[int, int], *,
                  span: tuple[float, float], label: str) -> Image.Image:
    """The second painting pass: the plate enlarged and repainted at low strength from its own prompt, so it gains detail."""
    data = imaging.png_bytes(img)
    client = await runtime.client()
    try:
        name = await client.upload_image(f"forge_{hashlib.sha256(data).hexdigest()[:16]}.png", data)
    except ComfyError as exc:
        raise to_tool_error(exc) from exc
    big, _, _ = await _generate(ctx, "plate_refine", {"image": name, "prompt": prompt, "seed": seed, "denoise": denoise, "out_width": out[0], "out_height": out[1]},
                                span=span, label=label, timeout=PLATE_TIMEOUT_S)
    return big


@app.tool()
@guard
async def paint_plates(ctx: Context, plates: list[dict[str, Any]], folder: str, era: str = "", people: bool = False, width: int = 832, height: int = 1472,
                       steps: int = 8, upscale: bool = True, upscale_size: list[int] | None = None, refine: float = 0.0) -> dict[str, Any]:
    """Paint a documentary Short's film stills: ``plates`` is ``[{"name", "prompt", "seed", "people"}]``, written to ``folder/<name>.png``.
    ``people`` on a plate overrides the film's: a figure seen from behind or far off is fine, a face is not.

    Only what changed is painted: a plate whose prompt, seed or settings are the same as last time is kept, and a changed prompt repaints by
    itself. ``era`` ("1872") keeps the period right. Each plate is painted at the model's own size, then sharpened to ``upscale_size``;
    ``refine`` (0.2-0.45) instead repaints it larger at that strength, which adds real detail (about twice the time)."""
    if refine and not 0.1 <= refine <= 0.6:
        raise invalid("refine must be 0 (off) or between 0.1 and 0.6")
    if not 1 <= len(plates) <= MAX_PLATES:
        raise invalid(f"plates must hold 1-{MAX_PLATES} entries")
    names = [str(p.get("name", "")) for p in plates]
    bad = [n for n in names if not _PLATE_NAME.fullmatch(n)]
    if bad or len(set(names)) != len(names):
        raise invalid(f"plate names must be unique lowercase words with underscores: {bad or names}")
    big = tuple(upscale_size or (1216, 2152))
    root = safe_path(folder, argument="folder")
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / "paint_log.json"
    log: dict[str, str] = json.loads(log_path.read_text(encoding="utf-8")) if log_path.is_file() else {}
    t0 = time.perf_counter()
    painted, kept = [], []
    used: list[dict[str, Any]] = []
    async with _gpu_scope():
        for i, p in enumerate(plates):
            name, seed = names[i], int(p.get("seed", 7))
            out = root / f"{name}.png"
            text = prompts.plate(str(p.get("prompt", "")), era, bool(p.get("people", people)))
            engine = str(p.get("engine") or "z_image")
            if engine not in PLATE_ENGINES:
                raise invalid(f"plates[{i}].engine must be one of {sorted(PLATE_ENGINES)}")
            workflow, engine_steps = PLATE_ENGINES[engine]
            plate_steps = steps if engine == "z_image" else engine_steps
            stamp = _plate_stamp(text, seed, plate_steps, (width, height), upscale, refine, engine)
            if out.is_file() and log.get(name, stamp) == stamp:
                log[name] = stamp  # a plate from before this log existed is taken as it is
                kept.append(name)
                continue
            span = (i / len(plates), (i + 0.9) / len(plates))
            img, _, used = await _generate(ctx, workflow, {"prompt": text, "seed": seed, "steps": plate_steps, "width": width, "height": height},
                                           span=span, label=f"plate {i + 1}/{len(plates)} {name}", timeout=PLATE_TIMEOUT_S)
            if refine:
                img = await _refine(ctx, img, text, seed, refine, big, span=(span[1], (i + 1) / len(plates)), label=f"refine {name}")
            elif upscale:
                img = await _upscale(ctx, img, big[0], big[1], span=(span[1], (i + 1) / len(plates)), label=f"sharpen {name}")
            _write(img, out)
            log[name] = stamp
            log_path.write_text(json.dumps(log, indent=1, sort_keys=True), encoding="utf-8")  # after every plate: a crash loses only the one being painted
            painted.append(name)
    log_path.write_text(json.dumps(log, indent=1, sort_keys=True), encoding="utf-8")
    seconds = round(time.perf_counter() - t0, 1)
    files = {n: str(root / f"{n}.png") for n in names}
    return envelope(files, VERSION, {"seconds": seconds, "painted": len(painted), "kept": len(kept)}, painted=painted, kept=kept, files=files, models=_models(used))


CLIP_TIMEOUT_S = 3000.0
MAX_CLIP_S = 5.0
CLIP_LEAD = 2  # frames the finishing step drops from the start of a clip


def clip_length(seconds: float, fps: float) -> int:
    """How many frames to ask Wan for: enough for the shot, and of the form 4n+1, the only lengths it can make."""
    need = math.ceil(seconds * fps) + CLIP_LEAD
    return min(121, max(9, 4 * math.ceil((need - 1) / 4) + 1))


@app.tool()
@guard
async def animate_plate(ctx: Context, image_path: str, motion: str, out_path: str, seconds: float, seed: int = 11, width: int = 544, height: int = 960, steps: int = 20,
                        cfg: float = 5.0, shift: float = 8.0, fps: float = 24.0) -> dict[str, Any]:
    """Real motion from one painted plate (Wan 2.2 TI2V 5B): the picture moves as ``motion`` says. About three minutes of machine time per second of video on a 4 GB card."""
    src = safe_path(image_path, must_exist=True, argument="image_path")
    out = safe_path(out_path, argument="out_path")
    text = " ".join(motion.split())
    if not text:
        raise invalid("motion must say what moves")
    if not 0 < seconds <= MAX_CLIP_S:
        raise invalid(f"seconds must be above 0 and at most {MAX_CLIP_S:g}")
    length = clip_length(seconds, fps)
    data = imaging.png_bytes(Image.open(src).convert("RGB"))
    t0 = time.perf_counter()
    async with _gpu_scope():
        wf = CATALOG.get("plate_wan_i2v")
        wf.check_licenses(commercial_mode=get_settings().commercial_mode)  # fail before uploading anything
        wf.require_tier(worker_tier())
        wf.check_models(commercial_mode=get_settings().commercial_mode)
        client = await runtime.client()
        try:
            name = await client.upload_image(f"forge_{hashlib.sha256(data).hexdigest()[:16]}.png", data)
        except ComfyError as exc:
            raise to_tool_error(exc) from exc
        frames, wf, used = await _frames(ctx, "plate_wan_i2v", {"prompt": f"{text} Cinematic film, natural motion.", "image": name, "seed": seed, "width": width, "height": height, "steps": steps,
                                                                "cfg": cfg, "shift": shift, "length": length}, label="motion", timeout=CLIP_TIMEOUT_S)

    def encode() -> None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            for i, frame in enumerate(frames):
                (Path(tmp) / f"f{i:04d}.png").write_bytes(frame)
            run_ffmpeg(["-r", f"{fps:g}", "-i", str(Path(tmp) / "f%04d.png"), "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p", str(out)], timeout=600)

    await anyio.to_thread.run_sync(encode)
    spent = round(time.perf_counter() - t0, 1)
    return envelope({"path": str(out)}, VERSION, {"seconds": spent, "per_clip_second": round(spent / max(seconds, 0.01), 1)}, path=str(out), frames=len(frames), workflow=f"{wf.id}@{wf.version}", models=_models(used))


@app.tool()
@guard
async def upscale_plate(ctx: Context, image_path: str, out_path: str, width: int = 1216, height: int = 2152) -> dict[str, Any]:
    """Restore fine detail in one picture (Real-ESRGAN x4plus) and fit it to ``width`` x ``height``."""
    src = safe_path(image_path, must_exist=True, argument="image_path")
    out = safe_path(out_path, argument="out_path")
    t0 = time.perf_counter()
    async with _gpu_scope():
        big = await _upscale(ctx, Image.open(src).convert("RGB"), width, height, span=(0.0, 1.0), label="sharpen")
    _write(big, out)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)}, path=str(out), width=big.width, height=big.height)


__all__ = ["app", "VERSION", "ForgeToolError"]
