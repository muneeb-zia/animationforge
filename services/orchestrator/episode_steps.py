"""The episode line: a kids' series episode the director wrote -> a finished cartoon, as one API job.

    validate (the toon cast, the series bible) -> the storyboard from the episode + the dress rehearsal
    -> [story] -> characters -> [characters] -> scenes -> [scenes] -> shots and voices -> preview
    -> [preview] -> final render -> mix -> export + contact sheet -> done

It is the story line (graph.STEPS) with the story model replaced by the director's episode, and the contact check that
scripts/make_episode.py used to run on the director's machine made a stage of the job: a body through a body refuses the
job before anything is rendered (``force`` in the brief renders anyway, with the faults as warnings). The rehearsal
report and the contact sheet are stored with the film.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from core.errors import ValidationError
from services.orchestrator import graph as g
from services.orchestrator.graph import StageContext, Step
from services.orchestrator.states import PipelineStage

TOON = "toon"
SHOWN_FAULTS = 5


def _episode(ctx: StageContext) -> dict[str, Any]:
    raw = ctx.state.brief.get("episode")
    if not isinstance(raw, dict) or not raw.get("shots"):
        raise ValidationError("An episode project needs the episode document (its storyboard JSON) in the brief's 'episode'.")
    return raw


def _expanded(raw: dict[str, Any]) -> dict[str, Any]:
    from services.story.series import expand_episode

    try:
        story = expand_episode(json.loads(json.dumps(raw)))
    except (KeyError, ValueError, TypeError, OSError) as exc:
        raise ValidationError(f"The episode cannot be read: {exc}") from exc
    return dict(story.get("storyboard", story))


def _seconds(story: dict[str, Any]) -> float:
    return round(sum(float(sh.get("duration") or 3) for sh in story["shots"]), 3)


async def validate_episode(ctx: StageContext) -> None:
    from core.config import get_settings
    from forge_blender_runtime.rig import PROFILE

    if PROFILE != TOON:  # the cast is chosen once per server (the gateway hands it to every forge server)
        raise ValidationError(f"Episodes are made with the toon cast, and this server animates the '{PROFILE}' cast. "
                              "Start the app with FORGE_SKELETON=toon to make episodes.")
    story = _expanded(_episode(ctx))
    seconds = _seconds(story)
    limit = get_settings().max_duration_seconds
    if not 5 <= seconds <= limit:
        raise ValidationError(f"The episode runs {seconds:.1f} s; this server makes films of 5 to {limit} s (MAX_DURATION_SECONDS).")
    b = dict(ctx.state.brief)
    title = str(story.get("title") or b.get("project_name") or "Episode")
    b.update({"brief": str(story.get("logline") or title)[:4000], "duration_seconds": seconds, "format": "9:16",
              "style": b.get("style") or "vinyl_toy", "voice": True, "music": True})
    ctx.state.brief = b


async def write_episode(ctx: StageContext) -> None:
    """The storyboard is the director's episode; the dress rehearsal measures its motion before anything renders."""
    from core.storage import sha256_file
    from services.review import rehearsal
    from services.story.craft import review
    from services.story.schemas import coerce_storyboard

    b = ctx.state.brief
    raw = _episode(ctx)
    ver = ctx.version("story", bump=True)
    folder = ctx.dir / "story"
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / f"episode_v{ver}.json"
    source.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.asset("episode", source, "director", ver)

    story = _expanded(raw)
    seconds = _seconds(story)
    brand = (b.get("brand") or {}).get("colors") or []
    try:
        sb = coerce_storyboard(story, duration=seconds, brief_text=str(b.get("brief", "")), brand_colors=brand)
        notes = review(story, coerce_storyboard(story, duration=seconds, brief_text=str(b.get("brief", "")), require_dialogue=False), duration=seconds)
    except (KeyError, ValueError, TypeError) as exc:
        raise ValidationError(f"The episode's storyboard is not valid: {exc}") from exc
    ctx.state.story = sb.model_dump()
    board = folder / f"story_v{ver}.json"
    board.write_text(json.dumps(ctx.state.story, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.state.artifacts["story"] = ctx.asset("story", board, "director", ver)
    ctx.state.warnings = [w for w in ctx.state.warnings if not w.startswith(("Story review:", "Dress rehearsal:"))]
    for n in notes:
        g._warn_once(ctx, f"Story review: {n}")

    try:
        found = await asyncio.to_thread(rehearsal.faults, source)
    except rehearsal.RehearsalError as exc:
        raise ValidationError(str(exc)) from exc  # the same episode would fail the same way: retrying cannot help
    forced = bool(b.get("force"))
    report = ctx.dir / "qc" / f"contact_v{ver}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"episode": source.name, "faults": found, "forced": forced}, indent=2), encoding="utf-8")
    ctx.state.artifacts["contact_report"] = ctx.asset("contact_report", report, "rehearsal", ver, faults=len(found))
    ctx.state.motion["rehearsal"] = {"faults": len(found), "report": ctx.rel(report), "checksum": sha256_file(report)}
    if found and not forced:
        shown = "; ".join(found[:SHOWN_FAULTS]) + (f"; and {len(found) - SHOWN_FAULTS} more" if len(found) > SHOWN_FAULTS else "")
        raise ValidationError(f"The dress rehearsal found {len(found)} contact problem(s), so nothing was rendered: {shown}. "
                              "Fix the blocking and send the episode again (PUT /source), or create the project with force to render anyway.")
    for f in found[:SHOWN_FAULTS]:
        g._warn_once(ctx, f"Dress rehearsal: {f} (rendered anyway: force)")


async def export_episode(ctx: StageContext) -> None:
    """The story line's export, plus the contact sheet a director looks at before saying the film is good."""
    await g.export_video(ctx)
    ver = ctx.version("final")
    video = ctx.dir / ctx.state.final_output["video"]
    sheet = video.with_name(f"{video.stem}_contact_sheet.jpg")
    try:
        res = await ctx.invoke("video.contact_sheet", {"video": str(video), "out_path": str(sheet)})
    except Exception as exc:  # the film is made: a missing sheet is a warning, never a lost film
        g._warn_once(ctx, f"Contact sheet unavailable ({str(exc)[:120]}).")
        return
    ctx.state.final_output["contact_sheet"] = ctx.asset("contact_sheet", sheet, res["_provider"], ver)
    if "contact_report" in ctx.state.artifacts:
        ctx.state.final_output["contact_report"] = ctx.state.artifacts["contact_report"]


def _story_steps() -> list[Step]:
    """The story line from its storyboard gate on, with the episode's export."""
    tail = g.STEPS[g.STEP_INDEX[PipelineStage.STORY_APPROVED]:]
    return [Step(s.stage, export_episode, s.gate, s.label) if s.stage == PipelineStage.EXPORTED else s for s in tail]


EPISODE_STEPS: list[Step] = [
    Step(PipelineStage.BRIEF_VALIDATED, validate_episode, label="Checking the episode"),
    Step(PipelineStage.STORY_DRAFTED, write_episode, label="Storyboard and dress rehearsal"),
    *_story_steps(),
]
EPISODE_INDEX = {s.stage: i for i, s in enumerate(EPISODE_STEPS)}
EPISODE_REWIND: dict[str, str] = {"story": "BRIEF_VALIDATED"}  # a rejected storyboard is read again from the episode
