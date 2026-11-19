"""AnimationForge Orchestrator — pipeline state definitions.

Maps directly to the state machine in section 9 of the build spec.  The whole
state is JSON-serialisable and persisted on the project row, which is what makes
every run resumable after a crash, restart or human approval pause.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class PipelineStage(str, Enum):  # noqa: UP042  (job state stores str() of a stage: StrEnum would change it)
    """All possible stages of the animation pipeline."""

    CREATED = "CREATED"
    BRIEF_VALIDATED = "BRIEF_VALIDATED"
    STORY_DRAFTED = "STORY_DRAFTED"
    STORY_APPROVED = "STORY_APPROVED"
    CHARACTERS_GENERATED = "CHARACTERS_GENERATED"
    CHARACTERS_APPROVED = "CHARACTERS_APPROVED"
    SCENES_GENERATED = "SCENES_GENERATED"
    SCENES_APPROVED = "SCENES_APPROVED"
    SHOTS_PLANNED = "SHOTS_PLANNED"
    PREVIEWS_RENDERED = "PREVIEWS_RENDERED"
    FINAL_RENDERING = "FINAL_RENDERING"
    AUDIO_MIXED = "AUDIO_MIXED"
    EXPORTED = "EXPORTED"
    COMPLETED = "COMPLETED"

    # Failure paths
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    PERMANENT_FAILURE = "PERMANENT_FAILURE"
    PROVIDER_DEGRADED = "PROVIDER_DEGRADED"


class PipelineState(BaseModel):
    """Snapshot of the orchestrator state at a given point."""

    project_id: str
    stage: PipelineStage = PipelineStage.CREATED
    quality: str = "preview"
    resolution: str = "1280x720"
    auto_approve: bool = False
    attempts: int = 0
    max_retries: int = 3
    error: str | None = None
    failed_step: str | None = None

    # Human-in-the-loop
    approvals: dict[str, bool] = Field(default_factory=dict)
    feedback: dict[str, str] = Field(default_factory=dict)
    selected_variants: dict[str, int] = Field(default_factory=dict)

    # Immutable versioning: each (re)generation of a stage bumps its counter
    versions: dict[str, int] = Field(default_factory=dict)
    providers_used: dict[str, str] = Field(default_factory=dict)
    # capability -> {"model": tag, "license": LicenseInfo dict}; feeds LICENSES.json
    models_used: dict[str, dict[str, Any]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

    # Accumulated outputs from each stage
    brief: dict[str, Any] = Field(default_factory=dict)
    story: dict[str, Any] = Field(default_factory=dict)
    characters: list[dict[str, Any]] = Field(default_factory=list)
    scenes: list[dict[str, Any]] = Field(default_factory=list)
    shots: list[dict[str, Any]] = Field(default_factory=list)
    audio: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    final_output: dict[str, Any] = Field(default_factory=dict)
    # Which renderer produced the film and why ({"engine": "3d" | "2d" | "2d-fallback", "reason", ...})
    render: dict[str, Any] = Field(default_factory=dict)
    motion: dict[str, Any] = Field(default_factory=dict)  # Phase 4: per-shot motion plan + foot QC
    previs: dict[str, Any] = Field(default_factory=dict)  # Phase 5: the animatic's engine, speed, overlap report
