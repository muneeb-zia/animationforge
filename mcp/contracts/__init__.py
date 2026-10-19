"""AnimationForge MCP — capability contract schemas.

These Pydantic v2 models define the input/output contracts for every
registered capability.  MCP providers implement one or more of these
capabilities.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# ── Character ────────────────────────────────────────────


class CharacterConstraints(BaseModel):
    age: str | None = None
    gender: str | None = None
    outfit: str | None = None
    color_palette: list[str] = Field(default_factory=list)


class CharacterGenerateInput(BaseModel):
    description: str
    style: str = "default"
    reference_image: str | None = None
    constraints: CharacterConstraints = Field(default_factory=CharacterConstraints)


class CharacterGenerateOutput(BaseModel):
    asset_id: str
    images: list[str] = Field(default_factory=list)
    model_3d: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Scene ────────────────────────────────────────────────


class CameraSetup(BaseModel):
    position: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    target: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    lens_mm: float = 35.0


class SceneBuildInput(BaseModel):
    description: str
    environment: str = "indoor"
    time_of_day: str = "day"
    props: list[str] = Field(default_factory=list)
    camera: CameraSetup = Field(default_factory=CameraSetup)


class SceneBuildOutput(BaseModel):
    scene_id: str
    blend_file: str | None = None
    preview: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Motion ───────────────────────────────────────────────


class MotionGenerateInput(BaseModel):
    character_id: str
    action: str
    duration_seconds: float = 2.5
    style: str = "default"


class MotionGenerateOutput(BaseModel):
    motion_id: str
    bvh: str | None = None
    fbx: str | None = None
    keyframes: dict[str, Any] | None = None


# ── Image ────────────────────────────────────────────────


class ImageGenerateInput(BaseModel):
    prompt: str
    width: int = 512
    height: int = 512
    style: str = "default"


class ImageGenerateOutput(BaseModel):
    image_uri: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Render ───────────────────────────────────────────────


class RenderFrameInput(BaseModel):
    scene_id: str
    frame: int = 1
    resolution: tuple[int, int] = (1280, 720)
    engine: str = "EEVEE"


class RenderFrameOutput(BaseModel):
    image_uri: str
    render_time_ms: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Asset export ─────────────────────────────────────────


class AssetExportInput(BaseModel):
    scene_id: str
    format: str = "GLB"


class AssetExportOutput(BaseModel):
    asset_uri: str
    format: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Generic invoke envelope ──────────────────────────────


class InvokeRequest(BaseModel):
    capability: str
    payload: dict[str, Any]


class InvokeResponse(BaseModel):
    success: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
