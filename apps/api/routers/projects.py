"""AnimationForge API — project endpoints.

POST   /api/v1/projects                               create project
GET    /api/v1/projects                               list projects
POST   /api/v1/projects/{id}/generate                 start generation
GET    /api/v1/projects/{id}/status                   full status + artifacts
PUT    /api/v1/projects/{id}/storyboard               edit storyboard (at the story gate)
POST   /api/v1/projects/{id}/artifacts/{gate}/approve approve story|characters|scenes|preview
POST   /api/v1/projects/{id}/artifacts/{gate}/reject  reject + regenerate with feedback
POST   /api/v1/projects/{id}/characters/{cid}/select  choose a concept variant
POST   /api/v1/projects/{id}/takes/{shot}/select      choose a documentary shot's take (at the takes gate)
PUT    /api/v1/projects/{id}/source                   a new version of an episode's or a Short's document
POST   /api/v1/projects/{id}/resume                   retry after failure / restart
GET    /api/v1/projects/{id}/export                   download final MP4
GET    /api/v1/projects/{id}/files/{path}             serve a project artifact
DELETE /api/v1/projects/{id}                          delete project and files
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.schemas import (
    GenerateRequest,
    GenerateResponse,
    JobStatusResponse,
    JobSummary,
    ProjectCreate,
    ProjectResponse,
    RegenerateRequest,
    TakeSelect,
    VariantSelect,
)
from core.database import get_db
from core.errors import AnimationForgeError, ValidationError
from core.events import DomainEvent, publish
from core.logging import get_logger
from core.models import Asset, Job, Project
from core.security import require_api_key
from core.storage import delete_project_files, project_dir, resolve_project_file
from services.orchestrator import runner
from services.orchestrator.lines import steps_for
from services.orchestrator.states import PipelineStage, PipelineState
from services.vehicle.brief import looks_like_vehicle_brief

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"], dependencies=[Depends(require_api_key)])

RENDER_STAGES = {PipelineStage.PREVIEWS_RENDERED, PipelineStage.FINAL_RENDERING}


async def _get_project(db: AsyncSession, project_id: uuid.UUID) -> Project:
    project = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _domain_error(exc: AnimationForgeError) -> HTTPException:
    code = 422 if isinstance(exc, ValidationError) else 409
    return HTTPException(status_code=code, detail=str(exc))


# ── create / list / delete ───────────────────────────────


@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(body: ProjectCreate, db: AsyncSession = Depends(get_db)) -> Project:
    brief: dict[str, Any] = {
        "project_name": body.name, "brief": body.brief, "format": body.format,
        "duration_seconds": body.duration_seconds, "style": body.style, "audience": body.audience,
        "brand": body.brand.model_dump(), "voice": body.voice, "music": body.music,
        "kind": body.kind if body.kind != "auto" else (
            "vehicle" if looks_like_vehicle_brief(body.brief) else "story"),
    }
    if brief["kind"] == "vehicle":
        brief["vehicle"] = body.vehicle.model_dump(exclude_none=True) if body.vehicle else {}
    elif brief["kind"] == "episode":  # the first step reads the length, title and look from the episode itself
        brief.update({"episode": body.episode, "force": body.force, "format": "9:16"})
    elif brief["kind"] == "documentary":
        brief.update({"documentary": body.documentary, "format": "9:16"})
    project = Project(name=body.name, brief=brief, status="CREATED", run_state="idle", state={})
    db.add(project)
    # Commit before answering: the session dependency commits only after the handler returns, and a client that
    # calls /generate the moment it has the id raced it under load (404 "Project not found" in a real run).
    await db.commit()
    await db.refresh(project)
    publish(DomainEvent(event_type="project.created",
                        payload={"project_id": str(project.id), "name": project.name}))
    return project


@router.get("", response_model=list[ProjectResponse])
async def list_projects(db: AsyncSession = Depends(get_db)) -> list[Project]:
    res = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(100))
    return list(res.scalars().all())


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    project = await _get_project(db, project_id)
    if runner.is_running(str(project_id)):
        raise HTTPException(status_code=409, detail="Project is generating; wait for it to pause.")
    await db.execute(delete(Job).where(Job.project_id == project_id))
    await db.execute(delete(Asset).where(Asset.project_id == project_id))
    await db.delete(project)
    await db.flush()
    delete_project_files(str(project_id))


# ── generation control ───────────────────────────────────


@router.post("/{project_id}/generate", response_model=GenerateResponse)
async def start_generation(project_id: uuid.UUID, body: GenerateRequest,
                           db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    await _get_project(db, project_id)
    await db.commit()  # release the row before the runner opens its own session
    try:
        await runner.start(str(project_id), quality=body.quality, resolution=body.resolution,
                           auto_approve=body.auto_approve)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    publish(DomainEvent(event_type="generation.started", payload={
        "project_id": str(project_id), "quality": body.quality, "auto_approve": body.auto_approve}))
    return GenerateResponse(project_id=project_id, status="running",
                            message="Generation started.")


@router.post("/{project_id}/artifacts/{gate}/approve", response_model=GenerateResponse)
async def approve_artifact(project_id: uuid.UUID, gate: str, db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    await _get_project(db, project_id)
    await db.commit()
    try:
        await runner.approve(str(project_id), gate)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    return GenerateResponse(project_id=project_id, status="running", message=f"'{gate}' approved.")


@router.post("/{project_id}/artifacts/{gate}/reject", response_model=GenerateResponse)
async def reject_artifact(project_id: uuid.UUID, gate: str, body: RegenerateRequest,
                          db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    project = await _get_project(db, project_id)
    if project.awaiting != gate:
        raise HTTPException(status_code=409, detail=f"Project is not waiting on '{gate}'.")
    await db.commit()
    try:
        await runner.regenerate(str(project_id), gate, body.feedback)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    return GenerateResponse(project_id=project_id, status="running", message=f"Regenerating '{gate}'.")


@router.post("/{project_id}/resume", response_model=GenerateResponse)
async def resume_generation(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    await _get_project(db, project_id)
    await db.commit()
    try:
        await runner.resume(str(project_id))
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    return GenerateResponse(project_id=project_id, status="running", message="Resumed.")


@router.put("/{project_id}/storyboard")
async def edit_storyboard(project_id: uuid.UUID, body: dict[str, Any],
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    await _get_project(db, project_id)
    await db.commit()
    try:
        return await runner.update_story(str(project_id), body)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc


@router.post("/{project_id}/characters/{character_id}/select", response_model=GenerateResponse)
async def select_character_variant(project_id: uuid.UUID, character_id: str, body: VariantSelect,
                                   db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    await _get_project(db, project_id)
    await db.commit()
    try:
        await runner.select_variant(str(project_id), character_id, body.variant)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    return GenerateResponse(project_id=project_id, status="awaiting_approval", message="Option selected.")


@router.post("/{project_id}/takes/{shot_id}/select")
async def select_take(project_id: uuid.UUID, shot_id: str, body: TakeSelect,
                      db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    await _get_project(db, project_id)
    await db.commit()
    try:
        return await runner.select_take(str(project_id), shot_id, body.take)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc


@router.put("/{project_id}/source", response_model=GenerateResponse)
async def replace_source(project_id: uuid.UUID, body: dict[str, Any],
                         db: AsyncSession = Depends(get_db)) -> GenerateResponse:
    """A new version of the episode or Short this project is made from. The run starts again; press generate."""
    import json as _json

    from apps.api.schemas import MAX_DOCUMENT_BYTES

    await _get_project(db, project_id)
    await db.commit()
    if len(_json.dumps(body)) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail=f"The document is larger than {MAX_DOCUMENT_BYTES // 1000} kB.")
    try:
        await runner.replace_source(str(project_id), body)
    except AnimationForgeError as exc:
        raise _domain_error(exc) from exc
    return GenerateResponse(project_id=project_id, status="idle", message="Document replaced. Start generation to make it.")


# ── status ───────────────────────────────────────────────


def _progress(project: Project, state: PipelineState) -> tuple[float, str]:
    steps, index = steps_for(project.brief)
    n = len(steps)
    if project.run_state == "completed" or state.stage == PipelineStage.COMPLETED:
        return 1.0, "Done"
    idx = -1 if state.stage == PipelineStage.CREATED else index.get(state.stage, -1)
    nxt = steps[min(idx + 1, n - 1)]
    frac = 0.0
    if project.run_state == "running" and nxt.stage in RENDER_STAGES:
        try:
            frac = float(json.loads((project_dir(str(project.id)) / "progress.json").read_text())["progress"])
        except (OSError, ValueError, KeyError):
            frac = 0.0
    label = nxt.label
    if project.run_state == "awaiting_approval":
        label = f"Waiting for your approval: {project.awaiting}"
    elif project.run_state == "failed":
        label = "Failed"
    elif project.run_state == "interrupted":
        label = "Interrupted — press Resume"
    return round(min((idx + 1 + frac) / n, 0.999), 4), label


@router.get("/{project_id}/status", response_model=JobStatusResponse)
async def get_project_status(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> JobStatusResponse:
    project = await _get_project(db, project_id)
    jobs = (await db.execute(select(Job).where(Job.project_id == project_id)
                             .order_by(Job.started_at))).scalars().all()
    state = PipelineState.model_validate(project.state) if project.state else PipelineState(
        project_id=str(project_id))
    progress, label = _progress(project, state)
    return JobStatusResponse(
        project_id=project.id, project_name=project.name, project_status=project.status,
        run_state=project.run_state, awaiting=project.awaiting, step_label=label, progress=progress,
        error=state.error, warnings=state.warnings, brief=project.brief, story=state.story,
        characters=state.characters, scenes=state.scenes, shots=state.shots,
        artifacts=state.artifacts, final_output=state.final_output, audio={
            k: v for k, v in state.audio.items() if k in ("engine", "voice", "music")},
        motion=state.motion, previs=state.previs, jobs=[JobSummary.model_validate(j) for j in jobs],
    )


# ── files & export ───────────────────────────────────────


@router.get("/{project_id}/files/{path:path}")
async def get_file(project_id: uuid.UUID, path: str) -> FileResponse:
    try:
        target = resolve_project_file(str(project_id), path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Forbidden") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)


@router.get("/{project_id}/export")
async def export_video(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> FileResponse:
    project = await _get_project(db, project_id)
    state = PipelineState.model_validate(project.state) if project.state else None
    video = (state.final_output.get("video") if state else None)
    if not video:
        raise HTTPException(status_code=409, detail="The final video is not ready yet.")
    target: Path = resolve_project_file(str(project_id), video)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Final video file is missing")
    return FileResponse(target, media_type="video/mp4", filename=target.name)
