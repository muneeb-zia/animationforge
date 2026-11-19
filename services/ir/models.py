"""AnimationIR — the single source of truth every engine compiles from (architecture §7).

Design notes
* Strict: ``extra="forbid"`` everywhere, so a misspelt field in an LLM- or user-authored patch is an
  error instead of silently ignored data.
* All times *inside a shot* (camera keys, dialogue ``t``, track ``t``) are relative to the shot start.
  Only ``Shot.start_s`` places the shot on the film timeline, and the render cache key deliberately
  ignores it (see ``hashing.shot_hash``).
* References are URIs (``asset://``, ``motion://``, ``s3://``) resolved by the gateway. Props and
  accessories may carry an unresolved semantic ``tag`` until ``forge-assets`` maps it to an asset.
* ``look_at`` / ``gaze.target`` grammar: ``<character>.<head|body|feet>`` or ``set.center``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)]
Uri = Annotated[str, StringConstraints(pattern=r"^(asset|motion|s3)://\S+$")]
MotionUri = Annotated[str, StringConstraints(pattern=r"^motion://\S+$")]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Target = Annotated[str, StringConstraints(
    pattern=r"^([a-z0-9][a-z0-9_\-]*\.(head|body|feet)|set\.(center|high)|at:-?[\d.]+,-?[\d.]+,-?[\d.]+)$")]
Transition = Annotated[str, StringConstraints(pattern=r"^(cut|(dissolve|fade|wipe):\d+(\.\d+)?)$")]
Vec3 = tuple[float, float, float]

StylePreset = Literal["pixar_like", "toon", "clay", "storybook2d", "vinyl_toy"]
Emotion = Literal["neutral", "happy", "sad", "surprised", "excited", "angry", "afraid", "thinking"]


class IRModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ── project ─────────────────────────────────────────────


class Brand(IRModel):
    colors: list[HexColor] = Field(default_factory=list)
    logo_asset: Uri | None = None


class Project(IRModel):
    id: str
    title: str
    format: Literal["16:9", "9:16", "1:1"] = "16:9"
    fps: int = Field(24, gt=0, le=120)
    resolution: tuple[int, int] = (1280, 720)
    style_preset: StylePreset = "pixar_like"
    duration_target_s: float = Field(gt=0)
    brand: Brand = Field(default_factory=Brand)

    @field_validator("resolution")
    @classmethod
    def _positive(cls, v: tuple[int, int]) -> tuple[int, int]:
        if min(v) <= 0:
            raise ValueError("resolution must be positive")
        return v


# ── characters ──────────────────────────────────────────


class Material(IRModel):
    base_color: HexColor
    roughness: float = Field(0.5, ge=0, le=1)
    metallic: float = Field(0.0, ge=0, le=1)


class Customisation(IRModel):
    proportions: dict[str, float] = Field(default_factory=dict)
    materials: dict[str, Material] = Field(default_factory=dict)
    accessories: list[Uri] = Field(default_factory=list)
    accessory_tags: list[str] = Field(default_factory=list)  # unresolved names until forge-assets maps them
    face_rig: Literal["shapekeys", "texture_swap"] = "shapekeys"


class Voice(IRModel):
    provider_voice: str
    pitch: float = 0.0
    speed: float = Field(1.0, gt=0)


class IdentityLock(IRModel):
    reference_renders: list[Uri] = Field(default_factory=list)
    hash: str = ""


class Character(IRModel):
    id: Slug
    name: str
    role: str = ""
    archetype: Literal["robot", "human", "creature", "animal", "custom"] = "custom"
    base_asset: Uri | None = None
    customisation: Customisation = Field(default_factory=Customisation)
    voice: Voice | None = None
    identity_lock: IdentityLock | None = None


# ── environments ────────────────────────────────────────


class Transform(IRModel):
    loc: Vec3 = (0.0, 0.0, 0.0)
    rot: Vec3 = (0.0, 0.0, 0.0)
    scale: float = Field(1.0, gt=0)


class Prop(IRModel):
    asset: Uri | None = None
    tag: str | None = None
    transform: Transform = Field(default_factory=Transform)

    @model_validator(mode="after")
    def _asset_or_tag(self) -> Prop:
        if not self.asset and not self.tag:
            raise ValueError("a prop needs an 'asset' URI or a semantic 'tag'")
        return self


class Environment(IRModel):
    id: Slug
    template: str
    time_of_day: Literal["morning", "day", "evening", "night"] = "day"
    hdri: Uri | None = None
    lighting_preset: str = "neutral_day"
    props: list[Prop] = Field(default_factory=list)
    set_bounds: tuple[Vec3, Vec3] | None = None
    set: dict[str, Any] | None = None  # a composed set, all in data (forge_blender_runtime.compose)


# ── audio ───────────────────────────────────────────────


class MusicCue(IRModel):
    start_s: float = Field(ge=0)
    mood: str
    tempo: int = Field(110, gt=0)
    stem: Uri | None = None


class Sfx(IRModel):
    t_s: float = Field(ge=0)
    asset: Uri
    gain_db: float = 0.0


class Audio(IRModel):
    music_cues: list[MusicCue] = Field(default_factory=list)
    sfx: list[Sfx] = Field(default_factory=list)


# ── shots ───────────────────────────────────────────────


class CameraKey(IRModel):
    t: float = Field(ge=0)
    pos: Vec3
    look_at: Target
    lens_mm: float | None = Field(None, gt=0)  # a cut to another lens (Shorts); None = the camera's lens
    frame: list[Slug] | None = None            # who this key must fit; None = the camera's frame
    free: bool | None = None                   # a planned move: never re-fitted to the actors


class DepthOfField(IRModel):
    focus: Target
    fstop: float = Field(2.8, gt=0)


class Camera(IRModel):
    lens_mm: float = Field(35.0, gt=0)
    rig: Literal["dolly", "orbit", "static", "handheld", "crane"] = "static"
    keys: list[CameraKey] = Field(min_length=1)
    dof: DepthOfField | None = None
    frame: list[Slug] | None = None  # who must stay in the picture (a close-up: its subject); None = every actor
    cuts: list[dict[str, Any]] | None = None  # Shorts: the camera set-ups covering this shot (QC, sound cues)


class ClipTrack(IRModel):
    type: Literal["clip"] = "clip"
    clip: MotionUri
    t: float = Field(0.0, ge=0)
    blend: float = Field(0.0, ge=0)


class GazeTrack(IRModel):
    type: Literal["gaze"] = "gaze"
    target: Target
    t: float = Field(0.0, ge=0)


class EmotionTrack(IRModel):
    type: Literal["emotion"] = "emotion"
    value: Emotion
    t: float = Field(0.0, ge=0)
    intensity: float = Field(1.0, ge=0, le=1)


class PropTrack(IRModel):
    """Business with a story object: what the actor does with it in this shot (``services.story.business``)."""

    type: Literal["prop"] = "prop"
    object: str = Field(min_length=1, max_length=60)
    do: Literal["grab", "give", "drop", "place", "throw", "use", "hold"]
    to: Slug | None = None      # give: who receives it
    holding: bool = False       # the actor holds it as the shot starts
    t: float = Field(0.0, ge=0)


class ActingTrack(IRModel):
    """Cartoon key poses authored for this shot (``forge_blender_runtime.acting``)."""

    type: Literal["acting"] = "acting"
    beats: list[dict[str, Any]] = Field(default_factory=list)


Track = Annotated[ClipTrack | GazeTrack | EmotionTrack | PropTrack | ActingTrack, Field(discriminator="type")]


class Actor(IRModel):
    character: Slug
    mark: Vec3 = (0.0, 0.0, 0.0)
    facing: str = "camera"  # "camera" or a character id
    start: Vec3 | None = None  # blocking: walks from here onto the mark during the shot
    tracks: list[Track] = Field(default_factory=list)


class DialogueLine(IRModel):
    character: Slug
    text: str
    t: float = Field(0.0, ge=0)
    audio: Uri | None = None
    visemes: Uri | None = None


class Transitions(IRModel):
    in_: Transition = Field("cut", alias="in")
    out: Transition = "cut"


RenderPass = Literal["beauty", "depth", "normal", "lineart"]


def _default_passes() -> list[RenderPass]:
    return ["beauty"]


class RenderSpec(IRModel):
    engine: Literal["eevee", "cycles", "workbench", "procedural2d"] = "eevee"
    samples: int = Field(64, gt=0)
    passes: list[RenderPass] = Field(default_factory=_default_passes)


class Shot(IRModel):
    id: Slug
    environment: Slug
    start_s: float = Field(ge=0)
    duration_s: float = Field(gt=0)
    beat: str = ""
    caption: str = ""
    camera: Camera
    actors: list[Actor] = Field(default_factory=list)
    dialogue: list[DialogueLine] = Field(default_factory=list)
    transitions: Transitions = Field(default_factory=Transitions)
    render: RenderSpec = Field(default_factory=RenderSpec)
    gags: list[dict[str, Any]] = Field(default_factory=list)  # props that change during a gag (gagplan)
    weather: str = ""


# ── root ────────────────────────────────────────────────


class AnimationIR(IRModel):
    ir_version: Literal["2.0"] = "2.0"
    project: Project
    characters: list[Character]
    environments: list[Environment]
    audio: Audio = Field(default_factory=Audio)
    shots: list[Shot]

    @model_validator(mode="after")
    def _references_resolve(self) -> AnimationIR:
        for label, items in (("character", self.characters), ("environment", self.environments),
                             ("shot", self.shots)):
            ids = [i.id for i in items]
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            if dupes:
                raise ValueError(f"duplicate {label} id(s): {', '.join(dupes)}")
        chars = {c.id for c in self.characters}
        envs = {e.id for e in self.environments}
        for s in self.shots:
            if s.environment not in envs:
                raise ValueError(f"shot '{s.id}' uses unknown environment '{s.environment}'")
            for who in [a.character for a in s.actors] + [d.character for d in s.dialogue]:
                if who not in chars:
                    raise ValueError(f"shot '{s.id}' references unknown character '{who}'")
        return self

    def to_json_dict(self) -> dict:
        """Full JSON form (aliases, ``None`` kept) — the document JSON-Patch paths address."""
        return self.model_dump(mode="json", by_alias=True)

    def shot(self, shot_id: str) -> Shot:
        for s in self.shots:
            if s.id == shot_id:
                return s
        raise KeyError(shot_id)
