"""Typed tool inputs for forge-blender. Everything a shot needs is validated *before* Blender starts.

Bounds are deliberate (a shot spec arrives from an LLM-shaped pipeline): at most 8 characters and 40 lines
per shot, 120 s per shot, 32 camera keys. Identity dicts allow extra keys (the 2D renderer's identity has
more fields than the 3D builder reads); everything else is strict.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from forge_blender_runtime.retarget import CLIP_FORMAT, CLIP_JOINTS
from services.motion.vocabulary import ACTION_WORDS, PROCEDURAL

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_\-]*$", max_length=64)]
Target = Annotated[str, StringConstraints(
    pattern=r"^([a-z0-9][a-z0-9_\-]*\.(head|body|feet)|set\.center|set\.high|camera|at:-?[\d.]+,-?[\d.]+,-?[\d.]+)$")]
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
    design: dict[str, str | bool | float] = Field(default_factory=dict)  # toy characters (``toonplan``)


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


class SetFloor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: Literal["plain", "shiny", "wood", "tile", "grass", "sand", "snow", "none"] = "plain"
    color: HexColor = "#FFD8A8"
    grout: HexColor = "#FFFFFF"
    tile: float = Field(0.5, gt=0.05, le=3.0)
    # a CC0 texture from the asset library (``textures/<id>``): its grain on the set's own colour (``compose.textured``)
    texture: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,60}$")] | None = None
    texture_scale: float = Field(1.5, gt=0.1, le=20.0)  # metres one copy of the texture covers


class SetWalls(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: HexColor = "#FFF2B3"
    trim: HexColor | None = None
    y: float = Field(2.6, ge=1.0, le=12.0)
    texture: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,60}$")] | None = None  # as ``SetFloor.texture``
    texture_scale: float = Field(1.5, gt=0.1, le=20.0)


class SetItem(BaseModel):
    """One thing in a composed set (``forge_blender_runtime.compose``): exactly one of prop, shape, text, crowd, kit,
    light. Plain data with no code: a storyboard can invent any place, and none of it can touch the machine."""

    model_config = ConfigDict(extra="forbid")

    prop: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_/\-]{1,80}$")] | None = None
    shape: Literal["box", "ball", "cylinder", "cone", "torus", "rounded"] | None = None
    text: Annotated[str, StringConstraints(max_length=40)] | None = None
    crowd: dict[str, float | int | str | list[float]] | None = None
    kit: Literal["tree", "bench", "plant", "street_lamp", "playground", "clouds", "flower_bed", "window", "sea", "palm", "pine",
                 "hills", "mountains", "moon", "stars", "campfire", "tent", "rock", "bush", "mushroom", "fence", "pond",
                 "snowman", "umbrella", "sandcastle", "starfish", "shell", "path", "lantern", "balloon_stall", "bakery_front",
                 "flowers", "cottage", "fairy_lights", "well", "tree_big", "hilltop", "village", "tufts"] | None = None
    opts: dict[str, float | int | str | bool | list[str]] = Field(default_factory=dict)  # a nature kit's own settings
    light: dict[str, float | str] | None = None
    at: list[float] = Field(default_factory=lambda: [0.0, 0.0], min_length=2, max_length=2)
    z: float = Field(0.0, ge=-120.0, le=40.0)  # far hills are huge balls mostly below the ground
    rot: float | list[float] = 0.0
    scale: float = Field(1.0, gt=0.01, le=40.0)
    size: float | list[float] = 0.3
    color: HexColor = "#FFFFFF"
    finish: Literal["plastic", "cloth", "glossy", "metal", "wood", "stone", "foliage", "emit", "screen", "rainbow"] = "plastic"
    depth: float = Field(0.012, ge=0.0, le=1.0)
    lit: bool = False

    @model_validator(mode="after")
    def _one_kind(self) -> SetItem:
        kinds = [k for k in ("prop", "shape", "text", "crowd", "kit", "light") if getattr(self, k) is not None]
        if len(kinds) != 1:
            raise ValueError(f"a set item is exactly one of prop, shape, text, crowd, kit, light (got {kinds or 'none'})")
        return self


class SetSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    floor: SetFloor = Field(default_factory=SetFloor)
    walls: SetWalls | None = None
    items: list[SetItem] = Field(default_factory=list, max_length=120)
    ambience: str | None = None  # the sound of the place (services.audio.ambience): read before the render, ignored by it
    mood: dict[str, float | str] | None = None  # how the place is lit: ``{"key": 0.6, "fill": 0.4, "rim": 1.4, "key_color": "#AFC4FF"}``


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
    set: SetSpec | None = None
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
        if self.set is not None:
            doc["set"] = self.set.model_dump(mode="json", exclude_defaults=False)
            doc["set"]["items"] = [i.model_dump(mode="json", exclude_none=True) for i in self.set.items]
        return doc


class CameraKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=0)
    pos: Vec3
    look_at: Target
    lens_mm: float | None = Field(None, ge=10, le=200)  # Shorts: each cut can change lens
    frame: list[str] | None = Field(None, max_length=8)
    free: bool | None = None  # a planned camera move: never re-fitted to the actors


class CameraSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lens_mm: float = Field(35.0, ge=10, le=200)
    rig: Literal["dolly", "orbit", "static", "handheld", "crane"] = "static"
    keys: list[CameraKey] = Field(min_length=1, max_length=2400)  # a camera move is one key per frame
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


class ActingBeat(BaseModel):
    """One key pose of a cartoon performance (``forge_blender_runtime.acting``). Unknown names are refused here, so a
    typo in a storyboard is a clear error and not a character that silently does nothing."""

    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=-1, le=120)
    pose: str | None = None
    face: str | None = None
    speed: Literal["snappy", "normal", "slow", "take"] | None = None  # "take": the cartoon reaction (``acting.AMOUNTS``)
    mirror: bool | None = None
    hop: float | None = Field(None, ge=0, le=2.0)
    squash: float | None = Field(None, gt=0.3, le=1.5)
    loop: str | None = None
    turn: float | None = Field(None, ge=-180, le=180)
    to: tuple[float, float] | None = None  # dash to this spot
    dur: float | None = Field(None, gt=0.05, le=10.0)
    spin: float | None = Field(None, ge=-5, le=5)
    flip: float | None = Field(None, ge=-4, le=4)
    tip: float | None = Field(None, ge=-100, le=100)
    # contact (``forge_blender_runtime.touch``): where the hands go, where the eyes go
    reach: dict[str, Any] | str | None = None   # {"R": "mimi.hand.L", "L": "mouth"}, or a two-handed preset: "cup"
    reach_dur: float | None = Field(None, gt=0, le=10.0)
    look: Any = None                            # "camera", "papa", "papa.hand.R", "prop:pip", [x, y, z], null to stop
    # a hand's shape, when the pose's is not the one (``forge_blender_runtime.hands.POSES``)
    hand: dict[str, Literal["relax", "open", "grip", "point", "pinch", "flat", "cup", "hook", "fist", "wide"]] | None = None
    hand_time: float | dict[str, float] | None = None  # seconds a hand takes to change shape from here on (a slow, felt opening)
    rise: float | None = Field(None, ge=0, le=3.0)   # lifted off the floor: someone is holding them up
    yaw: float | None = Field(None, ge=-360, le=360)  # turn to exactly this heading (0 = towards the camera side, 90 = towards +x)
    yaw_dur: float | None = Field(None, gt=0, le=5.0)
    gait: Literal["walk"] | None = None         # a move (``to``) at a stroll
    touching: list[tuple[str, str]] | None = None  # who is meant to be touching whom in this shot: the check allows it

    @model_validator(mode="after")
    def _known(self) -> ActingBeat:
        from forge_blender_runtime.acting import LOOPS, POSES
        from forge_blender_runtime.toonface import EMOTION_FACE, EXPRESSIONS

        if self.pose is not None and self.pose not in POSES:
            raise ValueError(f"unknown pose '{self.pose}'; poses: {', '.join(sorted(POSES))}")
        if self.face is not None and self.face not in EXPRESSIONS and self.face not in EMOTION_FACE:
            raise ValueError(f"unknown face '{self.face}'; faces: {', '.join(sorted(EXPRESSIONS))}")
        if self.loop is not None and self.loop not in LOOPS:
            raise ValueError(f"unknown loop '{self.loop}'; loops: {', '.join(LOOPS)}")
        return self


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
    acting: list[ActingBeat] = Field(default_factory=list, max_length=40)  # authored cartoon key poses, in time order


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
    gags: list[dict[str, Any]] = Field(default_factory=list, max_length=16)  # forge_blender_runtime.gagplan
    weather: Literal["", "rain", "snow", "leaves", "petals", "fireflies", "bubbles", "gold_snow"] = ""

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
        for ident in doc["characters"].values():  # absent when unused: older shots keep their render cache keys
            if not ident.get("design"):
                ident.pop("design", None)
        if not doc.get("objects"):  # absent when empty: shots without business keep their render cache keys
            doc.pop("objects", None)
        for actor, model in zip(doc["actors"], self.actors, strict=True):  # absent, not null: the runtime then uses the procedural animator
            for key in ("motion", "procedural", "start", "face", "business", "seat"):
                if actor.get(key) is None:
                    actor.pop(key, None)
            if not actor.get("holds"):
                actor.pop("holds", None)
            if actor.get("acting"):  # what the beat says, and only that: "pose": null means back to the body, no "pose" means keep it
                actor["acting"] = [b.model_dump(mode="json", exclude_unset=True) for b in model.acting]
            else:  # absent when unauthored: shots keep their render cache keys
                actor.pop("acting", None)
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
    """A vehicle shot: one car on a generated road (``forge_blender_runtime.vehicles``).

    By default no brand or licensed model is used: ``body`` picks a generic silhouette and ``color`` its paint. ``car_model``
    names a model the user installed under ``assets_library/cars/<name>/`` instead. Its licence is theirs to respect."""

    model_config = ConfigDict(extra="forbid")

    duration_s: float = Field(default=6.0, ge=2.0, le=120.0)
    style: Style = "pixar_like"
    body: Literal["hatchback", "coupe", "sedan", "suv"] = "hatchback"
    car_model: Slug | None = None
    rival_model: Slug | None = None                                        # the leader in a chase: with duel, two cars and an overtake
    duel: bool = False
    color: HexColor = "#F2F2F0"
    stripe: HexColor | None = None
    spoiler: bool = False
    time_of_day: Literal["morning", "day", "evening", "night"] = "evening"
    # where: None = the mountain pass (keeps the cache keys of shots made before locations existed)
    location: Literal["mountain", "touge", "city", "desert", "snow", "coast"] | None = None
    mode: Literal["cruise", "drift", "race"] = "drift"
    camera: Literal["cinematic", "touge", "road_level", "roadside", "chase", "side_track", "rear_low", "front_low",
                    "aerial"] = "cinematic"
    speed: float | None = Field(default=None, ge=5.0, le=45.0)           # m/s; default per mode
    drift_angle_deg: float = Field(default=34.0, ge=10.0, le=55.0)
    corners: int = Field(default=2, ge=0, le=6)
    hairpin: bool = False
    slowmo: bool = True                                                    # speed ramp through the first corner (drift)
    physics: bool = False                                                  # tyres, gears and a driver, not a scripted slide
    seed: int = Field(default=0, ge=0, le=999_999)

    def runtime(self) -> dict:
        return self.model_dump(mode="json", exclude_none=True)
