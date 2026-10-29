"""The previs scene document, validated before Godot starts (bounded: it comes from a pipeline that an LLM drives).

Only what the player reads is checked, and everything is bounded, so a malformed or hostile document is an
``INVALID_INPUT`` in milliseconds instead of a crashed engine. Text fields are drawn as labels, never evaluated.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.previs.compile import MAX_FRAMES, SCHEMA, pack_header_check
from services.previs.rigparts import ROLES

Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Slug = Annotated[str, StringConstraints(max_length=64)]
Short = Annotated[str, StringConstraints(max_length=200)]
Size = Annotated[float, Field(ge=0, le=200)]
Coord = Annotated[float, Field(ge=-1000, le=1000)]


class Part(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Slug
    shape: Literal["box", "sphere", "capsule"]
    size: list[Size] = Field(min_length=1, max_length=3)
    role: Literal[*ROLES]  # type: ignore[valid-type]


class Char(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Slug
    name: Short = ""
    colors: dict[Literal[*ROLES], Hex]  # type: ignore[valid-type]


class Prop(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Slug
    center: list[Coord] = Field(min_length=3, max_length=3)
    size: list[Size] = Field(min_length=3, max_length=3)
    flagged: bool = False


class Caption(BaseModel):
    model_config = ConfigDict(extra="ignore")
    f0: int = Field(ge=0, le=MAX_FRAMES)
    f1: int = Field(ge=0, le=MAX_FRAMES)
    speaker: Short = ""
    text: Short = ""


class Shot(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Slug
    frame0: int = Field(ge=0, le=MAX_FRAMES)
    frames: int = Field(ge=1, le=MAX_FRAMES)
    float0: int = Field(ge=0)
    sky: Hex
    floor: Hex
    prop_color: Hex
    light: float = Field(ge=0, le=4)
    chars: list[Char] = Field(max_length=8)
    props: list[Prop] = Field(default_factory=list, max_length=400)
    dialogue: list[Caption] = Field(default_factory=list, max_length=100)
    flags: list[Caption] = Field(default_factory=list, max_length=200)


class PrevisDoc(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_: Literal[SCHEMA] = Field(alias="schema")  # type: ignore[valid-type]
    fps: int = Field(ge=4, le=60)
    width: int = Field(ge=64, le=3840)
    height: int = Field(ge=64, le=2160)
    frames: int = Field(ge=1, le=MAX_FRAMES)
    duration: float = Field(gt=0)
    floats_per_camera: Literal[7]
    floats_per_char: int = Field(ge=7, le=7 * 64)
    parts: list[Part] = Field(min_length=1, max_length=64)
    shots: list[Shot] = Field(min_length=1, max_length=400)


def check_tracks(doc: PrevisDoc, raw: dict, size_bytes: int) -> str | None:
    """None if the binary is exactly what the document describes, else why not."""
    if doc.floats_per_char != 7 * len(doc.parts):
        return "floats_per_char does not match the number of parts"
    expected = pack_header_check(raw)
    if size_bytes != 4 * expected:
        return f"tracks.bin holds {size_bytes // 4} floats, previs.json describes {expected}"
    if sum(s.frames for s in doc.shots) != doc.frames:
        return "shot frame counts do not add up to the document's frames"
    return None
