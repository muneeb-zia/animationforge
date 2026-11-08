"""The vehicle pipeline: a plain-language brief -> one finished MP4 of a car on a mountain road.

It is the same state machine as the story pipeline (same project, status, approval, resume, export, captions, QC and
licence report), with the story/character/scene stages replaced by one planning stage and two renders:

    validate brief -> plan the shot (spec + soundtrack) -> preview -> [approve] -> final render -> mix -> export

``steps_for`` is what the runner and the status route call: a brief marked ``kind: "vehicle"`` walks
``VEHICLE_STEPS``, everything else walks the story ``STEPS``.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import numpy as np

from core.errors import ValidationError
from forge_blender_runtime import vehicle_motion as vm
from services.audio.music import generate_music, write_wav
from services.audio.vehicle_sfx import drive_sfx
from services.orchestrator import graph as g
from services.orchestrator.graph import StageContext, Step
from services.orchestrator.states import PipelineStage
from services.shot import resolution_for
from services.vehicle import brief as vb

VEHICLE_PREVIEW_SHORT_SIDE = 360
MOODS = {"drift": ("dramatic", 140), "race": ("upbeat", 150), "cruise": ("calm", 90)}


def is_vehicle(brief: dict[str, Any] | None) -> bool:
    return bool(brief) and brief.get("kind") == "vehicle"


def _spec_of(ctx: StageContext) -> dict[str, Any]:
    spec = (ctx.state.story or {}).get("vehicle")
    if not spec:
        raise ValidationError("This project has no vehicle shot yet.")
    return spec


def _plan(spec: dict[str, Any], fps: int) -> vm.VehiclePlan:
    if spec.get("duel"):
        from forge_blender_runtime.vehicle_duel import plan_duel

        return plan_duel(spec["duration_s"], fps, spec.get("seed", 3))
    return vm.plan_shot(vm.DriftSpec(duration=spec["duration_s"], fps=fps, mode=spec.get("mode", "drift"),
                                     speed=spec.get("speed"), drift_angle_deg=spec.get("drift_angle_deg", 34.0),
                                     corners=spec.get("corners", 2), hairpin=spec.get("hairpin", False),
                                     seed=spec.get("seed", 0), slowmo=spec.get("slowmo", True), physics=spec.get("physics", False)),
                        camera=spec.get("camera", "cinematic"))


MUSIC_LEVEL, CAR_LEVEL = 0.56, 1.0


def _soundtrack_from_physics(ctx: StageContext, spec: dict[str, Any], plan: vm.VehiclePlan, audio_dir: Path, ver: int,
                             with_music: bool) -> None:
    """The real thing: the engine, tyres and exhaust the physics asked for, heard from each camera, under original drift music whose
    drop lands on the moment the car first breaks loose."""
    from services.audio.engine_sound import drive
    from services.audio.eurobeat import track
    from services.audio.shorts_audio import write_stereo

    from core.config import get_settings

    recorded = sorted(p for p in (Path(get_settings().asset_library) / "audio" / "tyres").glob("*") if p.suffix.lower() in (".wav", ".mp3", ".ogg", ".flac"))
    tyre_file = recorded[0] if recorded else None
    car = drive(plan.frames, plan.cameras, 24, spec["seed"], tyre_recording=tyre_file, sound="i4")
    if spec.get("duel"):  # two different engines, each heard from where it really is
        car = car + drive(plan.rival_frames, plan.cameras, 24, spec["seed"] + 5, tyre_recording=tyre_file, sound="rotary", tyre_pitch=0.9)
    if recorded:  # installed by the user: its credit goes in the licence file with the film
        ctx.state.models_used["asset:tyre-recording"] = {"model": recorded[0].name, "license": {
            "class": "permissive", "spdx": "CC0-1.0", "engine": f"Tyre recording supplied by the user: {recorded[0].name}"}}
    mix = car * CAR_LEVEL
    if spec.get("duel"):
        from services.audio.engine_sound import popup_clack

        popup_clack(mix, plan.film_off, plan.film_on)
    if with_music:
        loose = next((f.t for f in plan.frames if f.drift > 0.35), 2.5)
        corners = plan.road.corners
        last = next((f.t for f in plan.frames if corners and f.s > corners[-1].s0), None)
        if spec.get("duel"):  # the score drops out when the lights do, and lands with them
            music = track(spec["duration_s"], loose, None, spec["seed"], hit_at=plan.film_on, hush=(plan.film_off, plan.film_on))
        else:
            music = track(spec["duration_s"], loose, last, spec["seed"])
        size = min(len(mix), len(music))
        mix = mix[:size] + music[:size] * MUSIC_LEVEL
    mix = np.tanh(mix * 1.1)
    path = write_stereo(audio_dir / "soundtrack.wav", mix)
    ctx.asset("music", path, "orchestrator", ver)
    ctx.state.audio = {"engine": None, "voice": False, "music": with_music, "music_path": str(path), "dir": str(audio_dir), "sfx": True,
                       "master": True}


async def plan_vehicle(ctx: StageContext) -> None:
    """Brief (and any revision note) -> the shot spec, a stand-in timeline, and the soundtrack."""
    b = ctx.state.brief
    ver = ctx.version("shots", bump=True)
    parsed = vb.parse(b["brief"], duration_s=b.get("duration_seconds"), style=b.get("style") or "",
                      overrides=b.get("vehicle"))
    note = ctx.state.feedback.get("preview", "").strip()
    if note:  # a revision note changes only what it names ("make it night"); its words also pick a fresh road
        fb = vb.parse(note)
        for key in fb.found:
            setattr(parsed, key, getattr(fb, key))
        if "color" in fb.found:
            parsed.stripe = fb.stripe
        parsed.seed = (parsed.seed + fb.seed + ver) % 1000
        parsed.notes += [n for n in fb.notes if n not in parsed.notes]
    spec = parsed.spec()
    for n in parsed.notes:
        g._warn_once(ctx, n)
    mood, tempo = MOODS[spec["mode"]]
    if spec["time_of_day"] == "night" and spec["mode"] == "drift":
        mood = "mysterious"
    ctx.state.story = {"title": parsed.title, "logline": b["brief"][:300], "kind": "vehicle", "vehicle": spec,
                       "notes": parsed.notes, "characters": [], "scenes": [], "shots": [],
                       "music": {"mood": mood, "tempo": tempo}}

    w, h = resolution_for(b["format"], 720)
    tl = {"duration": spec["duration_s"], "shots": [], "music": {"mood": mood, "tempo": tempo}, "width": w,
          "height": h, "fps": 24, "kind": "vehicle"}
    tl_path = ctx.dir / f"timeline_v{ver}.json"
    tl_path.write_text(json.dumps(tl, indent=2), encoding="utf-8")
    ctx.asset("timeline", tl_path, "orchestrator", ver, duration=tl["duration"])
    ctx.state.artifacts["timeline"] = ctx.rel(tl_path)

    audio_dir = ctx.dir / "audio" / f"v{ver}"
    audio_dir.mkdir(parents=True, exist_ok=True)
    plan = await asyncio.to_thread(_plan, spec, 24)
    if spec.get("physics"):
        await asyncio.to_thread(_soundtrack_from_physics, ctx, spec, plan, audio_dir, ver, b.get("music", True))
        return
    sfx = await asyncio.to_thread(drive_sfx, plan.frames, 24, spec["seed"])
    track = sfx
    if b.get("music", True):
        music = generate_music(spec["duration_s"], mood, tempo, ver)
        music = np.pad(music[: sfx.size], (0, max(0, sfx.size - music.size)))  # equal length to the sample
        track = 0.8 * sfx + 0.38 * music.astype(np.float32)
    track = (track * (0.85 / max(float(np.max(np.abs(track))), 1e-9))).astype(np.float32)
    music_path = write_wav(audio_dir / "soundtrack.wav", track)
    ctx.asset("music", music_path, "orchestrator", ver)
    ctx.state.audio = {"engine": None, "voice": False, "music": True, "music_path": str(music_path),
                       "dir": str(audio_dir), "sfx": True}


async def _render(ctx: StageContext, *, final: bool, out: Path) -> dict[str, Any]:
    spec = _spec_of(ctx)
    fmt = ctx.state.brief["format"]
    w, h = g._final_dims(ctx) if final else resolution_for(fmt, VEHICLE_PREVIEW_SHORT_SIDE)
    draft = final and ctx.state.quality != "final"
    fps = (15 if draft else 24) if final else 12
    payload: dict[str, Any] = {"vehicle": spec, "out_path": str(out), "fps": fps, "resolution": [w, h],
                               "quality": "preview" if (draft or not final) else "final"}
    tracker = g._Render3DProgress(ctx, [{"id": "vehicle", "duration": 1.0}], "vehicle.shot")
    try:
        with tracker:
            res = await ctx.invoke("vehicle.shot", payload, only=[g.BLENDER])
    except Exception as exc:
        raise ValidationError(f"The vehicle shot could not be rendered: {str(exc)[:300]}") from exc
    for a in res.get("assets_used") or []:
        ctx.state.models_used[f"asset:{a['id']}"] = {"model": a["id"], "license": a["license"]}
    ctx.state.render = {"engine": "3d", "kind": "vehicle", "style": spec.get("style", "pixar_like"),
                        "stage": "final" if final else "preview", "frames": res.get("frames"),
                        "cache": res.get("_cache")}
    return res


async def render_vehicle_preview(ctx: StageContext) -> None:
    ver = ctx.version("preview", bump=True)
    tl = g._load_timeline(ctx)
    mix = ctx.dir / "audio" / f"mix_preview_v{ver}.wav"
    await g._mix(ctx, tl, mix)
    silent = ctx.dir / "preview" / f"preview_silent_v{ver}.mp4"
    res = await _render(ctx, final=False, out=silent)
    out = ctx.dir / "preview" / f"preview_v{ver}.mp4"
    muxed = await ctx.invoke("video.mux", {"video": str(silent), "audio": str(mix), "out_path": str(out)})
    ctx.state.artifacts["preview"] = ctx.asset("preview_video", out, res["_provider"], ver, duration=muxed["duration"],
                                               engine="3d")


async def render_vehicle_final(ctx: StageContext) -> None:
    ver = ctx.version("final", bump=True)
    w, h = g._final_dims(ctx)
    out = ctx.dir / "final" / f"silent_v{ver}.mp4"
    res = await _render(ctx, final=True, out=out)
    ctx.state.artifacts["silent_video"] = ctx.rel(out)
    ctx.asset("final_video_silent", out, res["_provider"], ver, width=w, height=h, engine="3d")


VEHICLE_STEPS: list[Step] = [
    Step(PipelineStage.BRIEF_VALIDATED, g.validate_brief, label="Validating brief"),
    Step(PipelineStage.STORY_DRAFTED, plan_vehicle, label="Planning the shot and soundtrack"),
    Step(PipelineStage.PREVIEWS_RENDERED, render_vehicle_preview, label="Rendering preview"),
    Step(PipelineStage.FINAL_RENDERING, render_vehicle_final, gate="preview", label="Final render"),
    Step(PipelineStage.AUDIO_MIXED, g.mix_audio, label="Mixing audio"),
    Step(PipelineStage.EXPORTED, g.export_video, label="Exporting MP4"),
    Step(PipelineStage.COMPLETED, g.complete, label="Completing"),
]
VEHICLE_INDEX = {s.stage: i for i, s in enumerate(VEHICLE_STEPS)}


def steps_for(brief: dict[str, Any] | None) -> tuple[list[Step], dict[PipelineStage, int]]:
    """The step list and stage index for a project's brief."""
    return (VEHICLE_STEPS, VEHICLE_INDEX) if is_vehicle(brief) else (g.STEPS, g.STEP_INDEX)

