"""How a line is said (pure Python): a feeling -> what the voice engine and the post-processing do with it.

A storyboard line may name its ``emotion``. If it does not, the speaker's own feeling at that moment is used (the acting
beat's face when there is one, else the shot's emotion), and the off-screen narrator tells the story in the feeling of
whoever the shot is about, more gently than the character feels it.

Chatterbox has two controls that matter: ``exaggeration`` (how dramatic) and ``cfg_weight`` (lower = slower, freer,
more human pacing). Speed, pitch and loudness are shaped afterwards, the way a voice director asks for "smaller" or
"bigger": a sad line is slower, lower and quieter; an excited one is faster, higher and louder.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Delivery:
    exaggeration: float = 0.55
    cfg_weight: float = 0.45
    temperature: float = 0.8
    speed: float = 1.0       # 1 = as spoken; applied after the engine, keeps the pitch
    pitch: float = 0.0       # semitones on top of the character's own pitch
    gain_db: float = 0.0


DELIVERIES: dict[str, Delivery] = {
    "neutral": Delivery(0.5, 0.5, 0.75),
    "happy": Delivery(0.8, 0.4, 0.85, 1.03, 0.6, 1.0),
    "excited": Delivery(1.15, 0.3, 0.9, 1.08, 1.2, 2.5),
    "sad": Delivery(0.85, 0.28, 0.75, 0.9, -0.9, -1.5),
    "crying": Delivery(1.2, 0.25, 0.85, 0.88, 0.4, 0.0),
    "afraid": Delivery(1.0, 0.3, 0.9, 1.06, 0.9, -1.5),
    "scared": Delivery(1.0, 0.3, 0.9, 1.06, 0.9, -1.5),
    "angry": Delivery(1.1, 0.35, 0.85, 1.02, -0.3, 3.0),
    "surprised": Delivery(1.15, 0.3, 0.9, 1.05, 1.6, 2.0),
    "thinking": Delivery(0.6, 0.35, 0.75, 0.92, -0.2, -1.0),
    "gentle": Delivery(0.65, 0.35, 0.7, 0.94, 0.0, -1.0),
    "whisper": Delivery(0.55, 0.35, 0.7, 0.93, 0.0, -3.5),
    "shout": Delivery(1.3, 0.3, 0.9, 1.05, 1.0, 4.0),
    "giggly": Delivery(1.3, 0.3, 0.95, 1.08, 1.5, 1.5),
    "proud": Delivery(0.95, 0.38, 0.85, 0.98, 0.5, 2.0),
    "determined": Delivery(0.9, 0.4, 0.8, 1.0, -0.2, 1.5),
    "story": Delivery(0.7, 0.42, 0.8, 0.98, 0.0, 0.0),
}
# The painted faces (services.render.face_atlas) and how each sounds.
FACE_FEELING = {"happy": "happy", "laugh": "giggly", "grin": "happy", "love": "happy", "wink": "happy", "excited": "excited",
                "starstruck": "excited", "shocked": "surprised", "surprised": "surprised", "sad": "sad", "pout": "sad",
                "crying": "crying", "scared": "scared", "worried": "afraid", "angry": "angry", "confused": "thinking",
                "thinking": "thinking", "determined": "determined", "dizzy": "thinking", "knocked_out": "sad", "neutral": "neutral"}
# The narrator tells the feeling; it does not have it.
NARRATOR_FEELING = {"sad": "gentle", "crying": "gentle", "afraid": "gentle", "scared": "gentle", "excited": "excited",
                    "surprised": "excited", "giggly": "happy", "angry": "story", "shout": "excited", "thinking": "story",
                    "neutral": "story", "determined": "story", "happy": "happy", "proud": "happy"}


# Chatterbox Turbo is acted with a tag instead of exaggeration (measured 2026-11-24 on our own characters: 2.5x faster in
# 3.35 GB instead of 3.72, closer to each character's reference voice, and [whispering] really whispers). Angry and shout
# get no tag: the speed, pitch and loudness above still colour them, and a film for 3 to 7 year olds has no yelling.
ACTING_MODEL = "turbo"
TURBO_TAGS = {"happy": "[happy]", "excited": "[happy]", "proud": "[happy]", "surprised": "[surprised]", "afraid": "[fear]",
              "scared": "[fear]", "crying": "[crying]", "sad": "[sigh]", "whisper": "[whispering]", "giggly": "[chuckle]",
              "story": "[narration]"}


def delivery_for(feeling: str) -> Delivery:
    return DELIVERIES.get(feeling, DELIVERIES["neutral"])


def _face_at(placement: Mapping[str, Any], t: float) -> str:
    """The speaker's feeling at *t*: the last acting beat with a face, else the shot's emotion."""
    face = ""
    for beat in sorted(placement.get("acting") or [], key=lambda b: float(b.get("t", 0))):
        if float(beat.get("t", 0)) <= t + 0.15 and beat.get("face"):
            face = str(beat["face"])
    return FACE_FEELING.get(face, "") or str(placement.get("emotion") or "neutral")


def feeling_of(line: Mapping[str, Any], shot: Mapping[str, Any], *, offscreen: bool, t: float = 0.0) -> str:
    """What this line feels like. *shot*'s ``characters`` are the placements; *t* is when the line starts."""
    named = str(line.get("emotion") or "")
    if named in DELIVERIES:
        return named
    placements: Sequence[Mapping[str, Any]] = shot.get("characters") or []
    if offscreen:
        lead = next(iter(placements), None)
        felt = _face_at(lead, t) if lead else "neutral"
        return NARRATOR_FEELING.get(felt, "story")
    me = next((p for p in placements if p.get("character_id") == line.get("character_id")), None)
    return _face_at(me, t) if me else "neutral"


def args_for(feeling: str) -> dict[str, Any]:
    known = feeling if feeling in DELIVERIES else "neutral"
    return {"emotion": feeling, **asdict(delivery_for(feeling)), "model": ACTING_MODEL, "tag": TURBO_TAGS.get(known, "")}


__all__ = ["ACTING_MODEL", "DELIVERIES", "Delivery", "FACE_FEELING", "TURBO_TAGS", "args_for", "delivery_for", "feeling_of"]
