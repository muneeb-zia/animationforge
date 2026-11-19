"""AnimationForge API — Pydantic v2 request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

# ── Projects ─────────────────────────────────────────────


class Brand(BaseModel):
    colors: list[str] = Field(default_factory=list, max_length=4)
    tone: str | None = Field(default=None, max_length=80)
    logo_url: str | None = None


class VehicleOptions(BaseModel):
    """Optional overrides for a vehicle shot; anything left out is read from the brief's words."""

    model_config = {"extra": "forbid"}

    body: Literal["hatchback", "coupe", "sedan", "suv"] | None = None
    car_model: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)  # under assets_library/cars/
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    time_of_day: Literal["morning", "day", "evening", "night"] | None = None
    location: Literal["mountain", "touge", "city", "desert", "snow", "coast"] | None = None
    mode: Literal["cruise", "drift", "race"] | None = None
    camera: Literal["cinematic", "touge", "road_level", "roadside", "chase", "side_track", "rear_low", "front_low", "aerial"] | None = None
    corners: int | None = Field(default=None, ge=0, le=6)
    hairpin: bool | None = None
    drift_angle_deg: float | None = Field(default=None, ge=10, le=55)
    spoiler: bool | None = None
    slowmo: bool | None = None
    physics: bool | None = None
    duel: bool | None = None
    rival_model: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)
    seed: int | None = Field(default=None, ge=0, le=999_999)


MAX_DOCUMENT_BYTES = 512_000  # an episode or a Short's document; the longest real one is about 20 kB


def _document_size(doc: dict[str, Any] | None, what: str) -> None:
    import json

    if doc is not None and len(json.dumps(doc)) > MAX_DOCUMENT_BYTES:
        raise ValueError(f"the {what} document is larger than {MAX_DOCUMENT_BYTES // 1000} kB")


class ProjectCreate(BaseModel):
    """POST /api/v1/projects request body (section 6, stage 1).

    A story or vehicle film is made from ``brief``. An ``episode`` (a series episode, config/series/episodes/*.json) or a
    ``documentary`` Short (config/faceless/*.json) is made from its document, and ``brief`` may be left empty."""

    name: str = Field(..., min_length=1, max_length=120)
    brief: str = Field(default="", max_length=4000)
    format: Literal["16:9", "9:16", "1:1"] = "16:9"
    duration_seconds: float = Field(default=15, ge=5, le=600)
    style: str | None = Field(default=None, max_length=200)
    audience: str | None = Field(default=None, max_length=200)
    brand: Brand = Field(default_factory=Brand)
    voice: bool = True
    music: bool = True
    # "auto" picks the line from what was sent: a document's own line, a vehicle shot when the brief is about a car (and has
    # no characters), else a story film
    kind: Literal["auto", "story", "vehicle", "episode", "documentary"] = "auto"
    vehicle: VehicleOptions | None = None
    episode: dict[str, Any] | None = None
    documentary: dict[str, Any] | None = None
    force: bool = False  # episode: render even though the dress rehearsal found a body passing through a body

    @model_validator(mode="after")
    def _the_document_fits_the_kind(self) -> ProjectCreate:
        _document_size(self.episode, "episode")
        _document_size(self.documentary, "documentary")
        if self.episode is not None and self.documentary is not None:
            raise ValueError("send an episode or a documentary document, not both")
        if self.kind == "auto" and self.episode is not None:
            self.kind = "episode"
        elif self.kind == "auto" and self.documentary is not None:
            self.kind = "documentary"
        if self.kind == "episode" and not self.episode:
            raise ValueError("an episode project needs the episode document in 'episode'")
        if self.kind == "documentary" and not self.documentary:
            raise ValueError("a documentary project needs the Short's document in 'documentary'")
        if self.kind not in ("episode", "documentary") and not self.brief.strip():
            raise ValueError("brief is required: describe the animation in a sentence or two")
        return self


class ProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    brief: dict[str, Any]
    status: str
    run_state: str = "idle"
    awaiting: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Generation ───────────────────────────────────────────


class GenerateRequest(BaseModel):
    quality: Literal["preview", "final"] = "final"
    resolution: str = Field(default="1280x720", pattern=r"^\d{3,4}x\d{3,4}$")
    auto_approve: bool = False


class GenerateResponse(BaseModel):
    project_id: uuid.UUID
    status: str
    message: str


class RegenerateRequest(BaseModel):
    feedback: str = Field(default="", max_length=1000)


class VariantSelect(BaseModel):
    variant: int = Field(ge=0, le=2)


class TakeSelect(BaseModel):
    """The take a documentary shot uses, by its place in the shot's ``takes`` (0 = the first)."""

    take: int = Field(ge=0, le=99)


# ── Status ───────────────────────────────────────────────


class JobSummary(BaseModel):
    id: uuid.UUID
    stage: str
    status: str
    provider: str | None = None
    attempts: int = 0
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None

    model_config = {"from_attributes": True}


class JobStatusResponse(BaseModel):
    project_id: uuid.UUID
    project_name: str
    project_status: str
    run_state: str
    awaiting: str | None = None
    step_label: str = ""
    progress: float = 0.0
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)
    brief: dict[str, Any] = Field(default_factory=dict)
    story: dict[str, Any] = Field(default_factory=dict)
    characters: list[dict[str, Any]] = Field(default_factory=list)
    scenes: list[dict[str, Any]] = Field(default_factory=list)
    shots: list[dict[str, Any]] = Field(default_factory=list)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    final_output: dict[str, Any] = Field(default_factory=dict)
    audio: dict[str, Any] = Field(default_factory=dict)
    motion: dict[str, Any] = Field(default_factory=dict)  # per-shot motion plan + foot-sliding QC
    previs: dict[str, Any] = Field(default_factory=dict)  # the preview animatic: engine, speed, overlap report
    jobs: list[JobSummary] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    redis: str
    minio: str
    providers: dict[str, Any] = Field(default_factory=dict)
