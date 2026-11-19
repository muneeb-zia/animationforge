"""AnimationForge Orchestrator — durable pipeline runner.

Walks the project's steps (``graph.STEPS``, or ``vehicle_steps.VEHICLE_STEPS`` for a vehicle brief) from the persisted stage.  After every step the full
``PipelineState`` is written to the project row, so a run can pause at a human
approval gate, survive a server restart, and resume exactly where it stopped.

Run states (``Project.run_state``):
    idle -> running -> awaiting_approval -> running -> ... -> completed
                   \\-> failed (permanent; ``resume`` retries the failed step)
    running --(server restart)--> interrupted (``resume`` continues)
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from typing import Any

from sqlalchemy import select, update

from core.config import get_settings
from core.database import get_session_factory
from core.errors import PipelineError, ValidationError
from core.events import DomainEvent, publish
from core.logging import get_logger
from core.models import Asset, Job, Project
from forge_gateway.router import MCPRouter
from services.orchestrator.graph import StageContext
from services.orchestrator.lines import gate_order, kind_of, rewind_for, steps_for
from services.orchestrator.policies import GATES
from services.orchestrator.states import PipelineStage, PipelineState

logger = get_logger(__name__)

_router: MCPRouter | None = None
_tasks: dict[str, asyncio.Task[None]] = {}
_semaphore: asyncio.Semaphore | None = None


def configure(router: MCPRouter) -> None:
    global _router, _semaphore
    _router = router
    _semaphore = asyncio.Semaphore(max(1, get_settings().max_concurrent_jobs))


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


# ── persistence helpers ──────────────────────────────────


async def load_state(project_id: str) -> tuple[Project, PipelineState]:
    async with get_session_factory()() as s:
        project = (await s.execute(select(Project).where(Project.id == uuid.UUID(project_id)))).scalar_one()
    raw = project.state or {}
    state = PipelineState.model_validate(raw) if raw else PipelineState(project_id=project_id)
    return project, state


async def save_state(project_id: str, state: PipelineState, **fields: Any) -> None:
    async with get_session_factory()() as s:
        await s.execute(
            update(Project).where(Project.id == uuid.UUID(project_id)).values(
                state=json.loads(state.model_dump_json()), status=state.stage.value, **fields)
        )
        await s.commit()


async def _persist_assets(project_id: str, assets: list[dict[str, Any]]) -> None:
    if not assets:
        return
    async with get_session_factory()() as s:
        for a in assets:
            s.add(Asset(project_id=uuid.UUID(project_id), asset_type=a["asset_type"],
                        provider=a["provider"], uri=a["uri"], checksum=a["checksum"],
                        version=a["version"], metadata_=a["metadata"]))
        await s.commit()


# ── public control API ───────────────────────────────────


def is_running(project_id: str) -> bool:
    t = _tasks.get(project_id)
    return bool(t and not t.done())


async def start(project_id: str, *, quality: str, resolution: str, auto_approve: bool) -> None:
    """Initialise (or reconfigure) a run and launch it in the background."""
    project, state = await load_state(project_id)
    if is_running(project_id):
        raise PipelineError("This project is already generating.")
    state.project_id = project_id
    state.quality, state.resolution, state.auto_approve = quality, resolution, auto_approve
    state.max_retries = get_settings().max_retries
    if not state.brief:
        state.brief = dict(project.brief)
    if state.stage in (PipelineStage.COMPLETED, PipelineStage.PERMANENT_FAILURE):
        raise PipelineError("Project already finished. Use regenerate or create a new project.")
    await save_state(project_id, state, run_state="running", awaiting=None)
    launch(project_id)


def launch(project_id: str) -> None:
    """Run the pipeline now (inline) or hand it to the Celery worker."""
    if get_settings().job_runner == "celery":
        from apps.worker.tasks import run_pipeline

        run_pipeline.delay(project_id)
        return
    _tasks[project_id] = asyncio.create_task(advance(project_id), name=f"pipeline-{project_id}")


async def approve(project_id: str, gate: str) -> None:
    if gate not in GATES:
        raise ValidationError(f"Unknown approval gate '{gate}'. Valid: {', '.join(GATES)}")
    project, state = await load_state(project_id)
    if project.awaiting != gate:
        raise PipelineError(
            f"Nothing to approve for '{gate}' right now (project is "
            f"{'waiting for ' + project.awaiting if project.awaiting else project.run_state})."
        )
    state.approvals[gate] = True
    await save_state(project_id, state, run_state="running", awaiting=None)
    publish(DomainEvent(event_type="artifact.approved", payload={"project_id": project_id, "gate": gate}))
    launch(project_id)


async def regenerate(project_id: str, gate: str, feedback: str = "") -> None:
    """Reject a gate's artifact: rewind, bump version, and re-run that stage.

    The note is kept even when empty: a line may act on the rejection itself (a documentary repaints the plates its picture
    check flagged), and an old note must not be read as the new one."""
    project, state = await load_state(project_id)
    order = gate_order(state.brief or project.brief)
    if gate not in order:
        raise ValidationError(f"Unknown stage '{gate}'. Valid: {', '.join(order)}")
    if is_running(project_id):
        raise PipelineError("Wait for the current step to finish first.")
    for g in order[order.index(gate):]:
        state.approvals.pop(g, None)
    state.feedback[gate] = feedback
    state.stage = PipelineStage(rewind_for(state.brief or project.brief, gate))
    state.error = None
    await save_state(project_id, state, run_state="running", awaiting=None)
    launch(project_id)


async def resume(project_id: str) -> None:
    """Continue after a failure or an interrupted run."""
    project, state = await load_state(project_id)
    if is_running(project_id):
        raise PipelineError("Already running.")
    if project.run_state == "awaiting_approval":
        raise PipelineError(f"Waiting for your approval of '{project.awaiting}'.")
    if state.stage == PipelineStage.PERMANENT_FAILURE:
        state.stage = PipelineStage(state.failed_step or "CREATED")
    state.error = None
    await save_state(project_id, state, run_state="running", awaiting=None)
    launch(project_id)


async def recover_interrupted() -> int:
    """On startup: runs that were mid-flight when the server stopped become 'interrupted'."""
    async with get_session_factory()() as s:
        res = await s.execute(update(Project).where(Project.run_state == "running")
                              .values(run_state="interrupted"))
        await s.commit()
        return int(res.rowcount or 0)


# ── the loop ─────────────────────────────────────────────


async def advance(project_id: str) -> None:
    """Execute steps until a gate, completion or permanent failure."""
    assert _router is not None and _semaphore is not None, "runner.configure() not called"
    async with _semaphore:
        try:
            await _advance(project_id)
        except Exception as exc:  # last-resort guard so a bug never leaves the project 'running'
            logger.exception("pipeline.crashed", project_id=project_id, error=str(exc))
            try:
                _, state = await load_state(project_id)
                state.error = f"Internal error: {exc}"
                await save_state(project_id, state, run_state="failed")
            except Exception:
                pass


async def _advance(project_id: str) -> None:
    assert _router is not None
    while True:
        _, state = await load_state(project_id)
        cur = state.stage
        steps, index = steps_for(state.brief)
        idx = -1 if cur == PipelineStage.CREATED else index.get(cur, -1)
        if cur == PipelineStage.COMPLETED:
            await save_state(project_id, state, run_state="completed", awaiting=None)
            return
        step = steps[idx + 1]

        if step.gate and not (state.approvals.get(step.gate) or state.auto_approve):
            await save_state(project_id, state, run_state="awaiting_approval", awaiting=step.gate)
            publish(DomainEvent(event_type="approval.required",
                                payload={"project_id": project_id, "gate": step.gate}))
            logger.info("pipeline.awaiting_approval", project_id=project_id, gate=step.gate)
            return

        ok = await _run_step(project_id, state, step)
        if not ok:
            return


async def _run_step(project_id: str, state: PipelineState, step: Any) -> bool:
    assert _router is not None
    settings = get_settings()
    async with get_session_factory()() as s:
        job = Job(project_id=uuid.UUID(project_id), stage=step.stage.value, status="RUNNING",
                  started_at=_now())
        s.add(job)
        await s.commit()
        job_id = job.id

    last_error: Exception | None = None
    for attempt in range(1, state.max_retries + 1):
        ctx = StageContext(project_id=project_id, router=_router, state=state.model_copy(deep=True))
        try:
            logger.info("pipeline.step_start", project_id=project_id, stage=step.stage.value, attempt=attempt)
            publish(DomainEvent(event_type="stage.started", payload={
                "project_id": project_id, "stage": step.stage.value, "label": step.label, "attempt": attempt}))
            await step.handler(ctx)
            publish(DomainEvent(event_type="stage.completed", payload={
                "project_id": project_id, "stage": step.stage.value, "label": step.label}))
            new = ctx.state
            new.stage, new.error, new.failed_step, new.attempts = step.stage, None, None, 0
            await _persist_assets(project_id, ctx.new_assets)
            await save_state(project_id, new, run_state="running", awaiting=None)
            await _finish_job(job_id, "SUCCEEDED", ctx.current_provider, attempt, None)
            logger.info("pipeline.step_done", project_id=project_id, stage=step.stage.value)
            if step.stage == PipelineStage.COMPLETED:
                await save_state(project_id, new, run_state="completed", awaiting=None)
                return False
            return True
        except (ValidationError, PipelineError) as exc:  # permanent — retrying cannot help
            last_error = exc
            await _finish_job(job_id, "FAILED", ctx.current_provider, attempt, str(exc))
            break
        except Exception as exc:
            last_error = exc
            logger.warning("pipeline.step_retry", project_id=project_id, stage=step.stage.value,
                           attempt=attempt, error=str(exc))
            await _finish_job(job_id, "RETRYING" if attempt < state.max_retries else "FAILED",
                              ctx.current_provider, attempt, str(exc))
            if attempt < state.max_retries:
                await asyncio.sleep(settings.retry_backoff_seconds * 2 ** (attempt - 1))

    prev = state.model_copy(deep=True)
    prev.stage = PipelineStage.PERMANENT_FAILURE
    prev.failed_step = state.stage.value
    prev.error = f"{step.label or step.stage.value} failed: {last_error}"
    await save_state(project_id, prev, run_state="failed", awaiting=None)
    publish(DomainEvent(event_type="pipeline.failed",
                        payload={"project_id": project_id, "stage": step.stage.value,
                                 "error": str(last_error)}))
    logger.error("pipeline.failed", project_id=project_id, stage=step.stage.value, error=str(last_error))
    return False


async def _finish_job(job_id: uuid.UUID, status: str, provider: str | None, attempts: int,
                      error: str | None) -> None:
    async with get_session_factory()() as s:
        await s.execute(update(Job).where(Job.id == job_id).values(
            status=status, provider=provider, attempts=attempts, error=(error or None),
            finished_at=_now() if status != "RETRYING" else None))
        await s.commit()


async def update_story(project_id: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Human edit of the storyboard while it awaits approval (new immutable version)."""
    from core.storage import project_dir, relative_to_project, sha256_file
    from services.story.schemas import coerce_storyboard

    project, state = await load_state(project_id)
    if project.awaiting != "story":
        raise PipelineError("The storyboard can only be edited while it is awaiting approval.")
    if kind_of(state.brief or project.brief) in SOURCE_KEYS:  # an edit here would skip the dress rehearsal
        raise PipelineError("This project's storyboard comes from its document: send a corrected version (PUT /source).")
    brand = (state.brief.get("brand") or {}).get("colors") or []
    sb = coerce_storyboard(raw, duration=float(state.brief["duration_seconds"]),
                           brief_text=str(state.brief.get("brief", "")), brand_colors=brand)
    state.story = sb.model_dump()
    state.warnings = [w for w in state.warnings if not w.startswith("Director mode:")]  # the director's board is in
    ver = state.versions.get("story", 0) + 1
    state.versions["story"] = ver
    path = project_dir(project_id) / "story" / f"story_v{ver}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state.story, indent=2, ensure_ascii=False), encoding="utf-8")
    state.artifacts["story"] = relative_to_project(project_id, path)
    await _persist_assets(project_id, [{
        "asset_type": "story", "provider": "human_edit", "uri": state.artifacts["story"],
        "checksum": sha256_file(path), "version": ver, "metadata": {"edited": True}}])
    await save_state(project_id, state, run_state="awaiting_approval", awaiting="story")
    return state.story


async def select_take(project_id: str, shot_id: str, take: int) -> dict[str, Any]:
    """The reviewer's choice among a documentary shot's takes, while the takes review waits."""
    project, state = await load_state(project_id)
    if project.awaiting != "takes":
        raise PipelineError("A take can only be chosen while the takes review is waiting.")
    row = next((r for r in state.shots if r.get("id") == shot_id), None)
    if row is None or not row.get("takes"):
        raise ValidationError(f"Shot '{shot_id}' has no takes to choose from.")
    if not 0 <= take < len(row["takes"]):
        raise ValidationError(f"take must be 0..{len(row['takes']) - 1}")
    row["chosen"] = take
    await save_state(project_id, state, run_state="awaiting_approval", awaiting="takes")
    publish(DomainEvent(event_type="take.selected", payload={"project_id": project_id, "shot": shot_id, "take": take}))
    return row


SOURCE_KEYS = {"episode": "episode", "documentary": "documentary"}  # the line -> the brief key holding its document


async def replace_source(project_id: str, document: dict[str, Any]) -> None:
    """A new version of the document an episode or a Short is made from: the run starts again from its first step.

    Work already done is reused where it still fits (painted plates, recorded lines, takes and renders are kept on disk and
    found again by their contents); versions keep counting, so nothing earlier is overwritten."""
    project, state = await load_state(project_id)
    if is_running(project_id):
        raise PipelineError("Wait for the current step to finish first.")
    brief = dict(state.brief or project.brief)
    key = SOURCE_KEYS.get(kind_of(brief))
    if key is None:
        raise ValidationError("Only an episode or a documentary project is made from a document.")
    brief[key] = document
    state.brief = brief
    state.stage = PipelineStage.CREATED
    state.approvals, state.feedback, state.error, state.failed_step = {}, {}, None, None
    state.warnings = []
    async with get_session_factory()() as s:
        await s.execute(update(Project).where(Project.id == uuid.UUID(project_id)).values(brief=brief))
        await s.commit()
    await save_state(project_id, state, run_state="idle", awaiting=None)
    publish(DomainEvent(event_type="source.replaced", payload={"project_id": project_id, "kind": kind_of(brief)}))


async def select_variant(project_id: str, character_id: str, variant: int) -> None:
    project, state = await load_state(project_id)
    if project.awaiting != "characters":
        raise PipelineError("Character options can only be changed while awaiting character approval.")
    ch = next((c for c in state.characters if c["id"] == character_id), None)
    if ch is None:
        raise ValidationError(f"Unknown character '{character_id}'")
    if not 0 <= variant < len(ch["variants"]):
        raise ValidationError(f"variant must be 0..{len(ch['variants']) - 1}")
    state.selected_variants[character_id] = variant
    ch["selected"] = variant
    await save_state(project_id, state, run_state="awaiting_approval", awaiting="characters")
