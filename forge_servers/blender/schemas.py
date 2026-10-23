"""Typed tool inputs for forge-blender. Everything a shot needs is validated *before* Blender starts.

Bounds are deliberate (a shot spec arrives from an LLM-shaped pipeline): at most 8 characters and 40 lines
per shot, 120 s per shot, 32 camera keys. Identity dicts allow extra keys (the 2D renderer's identity has
more fields than the 3D builder reads); everything else is strict.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)]
Target = Annotated[str, StringConstraints(pattern=r"^([a-z0-9][a-z0-9_\-]*\.(head|body|feet)|set\.center|camera)$")]
Vec3 = tuple[float, float, float]
Style = Literal["pixar_like", "toon", "clay"]
Action = Literal["idle", "walk_in", "wave", "jump", "talk", "celebrate", "think"]
Emotion = Literal["neutral", "happy", "sad", "surprised", "excited", "angry", "afraid", "thinking"]
Shape = Literal["A", "B", "C", "D", "E", "F", "G", "H", "X"]


class Identity(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    name: str = ""
    kind: Literal["human", "robot", "creature"] = "human"
    primary: HexColor
    secondary: HexColor
    accent: HexColor
    skin: HexColor = "#F5CBA7"
    hair: HexColor = "#2B1B12"
    hair_style: int = Field(0, ge=0, le=16)
    accessories: list[Annotated[str, StringConstraints(max_length=40)]] = Field(default_factory=list, max_length=12)
    seed: int = 0


class EnvironmentSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    name: str = ""
    template: str = "generic"
    environment: str | None = None  # storyboard scenes call the template "environment"
    time_of_day: Literal["morning", "day", "evening", "night"] = "day"
    props: list[Annotated[str, StringConstraints(max_length=60)]] = Field(default_factory=list, max_length=12)
    accent: HexColor = "#FFD166"

    def runtime(self) -> dict:
        return {"id": self.id, "template": self.environment or self.template, "time_of_day": self.time_of_day,
                "props": self.props, "accent": self.accent}


class CameraKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=0)
    pos: Vec3
    look_at: Target


class CameraSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lens_mm: float = Field(35.0, ge=10, le=200)
    rig: Literal["dolly", "orbit", "static", "handheld", "crane"] = "static"
    keys: list[CameraKey] = Field(min_length=1, max_length=32)
    dof: dict | None = None


class ActorSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character: Slug
    mark: Vec3 = (0.0, 0.0, 0.0)
    facing: str = "camera"
    action: Action = "idle"
    emotion: Emotion = "neutral"
    gaze: Target | None = "camera"


class LineSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character: Slug
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str = Field("", max_length=600)
    mouth: list[tuple[float, Shape]] | None = Field(None, max_length=6000)

    @model_validator(mode="after")
    def _ordered(self) -> LineSpec:
        if self.end < self.start:
            raise ValueError("line end must be >= start")
        return self


class ShotSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Slug
    duration_s: float = Field(gt=0, le=120)
    style: Style = "pixar_like"
    environment: EnvironmentSpec
    characters: dict[Slug, Identity] = Field(max_length=8)
    camera: CameraSpec
    actors: list[ActorSpec] = Field(default_factory=list, max_length=8)
    dialogue: list[LineSpec] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def _references(self) -> ShotSpec:
        for who in [a.character for a in self.actors] + [d.character for d in self.dialogue]:
            if who not in self.characters:
                raise ValueError(f"shot '{self.id}' references unknown character '{who}'")
        for a in self.actors:
            if a.facing != "camera" and a.facing not in self.characters:
                raise ValueError(f"actor '{a.character}' faces unknown character '{a.facing}'")
        return self

    def runtime(self) -> dict:
        doc = self.model_dump(mode="json")
        doc["environment"] = self.environment.runtime()
        return doc
