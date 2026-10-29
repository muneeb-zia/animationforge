"""AnimationForge MCP — built-in, zero-install capability providers.

These providers make the whole pipeline work out-of-the-box on a laptop:
a local Ollama LLM (with deterministic fallback), a procedural 2D renderer,
local TTS, procedural music and FFmpeg.  They implement the same
``MCPProvider`` contract as the Blender/ComfyUI adapters, so heavier engines
can replace them per capability through the registry without agent changes.
"""

from __future__ import annotations

import asyncio
import json
import time
from functools import cache
from pathlib import Path
from typing import Any

import httpx

from core.config import get_settings
from core.errors import ProviderInvocationError, ValidationError
from core.logging import get_logger
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import (
    LicenseClass,
    LicenseInfo,
    ModelChoice,
    choose_model,
    evaluate_license,
    model_license,
)
from forge_gateway.licensing import normalize_model as _norm_model
from services.audio import mixer, music, tts
from services.render import ffmpeg as ff
from services.render import sheets
from services.render.characters import Identity
from services.render.compositor import render_still, render_video
from services.story import build_messages
from services.story.schemas import coerce_storyboard, template_storyboard

logger = get_logger(__name__)


# ── Story: Ollama (primary) ──────────────────────────────


class OllamaStoryProvider(MCPProvider):
    """Story writer on a local Ollama model.

    The model is chosen per call from a *chain* (``OLLAMA_MODEL`` then ``OLLAMA_FALLBACK_MODELS``): the
    first model that is pulled and whose licence — read from Ollama's ``/api/show``, not guessed from the
    tag — is allowed under ``COMMERCIAL_MODE``. If none qualifies the router falls back to the template.
    """

    name = "ollama"
    capabilities = ["story.generate"]
    cost_tier = "free_local"
    version = "ollama-api"
    _CHOICE_TTL_S = 60.0

    def __init__(self, base_url: str | None = None, model: str | None = None,
                 fallback_models: list[str] | None = None, commercial_mode: bool | None = None) -> None:
        s = get_settings()
        self._base = (base_url or s.ollama_base_url).rstrip("/")
        primary = model or s.ollama_model
        extra = fallback_models if fallback_models is not None else \
            [m.strip() for m in s.ollama_fallback_models.split(",") if m.strip()]
        self._candidates = [primary, *[m for m in extra if m != primary]]
        self._commercial = s.commercial_mode if commercial_mode is None else commercial_mode
        self._timeout = s.ollama_timeout_seconds
        self._choice: tuple[float, ModelChoice | None, list[str]] | None = None

    @property
    def _model(self) -> str:
        return self._candidates[0]

    @property
    def license(self) -> LicenseInfo:  # type: ignore[override]
        """Licence of the best candidate the static table allows (the registry gate runs before Ollama is up).

        The live check in ``_select`` is stricter: it classifies the licence text of the pulled weights.
        """
        weights = next((lic for lic in map(model_license, self._candidates)
                        if evaluate_license(lic, commercial_mode=self._commercial).allowed),
                       model_license(self._candidates[0]))
        return LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT", engine="adapter; weights per model",
                           weights_class=weights.effective_class, weights_spdx=weights.spdx)

    async def _select(self, *, force: bool = False) -> tuple[ModelChoice | None, list[str]]:
        """Pick the model to use now; returns (choice, pulled model names). Cached briefly."""
        now = time.monotonic()
        if not force and self._choice and now - self._choice[0] < self._CHOICE_TTL_S:
            return self._choice[1], self._choice[2]
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(f"{self._base}/api/tags")
            r.raise_for_status()
            pulled = [m["name"] for m in r.json().get("models", [])]
            have = {_norm_model(p) for p in pulled}
            texts: dict[str, str] = {}
            for cand in self._candidates:
                if _norm_model(cand) not in have:
                    continue
                try:
                    show = await c.post(f"{self._base}/api/show", json={"model": cand})
                    show.raise_for_status()
                    texts[cand] = str(show.json().get("license") or "")
                except Exception as exc:  # no text -> the static table alone decides
                    logger.debug("ollama.show_failed", model=cand, error=str(exc))
        choice = choose_model(self._candidates, pulled, texts, commercial_mode=self._commercial)
        self._choice = (now, choice, pulled)
        return choice, pulled

    async def health(self) -> dict[str, Any]:
        try:
            choice, pulled = await self._select(force=True)
        except Exception as exc:
            return {"status": "unhealthy", "error": str(exc)}
        if choice is None:
            return {"status": "degraded", "model": None, "models": pulled[:20],
                    "detail": f"none of {self._candidates} is pulled and licence-compatible "
                              f"(try: ollama pull {self._model})"}
        note = None if choice.model == self._model else \
            f"using fallback '{choice.model}'; preferred '{self._model}' unavailable (ollama pull {self._model})"
        return {"status": "healthy", "model": choice.model, "detail": note, "models": pulled[:20],
                "license": choice.license.as_dict(),
                "skipped": [{"model": m, "reason": why} for m, why in choice.skipped]}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability != "story.generate":
            raise ProviderInvocationError(f"ollama does not support '{capability}'")
        try:
            choice, _ = await self._select()
        except Exception as exc:  # Ollama not running — let the router fall back
            raise ProviderInvocationError(f"Ollama request failed: {exc}") from exc
        if choice is None:
            raise ProviderInvocationError(
                f"No licence-compatible Ollama model is available (wanted one of {self._candidates}; "
                f"COMMERCIAL_MODE={self._commercial}). Run: ollama pull {self._model}")
        model = choice.model
        brief, duration = payload["brief"], float(payload["duration"])
        messages = build_messages(brief, duration, payload.get("feedback", ""))
        brand = (brief.get("brand") or {}).get("colors") or []
        last: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as c:
                    r = await c.post(f"{self._base}/api/chat", json={
                        "model": model, "messages": messages, "stream": False,
                        "format": "json",
                        "think": False,  # JSON mode: a reasoning preamble would only burn tokens on 4 GB GPUs
                        "options": {"temperature": 0.7 if attempt == 0 else 0.4,
                                    "num_ctx": 4096, "num_predict": 2200},
                        "keep_alive": "10m",
                    })
                    r.raise_for_status()
                content = r.json()["message"]["content"]
                sb = coerce_storyboard(json.loads(content), duration=duration,
                                       brief_text=str(brief.get("brief") or ""), brand_colors=brand,
                                       require_dialogue=bool(brief.get("voice", True)))
                return {"storyboard": sb.model_dump(), "model": model, "attempt": attempt + 1,
                        "model_license": choice.license.as_dict()}
            except (ValidationError, json.JSONDecodeError, KeyError) as exc:
                last = exc
                messages = messages + [{"role": "user", "content":
                                        f"Your reply was invalid ({exc}). Reply again with ONLY valid JSON "
                                        "matching the schema, with at least 1 character, 1 scene and 3 shots."}]
            except Exception as exc:  # network / timeout — let the router fall back
                raise ProviderInvocationError(f"Ollama request failed: {exc}") from exc
        raise ProviderInvocationError(f"Ollama produced no usable storyboard: {last}")


# ── Story: deterministic template (fallback) ─────────────


_OURS = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT")
_MVP_VERSION = "0.2.0"


class TemplateStoryProvider(MCPProvider):
    name = "template_story"
    capabilities = ["story.generate"]
    cost_tier = "free_local"
    license = _OURS
    version = _MVP_VERSION

    async def health(self) -> dict[str, Any]:
        return {"status": "healthy"}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability != "story.generate":
            raise ProviderInvocationError(f"template_story does not support '{capability}'")
        brief = payload["brief"]
        sb = template_storyboard(
            str(brief.get("brief") or ""), duration=float(payload["duration"]),
            style=str(brief.get("style") or ""),
            brand_colors=(brief.get("brand") or {}).get("colors") or [],
            title=str(brief.get("project_name") or ""),
        )
        return {"storyboard": sb.model_dump(), "model": "template", "attempt": 1}


# ── Visuals: procedural renderer ─────────────────────────


class ProceduralRenderProvider(MCPProvider):
    name = "procedural2d"
    capabilities = ["character.concept_sheet", "character.expression_sheet", "scene.concept",
                    "shot.still", "render.timeline"]
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT",
                          engine="Pillow (HPND), NumPy (BSD-3-Clause); in-process, no external engine")
    version = _MVP_VERSION

    async def health(self) -> dict[str, Any]:
        return {"status": "healthy" if ff.ffmpeg_available() else "unhealthy",
                "ffmpeg": ff.ffmpeg_available()}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability not in self.capabilities:
            raise ProviderInvocationError(f"procedural2d does not support '{capability}'")
        return await asyncio.to_thread(self._run, capability, payload)

    def _run(self, cap: str, p: dict[str, Any]) -> dict[str, Any]:
        if cap == "character.concept_sheet":
            variants = [Identity(**v) for v in p["variants"]]
            out = sheets.concept_sheet(variants, Path(p["out_path"]), p.get("label", ""))
            return {"path": str(out)}
        if cap == "character.expression_sheet":
            return {"path": str(sheets.expression_sheet(Identity(**p["identity"]), Path(p["out_path"])))}
        if cap == "scene.concept":
            return {"path": str(sheets.scene_concept(p["scene"], p["accent"], Path(p["out_path"])))}
        if cap == "shot.still":
            return {"path": str(render_still(p["timeline"], float(p["t"]), Path(p["out_path"]),
                                             float(p.get("supersample", 1.5))))}
        cb = _progress_writer(p.get("progress_path"), p.get("progress_base", 0.0), p.get("progress_span", 1.0))
        out = render_video(
            p["timeline"], Path(p["out_path"]), supersample=float(p.get("supersample", 1.5)),
            crf=int(p.get("crf", 20)), preset=p.get("preset", "veryfast"),
            audio_path=Path(p["audio_path"]) if p.get("audio_path") else None, progress=cb,
        )
        return {"path": str(out), "duration": float(p["timeline"]["duration"])}


def _progress_writer(path: str | None, base: float, span: float):  # noqa: ANN202
    if not path:
        return None

    def write(frac: float) -> None:
        try:
            Path(path).write_text(json.dumps({"progress": round(base + span * frac, 4)}))
        except OSError:
            pass

    return write


# ── Audio ────────────────────────────────────────────────


class LocalAudioProvider(MCPProvider):
    name = "local_audio"
    capabilities = ["voice.synthesize", "music.generate", "audio.mix"]
    cost_tier = "free_local"
    # Procedural music and the mixer are ours (MIT). Speech comes from the OS voice (SAPI / say / espeak-ng),
    # whose redistribution terms we do not control, hence "community": allowed, with a notice.
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT",
                          engine="OS text-to-speech (SAPI/say/espeak-ng) run as an external process",
                          weights_class=LicenseClass.COMMUNITY, weights_spdx="LicenseRef-OS-voice-terms")
    version = _MVP_VERSION

    async def health(self) -> dict[str, Any]:
        engine = tts.available_engine()
        return {"status": "healthy" if engine else "degraded", "tts_engine": engine,
                "detail": None if engine else "No TTS engine: video will have music but no voice"}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability not in self.capabilities:
            raise ProviderInvocationError(f"local_audio does not support '{capability}'")
        return await asyncio.to_thread(self._run, capability, payload)

    def _run(self, cap: str, p: dict[str, Any]) -> dict[str, Any]:
        if cap == "voice.synthesize":
            engine = tts.synthesize(p["text"], Path(p["out_path"]), str(p.get("voice", "neutral")).split(":")[0],
                                    int(p.get("rate", 0)))
            return {"path": p["out_path"], "duration": ff.probe_duration(p["out_path"]), "engine": engine}
        if cap == "music.generate":
            audio = music.generate_music(float(p["duration"]), p.get("mood", "upbeat"),
                                         int(p.get("tempo", 110)), int(p.get("seed", 1)))
            music.write_wav(Path(p["out_path"]), audio)
            return {"path": p["out_path"]}
        audio = None
        if p.get("music_path") and Path(p["music_path"]).exists():
            audio, _ = music.read_wav(Path(p["music_path"]))
        mixer.mix_audio(Path(p["out_path"]), float(p["duration"]), music=audio,
                        voice_clips=p.get("voice_clips", []))
        return {"path": p["out_path"]}


# ── Video assembly: FFmpeg ───────────────────────────────


@cache
def _ffmpeg_version() -> str:
    """'ffmpeg version 7.1-essentials_build-www.gyan.dev …' -> '7.1-essentials_build-www.gyan.dev'."""
    try:
        import subprocess

        out = subprocess.run([ff.ffmpeg_exe(), "-version"], capture_output=True, text=True, timeout=10).stdout
        return out.split()[2] if out.startswith("ffmpeg version") else "unknown"
    except Exception:
        return "unavailable"


class FFmpegProvider(MCPProvider):
    name = "ffmpeg"
    capabilities = ["video.mux", "video.thumbnail"]
    cost_tier = "free_local"
    # imageio-ffmpeg ships a gyan.dev build configured --enable-gpl --enable-version3 (checked with
    # `ffmpeg -version`). It only ever runs as a separate process, which §3 permits for copyleft engines.
    license = LicenseInfo(license_class=LicenseClass.COPYLEFT, spdx="GPL-3.0-or-later",
                          engine="FFmpeg (external process); H.264/x264 output may need patent licences when distributed")

    @property
    def version(self) -> str:  # type: ignore[override]
        return _ffmpeg_version()

    async def health(self) -> dict[str, Any]:
        try:
            return {"status": "healthy", "binary": ff.ffmpeg_exe()}
        except ProviderInvocationError as exc:
            return {"status": "unhealthy", "error": str(exc)}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability not in self.capabilities:
            raise ProviderInvocationError(f"ffmpeg does not support '{capability}'")
        return await asyncio.to_thread(self._run, capability, payload)

    def _run(self, cap: str, p: dict[str, Any]) -> dict[str, Any]:
        if cap == "video.thumbnail":
            ff.run_ffmpeg(["-ss", str(p.get("t", 1.0)), "-i", p["video"], "-frames:v", "1", p["out_path"]])
            return {"path": p["out_path"]}
        args = ["-i", p["video"], "-i", p["audio"], "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                p["out_path"]]
        ff.run_ffmpeg(args)
        return {"path": p["out_path"], "duration": ff.probe_duration(p["out_path"])}
