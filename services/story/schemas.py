"""AnimationForge story — storyboard schema, normalisation and fallback template.

LLM output is never trusted: ``coerce_storyboard`` turns whatever JSON the model
produced into a valid, self-consistent ``Storyboard`` (unknown enums are mapped
to safe defaults, dangling references are repaired, shot durations are rescaled
to the requested total).  Only completely unusable output raises.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from core.errors import ValidationError
from services.motion.vocabulary import ACTION_WORDS, match_action

MAX_SHOTS = 24
Kind = Literal["robot", "human", "creature"]
Voice = Literal["male", "female", "neutral"]
Accent = Literal["american", "british"]
Environment = Literal[
    "cafe", "office", "street", "home", "kitchen", "park", "space", "lab", "city", "generic", "custom"
]
TimeOfDay = Literal["morning", "day", "evening", "night"]
Action = Literal[*ACTION_WORDS]  # type: ignore[valid-type]  # the Director vocabulary (services.motion)
Emotion = Literal["happy", "neutral", "surprised", "sad", "excited", "angry", "afraid", "thinking"]
CameraMove = Literal["static", "push_in", "pull_out", "pan_left", "pan_right"]
Position = Literal["left", "center", "right"]
# Shot grammar (services.ir.from_storyboard._camera): "" keeps the classic full-figure framing of every shot.
ShotSize = Literal["", "wide", "medium", "close_up", "two_shot", "over_shoulder", "extreme_close_up"]
Angle = Literal["", "eye", "low", "high"]

KINDS = ("robot", "human", "creature")
ENVIRONMENTS = ("cafe", "office", "street", "home", "kitchen", "park", "space", "lab", "city", "generic", "custom")
TIMES = ("morning", "day", "evening", "night")
ACTIONS = ACTION_WORDS
EMOTIONS = ("happy", "neutral", "surprised", "sad", "excited", "angry", "afraid", "thinking")  # the 3D face's set
CAMERAS = ("static", "push_in", "pull_out", "pan_left", "pan_right")
POSITIONS = ("left", "center", "right")
SHOT_SIZES = ("wide", "medium", "close_up", "two_shot", "over_shoulder", "extreme_close_up")
ANGLES = ("eye", "low", "high")
VOICES = ("male", "female", "neutral")
ACCENTS = ("american", "british")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_PALETTES = [
    {"primary": "#FF7A00", "secondary": "#2B2D42", "accent": "#FFD166"},
    {"primary": "#3A86FF", "secondary": "#1B263B", "accent": "#FFBE0B"},
    {"primary": "#8338EC", "secondary": "#22223B", "accent": "#06D6A0"},
    {"primary": "#EF476F", "secondary": "#264653", "accent": "#FFD166"},
]


class Colors(BaseModel):
    primary: str = "#FF7A00"
    secondary: str = "#2B2D42"
    accent: str = "#FFD166"


class Character(BaseModel):
    id: str
    name: str
    role: str = ""
    kind: Kind = "human"
    description: str = ""
    personality: str = ""
    colors: Colors = Field(default_factory=Colors)
    voice: Voice = "neutral"
    accent: Accent = "american"
    accessories: list[str] = Field(default_factory=list)
    age: str = ""     # child|teen|adult|elder, or a number; "" = read from the description (services.story.people)
    build: str = ""   # slim|average|heavy; "" = read from the description
    design: dict[str, Any] = Field(default_factory=dict)  # toy characters: head, hair, outfit, voice (series bible)
    offscreen: bool = False  # a voice with no body: the narrator


class Scene(BaseModel):
    id: str
    name: str
    description: str = ""
    environment: Environment = "generic"
    time_of_day: TimeOfDay = "day"
    props: list[str] = Field(default_factory=list)
    set: dict[str, Any] = Field(default_factory=dict)  # a composed set (forge_blender_runtime.compose): "custom" scenes
    ambience: str = ""  # the sound of the place (services.audio.ambience.PLACES); a named set brings its own
    auto_props: bool = True  # False: the director placed everything; nothing is added because a beat happens to name it


class Placement(BaseModel):
    character_id: str
    position: Position = "center"
    action: Action = "idle"
    emotion: Emotion = "neutral"
    # business with a story object (services.story.business): grab|give|drop|place|throw|use|hold, "" = none
    business: str = ""
    object: str = ""
    to: str = ""            # give: the character who receives it
    acting: list[dict[str, Any]] = Field(default_factory=list)  # cartoon key poses (forge_blender_runtime.acting)
    mark: list[float] = Field(default_factory=list)  # [x, y]: exactly where to stand (the director's blocking)
    look: str = ""  # "camera": talks to the child watching; "" = looks at whoever else is in the shot


class DialogueLine(BaseModel):
    character_id: str
    text: str
    emotion: str = ""  # how it is said (services.audio.delivery); "" = what the speaker feels in this shot
    at: float | None = None  # seconds into the shot, so a gasp lands on the gag; None = after the line before it


class Shot(BaseModel):
    id: str
    scene_id: str
    duration: float = 3.0
    camera: CameraMove = "static"
    shot: ShotSize = ""     # framing; "" = the classic full-figure shot
    subject: str = ""       # the character a close_up / medium / over_shoulder is about
    angle: Angle = ""       # low = powerful, high = small/vulnerable; "" = eye level
    one_take: bool = False  # Shorts: hold one camera set-up for the whole shot (the hold is the joke)
    sfx: list[dict[str, Any]] = Field(default_factory=list)  # the director's sound cues: {"at": s, "tag": "boing"}
    beat: str = ""
    characters: list[Placement] = Field(default_factory=list)
    dialogue: list[DialogueLine] = Field(default_factory=list)
    caption: str = ""
    caption_at: float = 0.0   # when the caption comes up, seconds into the shot
    caption_dur: float = 0.0  # how long it stays; 0 = to the end of the shot
    holding: dict[str, str] = Field(default_factory=dict)  # object -> who holds it as the shot starts
    fx: list[dict[str, Any]] = Field(default_factory=list)  # stickers, words, confetti (services.render.overlays)
    setups: list[dict[str, Any]] = Field(default_factory=list)  # camera set-ups over one action (services.ir.camera_moves)
    gags: list[dict[str, Any]] = Field(default_factory=list)  # props that change during a gag (forge_blender_runtime.gagplan)
    weather: str = ""  # rain, snow, leaves, petals, fireflies, bubbles (forge_blender_runtime.gagplan)
    ambience: list[str] = Field(default_factory=list)  # extra background sound for this stretch: ["rain"]
    music: dict[str, Any] = Field(default_factory=dict)  # {"mood": "tender", "level": 0.5} from here on, for this shot
    sing: list[dict[str, Any]] = Field(default_factory=list)  # parts of the film's song sung in this shot (services.audio.song)


class StyleGuide(BaseModel):
    style: str = "friendly 3D-cartoon look"
    mood: str = "warm"
    palette: list[str] = Field(default_factory=list)
    pace: str = ""  # "gentle": longer cuts for ages 3-7 (services.ir.shorts); "" = the fast Shorts rhythm


class MusicSpec(BaseModel):
    mood: Literal["upbeat", "calm", "dramatic", "playful", "mysterious"] = "upbeat"
    tempo: int = 110


class Storyboard(BaseModel):
    title: str
    logline: str = ""
    style_guide: StyleGuide = Field(default_factory=StyleGuide)
    music: MusicSpec = Field(default_factory=MusicSpec)
    song: dict[str, Any] = Field(default_factory=dict)  # the film's sung song, if it has one (services.audio.song)
    characters: list[Character]
    scenes: list[Scene]
    shots: list[Shot]

    @property
    def total_duration(self) -> float:
        return round(sum(s.duration for s in self.shots), 3)


# ── helpers ──────────────────────────────────────────────


def _slug(text: str, fallback: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return s or fallback


def _enum(value: Any, allowed: tuple[str, ...], default: str) -> str:
    v = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    if v in allowed:
        return v
    for a in allowed:  # "walking_in" -> "walk_in", "excited!" -> "excited"
        if a in v or (v and v in a and len(v) > 3):
            return a
    return default


def _action(value: Any) -> str:
    """An action word from the Director's vocabulary: exact, then by synonym ("sips coffee" -> drink), then a
    substring match (the old rule, "walking_in" -> walk_in), else idle."""
    text = str(value or "").strip()
    return match_action(text) or _enum(text, ACTIONS, "idle")


def _accent(value: Any) -> str:
    """British English, UK, English -> british; anything else (or nothing) -> american."""
    v = str(value or "").lower()
    if re.search(r"americ|\bus\b|\busa\b", v):  # "American English" is American
        return "american"
    return "british" if re.search(r"brit|\buk\b|england|english|london|scottish|cockney", v) else "american"


def _hex(value: Any, default: str) -> str:
    v = str(value or "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{6}", v):
        v = "#" + v
    return v.upper() if _HEX.match(v) else default


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


def _str_list(v: Any) -> list[str]:
    return [str(x).strip() for x in _list(v) if str(x).strip()]


# ── coercion ─────────────────────────────────────────────


def coerce_storyboard(
    raw: Any, *, duration: float, brief_text: str = "", brand_colors: list[str] | None = None,
    require_dialogue: bool = False,
) -> Storyboard:
    """Repair arbitrary model output into a valid ``Storyboard``."""
    if isinstance(raw, dict) and "storyboard" in raw and isinstance(raw["storyboard"], dict):
        raw = raw["storyboard"]
    if not isinstance(raw, dict):
        raise ValidationError("Story output is not a JSON object")

    brand = [c for c in (_hex(c, "") for c in (brand_colors or [])) if c]

    # characters
    chars: list[Character] = []
    seen: set[str] = set()
    cast = _list(raw.get("characters"))
    limit = 8 if any(isinstance(c, dict) and (c.get("design") or c.get("offscreen")) for c in cast) else 4  # a series
    for i, c in enumerate(cast[:limit]):
        c = _dict(c)
        name = str(c.get("name") or f"Character {i + 1}").strip()
        cid = _slug(c.get("id") or name, f"char_{i + 1}")
        while cid in seen:
            cid += "_x"
        seen.add(cid)
        pal = DEFAULT_PALETTES[i % len(DEFAULT_PALETTES)]
        colors = _dict(c.get("colors"))
        primary = _hex(colors.get("primary"), brand[0] if brand and i == 0 else pal["primary"])
        chars.append(
            Character(
                id=cid,
                name=name[:40],
                role=str(c.get("role") or "")[:80],
                kind=_enum(c.get("kind") or c.get("type"), KINDS, "human"),  # type: ignore[arg-type]
                description=str(c.get("description") or "")[:400],
                personality=str(c.get("personality") or "")[:200],
                colors=Colors(
                    primary=primary,
                    secondary=_hex(colors.get("secondary"), pal["secondary"]),
                    accent=_hex(colors.get("accent"), pal["accent"]),
                ),
                voice=_enum(c.get("voice") or c.get("gender"), VOICES, "neutral"),  # type: ignore[arg-type]
                accent=_accent(c.get("accent")),  # type: ignore[arg-type]
                accessories=_str_list(c.get("accessories"))[:4],
                age=str(c.get("age") or "")[:12],
                build=str(c.get("build") or "")[:12],
                design=_dict(c.get("design")),
                offscreen=bool(c.get("offscreen", False)),
            )
        )
    if not chars:
        raise ValidationError("Story has no characters")

    # scenes
    scenes: list[Scene] = []
    sseen: set[str] = set()
    for i, s in enumerate(_list(raw.get("scenes"))[:8]):
        s = _dict(s)
        name = str(s.get("name") or f"Scene {i + 1}").strip()
        sid = _slug(s.get("id") or name, f"scene_{i + 1}")
        while sid in sseen:
            sid += "_x"
        sseen.add(sid)
        scenes.append(
            Scene(
                id=sid,
                name=name[:60],
                description=str(s.get("description") or "")[:400],
                environment="custom" if _dict(s.get("set")) else scene_environment(
                    s.get("environment"), name, str(s.get("description") or ""), brief_text),  # type: ignore[arg-type]
                time_of_day=_enum(s.get("time_of_day"), TIMES, "day"),  # type: ignore[arg-type]
                props=_str_list(s.get("props"))[:6],
                set=_dict(s.get("set")),
                ambience=str(s.get("ambience") or "")[:24],
                auto_props=s.get("auto_props") is not False,
            )
        )
    if not scenes:
        raise ValidationError("Story has no scenes")

    char_ids = [c.id for c in chars]
    offscreen = {c.id for c in chars if c.offscreen}
    scene_ids = [s.id for s in scenes]

    # shots
    shots: list[Shot] = []
    for i, sh in enumerate(_list(raw.get("shots"))[:MAX_SHOTS]):
        sh = _dict(sh)
        scene_id = str(sh.get("scene_id") or sh.get("scene") or "")
        scene_id = scene_id if scene_id in scene_ids else _slug(scene_id, "")
        if scene_id not in scene_ids:
            scene_id = scene_ids[min(i * len(scene_ids) // max(len(_list(raw.get("shots"))), 1), len(scene_ids) - 1)]
        placements: list[Placement] = []
        for p in _list(sh.get("characters")):
            p = _dict(p) if isinstance(p, dict) else {"character_id": p}
            cid = _slug(p.get("character_id") or p.get("id") or p.get("name") or "", "")
            if cid not in char_ids:
                continue
            if any(x.character_id == cid for x in placements):
                continue
            do = _business_word(p.get("business") or p.get("object_action"))
            obj = str(p.get("object") or "").strip()[:60]
            placements.append(
                Placement(
                    character_id=cid,
                    position=_enum(p.get("position"), POSITIONS, "center"),  # type: ignore[arg-type]
                    action=_action(p.get("action")),  # type: ignore[arg-type]
                    emotion=_enum(p.get("emotion"), EMOTIONS, "neutral"),  # type: ignore[arg-type]
                    business=do if obj else "",
                    object=obj if do else "",
                    to=_slug(p.get("to") or p.get("gives_to") or "", "") if do == "give" else "",
                    acting=[b for b in _list(p.get("acting"))[:40] if isinstance(b, dict) and "t" in b],
                    mark=[float(v) for v in _list(p.get("mark"))[:2]] if len(_list(p.get("mark"))) >= 2 else [],
                    look="camera" if p.get("look") == "camera" else "",
                )
            )
        lines: list[DialogueLine] = []
        for d in _list(sh.get("dialogue")):
            d = _dict(d)
            cid = _slug(d.get("character_id") or d.get("character") or d.get("speaker") or "", "")
            text = str(d.get("text") or d.get("line") or "").strip()
            if cid not in char_ids:
                cid = placements[0].character_id if placements else char_ids[0]
            if text:
                at = d.get("at")
                lines.append(DialogueLine(character_id=cid, text=text[:220], emotion=str(d.get("emotion") or "")[:24],
                                          at=float(at) if isinstance(at, int | float) else None))
                if cid not in offscreen and not any(x.character_id == cid for x in placements):
                    placements.append(Placement(character_id=cid))
        if not placements:
            placements.append(Placement(character_id=char_ids[i % len(char_ids)]))
        spread_positions(placements)
        beat = str(sh.get("beat") or sh.get("description") or "")[:200]
        if not any(p.acting for p in placements):  # a director's performance is never second-guessed from the text
            acts_from_beat(beat, placements, {c.id: c.name for c in chars})
        # a speaking character should look like they are talking
        speakers = {d.character_id for d in lines}
        for p in placements:
            if p.character_id in speakers and p.action == "idle":
                p.action = "talk"
        try:
            dur = float(sh.get("duration") or sh.get("duration_seconds") or 3.0)
        except (TypeError, ValueError):
            dur = 3.0
        shots.append(
            Shot(
                id=f"shot_{i + 1}",
                scene_id=scene_id,
                duration=min(max(dur, 1.0), 20.0),
                camera=_enum(sh.get("camera") or sh.get("camera_move"), CAMERAS, "static"),  # type: ignore[arg-type]
                **_framing(sh, placements),
                one_take=bool(sh.get("one_take", False)),
                sfx=[{"at": float(c.get("at", 0)), "tag": str(c["tag"])[:24], "gain": float(c.get("gain", 0.7))}
                     for c in _list(sh.get("sfx"))[:24] if isinstance(c, dict) and c.get("tag")],
                beat=beat,
                characters=placements,
                dialogue=lines,
                caption=str(sh.get("caption") or "")[:120],
                caption_at=max(0.0, float(sh.get("caption_at") or 0.0)),
                caption_dur=max(0.0, float(sh.get("caption_dur") or 0.0)),
                fx=[f for f in _list(sh.get("fx"))[:16] if isinstance(f, dict) and f.get("kind")],
                setups=[c for c in _list(sh.get("setups"))[:12] if isinstance(c, dict)],
                gags=[g for g in _list(sh.get("gags"))[:8] if isinstance(g, dict) and g.get("kind")],
                weather=str(sh.get("weather") or "")[:16],
                ambience=_str_list(sh.get("ambience"))[:3],
                music=_dict(sh.get("music")),
                sing=[p for p in _list(sh.get("sing"))[:6] if isinstance(p, dict) and p.get("src")],
            )
        )
    if not shots:
        raise ValidationError("Story has no shots")
    if require_dialogue and not any(sh.dialogue for sh in shots):
        raise ValidationError(
            'No dialogue: add a "dialogue" list with 1-2 short spoken lines to most shots')

    # Rescale durations to the requested total, never below 1.5 s per shot.
    shots = rescale_durations(shots, duration)
    total_len = sum(sh.duration for sh in shots)
    rebalance_for_speech(shots)
    fit_dialogue(shots, total_len)
    rebalance_for_speech(shots)
    derive_scene_props(scenes, shots)
    derive_business(chars, scenes, shots, brief_text)
    keep_seated(shots)
    stage_entrances(shots)
    vary_cameras(shots)

    guide = _dict(raw.get("style_guide"))
    music = _dict(raw.get("music"))
    try:
        tempo = int(music.get("tempo") or 110)
    except (TypeError, ValueError):
        tempo = 110
    return Storyboard(
        title=str(raw.get("title") or raw.get("project_name") or "Untitled Animation")[:80],
        logline=str(raw.get("logline") or brief_text)[:300],
        style_guide=StyleGuide(
            style=str(guide.get("style") or "friendly 3D-cartoon look")[:120],
            mood=str(guide.get("mood") or "warm")[:60],
            palette=brand or [c.colors.primary for c in chars],
            pace=str(guide.get("pace") or "")[:12],
        ),
        music=MusicSpec(
            mood=_enum(music.get("mood"), ("upbeat", "calm", "dramatic", "playful", "mysterious"), "upbeat"),  # type: ignore[arg-type]
            tempo=min(max(tempo, 70), 160),
        ),
        song=_dict(raw.get("song")),
        characters=chars,
        scenes=scenes,
        shots=shots,
    )


def spread_positions(placements: list[Placement]) -> None:
    """Give every character in a shot its own stage position.

    Models often put two characters at "center"; both renderers would then stand them on one spot. The
    stated left-to-right order is kept (ties in the order given) and only the slots change. More than three
    characters cannot each have a named slot; the IR spreads those marks itself.
    """
    n = len(placements)
    if n < 2 or n > len(POSITIONS) or len({p.position for p in placements}) == n:
        return
    slots = ("left", "right") if n == 2 else POSITIONS
    ranked = sorted(range(n), key=lambda i: (POSITIONS.index(placements[i].position), i))
    for slot, i in zip(slots, ranked, strict=True):
        placements[i].position = slot  # type: ignore[assignment]


_CLAUSE = re.compile(r"[,;.:!?]|\b(?:and|but|then|while|as|before|after|so)\b", re.I)
GENERIC_ACTIONS = ("talk", "idle")


def acts_from_beat(beat: str, placements: list[Placement], names: dict[str, str]) -> None:
    """Let the shot's beat set what a character does when the model left it at a generic "talk"/"idle".

    Small models write "Bolt stirs soup but it starts to burn" and then give Bolt the action "talk" in the same
    shot. The beat is split into clauses; a clause naming a character (by name or id) is about that character, and
    so are the clauses after it until another character is named ("Bolt panics, drops the spoon"). In a one-person
    shot every clause is about that person. The first clause that describes an action wins. A specific action the
    model did choose is never replaced.
    """
    if not beat.strip() or not any(p.action in GENERIC_ACTIONS for p in placements):
        return
    pattern = {p.character_id: re.compile(
        r"\b(?:" + "|".join(re.escape(w) for w in {p.character_id.replace("_", " "), names.get(p.character_id, "")}
                            if w.strip()) + r")\b", re.I) for p in placements}
    subject = placements[0].character_id if len(placements) == 1 else None
    found: dict[str, str] = {}
    for clause in _CLAUSE.split(beat):
        hits = sorted((m.start(), cid) for cid, rx in pattern.items() if (m := rx.search(clause)))
        if hits:
            subject = hits[0][1]  # the first character named is the clause's subject: "Mia waves at Bolt"
        if subject is None or subject in found:
            continue
        action = match_action(clause)
        if action and action not in GENERIC_ACTIONS:
            found[subject] = action
    for p in placements:
        if p.action in GENERIC_ACTIONS and p.character_id in found:
            p.action = found[p.character_id]  # type: ignore[assignment]


MAX_SCENE_PROPS = 8
SET_DEFAULT_PROPS = {
    "kitchen": ("bowl", "spoon", "bread", "bottle"), "cafe": ("coffee cup", "plant", "menu"),
    "office": ("laptop", "coffee mug", "plant"), "lab": ("flask", "beaker", "laptop"), "home": ("book", "plant", "lamp"),
    "park": ("bench", "tree", "ball"), "street": ("lamp", "car", "sign"),
}
GENERIC_ENTRY = ("idle", "talk")


def derive_scene_props(scenes: list[Scene], shots: list[Shot]) -> None:
    """Add the objects a scene's own story names (beats, dialogue, description) to its prop list.

    The model lists 2-4 props, usually the obvious ones; the beats say more ("stirs the soup with a spoon, serves the
    bowl"). Every kind is added once, after the model's own props, up to ``MAX_SCENE_PROPS``."""
    from forge_blender_runtime.propwords import classify, mentioned

    for sc in scenes:
        if not sc.auto_props:
            continue
        text = " ".join([sc.name, sc.description] + [
            f"{sh.beat} " + " ".join(d.text for d in sh.dialogue) for sh in shots if sh.scene_id == sc.id])
        have = {classify(pr) for pr in sc.props} - {None}
        for word in mentioned(text):
            kind = classify(word)
            if kind not in have and len(sc.props) < MAX_SCENE_PROPS:
                sc.props.append(word)
                have.add(kind)
        for word in SET_DEFAULT_PROPS.get(sc.environment, ()):   # a sparse scene still gets objects worth looking at
            kind = classify(word)
            if len(sc.props) >= 4:
                break
            if kind not in have:
                sc.props.append(word)
                have.add(kind)


BUSINESS_DOES = ("grab", "give", "drop", "place", "throw", "use", "hold")


def _business_word(value: Any) -> str:
    """grab|give|drop|place|throw|use|hold from what the model wrote ("picks up", "hands over", "carry")."""
    from services.story.business import _find_verb

    v = str(value or "").strip().lower().replace("_", " ")
    if v.replace(" ", "_") in BUSINESS_DOES:
        return v.replace(" ", "_")
    found = _find_verb(v)
    return found[1] if found else ""


def derive_business(chars: list[Character], scenes: list[Scene], shots: list[Shot], brief_text: str = "") -> None:
    """Fill in what each character does with the story's objects (``services.story.business``): the model's own
    ``business``/``object``/``to`` first, else what the beat says; then run the film's inventory (who holds what as
    each shot starts) and put every handled object in its scene's props, so a real model is found for it."""
    from services.story.business import PRIORITY, aliases, business_from_beat, handleable, run_inventory

    def in_brief(name: str) -> str:
        """What the client's brief says right after a character's name ("Nadia: Sami's mom, early thirties"): small
        models drop the relation from the role ("supporting"), and the beats still call her "mom"."""
        first = name.split()[-1] if name.split() else name
        m = re.search(r"\b" + re.escape(first) + r"\b[^.\n]{0,80}", brief_text or "", re.I)
        return m.group(0)[len(first):] if m else ""

    names = {c.id: aliases(c.id, c.name, f"{c.role} {in_brief(c.name)}", c.description) for c in chars}
    worn = {a.lower() for c in chars for a in c.accessories}
    props_of = {s.id: [p for p in s.props if handleable(p, worn)] for s in scenes}
    docs = []
    animated = {str(g.get("name", "")).lower() for sh in shots for g in (getattr(sh, "gags", None) or []) if isinstance(g, dict) and g.get("name")}
    for sh in shots:
        cast = [p.character_id for p in sh.characters]
        found = business_from_beat(sh.beat, cast, names, props_of.get(sh.scene_id, []))
        # an object the director animates by hand (a gag prop of that name) is theirs: guessing business for it from the
        # prose would build a second copy of it and walk people to it, which reads as objects and bodies swapping
        found = {cid: b for cid, b in found.items() if str(b.get("object", "")).lower() not in animated}
        biz = {}
        for p in sh.characters:
            own = None
            if p.business and p.object and handleable(p.object, worn):  # never "holds" its own hoodie
                own = {"do": p.business, "object": p.object, **({"to": p.to} if p.to else {})}
                if p.business == "hold" and p.object not in props_of.get(sh.scene_id, []):
                    own = None  # carrying is the inventory's job; a model's "hold" was noise ("asks for money")
            beat = found.get(p.character_id)
            # the beat is what the audience must see: it wins over a model field that says less ("hold" vs "give")
            pick = beat if beat and (own is None or PRIORITY[beat["do"]] > PRIORITY[own["do"]]) else own
            if pick is not None:
                biz[p.character_id] = pick
        for giver, b in list(biz.items()):  # two giving one object to each other: the beat says which one
            other = biz.get(b.get("to", ""))
            if b["do"] == "give" and other and other["do"] == "give" and other["object"] == b["object"] \
                    and other.get("to") == giver:
                said = found.get(giver)
                keep_this = bool(said and said["do"] == "give" and said.get("to") == b.get("to"))
                if not keep_this and not (found.get(b["to"]) or {}).get("do") == "give":
                    keep_this = giver == cast[-1]  # no word either way: the later-listed one (the reply)
                del biz[b["to"] if keep_this else giver]
                break
        for _giver, b in list(biz.items()):  # someone being handed a thing receives it: no grab of their own
            if b["do"] == "give" and b.get("to") in biz and biz[b["to"]]["object"] == b["object"] \
                    and biz[b["to"]]["do"] in ("grab", "hold"):
                del biz[b["to"]]
        docs.append({"cast": cast, "business": biz})
    run_inventory(docs)
    by_id = {s.id: s for s in scenes}
    for sh, doc in zip(shots, docs, strict=True):
        sh.holding = dict(doc["holding"])
        for p in sh.characters:
            b = doc["business"].get(p.character_id)
            p.business, p.object, p.to = (b["do"], b["object"], b.get("to", "")) if b else ("", "", "")
            scene = by_id.get(sh.scene_id)
            if b and scene is not None and b["object"] not in scene.props:
                if len(scene.props) >= MAX_SCENE_PROPS:
                    scene.props.pop()  # a handled object matters more than the last piece of set dressing
                scene.props.insert(0, b["object"])
            if b and b["do"] in ("grab", "give", "drop", "place", "throw") and p.action in ("idle", "talk"):
                p.action = {"grab": "pick_up", "give": "pick_up", "drop": "flinch", "place": "pick_up",
                            "throw": "throw"}[b["do"]]  # type: ignore[assignment]


SEATED_OK = ("idle", "talk", "pick_up", "interact", "nod", "shake_head", "think", "eat", "drink", "fold_arms")


def keep_seated(shots: list[Shot]) -> None:
    """Someone seated when they first appear in a scene (the old man on his box) stays seated in that scene while
    they only talk, nod or take something: small models stand them up for a shot and sit them down again."""
    seated: set[tuple[str, str]] = set()
    seen: set[tuple[str, str]] = set()
    for sh in shots:
        for p in sh.characters:
            key = (sh.scene_id, p.character_id)
            if key not in seen and p.action == "sit":
                seated.add(key)
            seen.add(key)
            if key in seated:
                if p.action in SEATED_OK:
                    p.action = "sit"  # type: ignore[assignment]
                elif p.action != "sit":
                    seated.discard(key)  # they got up and walked: from now on they stand


def stage_entrances(shots: list[Shot]) -> None:
    """A character who first appears in the film walks in (a standing start reads as a slideshow). Characters who were
    given a specific action by the model keep it."""
    seen: set[str] = set()
    for sh in shots:
        for pl in sh.characters:
            if pl.character_id not in seen and pl.action in GENERIC_ENTRY and not pl.acting:
                pl.action = "walk_in"  # type: ignore[assignment]
            seen.add(pl.character_id)


CAMERA_CYCLE = ("push_in", "pan_right", "static", "pan_left", "push_in", "static")


def vary_cameras(shots: list[Shot]) -> None:
    """When most shots are static, give the film camera movement: it opens by pulling out to reveal the set, then
    pushes in, pans and holds in turn. A move the model chose is never changed."""
    if len(shots) < 3 or sum(sh.camera == "static" for sh in shots) < 0.6 * len(shots):
        return
    for i, sh in enumerate(shots):
        if sh.camera == "static":
            sh.camera = "pull_out" if i == 0 else CAMERA_CYCLE[(i - 1) % len(CAMERA_CYCLE)]  # type: ignore[assignment]


_SIZE_ALIASES = {"cu": "close_up", "ecu": "close_up", "mcu": "medium", "ms": "medium", "mid": "medium", "ws": "wide",
                 "ls": "wide", "long": "wide", "establishing": "wide", "ots": "over_shoulder", "2_shot": "two_shot"}


def _framing(sh: dict[str, Any], placements: list[Placement]) -> dict[str, str]:
    """Shot size, subject and angle, repaired: a subject must be in the shot (else the first speaker or the first
    character); single-subject sizes with nobody to frame fall back to the classic framing."""
    said = str(sh.get("shot") or sh.get("shot_size") or sh.get("framing") or "").strip().lower()
    said = re.sub(r"[\s-]+", "_", said).replace("closeup", "close_up").replace("over_the_shoulder", "over_shoulder")
    said = said if said == "two_shot" else re.sub(r"_shot$", "", said)  # "establishing shot", "medium shot"
    size = _SIZE_ALIASES.get(said) or _enum(said, SHOT_SIZES, "")
    angle = _enum(sh.get("angle"), ANGLES, "")
    ids = [p.character_id for p in placements]
    if size == "over_shoulder" and len(ids) < 2:
        size = "close_up"  # nobody's shoulder to look over
    if size == "two_shot" and len(ids) < 2:
        size = "medium"
    subject = _slug(sh.get("subject") or "", "")
    if size in ("close_up", "medium", "over_shoulder") and subject not in ids:
        speakers = [_slug(d.get("character_id") or "", "") for d in _list(sh.get("dialogue")) if isinstance(d, dict)]
        subject = next((c for c in speakers if c in ids), ids[0] if ids else "")
    if size in ("", "wide", "two_shot"):
        subject = ""
    return {"shot": size, "subject": subject, "angle": "" if angle == "eye" else angle}


def estimate_speech_seconds(text: str) -> float:
    """Speech duration estimate (≈2.6 words/second) used before real TTS timing exists."""
    return max(0.8, len(text.split()) / 2.6 + 0.2)


def shot_speech_need(sh: Shot) -> float:
    """Seconds a shot must last to deliver its dialogue (lead-in + lines + gaps + tail)."""
    if not sh.dialogue:
        return 0.0
    return 0.35 + sum(estimate_speech_seconds(d.text) for d in sh.dialogue) + 0.25 * (len(sh.dialogue) - 1) + 0.5


def fit_dialogue(shots: list[Shot], total: float, slack: float = 1.08) -> None:
    """Drop dialogue lines until the film (stretched to fit speech) stays near *total*."""
    def stretched() -> float:
        return sum(max(sh.duration, shot_speech_need(sh)) for sh in shots)

    while stretched() > total * slack:
        over = [(shot_speech_need(sh) - sh.duration, sh) for sh in shots if len(sh.dialogue) > 1
                or (len(sh.dialogue) == 1 and sum(len(x.dialogue) for x in shots) > 1)]
        over = [o for o in over if o[0] > 0]
        if not over:
            break
        _, victim = max(over, key=lambda o: o[0])
        victim.dialogue.pop()


def rebalance_for_speech(shots: list[Shot], floor: float = 1.5) -> None:
    """Move time from shots with slack to shots whose dialogue needs more room (total unchanged)."""
    for _ in range(20):
        needy = [(shot_speech_need(sh) - sh.duration, sh) for sh in shots
                 if shot_speech_need(sh) - sh.duration > 0.05]
        donors = [(sh.duration - max(shot_speech_need(sh), floor), sh) for sh in shots
                  if sh.duration - max(shot_speech_need(sh), floor) > 0.05]
        if not needy or not donors:
            return
        deficit, taker = max(needy, key=lambda x: x[0])
        slack, donor = max(donors, key=lambda x: x[0])
        move = min(deficit, slack)
        taker.duration = round(taker.duration + move, 2)
        donor.duration = round(donor.duration - move, 2)


def rescale_durations(shots: list[Shot], total: float) -> list[Shot]:
    """Scale shot durations so they sum to *total* (floor of 1.5 s per shot)."""
    floor = 1.5
    n = len(shots)
    total = max(total, floor * n)
    current = sum(s.duration for s in shots) or 1.0
    scaled = [max(floor, s.duration * total / current) for s in shots]
    # re-balance after the floor clamp
    for _ in range(5):
        diff = total - sum(scaled)
        if abs(diff) < 0.01:
            break
        adjustable = [i for i, d in enumerate(scaled) if d > floor + 0.01 or diff > 0]
        if not adjustable:
            break
        for i in adjustable:
            scaled[i] = max(floor, scaled[i] + diff / len(adjustable))
    for s, d in zip(shots, scaled, strict=True):
        s.duration = round(d, 2)
    return shots


# ── deterministic fallback (no LLM available) ────────────

_ENV_KEYWORDS = {
    "kitchen": ("kitchen", "chef", "cook", "cooking", "soup", "stove", "recipe", "bake", "baking", "oven"),
    "cafe": ("coffee", "cafe", "café", "barista", "espresso", "latte"),
    "office": ("office", "meeting", "work", "desk", "startup", "software", "business"),
    "street": ("street", "road", "delivery", "bike", "car", "traffic"),
    "home": ("home", "house", "family", "living room", "bedroom"),
    "park": ("park", "garden", "forest", "nature", "picnic", "dog", "tree"),
    "space": ("space", "rocket", "planet", "alien", "galaxy", "astronaut", "star"),
    "lab": ("lab", "science", "experiment", "robot factory", "invent", "research"),
    "city": ("city", "skyline", "urban", "town"),
}


# Place nouns that settle the question when a scene's own name or description uses them ("Kitchen Chaos").
_PLACE_NOUNS = {
    "kitchen": ("kitchen",),
    "cafe": ("cafe", "café", "coffee shop", "coffeehouse"),
    "office": ("office", "meeting room"),
    "home": ("living room", "bedroom", "lounge"),
    "lab": ("lab", "laboratory", "workshop"),
    "park": ("park", "garden", "forest", "meadow"),
    "space": ("space station", "spaceship", "outer space", "planet"),
    "street": ("street", "road", "sidewalk", "alley"),
    "city": ("city", "skyline", "downtown"),
}


def _place_named(text: str) -> str | None:
    t = text.lower()
    for env, nouns in _PLACE_NOUNS.items():
        if any(re.search(r"\b" + re.escape(n) + r"s?\b", t) for n in nouns):
            return env
    return None


def scene_environment(value: Any, name: str, description: str, brief_text: str = "") -> str:
    """The set for a scene. A place the scene itself names wins over the model's pick: small models choose
    "home" for a scene they call "Kitchen Chaos" when the list they were shown had no kitchen."""
    named = _place_named(f"{name} {description}")
    if named:
        return named
    return _enum(value, ENVIRONMENTS, guess_environment(f"{name} {description} {brief_text}"))


def guess_environment(text: str) -> str:
    t = text.lower()
    for env, words in _ENV_KEYWORDS.items():
        if any(w in t for w in words):
            return env
    return "generic"


def template_storyboard(
    brief_text: str,
    *,
    duration: float,
    style: str = "",
    brand_colors: list[str] | None = None,
    title: str = "",
) -> Storyboard:
    """Deterministic three-act storyboard used when no LLM is reachable."""
    env = guess_environment(f"{brief_text} {style}")
    brand = [c for c in (_hex(c, "") for c in (brand_colors or [])) if c]
    kind = "robot" if re.search(r"robot|android|machine|bot\b", brief_text, re.I) else "human"
    hero_name = "Robo" if kind == "robot" else "Alex"
    short = brief_text.strip().rstrip(".")
    short = short[:140]
    raw = {
        "title": title or "Untitled Animation",
        "logline": short,
        "style_guide": {"style": style or "friendly 3D-cartoon look", "mood": "warm"},
        "music": {"mood": "upbeat", "tempo": 112},
        "characters": [
            {
                "id": "hero",
                "name": hero_name,
                "role": "protagonist",
                "kind": kind,
                "description": f"The hero of the story: {short}",
                "personality": "cheerful, determined",
                "colors": {"primary": brand[0] if brand else "#FF7A00"},
                "voice": "neutral" if kind == "robot" else "male",
            },
            {
                "id": "friend",
                "name": "Mia",
                "role": "supporting",
                "kind": "human",
                "description": "A friendly companion who needs help.",
                "personality": "curious, warm",
                "colors": {"primary": "#3A86FF", "secondary": brand[1] if len(brand) > 1 else "#1B263B"},
                "voice": "female",
            },
        ],
        "scenes": [{"id": "main", "name": "Main scene", "description": short, "environment": env,
                    "time_of_day": "morning", "props": ["plant", "lamp"]}],
        "shots": [
            {"scene_id": "main", "duration": 4, "camera": "push_in", "beat": "Introduce the hero",
             "characters": [{"character_id": "hero", "position": "center", "action": "walk_in", "emotion": "happy"}],
             "dialogue": [{"character_id": "hero", "text": "Hi there! Let me show you something great."}]},
            {"scene_id": "main", "duration": 5, "camera": "pan_right", "beat": "The challenge",
             "characters": [
                 {"character_id": "friend", "position": "left", "action": "think", "emotion": "surprised"},
                 {"character_id": "hero", "position": "right", "action": "talk", "emotion": "excited"}],
             "dialogue": [
                 {"character_id": "friend", "text": "Oh no, there is so much to do today!"},
                 {"character_id": "hero", "text": "Don't worry. I've got this!"}]},
            {"scene_id": "main", "duration": 6, "camera": "pull_out", "beat": "Resolution",
             "characters": [
                 {"character_id": "hero", "position": "left", "action": "celebrate", "emotion": "excited"},
                 {"character_id": "friend", "position": "right", "action": "wave", "emotion": "happy"}],
             "dialogue": [{"character_id": "friend", "text": "You did it. Thank you so much!"}]},
        ],
    }
    return coerce_storyboard(raw, duration=duration, brief_text=brief_text, brand_colors=brand)
