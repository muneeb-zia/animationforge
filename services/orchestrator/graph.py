"""AnimationForge Orchestrator — stage handlers and the pipeline DAG.

Each step is a ``Step(stage, handler, gate)``.  The runner (``runner.py``) walks
the table from the persisted stage, pauses at unapproved gates, retries with
backoff, and persists after every step — so the DAG is checkpointed and resumable.

Handlers are pure functions of ``(ctx, state)``: they call capabilities through
the MCP router (never a concrete engine) and write versioned artifacts under the
project directory.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.errors import PipelineError, ValidationError
from core.events import DomainEvent, hub, publish
from core.logging import get_logger
from core.storage import (
    mirror_to_object_store,
    project_dir,
    relative_to_project,
    sha256_file,
)
from forge_gateway.licensing import LicenseInfo, licenses_report
from forge_gateway.router import MCPRouter
from services.ir.compile3d import STYLES_3D, build_ir, shot_specs
from services.ir.from_storyboard import style_preset_for
from services.orchestrator.states import PipelineStage, PipelineState
from services.previs.compile import ShotInput, compile_previs
from services.render.characters import make_identity
from services.shot import build_timeline, resolution_for
from services.story.schemas import Storyboard

logger = get_logger(__name__)

PREVIEW_SHORT_SIDE = 360
FORMATS = ("16:9", "9:16", "1:1")
BLENDER = "forge-blender"
PREVIS = "forge-previs"
PREVIS_SHORT_SIDE = 480


@dataclass
class StageContext:
    """Everything a handler needs; collects asset records for the runner to persist."""

    project_id: str
    router: MCPRouter
    state: PipelineState
    new_assets: list[dict[str, Any]] = field(default_factory=list)
    current_provider: str | None = None

    @property
    def dir(self) -> Path:
        return project_dir(self.project_id)

    def version(self, key: str, bump: bool = False) -> int:
        if bump or key not in self.state.versions:
            self.state.versions[key] = self.state.versions.get(key, 0) + 1
        return self.state.versions[key]

    def rel(self, path: Path | str) -> str:
        return relative_to_project(self.project_id, path)

    async def invoke(self, capability: str, payload: dict[str, Any], *, only: list[str] | None = None,
                     exclude: list[str] | None = None) -> dict[str, Any]:
        result = await self.router.invoke(capability, payload, project_id=self.project_id,
                                          only=only, exclude=exclude)
        provider = result.get("_provider", "unknown")
        self.current_provider = provider
        self.state.providers_used[capability] = provider
        return result

    def asset(self, asset_type: str, path: Path | str, provider: str, version: int = 1,
              **meta: Any) -> str:
        p = Path(path)
        self.new_assets.append({
            "asset_type": asset_type, "provider": provider, "uri": self.rel(p),
            "checksum": sha256_file(p), "version": version, "metadata": meta,
        })
        return self.rel(p)

    def progress_file(self) -> str:
        return str(self.dir / "progress.json")


Handler = Callable[[StageContext], Awaitable[None]]


@dataclass(frozen=True)
class Step:
    stage: PipelineStage
    handler: Handler
    gate: str | None = None  # approval key that must be granted before this step runs
    label: str = ""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "animation"


def _style(ctx: StageContext) -> str:
    """The project's look (IR style preset) — decides which renderer is preferred."""
    guide = (ctx.state.story.get("style_guide") or {}).get("style") if ctx.state.story else ""
    return style_preset_for(str(ctx.state.brief.get("style") or guide or ""))


def _engine(ctx: StageContext) -> dict[str, Any]:
    """Routing for visual capabilities: 2D looks (storybook) never go to the 3D renderer; 3D looks prefer it
    and the router falls back to the 2D renderer per call if Blender is unavailable."""
    return {} if _style(ctx) in STYLES_3D else {"exclude": [BLENDER]}


def _visual_payload(ctx: StageContext, payload: dict[str, Any]) -> dict[str, Any]:
    style = _style(ctx)
    return {**payload, "style": style} if style in STYLES_3D else payload


class PrevisUnavailable(Exception):
    """The Godot animatic could not be made; the caller falls back to the Blender playblast."""


class Render3DUnavailable(Exception):
    """The 3D engine is not there (no Blender, no server); the caller falls back to the 2D renderer with a warning.
    A shot Blender refuses or fails on is a PipelineError instead: the step stops and says why."""


# ── Stage handlers ───────────────────────────────────────


async def validate_brief(ctx: StageContext) -> None:
    from core.config import get_settings

    b = dict(ctx.state.brief)
    text = str(b.get("brief") or b.get("text") or "").strip()
    if len(text) < 5:
        raise ValidationError("The brief is too short — describe the animation in a sentence or two.")
    try:
        duration = float(b.get("duration_seconds") or 15)
    except (TypeError, ValueError) as exc:
        raise ValidationError("duration_seconds must be a number") from exc
    max_d = get_settings().max_duration_seconds
    if not 5 <= duration <= max_d:
        raise ValidationError(f"duration_seconds must be between 5 and {max_d}")
    fmt = b.get("format") or "16:9"
    if fmt not in FORMATS:
        raise ValidationError(f"format must be one of {', '.join(FORMATS)}")
    if fmt == "9:16" and not b.get("style"):  # a vertical film is a kids' Short: the bright vinyl-toy look
        b["style"] = "vinyl_toy"
    b.update({"brief": text, "duration_seconds": duration, "format": fmt,
              "voice": b.get("voice", True), "music": b.get("music", True)})
    ctx.state.brief = b


async def draft_story(ctx: StageContext) -> None:
    b = ctx.state.brief
    ver = ctx.version("story", bump=True)
    director = _director_mode()
    result = await ctx.invoke("story.generate", {
        "brief": b, "duration": b["duration_seconds"],
        "feedback": ctx.state.feedback.get("story", ""),
    }, **({"only": ["template_story"]} if director else {}))
    sb = Storyboard.model_validate(result["storyboard"])
    ctx.state.story = sb.model_dump()
    if result.get("model_license"):
        ctx.state.models_used["story.generate"] = {"model": result["model"], "license": result["model_license"],
                                                   **({"cost_usd": result["cost_usd"]} if "cost_usd" in result else {})}
    else:
        ctx.state.models_used.pop("story.generate", None)  # a regenerate may fall back to the template
    served = result.get("_provider")
    if director:
        ctx.state.warnings.append(
            "Director mode: this storyboard is a placeholder. The director puts the real one in at the story gate "
            "(scripts/director.py story <project> story.json)."
        )
    elif served not in ("claude", "ollama"):
        ctx.state.warnings.append(
            "Story written by the built-in template (no story model was available) — "
            "start Ollama and pull the model, or enable Claude, for a custom story."
        )
    elif served == "ollama" and _claude_wanted():
        ctx.state.warnings.append(
            "Claude was unavailable, so the local Ollama model wrote this story — check ANTHROPIC_API_KEY "
            "and the network (http://127.0.0.1:8000/health shows the reason)."
        )
    path = ctx.dir / "story" / f"story_v{ver}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if result.get("review") is not None:  # the Director's draft notes, for whoever wonders why the board looks so
        (ctx.dir / "story" / f"story_v{ver}_review.json").write_text(json.dumps(
            {"model": result.get("model"), "rounds": result["review"], "usage": result.get("usage"),
             "cost_usd": result.get("cost_usd")}, indent=2), encoding="utf-8")
    path.write_text(json.dumps(ctx.state.story, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.state.artifacts["story"] = ctx.asset(
        "story", path, ctx.current_provider or "", ver, model=result.get("model"))


def _director_mode() -> bool:
    from core.config import get_settings

    return get_settings().story_mode == "director"


def _claude_wanted() -> bool:
    from core.config import get_settings

    return get_settings().claude_enabled


async def approve_story(ctx: StageContext) -> None:
    """Gate step: nothing to compute — the human approval is the work."""


def _warn_once(ctx: StageContext, message: str) -> None:
    if message not in ctx.state.warnings:
        ctx.state.warnings.append(message)


async def _ai_concepts(ctx: StageContext, char: dict[str, Any], variants: list[dict[str, Any]],
                       ver: int, sheet: Path) -> list[dict[str, Any]] | None:
    """Three AI concept options for *char* (forge-comfy). Recolours *variants* in place from each option's palette.

    Returns the per-option metadata, or ``None`` when AI concepts are unavailable here (no GPU tier, ComfyUI or
    weights not installed, engine failure). That is never fatal: the generated options are used instead.
    """
    from services.orchestrator.concepts import apply_palette, concept_seeds, concept_subject

    if _director_mode() or _shorts(ctx):  # MVP 2: 2D concept art is off the path (it never matched the 3D cast)
        return None
    try:
        res = await ctx.invoke("concept.character", {
            "prompt": concept_subject(char), "style": _style(ctx), "out_path": str(sheet),
            "seeds": concept_seeds(ctx.project_id, char["id"], ver)})
    except Exception as exc:
        if "No provider registered" in str(exc):
            return None  # this worker has no GPU tier: nothing to report
        reason = str(exc).split("] ", 1)[-1][:160]
        _warn_once(ctx, f"AI concept art is not available ({reason}); the character options were generated "
                        "without it. See docs/RUNBOOK.md to set up ComfyUI.")
        return None
    options = res.get("options") or []
    if len(options) < len(variants):
        return None
    for i, variant in enumerate(variants):
        variants[i] = apply_palette(variant, options[i]["palette"], char.get("kind", "human"))
    return options


async def generate_characters(ctx: StageContext) -> None:
    from PIL import Image

    from forge_servers.comfy.imaging import stack

    ver = ctx.version("characters", bump=True)
    chars: list[dict[str, Any]] = []
    ai_available = True  # once an engine says "not here", stop asking for the remaining characters
    for c in ctx.state.story["characters"]:
        if c.get("offscreen"):  # a voice with no body: nothing to design
            continue
        variants = [make_identity(c, v).to_dict() for v in range(3)]
        base = ctx.dir / "characters" / c["id"]
        out = base / f"concepts_v{ver}.png"
        ai_sheet = base / f"ai_concepts_v{ver}.png"
        options = await _ai_concepts(ctx, c, variants, ver, ai_sheet) if ai_available else None
        ai_available = ai_available and options is not None
        _distinct_from(chars, variants)
        render_sheet = out if options is None else base / f"render_v{ver}.png"
        res = await ctx.invoke("character.concept_sheet", _visual_payload(ctx, {
            "variants": variants, "out_path": str(render_sheet), "label": c["name"]}), **_engine(ctx))
        if options is not None:  # AI concepts above, the 3D/2D result of those exact colours below
            with Image.open(ai_sheet) as top, Image.open(render_sheet) as bottom:
                stack([top, bottom]).save(out)
            ctx.asset("character_concept_ai", ai_sheet, ctx.state.providers_used.get("concept.character", ""), ver,
                      character=c["id"])
        rel = ctx.asset("character_concept", out, res["_provider"], ver, character=c["id"])
        chars.append({
            "id": c["id"], "name": c["name"], "kind": c["kind"], "description": c.get("description", ""),
            "variants": variants, "selected": ctx.state.selected_variants.get(c["id"], 0),
            "concept_image": rel,
            "concept_options": [{"seed": o["seed"], "palette": o["palette"]} for o in options] if options else [],
            "concept_source": "ai" if options else "generated"})
    ctx.state.characters = chars


def _distinct_from(earlier: list[dict[str, Any]], variants: list[dict[str, Any]]) -> None:
    """No two characters may wear the same main colour (two brown shirts read as one person): each option of a new
    character is recoloured until it stands apart from the same option of every earlier character. Runs before the
    concept sheet is rendered, so the gate shows exactly the colours the film will use."""
    from services.orchestrator.concepts import distinct_cast

    for v, variant in enumerate(variants):
        before = [c["variants"][v]["primary"] for c in earlier if v < len(c["variants"])]
        variant["primary"] = distinct_cast([*before, variant["primary"]])[-1]


async def lock_characters(ctx: StageContext) -> None:
    """After approval: freeze each character's identity + expression sheet."""
    ver = ctx.version("characters")
    for ch in ctx.state.characters:
        sel = ctx.state.selected_variants.get(ch["id"], ch.get("selected", 0))
        ch["selected"] = sel
        ident = ch["variants"][sel]
        base = ctx.dir / "characters" / ch["id"]
        ident_path = base / f"identity_v{ver}.json"
        ident_path.parent.mkdir(parents=True, exist_ok=True)
        ident_path.write_text(json.dumps(ident, indent=2), encoding="utf-8")
        ctx.asset("character_identity", ident_path, "orchestrator", ver, character=ch["id"])
        exp = base / f"expressions_v{ver}.png"
        res = await ctx.invoke("character.expression_sheet",
                               _visual_payload(ctx, {"identity": ident, "out_path": str(exp)}), **_engine(ctx))
        ch["expression_image"] = ctx.asset("character_expressions", exp, res["_provider"], ver,
                                           character=ch["id"])
        ch["identity"] = ident


async def generate_scenes(ctx: StageContext) -> None:
    ver = ctx.version("scenes", bump=True)
    accent = ctx.state.characters[0]["identity"]["accent"] if ctx.state.characters else "#FFD166"
    scenes: list[dict[str, Any]] = []
    for s in ctx.state.story["scenes"]:
        out = ctx.dir / "scenes" / f"{s['id']}_v{ver}.png"
        res = await ctx.invoke("scene.concept", _visual_payload(ctx, {"scene": s, "accent": accent,
                                                                       "out_path": str(out)}), **_engine(ctx))
        rel = ctx.asset("scene_concept", out, res["_provider"], ver, scene=s["id"])
        scenes.append({**s, "concept_image": rel})
    ctx.state.scenes = scenes


async def approve_scenes(ctx: StageContext) -> None:
    """Gate step."""


def _final_dims(ctx: StageContext) -> tuple[int, int]:
    m = re.match(r"^(\d+)x(\d+)$", ctx.state.resolution or "")
    short = min(int(m[1]), int(m[2])) if m else 720
    return resolution_for(ctx.state.brief["format"], max(240, min(short, 2160)))


def _canonical_timeline(ctx: StageContext, line_durations: dict[str, float]) -> dict[str, Any]:
    ids = {c["id"]: c["identity"] for c in ctx.state.characters}
    w, h = _final_dims(ctx)
    brand = (ctx.state.brief.get("brand") or {}).get("colors") or []
    tl = build_timeline(
        ctx.state.story, ids, width=w, height=h, fps=24, line_durations=line_durations,
        brand_color=brand[0] if brand else next(iter(ids.values()))["accent"],
    )
    return tl


def retarget(tl: dict[str, Any], *, short_side: int, fmt: str, fps: int) -> dict[str, Any]:
    w, h = resolution_for(fmt, short_side)
    return {**tl, "width": w, "height": h, "fps": fps}


def voice_class(character: dict[str, Any]) -> str:
    """What forge-audio is asked for: ``male`` / ``female`` / ``neutral``, with ``:british`` for a British accent."""
    cls = character.get("voice", "neutral")
    return f"{cls}:british" if character.get("accent") == "british" else cls


def _voice_slots(characters: list[dict[str, Any]]) -> dict[str, int]:
    """Each character's index among those sharing its voice class (male #0, male #1, female #0 …).

    Sent with every line so the audio engine gives two male characters two *different* voices, and the same
    character the same voice in every line and every re-run.
    """
    seen: dict[str, int] = {}
    slots: dict[str, int] = {}
    for c in characters:
        cls = voice_class(c)
        slots[c["id"]] = seen.get(cls, 0)
        seen[cls] = seen.get(cls, 0) + 1
    return slots


def _line_delivery(story: dict[str, Any], key: str) -> dict[str, Any]:
    """How line *key* (``<shot>_<i>``) is said: its own emotion, else what its speaker feels at that moment."""
    from services.audio.delivery import args_for, feeling_of

    shot_id, _, index = key.rpartition("_")
    shot = next((sh for sh in story.get("shots") or [] if sh.get("id") == shot_id), None)
    if shot is None or not index.isdigit() or int(index) >= len(shot.get("dialogue") or []):
        return {}
    line = shot["dialogue"][int(index)]
    offscreen = {c["id"] for c in story.get("characters") or [] if c.get("offscreen")}
    at = float(line.get("at") or 0.0)
    return {**args_for(feeling_of(line, shot, offscreen=line.get("character_id") in offscreen, t=at)),
            "character": str(line.get("character_id") or "")}


async def _best_take(ctx: StageContext, args: dict[str, Any], text: str, out: Path, only: list[str] | None) -> dict[str, Any]:
    """Record a line; if the acting voice added or lost words, record it again and keep the best. Same seeds, same film.

    Every acted take is heard, even a one-word line: one with a word a child must not hear (``takes.clean``) is never kept,
    and when no take is clean the line is said by the plain voice instead."""
    from services.audio import takes

    best: tuple[float, bytes, dict[str, Any]] | None = None
    for take in range(takes.MAX_TAKES):
        res = await ctx.invoke("voice.synthesize", {**args, "seed": 7 + take * 11}, only=only)
        if res.get("engine") != "chatterbox":
            return res
        heard = await asyncio.to_thread(takes.listen, out)
        if heard is None:
            return res
        if not takes.judged(text):  # a bark or a giggle: only the child-safety check applies
            if takes.clean(text, heard):
                return res
            continue
        grade = takes.score(text, heard)
        if best is None or grade > best[0]:
            best = (grade, out.read_bytes(), res)
        if grade >= takes.GOOD:
            break
    if best is None or best[0] <= takes.UNUSABLE:
        plain = {k: v for k, v in args.items() if k != "character"}  # no reference clip: the plain voice says it
        return await ctx.invoke("voice.synthesize", plain, only=only)
    out.write_bytes(best[1])
    return best[2]


def pitch_shift(path: Path, semitones: float) -> None:
    """Raise a voice clip in place, keeping its length, so the lip-sync and the timing stay valid."""
    import subprocess

    import imageio_ffmpeg

    ratio = 2 ** (semitones / 12)
    tmp = path.with_name(path.stem + ".pitch.wav")
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(path), "-af",
                    f"asetrate=44100*{ratio:.5f},aresample=44100,atempo={1 / ratio:.5f}", "-ar", "44100", "-ac", "1",
                    str(tmp)], check=True)
    tmp.replace(path)


async def _speak_all(
    ctx: StageContext, lines: list[tuple[str, str, str]], voices: dict[str, str], slots: dict[str, int],
    audio_dir: Path, ver: int, pitches: dict[str, float] | None = None,
) -> tuple[dict[str, float], dict[str, str], str | None]:
    """Synthesise every dialogue line with ONE voice engine.

    Lines are tried through the normal fallback chain. If the engine changed part-way (Kokoro died, the OS
    voice took over), the film would have two different narrators, so everything is re-synthesised with the
    engine that is still alive. If even that fails, the mixed result is kept and flagged rather than lost.
    """
    async def run(only: list[str] | None) -> tuple[dict[str, float], dict[str, str], str | None, list[str], list[Any]]:
        durations: dict[str, float] = {}
        clips: dict[str, str] = {}
        providers: list[str] = []
        records: list[Any] = []
        engine: str | None = None
        for key, text, cid in lines:
            out = audio_dir / f"{key}.wav"
            acting = _line_delivery(ctx.state.story, key)
            speed = acting.pop("speed", 1.0)
            args = {"text": text, "voice": voices.get(cid, "neutral"), "out_path": str(out), "speaker": cid,
                    "slot": slots.get(cid, 0), "post_speed": speed, **acting}
            res = await _best_take(ctx, args, text, out, only)
            durations[key] = float(res["duration"])
            clips[key] = str(out)
            if (pitches or {}).get(cid) and res.get("engine") != "chatterbox":  # a child's or a pet's voice: higher, same length
                await asyncio.to_thread(pitch_shift, out, float((pitches or {})[cid]))
            engine = res.get("engine")
            providers.append(res["_provider"])
            records.append((out, res["_provider"], key))
        return durations, clips, engine, providers, records

    durations, clips, engine, providers, records = await run(None)
    if len(set(providers)) > 1:
        survivor = providers[-1]
        try:
            durations, clips, engine, providers, records = await run([survivor])
            ctx.state.warnings.append(
                f"The voice engine changed during synthesis; all lines were re-recorded with '{survivor}' "
                "so every character keeps one consistent voice.")
        except Exception:
            ctx.state.warnings.append(
                "The voice engine changed part-way through; some characters may sound different between shots.")
    for out, provider, key in records:
        ctx.asset("voice_line", out, provider, ver, line=key)
    return durations, clips, engine


async def _lipsync_all(ctx: StageContext, clips: dict[str, str], texts: dict[str, str], audio_dir: Path,
                       ver: int) -> dict[str, str]:
    """Mouth-shape timelines for each voiced line (best effort: the 2D renderer does not need them yet,
    the 3D compiler will). Stops at the first failure instead of paying a timeout per line."""
    out: dict[str, str] = {}
    for key, wav in clips.items():
        target = audio_dir / f"{key}.visemes.json"
        try:
            res = await ctx.invoke("lipsync.visemes", {"wav_path": wav, "out_path": str(target),
                                                       "text": texts.get(key, "")})
        except Exception as exc:
            if "No provider registered" not in str(exc):  # not installed at all is normal, a failure is not
                ctx.state.warnings.append(f"Lip-sync data unavailable ({str(exc)[:120]}); continuing without it.")
            break
        out[key] = ctx.asset("visemes", target, res["_provider"], ver, line=key)
    return out


async def plan_shots(ctx: StageContext) -> None:
    """Voice synthesis (to fix real timing), timeline, music and storyboard stills."""
    ver = ctx.version("shots", bump=True)
    b = ctx.state.brief
    audio_dir = ctx.dir / "audio" / f"v{ver}"
    audio_dir.mkdir(parents=True, exist_ok=True)
    voices = {c["id"]: (c.get("design") or {}).get("voice_id") or voice_class(c) for c in ctx.state.story["characters"]}
    slots = _voice_slots(ctx.state.story["characters"])
    pitches = {c["id"]: float((c.get("design") or {}).get("pitch") or 0.0) for c in ctx.state.story["characters"]}

    durations: dict[str, float] = {}
    clips: dict[str, str] = {}
    texts: dict[str, str] = {}
    engine: str | None = None
    if b.get("voice", True):
        lines = [(f"{sh['id']}_{i}", line["text"], line["character_id"])
                 for sh in ctx.state.story["shots"] for i, line in enumerate(sh["dialogue"])]
        try:
            durations, clips, engine = await _speak_all(ctx, lines, voices, slots, audio_dir, ver, pitches)
            texts = {key: text for key, text, _ in lines}
        except Exception as exc:
            ctx.state.warnings.append(f"Voice-over unavailable ({exc}); continuing without speech.")
            durations, clips = {}, {}

    visemes = await _lipsync_all(ctx, clips, texts, audio_dir, ver)

    tl = _canonical_timeline(ctx, durations)
    for sh in tl["shots"]:
        for ln in sh["lines"]:
            ln["audio"] = clips.get(ln["key"])
            if ln["key"] in visemes:
                ln["visemes"] = visemes[ln["key"]]
    if _style(ctx) in STYLES_3D:
        _compile_3d(ctx, tl, ver)
        await _provide_objects(ctx, tl)
    tl_path = ctx.dir / f"timeline_v{ver}.json"
    tl_path.write_text(json.dumps(tl, indent=2), encoding="utf-8")
    ctx.asset("timeline", tl_path, "orchestrator", ver, duration=tl["duration"])

    music_path = None
    if b.get("music", True):
        music_path = audio_dir / "music.wav"
        res = await ctx.invoke("music.generate", {
            "duration": tl["duration"], "mood": tl["music"]["mood"], "tempo": tl["music"]["tempo"],
            "out_path": str(music_path), "seed": ver})
        ctx.asset("music", music_path, res["_provider"], ver)

    # storyboard stills (one per shot, taken mid-shot)
    prev = retarget(tl, short_side=PREVIEW_SHORT_SIDE, fmt=b["format"], fps=12)

    async def take_still(sh: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
        still = ctx.dir / "shots" / f"v{ver}" / f"{sh['id']}.png"
        t_local = min(sh["duration"] * 0.55, sh["duration"] - 0.1)
        payload: dict[str, Any] = {"timeline": prev, "t": sh["start"] + t_local, "out_path": str(still),
                                   "supersample": 1.25}
        if "shot3d" in sh:  # same capability, extra inputs for the 3D renderer; the 2D one ignores them
            payload.update(shot3d=sh["shot3d"], t_local=t_local, resolution=[prev["width"], prev["height"]])
        return still, await ctx.invoke("shot.still", payload, **_engine(ctx))

    stills = await asyncio.gather(*(take_still(sh) for sh in tl["shots"]))  # the gateway bounds concurrency
    shots: list[dict[str, Any]] = []
    for sh, (still, res) in zip(tl["shots"], stills, strict=True):
        shots.append({"id": sh["id"], "scene_id": sh["scene_id"], "start": sh["start"],
                      "duration": sh["duration"], "beat": sh["beat"], "camera": sh["camera"],
                      "dialogue": [{"name": ln["name"], "text": ln["text"]} for ln in sh["lines"]],
                      "still": ctx.asset("shot_still", still, res["_provider"], ver, shot=sh["id"])})
    ctx.state.shots = shots
    ctx.state.audio = {
        "engine": engine, "voice": bool(clips), "music": bool(music_path),
        "music_path": str(music_path) if music_path else None, "dir": str(audio_dir),
    }
    ctx.state.artifacts["timeline"] = ctx.rel(tl_path)


def _load_timeline(ctx: StageContext) -> dict[str, Any]:
    return json.loads((ctx.dir / ctx.state.artifacts["timeline"]).read_text(encoding="utf-8"))


def _compile_3d(ctx: StageContext, tl: dict[str, Any], ver: int) -> None:
    """Voice-timed IR (saved as a versioned artifact) and one self-contained 3D spec per shot."""
    ir = build_ir(ctx.state.story, tl, project_id=ctx.project_id, brief=ctx.state.brief)
    ir_path = ctx.dir / "ir" / f"ir_v{ver}.json"
    ir_path.parent.mkdir(parents=True, exist_ok=True)
    ir_path.write_text(json.dumps(ir.to_json_dict(), indent=2), encoding="utf-8")
    ctx.state.artifacts["ir"] = ctx.asset("ir", ir_path, "orchestrator", ver, shots=len(ir.shots))
    identities = {c["id"]: c["identity"] for c in ctx.state.characters}
    for sh, spec in zip(tl["shots"], shot_specs(ir, tl, identities, project_dir=ctx.dir), strict=True):
        sh["shot3d"] = spec
    if _shorts(ctx):
        from services.ir.from_storyboard import _statures
        from services.ir.shorts import qc_shorts

        sb = Storyboard.model_validate(ctx.state.story)
        rep = qc_shorts(ir, sb.shots, _statures(sb), pace=sb.style_guide.pace)
        ctx.state.render = {**(ctx.state.render or {}), "shorts": {"cuts": rep.cuts, "mean_cut_s": rep.mean_cut,
                                                                   "findings": rep.findings}}
        for f in rep.findings[:5]:
            msg = f"Shorts QC: {f}"
            if msg not in ctx.state.warnings:
                ctx.state.warnings.append(msg)
    tl["transitions3d"] = [s.transitions.out for s in ir.shots[:-1]]


async def _provide_objects(ctx: StageContext, tl: dict[str, Any]) -> None:
    """Find, verify and install a real CC0 model for every object the story names (``services.assets.objects``), and
    tell each shot's set which model to use. Never fatal: without a network or a match the built-in props are used."""
    from core.config import get_settings
    from services.assets.objects import ObjectLibrary, ollama_chooser

    if not get_settings().object_library or ctx.state.brief.get("kind") == "episode":
        return  # a series episode's toy sets use their built-in props: realistic models clash with the style

    names = sorted({p for sh in tl["shots"] for p in sh["shot3d"]["environment"].get("props") or []})
    if not names:
        return
    s = get_settings()
    lib = ObjectLibrary(Path(s.asset_library))
    ask = None if s.story_mode == "director" else ollama_chooser(s.ollama_base_url, s.ollama_model)
    found, problems = await asyncio.to_thread(lib.provide, names, ask)
    for sh in tl["shots"]:
        env = sh["shot3d"]["environment"]
        models = {p: found[p] for p in env.get("props") or [] if p in found}
        if models:
            env["models"] = models
    if found:
        logger.info("objects.provided", project=ctx.project_id, models=found)
    if problems:
        _warn_once(ctx, "Some story objects could not be fetched from the CC0 model library (built-in props used): "
                        + "; ".join(problems[:3]))


def _uses_3d(ctx: StageContext, tl: dict[str, Any]) -> bool:
    return _style(ctx) in STYLES_3D and all("shot3d" in sh for sh in tl["shots"])


def _error_code(exc: BaseException) -> str:
    m = re.search(r"\[([A-Z_]+)\]", str(exc))
    return m.group(1) if m else ""


def _codes(exc: BaseException) -> list[str]:
    """The error code of every provider that failed the call (the router's ``details["codes"]``), else the one written
    in the message as ``[CODE]``."""
    details = getattr(exc, "details", None)
    codes = details.get("codes") if isinstance(details, dict) else None
    if codes:
        return [str(c or "") for c in codes]
    return [_error_code(exc)] if _error_code(exc) else []


def engine_missing(exc: BaseException) -> bool:
    """True when the 3D engine is simply not there (no Blender, no server): the only case where a film may fall back
    to 2D. A shot Blender refused (bad input) or broke on is a real failure and must stop the step."""
    if "No provider" in str(exc):
        return True
    codes = _codes(exc)
    return bool(codes) and all(c in ("ENGINE_UNAVAILABLE", "CIRCUIT_OPEN") for c in codes)


async def _render_3d(ctx: StageContext, tl: dict[str, Any], *, final: bool, out: Path,
                     audio: Path | None, ver: int) -> str:
    """Render every shot in 3D (in parallel, bounded by the gateway) and join them with their transitions.

    Shots are the unit of caching: each spec carries everything that affects its pixels, so after an edit
    only the shots whose spec changed are rendered again; the rest are result-cache hits.
    Raises ``Render3DUnavailable`` when the 3D engine is missing (the caller falls back to 2D), and ``PipelineError``
    when Blender is there but a shot fails.
    """
    fmt = ctx.state.brief["format"]
    w, h = _final_dims(ctx) if final else resolution_for(fmt, PREVIEW_SHORT_SIDE)
    draft = final and ctx.state.quality != "final"
    fps = (15 if draft else 24) if final else 12
    cap = "render.shot" if final else "render.playblast"
    shot_dir = ctx.dir / "shots3d" / f"{'final' if final else 'preview'}_v{ver}"

    await _plan_motion(ctx, tl)
    tracker = _Render3DProgress(ctx, tl["shots"], cap)

    async def one(sh: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {"shot3d": sh["shot3d"], "out_path": str(shot_dir / f"{sh['id']}.mp4"),
                                   "fps": fps, "resolution": [w, h]}
        if final:
            payload["quality"] = "preview" if draft else "final"
        last: BaseException | None = None
        for _attempt in range(2):  # one retry per shot: a GPU hiccup should not cost the whole 3D film
            try:
                result = await ctx.invoke(cap, payload, only=[BLENDER])
                tracker.done(sh["id"])
                return result
            except Exception as exc:
                last = exc
                if engine_missing(exc) or "INVALID_INPUT" in _codes(exc):  # retrying cannot help
                    break
        if last is None or engine_missing(last):
            raise Render3DUnavailable(f"shot {sh['id']}: {last}")
        # Blender is there but refused or broke on this shot: a bug in the film or the engine, not a missing engine.
        # Falling back to 2D here once delivered a whole 1080p episode in the wrong look with QC "pass" (E7, 2026-11-20).
        raise PipelineError(f"3D render of shot {sh['id']} failed: {str(last)[:400]}")

    with tracker:
        results = await asyncio.gather(*(one(sh) for sh in tl["shots"]), return_exceptions=True)
    failed = [r for r in results if isinstance(r, BaseException)]
    broken = [r for r in failed if not isinstance(r, Render3DUnavailable)]
    if broken:
        raise broken[0]
    if failed:
        raise Render3DUnavailable(str(failed[0])) from failed[0]
    rendered = [r for r in results if isinstance(r, dict)]
    try:
        res = await ctx.invoke("assemble.film", {
            "shots": [r["path"] for r in rendered], "out_path": str(out),
            "transitions": tl.get("transitions3d") or ["cut"] * (len(rendered) - 1),
            "audio_path": str(audio) if audio else None,
            "crf": 18 if final and not draft else 26, "preset": "medium" if final and not draft else "veryfast"})
    except Exception as exc:
        raise Render3DUnavailable(f"assembly failed: {exc}") from exc
    await _burn_captions(ctx, tl, Path(out))
    for r in rendered:
        for a in r.get("assets_used") or []:
            ctx.state.models_used[f"asset:{a['id']}"] = {"model": a["id"], "license": a["license"]}
    hits = sum(1 for r in rendered if r.get("_cache") == "hit")
    shorts = (ctx.state.render or {}).get("shorts")  # the Shorts QC report survives the render bookkeeping
    ctx.state.render = {"engine": "3d", "style": _style(ctx), "shots": len(rendered), "cache_hits": hits,
                        "rendered": len(rendered) - hits, "stage": "final" if final else "preview",
                        **({"shorts": shorts} if shorts else {})}
    return str(res["_provider"])


def _overlap_warning(overlaps: list[dict[str, Any]]) -> str:
    def when(o: dict[str, Any]) -> str:
        return f"{o['text']} (shot {o['shot']}, {int(o['t0']) // 60}:{int(o['t0']) % 60:02d})"

    shown = "; ".join(when(o) for o in overlaps[:3])
    return f"Previs found {len(overlaps)} overlap{'s' if len(overlaps) != 1 else ''}: {shown}" + (
        " …" if len(overlaps) > 3 else "") + ". Fix the blocking before the final render, or approve to keep it."


async def _set_layouts(ctx: StageContext, tl: dict[str, Any]) -> list[list[dict[str, Any]] | None]:
    """The world-space boxes of every shot's set (Blender builds it exactly as a render would); None if Blender is
    not available, in which case the previs still checks character-character overlaps."""
    envs = {json.dumps(sh["shot3d"]["environment"], sort_keys=True): sh["shot3d"]["environment"] for sh in tl["shots"]}
    keys = list(envs)
    results = await asyncio.gather(*(ctx.invoke("scene.layout", {"scene": envs[k]}, only=[BLENDER]) for k in keys),
                                   return_exceptions=True)
    by_key = {k: (r["objects"] if isinstance(r, dict) else None) for k, r in zip(keys, results, strict=True)}
    missing = sorted({p for r in results if isinstance(r, dict) for p in r.get("props_unmapped") or []})
    if missing:  # say so rather than silently showing a set without the story's objects
        _warn_once(ctx, "Not shown in the 3D set (no model yet, or no free spot): " + ", ".join(missing))
    return [by_key[json.dumps(sh["shot3d"]["environment"], sort_keys=True)] for sh in tl["shots"]]


async def _render_previs(ctx: StageContext, tl: dict[str, Any], *, out: Path, audio: Path | None, ver: int) -> str:
    """The Previs gate's video: a fast Godot animatic of the film's blocking, camera and timing, with the overlap
    report. Raises ``PrevisUnavailable`` when it cannot be made; the caller falls back to the Blender playblast."""
    fmt = ctx.state.brief["format"]
    w, h = resolution_for(fmt, PREVIS_SHORT_SIDE)
    await _plan_motion(ctx, tl)
    layouts = await _set_layouts(ctx, tl)
    compiled = await asyncio.to_thread(
        compile_previs, [ShotInput(sh["shot3d"], float(sh["start"]), lay) for sh, lay in zip(tl["shots"], layouts, strict=True)],
        fps=12, size=(w, h), title=str(ctx.state.story.get("title", "")))
    pdir = ctx.dir / "previs"
    pdir.mkdir(parents=True, exist_ok=True)
    doc_path, bin_path, silent = pdir / f"previs_v{ver}.json", pdir / f"tracks_v{ver}.bin", pdir / f"previs_silent_v{ver}.mp4"
    doc_path.write_text(json.dumps(compiled.document), encoding="utf-8")
    bin_path.write_bytes(compiled.tracks)
    try:
        with _PrevisProgress(ctx):
            res = await ctx.invoke("previs.render", {"previs_path": str(doc_path), "tracks_path": str(bin_path),
                                                     "out_path": str(silent)}, only=[PREVIS])
        film = await ctx.invoke("assemble.film", {
            "shots": [str(silent)], "out_path": str(out), "transitions": [],
            "audio_path": str(audio) if audio else None, "crf": 26, "preset": "veryfast"})
    except Exception as exc:
        raise PrevisUnavailable(str(exc)) from exc
    overlaps = [o.as_dict() for o in compiled.overlaps]
    ctx.state.previs = {"engine": "godot", "frames": compiled.document["frames"], "fps": compiled.document["fps"],
                        "seconds": res["metrics"]["seconds"], "provider": res["_provider"], "overlaps": overlaps,
                        "warnings": compiled.warnings, "document": ctx.rel(doc_path)}
    ctx.state.render = {"engine": "previs", "style": _style(ctx), "stage": "preview"}
    if overlaps:
        ctx.state.warnings.append(_overlap_warning(overlaps))
    return str(film["_provider"])


async def _plan_motion(ctx: StageContext, tl: dict[str, Any]) -> None:
    """Attach library motion to every actor of every 3D shot (forge-motion) and record the foot-sliding QC.

    Best-effort by design: without forge-motion (or its library) every shot keeps its procedural stand-in, and
    the film still renders — with one warning. A shot whose motion fails the foot QC still renders too; the QC
    *informs* the human at the gate (architecture §15 Phase 4: "foot-sliding check in QC")."""
    plans = await asyncio.gather(*(ctx.invoke("motion.plan", {"shot3d": sh["shot3d"]}) for sh in tl["shots"]),
                                 return_exceptions=True)
    shots, failed, library = [], [], 0
    for sh, res in zip(tl["shots"], plans, strict=True):
        if isinstance(res, BaseException):
            if "No provider registered" not in str(res) and not any(
                    w.startswith("Motion library unavailable") for w in ctx.state.warnings):
                ctx.state.warnings.append(f"Motion library unavailable ({str(res)[:120]}): characters use the "
                                          "procedural animator.")
            continue
        sh["shot3d"] = res["shot3d"]
        library += sum(a["source"] == "library" for a in res["actors"])
        qc = [{k: q[k] for k in ("character", "action", "source", "pass", "slide_p95", "pivot_slip_p95",
                                 "penetration", "lock_unreached_frames")} for q in res["qc"]]
        shots.append({"shot": sh["id"], "actors": res["actors"], "foot_qc": qc})
        failed += [f"{sh['id']} {q['character']} ({q['action']})" for q in qc if not q["pass"]]
        for a in res.get("assets_used") or []:
            ctx.state.models_used[f"asset:{a['id']}"] = {"model": a["id"], "license": a["license"]}
    if shots:
        ctx.state.motion = {**{k: v for k, v in ctx.state.motion.items() if k == "rehearsal"}, "shots": shots, "library_actors": library, "foot_qc_failed": failed,
                            "provider": next((r["_provider"] for r in plans if isinstance(r, dict)), None)}
    if failed:
        ctx.state.warnings.append("Foot-sliding QC failed for " + ", ".join(failed[:4])
                                  + (" …" if len(failed) > 4 else "") + " (see the manifest's motion report).")


_SHOT_PROGRESS = re.compile(r"rendering (\S+) ")
_RENDER_SHARE = 0.96  # the last few percent belong to joining the shots


class _PrevisProgress:
    """Feeds forge-previs' per-frame ``job.progress`` events into the progress file the status bar reads (the
    animatic is quick, but a bar that sits still for half a minute reads as a hang — Phase 2's lesson)."""

    def __init__(self, ctx: StageContext) -> None:
        self._path = Path(ctx.progress_file())
        self._sub = hub.subscribe(ctx.project_id)
        self._task: asyncio.Task[None] | None = None
        self._write(0.0)

    def _write(self, value: float) -> None:
        try:
            self._path.write_text(json.dumps({"progress": round(min(value, 0.98), 4)}))
        except OSError:
            pass

    async def _pump(self) -> None:
        while True:
            ev = await self._sub.get()
            p = ev.payload
            if ev.event_type == "job.progress" and p.get("capability") == "previs.render" and p.get("progress") is not None:
                self._write(0.05 + 0.9 * float(p["progress"]))

    def __enter__(self) -> _PrevisProgress:
        self._task = asyncio.ensure_future(self._pump())
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._task:
            self._task.cancel()
        self._sub.close()


class _Render3DProgress:
    """Turns forge-blender's per-frame ``job.progress`` events into the progress file the status bar reads.

    Shots render concurrently, so the overall fraction is the duration-weighted mean of each shot's fraction
    (without this the bar would sit still for the whole 3D render). Writes are best-effort: a progress bar must
    never fail a render.
    """

    def __init__(self, ctx: StageContext, shots: list[dict[str, Any]], capability: str) -> None:
        self._path = Path(ctx.progress_file())
        self._cap = capability
        self._weights = {sh["id"]: float(sh["duration"]) for sh in shots}
        self._frac = dict.fromkeys(self._weights, 0.0)
        self._sub = hub.subscribe(ctx.project_id)
        self._task: asyncio.Task[None] | None = None
        self._write()

    def done(self, shot_id: str) -> None:
        self._frac[shot_id] = 1.0
        self._write()

    def _write(self) -> None:
        total = sum(self._weights.values()) or 1.0
        value = sum(self._weights[k] * v for k, v in self._frac.items()) / total * _RENDER_SHARE
        try:
            self._path.write_text(json.dumps({"progress": round(value, 4)}))
        except OSError:
            pass

    async def _pump(self) -> None:
        while True:
            ev = await self._sub.get()
            p = ev.payload
            if ev.event_type != "job.progress" or p.get("capability") != self._cap:
                continue
            m = _SHOT_PROGRESS.match(p.get("message") or "")
            if m and m[1] in self._frac and p.get("progress") is not None:
                self._frac[m[1]] = max(self._frac[m[1]], min(1.0, float(p["progress"]) / 0.92))
                self._write()

    def __enter__(self) -> _Render3DProgress:
        self._task = asyncio.ensure_future(self._pump())
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._task:
            self._task.cancel()
        self._sub.close()


def _fallback_2d(ctx: StageContext, exc: BaseException) -> None:
    reason = str(exc)
    if "No provider" in reason:
        reason = "3D rendering is not available on this machine (Blender server not enabled or GPU tier too low)"
    ctx.state.render = {"engine": "2d-fallback", "style": _style(ctx), "reason": reason[:300]}
    ctx.state.warnings.append("3D render unavailable: this film was rendered with the 2D fallback renderer. "
                              f"Reason: {reason[:200]}")


def _shorts(ctx: StageContext) -> bool:
    """A vertical film is a kids' Short: cut grammar, burned-in captions and the busy stereo soundtrack."""
    return ctx.state.brief.get("format") == "9:16"


def _caption_beats(tl: dict[str, Any]) -> list[dict[str, Any]]:
    beats = []
    for sh in tl["shots"]:
        if not str(sh.get("caption") or "").strip():
            continue
        start, last = float(sh["start"]), float(sh["start"]) + float(sh["duration"]) - 0.02
        t0 = start + max(0.08, float(sh.get("caption_at") or 0.0))
        t1 = min(last, t0 + float(sh["caption_dur"])) if sh.get("caption_dur") else last
        beats.append({"text": sh["caption"], "start": round(t0, 3), "end": round(t1, 3)})
    return beats


async def _burn_captions(ctx: StageContext, tl: dict[str, Any], video: Path) -> None:
    """Shorts: burn the storyboard's captions into *video* (in place). Best effort: a failure keeps the film."""
    beats = _caption_beats(tl)
    if not (_shorts(ctx) and (beats or any(sh.get("fx") for sh in tl["shots"])) and video.exists()):
        return
    tmp = video.with_name(video.stem + ".captions.mp4")
    try:
        from services.render.overlays import overlays_for

        w, h = _final_dims(ctx)
        overlays = await asyncio.to_thread(overlays_for, tl["shots"], width=w, height=h)
        await ctx.invoke("captions.burn", {"video": str(video), "captions": beats, "out_path": str(tmp),
                                           "overlays": overlays})
        tmp.replace(video)
    except Exception as exc:
        ctx.state.warnings.append(f"Captions could not be burned in ({str(exc)[:120]}); the film has none.")


def _asset_license(asset_id: str) -> dict[str, Any] | None:
    """An asset's licence: from the library's install manifest, else from the asset register (``config/assets.yaml``),
    which also lists what is installed by hand, such as the orchestra's sparse git checkout."""
    from core.config import get_settings

    settings = get_settings()
    try:
        man = json.loads((Path(settings.asset_library) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        man = {}
    row = next((a for a in man.get("assets", []) if a.get("id") == asset_id), None)
    if row and row.get("license"):
        return row["license"]
    try:
        import yaml

        register = yaml.safe_load((Path(settings.config_dir) / "assets.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, ImportError):
        return None
    spec = next((a for a in register.get("assets", []) if a.get("id") == asset_id), None)
    return spec.get("license") if spec else None


async def _mix(ctx: StageContext, tl: dict[str, Any], out: Path) -> str:
    if ctx.state.audio.get("master"):  # already a finished stereo mix (a vehicle shot): it only needs its loudness set
        res = await ctx.invoke("audio.master", {"in_path": ctx.state.audio["music_path"], "out_path": str(out)})
        return str(res["_provider"])
    clips = [{"path": ln["audio"], "start": sh["start"] + ln["start"]}
             for sh in tl["shots"] for ln in sh["lines"] if ln.get("audio")]
    if _shorts(ctx):
        from services.audio import ambience as amb
        from services.audio import song as sung
        from services.audio.shorts_audio import cues_for

        story = ctx.state.story
        song_plan = sung.plan_for(story.get("song"), tl["shots"])
        scenes = story.get("scenes") or []
        places = {str(s.get("id")): amb.place_of(s) for s in scenes}
        offscreen = {c["id"] for c in story.get("characters") or [] if c.get("offscreen")}
        clips = [{"path": ln["audio"], "start": sh["start"] + ln["start"],
                  "room": "" if ln.get("character_id") in offscreen else places.get(str(sh.get("scene_id")), "")}
                 for sh in tl["shots"] for ln in sh["lines"] if ln.get("audio")]
        mood = (tl.get("music") or {}).get("mood", "playful")
        res = await ctx.invoke("audio.mix_shorts", {
            "out_path": str(out), "duration": tl["duration"], "voice_clips": clips,
            "music_mood": mood,
            "cues": cues_for(tl["shots"], _caption_beats(tl),
                             gentle=(story.get("style_guide") or {}).get("pace") == "gentle",
                             surfaces={k: amb.surface_of(v) for k, v in places.items()}),
            "ambience": amb.segments_for(tl["shots"], scenes),
            "music_plan": amb.music_segments(tl["shots"], mood),
            "seed": len(tl["shots"]), **({"song": song_plan} if song_plan else {})})
        if song_plan and (story.get("song") or {}).get("license"):  # generated for the film: its licence travels with the episode
            name = str(story["song"].get("asset") or "song")
            ctx.state.models_used[f"asset:{name}"] = {"model": name, "license": story["song"]["license"]}
        for asset in res.get("assets") or (res.get("outputs") or {}).get("assets") or []:
            lic = _asset_license(asset)
            if lic:  # CC-BY tracks need their credit: it goes into LICENSES.json with the film
                ctx.state.models_used[f"asset:{asset}"] = {"model": asset, "license": lic}
        return str(res["_provider"])
    res = await ctx.invoke("audio.mix", {
        "out_path": str(out), "duration": tl["duration"],
        "music_path": ctx.state.audio.get("music_path"), "voice_clips": clips})
    return res["_provider"]


async def render_previews(ctx: StageContext) -> None:
    ver = ctx.version("preview", bump=True)
    tl = _load_timeline(ctx)
    fmt = ctx.state.brief["format"]
    mix = ctx.dir / "audio" / f"mix_preview_v{ver}.wav"
    await _mix(ctx, tl, mix)
    out = ctx.dir / "preview" / f"preview_v{ver}.mp4"
    if _uses_3d(ctx, tl):
        try:
            provider = await _render_previs(ctx, tl, out=out, audio=mix, ver=ver)
            ctx.state.artifacts["preview"] = ctx.asset("preview_video", out, provider, ver, duration=tl["duration"],
                                                       engine="previs")
            return
        except PrevisUnavailable as exc:
            ctx.state.previs = {"engine": "none", "reason": str(exc)[:300]}
            if "No provider" not in str(exc):
                ctx.state.warnings.append(f"Previs animatic unavailable ({str(exc)[:150]}); showing the Blender "
                                          "playblast instead.")
        try:
            provider = await _render_3d(ctx, tl, final=False, out=out, audio=mix, ver=ver)
            ctx.state.artifacts["preview"] = ctx.asset("preview_video", out, provider, ver, duration=tl["duration"],
                                                       engine="3d")
            return
        except Render3DUnavailable as exc:
            _fallback_2d(ctx, exc)
    elif _style(ctx) not in STYLES_3D:
        ctx.state.render = {"engine": "2d", "style": _style(ctx)}
    res = await ctx.invoke("render.timeline", {
        "timeline": retarget(tl, short_side=PREVIEW_SHORT_SIDE, fmt=fmt, fps=12),
        "out_path": str(out), "audio_path": str(mix), "supersample": 1.25, "crf": 28,
        "preset": "veryfast", "progress_path": ctx.progress_file()})
    ctx.state.artifacts["preview"] = ctx.asset("preview_video", out, res["_provider"], ver,
                                               duration=tl["duration"])


async def final_render(ctx: StageContext) -> None:
    ver = ctx.version("final", bump=True)
    tl = _load_timeline(ctx)
    w, h = _final_dims(ctx)
    final_q = ctx.state.quality == "final"
    out = ctx.dir / "final" / f"silent_v{ver}.mp4"
    if _uses_3d(ctx, tl) and ctx.state.render.get("engine") != "2d-fallback":
        try:
            provider = await _render_3d(ctx, tl, final=True, out=out, audio=None, ver=ver)
            ctx.state.artifacts["silent_video"] = ctx.rel(out)
            ctx.asset("final_video_silent", out, provider, ver, width=w, height=h, engine="3d")
            return
        except Render3DUnavailable as exc:
            _fallback_2d(ctx, exc)
    res = await ctx.invoke("render.timeline", {
        "timeline": {**tl, "width": w, "height": h, "fps": 24 if final_q else 15},
        "out_path": str(out), "supersample": 2.0 if final_q else 1.25, "crf": 18 if final_q else 23,
        "preset": "medium" if final_q else "veryfast", "progress_path": ctx.progress_file()})
    ctx.state.artifacts["silent_video"] = ctx.rel(out)
    ctx.asset("final_video_silent", out, res["_provider"], ver, width=w, height=h)


async def mix_audio(ctx: StageContext) -> None:
    ver = ctx.version("final")
    tl = _load_timeline(ctx)
    mix = ctx.dir / "audio" / f"mix_final_v{ver}.wav"
    provider = await _mix(ctx, tl, mix)
    ctx.state.artifacts["mix"] = ctx.asset("audio_mix", mix, provider, ver)


async def export_video(ctx: StageContext) -> None:
    ver = ctx.version("final")
    name = _slug(ctx.state.brief.get("project_name") or ctx.state.story.get("title", "animation"))
    out = ctx.dir / "final" / f"{name}_v{ver}.mp4"
    res = await ctx.invoke("video.mux", {
        "video": str(ctx.dir / ctx.state.artifacts["silent_video"]),
        "audio": str(ctx.dir / ctx.state.artifacts["mix"]), "out_path": str(out)})
    thumb = ctx.dir / "final" / f"{name}_v{ver}.png"
    thumb_res = await ctx.invoke("video.thumbnail", {"video": str(out), "out_path": str(thumb), "t": 1.5})
    extras = await _captions_and_qc(ctx, out, name, ver)  # before the manifest: QC warnings belong in it
    manifest = {
        "project_id": ctx.project_id, "title": ctx.state.story.get("title"),
        "duration": res["duration"], "video": ctx.rel(out), "thumbnail": ctx.rel(thumb),
        "checksum": sha256_file(out), "quality": ctx.state.quality, "versions": ctx.state.versions,
        "providers": ctx.state.providers_used, "voice_engine": ctx.state.audio.get("engine"),
        "captions": {k: v for k, v in extras.items() if k.startswith("captions")}, "qc": extras.get("qc"),
        "render": ctx.state.render, "motion": ctx.state.motion, "warnings": ctx.state.warnings,
    }
    man = ctx.dir / "final" / f"manifest_v{ver}.json"
    man.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    lic = ctx.dir / "final" / "LICENSES.json"  # always the latest export's bill of materials
    lic.write_text(json.dumps(_licenses_report(ctx), indent=2), encoding="utf-8")
    ctx.asset("final_video", out, res["_provider"], ver, duration=res["duration"])
    ctx.asset("thumbnail", thumb, thumb_res["_provider"], ver)
    ctx.asset("manifest", man, "orchestrator", ver)
    ctx.asset("licenses", lic, "orchestrator", ver)
    mirror_to_object_store(ctx.project_id, out)
    ctx.state.final_output = {"video": ctx.rel(out), "thumbnail": ctx.rel(thumb),
                              "manifest": ctx.rel(man), "licenses": ctx.rel(lic), "duration": res["duration"],
                              **extras}


async def _captions_and_qc(ctx: StageContext, video: Path, name: str, ver: int) -> dict[str, Any]:
    """Deliverables beyond the MP4: SRT/VTT captions from the dialogue timing, and a quality-control report.

    Both are best-effort by design: a film that rendered is delivered, with a warning if QC finds a problem
    (QC *informs* the human at the final gate; it does not silently discard their work).
    """
    out: dict[str, Any] = {}
    tl = _load_timeline(ctx)
    lines = [{"start": sh["start"] + ln["start"], "end": sh["start"] + ln["end"], "text": ln["text"],
              "speaker": ln["name"]} for sh in tl["shots"] for ln in sh["lines"] if ln.get("text")]
    if lines:
        for fmt in ("srt", "vtt"):
            path = ctx.dir / "final" / f"{name}_v{ver}.{fmt}"
            try:
                res = await ctx.invoke("captions.generate", {"lines": lines, "out_path": str(path), "format": fmt})
            except Exception as exc:
                if "No provider registered" not in str(exc):
                    ctx.state.warnings.append(f"Captions unavailable ({str(exc)[:120]}).")
                break
            out[f"captions_{fmt}"] = ctx.asset("captions", path, res["_provider"], ver, format=fmt)

    report = ctx.dir / "final" / f"qc_report_v{ver}.json"
    try:
        res = await ctx.invoke("qc.check", {
            "video": str(video), "expect_duration": tl["duration"], "out_path": str(report),
            "expect_audio": bool(ctx.state.audio.get("voice") or ctx.state.audio.get("music"))})
    except Exception as exc:
        if "No provider registered" not in str(exc):
            ctx.state.warnings.append(f"Quality check unavailable ({str(exc)[:120]}).")
        return out
    out["qc"] = {"status": res["status"], "summary": res.get("summary", []),
                 "report": ctx.asset("qc_report", report, res["_provider"], ver)}
    if res["status"] != "pass":
        ctx.state.warnings.append(f"Quality check {res['status']}: " + "; ".join(res.get("summary", [])[:3]))
    return out


def _licenses_report(ctx: StageContext) -> dict[str, Any]:
    """Every provider that served this run and every model it loaded, with their licences (architecture §3)."""
    registry = ctx.router.registry
    entries: list[tuple[str, str, LicenseInfo]] = []
    for name in sorted(set(ctx.state.providers_used.values())):
        provider = registry.get(name)
        if provider is not None:
            entries.append((name, "provider", provider.license))
    for key, used in ctx.state.models_used.items():
        kind = "asset" if key.startswith("asset:") else "model"
        entries.append((used["model"], kind, LicenseInfo.model_validate(used["license"])))
    return licenses_report(entries, commercial_mode=registry.commercial_mode)


async def complete(ctx: StageContext) -> None:
    if not ctx.state.final_output.get("video"):
        raise PipelineError("Pipeline finished without a final video")
    from services.review import film_report

    try:  # every check the film went through, stored with it; a report that cannot be written never loses the film
        ctx.state.final_output.update(film_report.write(ctx))
    except Exception as exc:
        logger.exception("film_report.failed", project_id=ctx.project_id, error=str(exc))
        _warn_once(ctx, f"The quality report could not be written ({str(exc)[:120]}).")
    publish(DomainEvent(event_type="animation.completed",
                        payload={"project_id": ctx.project_id, **ctx.state.final_output}))


# ── The DAG ──────────────────────────────────────────────

STEPS: list[Step] = [
    Step(PipelineStage.BRIEF_VALIDATED, validate_brief, label="Validating brief"),
    Step(PipelineStage.STORY_DRAFTED, draft_story, label="Writing storyboard"),
    Step(PipelineStage.STORY_APPROVED, approve_story, gate="story", label="Storyboard approval"),
    Step(PipelineStage.CHARACTERS_GENERATED, generate_characters, label="Designing characters"),
    Step(PipelineStage.CHARACTERS_APPROVED, lock_characters, gate="characters",
         label="Locking characters"),
    Step(PipelineStage.SCENES_GENERATED, generate_scenes, label="Building scenes"),
    Step(PipelineStage.SCENES_APPROVED, approve_scenes, gate="scenes", label="Scene approval"),
    Step(PipelineStage.SHOTS_PLANNED, plan_shots, label="Planning shots & voice"),
    Step(PipelineStage.PREVIEWS_RENDERED, render_previews, label="Rendering preview"),
    Step(PipelineStage.FINAL_RENDERING, final_render, gate="preview", label="Final render"),
    Step(PipelineStage.AUDIO_MIXED, mix_audio, label="Mixing audio"),
    Step(PipelineStage.EXPORTED, export_video, label="Exporting MP4"),
    Step(PipelineStage.COMPLETED, complete, label="Completing"),
]
STEP_INDEX = {s.stage: i for i, s in enumerate(STEPS)}
