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
from pathlib import Path
from typing import Any

import httpx

from core.config import get_settings
from core.errors import ProviderInvocationError, ValidationError
from core.logging import get_logger
from forge_gateway.client import MCPProvider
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
    name = "ollama"
    capabilities = ["story.generate"]
    cost_tier = "free_local"

    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        s = get_settings()
        self._base = (base_url or s.ollama_base_url).rstrip("/")
        self._model = model or s.ollama_model
        self._timeout = s.ollama_timeout_seconds

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=4) as c:
                r = await c.get(f"{self._base}/api/tags")
                r.raise_for_status()
                names = [m["name"] for m in r.json().get("models", [])]
            ok = any(n == self._model or n.split(":")[0] == self._model.split(":")[0] for n in names)
            return {"status": "healthy" if ok else "degraded", "model": self._model,
                    "detail": None if ok else f"model '{self._model}' not pulled (ollama pull {self._model})",
                    "models": names[:20]}
        except Exception as exc:
            return {"status": "unhealthy", "error": str(exc)}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability != "story.generate":
            raise ProviderInvocationError(f"ollama does not support '{capability}'")
        brief, duration = payload["brief"], float(payload["duration"])
        messages = build_messages(brief, duration, payload.get("feedback", ""))
        brand = (brief.get("brand") or {}).get("colors") or []
        last: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as c:
                    r = await c.post(f"{self._base}/api/chat", json={
                        "model": self._model, "messages": messages, "stream": False,
                        "format": "json", "options": {"temperature": 0.7 if attempt == 0 else 0.4,
                                                       "num_ctx": 4096, "num_predict": 2200},
                        "keep_alive": "10m",
                    })
                    r.raise_for_status()
                content = r.json()["message"]["content"]
                sb = coerce_storyboard(json.loads(content), duration=duration,
                                       brief_text=str(brief.get("brief") or ""), brand_colors=brand,
                                       require_dialogue=bool(brief.get("voice", True)))
                return {"storyboard": sb.model_dump(), "model": self._model, "attempt": attempt + 1}
            except (ValidationError, json.JSONDecodeError, KeyError) as exc:
                last = exc
                messages = messages + [{"role": "user", "content":
                                        f"Your reply was invalid ({exc}). Reply again with ONLY valid JSON "
                                        "matching the schema, with at least 1 character, 1 scene and 3 shots."}]
            except Exception as exc:  # network / timeout — let the router fall back
                raise ProviderInvocationError(f"Ollama request failed: {exc}") from exc
        raise ProviderInvocationError(f"Ollama produced no usable storyboard: {last}")


# ── Story: deterministic template (fallback) ─────────────


class TemplateStoryProvider(MCPProvider):
    name = "template_story"
    capabilities = ["story.generate"]
    cost_tier = "free_local"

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
            engine = tts.synthesize(p["text"], Path(p["out_path"]), p.get("voice", "neutral"),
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


class FFmpegProvider(MCPProvider):
    name = "ffmpeg"
    capabilities = ["video.mux", "video.thumbnail"]
    cost_tier = "free_local"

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
