"""forge-comfy MCP server (architecture §6.3, §10): AI images through ComfyUI.

Tools: health, list_workflows, run_workflow, concept_art, turnaround, texture, background, restyle_frames.

The server never lets a caller send an arbitrary ComfyUI graph. Every tool picks a versioned workflow template
(``workflows/*.json``), fills its typed, bounded parameters, checks the weights it needs against the licence policy,
and only then talks to the engine (``process.ComfyRuntime``: a supervised ComfyUI child process, or an external one).

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import contextlib
import hashlib
import io
import os
import time
from pathlib import Path
from typing import Any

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


async def _generate(ctx: Context | None, workflow_id: str, params: dict[str, Any], *, span: tuple[float, float] = (0.0, 1.0),
                    label: str = "") -> tuple[Image.Image, Workflow, list[dict[str, Any]]]:
    """Validate -> check licences and weights -> run on the engine -> first image (post-processed)."""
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
        images = await client.run(graph, progress=report, timeout=JOB_TIMEOUT_S)
    except ComfyError as exc:
        raise to_tool_error(exc) from exc
    img = Image.open(io.BytesIO(images[0].data)).convert("RGB")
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


__all__ = ["app", "VERSION", "ForgeToolError"]
