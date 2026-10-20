"""AnimationForge Orchestrator — stage handlers and the pipeline DAG.

Each step is a ``Step(stage, handler, gate)``.  The runner (``runner.py``) walks
the table from the persisted stage, pauses at unapproved gates, retries with
backoff, and persists after every step — so the DAG is checkpointed and resumable.

Handlers are pure functions of ``(ctx, state)``: they call capabilities through
the MCP router (never a concrete engine) and write versioned artifacts under the
project directory.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.errors import PipelineError, ValidationError
from core.events import DomainEvent, publish
from core.logging import get_logger
from core.storage import (
    mirror_to_object_store,
    project_dir,
    relative_to_project,
    sha256_file,
)
from forge_gateway.licensing import LicenseInfo, licenses_report
from forge_gateway.router import MCPRouter
from services.orchestrator.states import PipelineStage, PipelineState
from services.render.characters import make_identity
from services.shot import build_timeline, resolution_for
from services.story.schemas import Storyboard

logger = get_logger(__name__)

PREVIEW_SHORT_SIDE = 360
FORMATS = ("16:9", "9:16", "1:1")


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
    b.update({"brief": text, "duration_seconds": duration, "format": fmt,
              "voice": b.get("voice", True), "music": b.get("music", True)})
    ctx.state.brief = b


async def draft_story(ctx: StageContext) -> None:
    b = ctx.state.brief
    ver = ctx.version("story", bump=True)
    result = await ctx.invoke("story.generate", {
        "brief": b, "duration": b["duration_seconds"],
        "feedback": ctx.state.feedback.get("story", ""),
    })
    sb = Storyboard.model_validate(result["storyboard"])
    ctx.state.story = sb.model_dump()
    if result.get("model_license"):
        ctx.state.models_used["story.generate"] = {"model": result["model"], "license": result["model_license"]}
    else:
        ctx.state.models_used.pop("story.generate", None)  # a regenerate may fall back to the template
    if result.get("_provider") != "ollama":
        ctx.state.warnings.append(
            "Story written by the built-in template (Ollama was unavailable) — "
            "start Ollama and pull the model for a custom story."
        )
    path = ctx.dir / "story" / f"story_v{ver}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ctx.state.story, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.state.artifacts["story"] = ctx.asset(
        "story", path, ctx.current_provider or "", ver, model=result.get("model"))


async def approve_story(ctx: StageContext) -> None:
    """Gate step: nothing to compute — the human approval is the work."""


async def generate_characters(ctx: StageContext) -> None:
    ver = ctx.version("characters", bump=True)
    chars: list[dict[str, Any]] = []
    for c in ctx.state.story["characters"]:
        variants = [make_identity(c, v).to_dict() for v in range(3)]
        out = ctx.dir / "characters" / c["id"] / f"concepts_v{ver}.png"
        res = await ctx.invoke("character.concept_sheet", {
            "variants": variants, "out_path": str(out), "label": c["name"]})
        rel = ctx.asset("character_concept", out, res["_provider"], ver, character=c["id"])
        chars.append({
            "id": c["id"], "name": c["name"], "kind": c["kind"], "description": c.get("description", ""),
            "variants": variants, "selected": ctx.state.selected_variants.get(c["id"], 0),
            "concept_image": rel,
        })
    ctx.state.characters = chars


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
        res = await ctx.invoke("character.expression_sheet", {"identity": ident, "out_path": str(exp)})
        ch["expression_image"] = ctx.asset("character_expressions", exp, res["_provider"], ver,
                                           character=ch["id"])
        ch["identity"] = ident


async def generate_scenes(ctx: StageContext) -> None:
    ver = ctx.version("scenes", bump=True)
    accent = ctx.state.characters[0]["identity"]["accent"] if ctx.state.characters else "#FFD166"
    scenes: list[dict[str, Any]] = []
    for s in ctx.state.story["scenes"]:
        out = ctx.dir / "scenes" / f"{s['id']}_v{ver}.png"
        res = await ctx.invoke("scene.concept", {"scene": s, "accent": accent, "out_path": str(out)})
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


def _voice_slots(characters: list[dict[str, Any]]) -> dict[str, int]:
    """Each character's index among those sharing its voice class (male #0, male #1, female #0 …).

    Sent with every line so the audio engine gives two male characters two *different* voices, and the same
    character the same voice in every line and every re-run.
    """
    seen: dict[str, int] = {}
    slots: dict[str, int] = {}
    for c in characters:
        cls = c.get("voice", "neutral")
        slots[c["id"]] = seen.get(cls, 0)
        seen[cls] = seen.get(cls, 0) + 1
    return slots


async def _speak_all(
    ctx: StageContext, lines: list[tuple[str, str, str]], voices: dict[str, str], slots: dict[str, int],
    audio_dir: Path, ver: int,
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
            res = await ctx.invoke("voice.synthesize", {
                "text": text, "voice": voices.get(cid, "neutral"), "out_path": str(out),
                "speaker": cid, "slot": slots.get(cid, 0)}, only=only)
            durations[key] = float(res["duration"])
            clips[key] = str(out)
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
    voices = {c["id"]: c.get("voice", "neutral") for c in ctx.state.story["characters"]}
    slots = _voice_slots(ctx.state.story["characters"])

    durations: dict[str, float] = {}
    clips: dict[str, str] = {}
    texts: dict[str, str] = {}
    engine: str | None = None
    if b.get("voice", True):
        lines = [(f"{sh['id']}_{i}", line["text"], line["character_id"])
                 for sh in ctx.state.story["shots"] for i, line in enumerate(sh["dialogue"])]
        try:
            durations, clips, engine = await _speak_all(ctx, lines, voices, slots, audio_dir, ver)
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
    shots: list[dict[str, Any]] = []
    for sh in tl["shots"]:
        still = ctx.dir / "shots" / f"v{ver}" / f"{sh['id']}.png"
        res = await ctx.invoke("shot.still", {
            "timeline": prev, "t": sh["start"] + min(sh["duration"] * 0.55, sh["duration"] - 0.1),
            "out_path": str(still), "supersample": 1.25})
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


async def _mix(ctx: StageContext, tl: dict[str, Any], out: Path) -> str:
    clips = [{"path": ln["audio"], "start": sh["start"] + ln["start"]}
             for sh in tl["shots"] for ln in sh["lines"] if ln.get("audio")]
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
        "warnings": ctx.state.warnings,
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
    for used in ctx.state.models_used.values():
        entries.append((used["model"], "model", LicenseInfo.model_validate(used["license"])))
    return licenses_report(entries, commercial_mode=registry.commercial_mode)


async def complete(ctx: StageContext) -> None:
    if not ctx.state.final_output.get("video"):
        raise PipelineError("Pipeline finished without a final video")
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
