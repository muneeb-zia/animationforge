"""Typed tool inputs for forge-blender. Everything a shot needs is validated *before* Blender starts.

Bounds are deliberate (a shot spec arrives from an LLM-shaped pipeline): at most 8 characters and 40 lines
per shot, 120 s per shot, 32 camera keys. Identity dicts allow extra keys (the 2D renderer's identity has
more fields than the 3D builder reads); everything else is strict.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from forge_blender_runtime.retarget import CLIP_FORMAT, CLIP_JOINTS
from services.motion.vocabulary import ACTION_WORDS, PROCEDURAL

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)]
Target = Annotated[str, StringConstraints(pattern=r"^([a-z0-9][a-z0-9_\-]*\.(head|body|feet)|set\.center|camera)$")]
Vec3 = tuple[float, float, float]
Style = Literal["pixar_like", "toon", "clay", "vinyl_toy"]
Action = Literal[*ACTION_WORDS]  # type: ignore[valid-type]  # the Director's vocabulary (services.motion)
ProceduralAction = Literal[*PROCEDURAL]  # type: ignore[valid-type]
MAX_CLIP_FRAMES = 3000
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
    age: Literal["child", "teen", "adult", "elder"] = "adult"
    build: Literal["slim", "average", "heavy"] = "average"
    gender: Literal["male", "female", "neutral"] = "neutral"


class Obstacle(BaseModel):
    """A prop the director placed at an exact spot (IR ``Prop`` with a transform): drawn as a plain box, and the
    thing the previs overlap report is for. ``loc`` is the floor point under its centre, ``size`` is w x d x h."""

    model_config = ConfigDict(extra="forbid")

    name: Slug
    loc: Annotated[tuple[float, float, float], Field(description="metres")]
    size: tuple[float, float, float]

    @model_validator(mode="after")
    def _bounded(self) -> Obstacle:
        if not all(-30 <= v <= 30 for v in self.loc):
            raise ValueError("obstacle location must be within 30 m of the set's centre")
        if not all(0.05 <= v <= 8 for v in self.size):
            raise ValueError("obstacle size must be between 0.05 and 8 m")
        return self


class EnvironmentSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    name: str = ""
    template: str = "generic"
    environment: str | None = None  # storyboard scenes call the template "environment"
    time_of_day: Literal["morning", "day", "evening", "night"] = "day"
    props: list[Annotated[str, StringConstraints(max_length=60)]] = Field(default_factory=list, max_length=12)
    accent: HexColor = "#FFD166"
    obstacles: list[Obstacle] = Field(default_factory=list, max_length=8)
    # prop -> installed object-library model id (services.assets.objects); the server maps ids to files itself
    models: dict[Annotated[str, StringConstraints(max_length=60)],
                 Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{1,80}$")]] = Field(default_factory=dict,
                                                                                               max_length=12)

    def runtime(self) -> dict:
        doc = {"id": self.id, "template": self.environment or self.template, "time_of_day": self.time_of_day,
               "props": self.props, "accent": self.accent}
        if self.obstacles:  # absent when empty: shots without obstacles keep their render cache keys
            doc["obstacles"] = [o.model_dump(mode="json") for o in self.obstacles]
        if self.models:  # likewise: only sets that use library models carry the key
            doc["models"] = dict(self.models)
        return doc


class CameraKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=0)
    pos: Vec3
    look_at: Target
    lens_mm: float | None = Field(None, ge=10, le=200)  # Shorts: each cut can change lens
    frame: list[str] | None = Field(None, max_length=8)


class CameraSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lens_mm: float = Field(35.0, ge=10, le=200)
    rig: Literal["dolly", "orbit", "static", "handheld", "crane"] = "static"
    keys: list[CameraKey] = Field(min_length=1, max_length=32)
    dof: dict | None = None
    frame: list[str] | None = Field(None, max_length=8)  # characters the framing must fit (None = all)


class ClipData(BaseModel):
    """A retargeted clip (``animationforge.clip/1``) inlined in a shot: bounded and shape-checked."""

    model_config = ConfigDict(extra="ignore")

    format: Literal[CLIP_FORMAT]  # type: ignore[valid-type]
    fps: float = Field(gt=0, le=240)
    loop: bool = False
    frames: int = Field(ge=1, le=MAX_CLIP_FRAMES)
    joints: list[str] = Field(min_length=1, max_length=len(CLIP_JOINTS))
    rot: list[list[float]]
    hips: list[Vec3]
    travel_speed: float = Field(0.0, ge=0, le=20)

    @model_validator(mode="after")
    def _shape(self) -> ClipData:
        unknown = sorted(set(self.joints) - set(CLIP_JOINTS))
        if unknown:
            raise ValueError(f"clip animates unknown joints {unknown}")
        if len(self.rot) != self.frames or len(self.hips) != self.frames:
            raise ValueError("clip rot/hips must have one row per frame")
        width = 3 * len(self.joints)
        for row in self.rot:
            if len(row) != width or not all(math.isfinite(v) for v in row):
                raise ValueError(f"every clip row must hold {width} finite angles")
        return self


class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip: str = Field(max_length=64)
    start: float = Field(ge=0, le=600)
    end: float = Field(ge=0, le=600)
    offset: float = Field(0.0, ge=-600, le=600)
    open_end: bool = False
    speed: float = Field(0.0, ge=0, le=20)
    fade_in: float | None = Field(None, ge=0, le=5)
    fade_out: float | None = Field(None, ge=0, le=5)


class Travel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    end: float = Field(gt=0, le=600)
    turn: float = Field(0.0, ge=0, le=10)
    side: Literal[-1, 1] | None = None  # enter from the left (-1) or right (+1) of the mark
    yaw0: float | None = Field(None, ge=-360, le=360)  # a cross from a start point: heading while walking


class BusinessClip(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip: str = Field(max_length=64)
    start: float = Field(ge=0, le=600)
    length: float = Field(0.0, ge=0, le=60)


class MotionBlock(BaseModel):
    """Library motion for one actor (``services.motion.planner``); played by ``forge_blender_runtime.clips``."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(max_length=64)
    source: Literal["library", "video", "generated"] = "library"
    clips: dict[Annotated[str, StringConstraints(max_length=64)], ClipData] = Field(min_length=1, max_length=4)
    segments: list[Segment] = Field(min_length=1, max_length=8)
    fade: float = Field(0.3, ge=0, le=5)
    travel: Travel | None = None
    arms_busy: float = Field(1.0, ge=0, le=1)
    business: BusinessClip | None = None  # the one-shot that handles a story object (``business`` module)

    @model_validator(mode="after")
    def _segments(self) -> MotionBlock:
        for s in self.segments:
            if s.clip not in self.clips:
                raise ValueError(f"segment plays clip '{s.clip}', which the block does not contain")
            if s.end < s.start:
                raise ValueError("segment end must be >= start")
        return self


Do = Literal["grab", "give", "drop", "place", "throw", "use", "hold"]
Hand = Literal["L", "R", "B"]


class Business(BaseModel):
    """What an actor does with a story object in this shot (``services.story.business``)."""

    model_config = ConfigDict(extra="forbid")

    do: Do
    object: str = Field(max_length=60)
    to: Slug | None = None                        # give: who receives it
    reach: Literal["floor", "waist"] | None = None  # grab/place: from/onto the floor or at hand height


class ActorSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character: Slug
    mark: Vec3 = (0.0, 0.0, 0.0)
    facing: str = "camera"
    action: Action = "idle"
    procedural: ProceduralAction | None = None  # stand-in when no library clip is attached (and for 2D)
    motion: MotionBlock | None = None
    emotion: Emotion = "neutral"
    gaze: Target | None = "camera"
    start: Vec3 | None = None        # walks from here onto the mark (a cross); planned walks record where they start
    face: Literal["full"] | None = None  # face the ``facing`` character squarely (handing something over)
    business: Business | None = None
    # (start s, end s, hand, two-handed): the arms hold an object over this interval (planner output)
    holds: list[tuple[float, float, Hand, bool]] = Field(default_factory=list, max_length=12)
    seat: float | None = Field(None, gt=0, le=1.0)  # sitting: height of what is under the hips (m)


class ObjectEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=-5, le=600)
    do: Literal["grab", "give", "drop", "place", "throw"]
    by: Slug
    to: Slug | None = None
    hand: Hand = "R"
    to_hand: Hand | None = None
    at: Vec3 | None = None
    spill: bool = False


class StoryObject(BaseModel):
    """A story object the cast handles: who holds it as the shot starts, and what happens to it (timed by the
    motion planner to the clips' contact moments)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=60)
    holder: Slug | None = None
    hand: Hand = "R"
    two_hands: bool = False
    liquid: HexColor | None = None
    rest: Vec3 | None = None
    events: list[ObjectEvent] = Field(default_factory=list, max_length=12)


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
    objects: list[StoryObject] = Field(default_factory=list, max_length=6)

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
        if not doc.get("objects"):  # absent when empty: shots without business keep their render cache keys
            doc.pop("objects", None)
        for actor in doc["actors"]:  # absent, not null: the runtime then uses the procedural animator
            for key in ("motion", "procedural", "start", "face", "business", "seat"):
                if actor.get(key) is None:
                    actor.pop(key, None)
            if not actor.get("holds"):
                actor.pop("holds", None)
            m = actor.get("motion") or {}
            if m.get("business") is None:
                m.pop("business", None)
            if m.get("travel") and m["travel"].get("yaw0") is None:
                m["travel"].pop("yaw0", None)
            for seg in (actor.get("motion") or {}).get("segments", []):  # unset fades mean "the block's fade"
                for key in ("fade_in", "fade_out"):
                    if seg.get(key) is None:
                        seg.pop(key, None)
        return doc


class VehicleSpec(BaseModel):
    """A vehicle shot: one procedurally modelled car on a generated road (``forge_blender_runtime.vehicles``).

    No brand, logo or licensed model is ever used: ``body`` picks a generic silhouette and ``color`` its paint."""

    model_config = ConfigDict(extra="forbid")

    duration_s: float = Field(default=6.0, ge=2.0, le=30.0)
    style: Style = "pixar_like"
    body: Literal["hatchback", "coupe", "sedan", "suv"] = "hatchback"
    color: HexColor = "#F2F2F0"
    stripe: HexColor | None = None
    spoiler: bool = False
    time_of_day: Literal["morning", "day", "evening", "night"] = "evening"
    # where: None = the mountain pass (keeps the cache keys of shots made before locations existed)
    location: Literal["mountain", "city", "desert", "snow", "coast"] | None = None
    mode: Literal["cruise", "drift", "race"] = "drift"
    camera: Literal["cinematic", "roadside", "chase", "side_track", "rear_low", "front_low", "aerial"] = "cinematic"
    speed: float | None = Field(default=None, ge=5.0, le=45.0)           # m/s; default per mode
    drift_angle_deg: float = Field(default=34.0, ge=10.0, le=55.0)
    corners: int = Field(default=2, ge=0, le=4)
    hairpin: bool = False
    slowmo: bool = True                                                    # speed ramp through the first corner (drift)
    seed: int = Field(default=0, ge=0, le=999_999)

    def runtime(self) -> dict:
        return self.model_dump(mode="json", exclude_none=True)
