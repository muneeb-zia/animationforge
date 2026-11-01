"""The Director: what a capable story model (Claude) is told, and the exact shape it must answer in.

The local model's prompt (``services.story.SYSTEM_PROMPT``) is a list of rules sized for a 4B model. A frontier model
can use the craft itself, so this prompt teaches it the way a senior animator would brief a new story artist: what
makes a 20-60 second film read (the silent-film test, one hero object with an arc, a turn the audience can see), the
shot grammar a film crew uses, how characters act and react — and, just as important, exactly what this engine can put
on screen, so that every idea it has survives the trip through the 3D pipeline.

The answer is constrained by ``storyboard_schema()`` (structured outputs): every enum is the engine's own vocabulary,
so an action, camera move, framing or emotion the renderer cannot perform cannot be written. ``coerce_storyboard``
still runs on the result; the schema guarantees the shape, the coercion the story's internal consistency.
"""

from __future__ import annotations

import json
from typing import Any

from services.motion.vocabulary import ACTION_WORDS
from services.story.schemas import (
    ACCENTS,
    ANGLES,
    BUSINESS_DOES,
    CAMERAS,
    EMOTIONS,
    ENVIRONMENTS,
    KINDS,
    POSITIONS,
    SHOT_SIZES,
    TIMES,
    VOICES,
)

AGES = ("child", "teen", "adult", "elder")
BUILDS = ("slim", "average", "heavy")
MUSIC_MOODS = ("upbeat", "calm", "dramatic", "playful", "mysterious")

# What each action looks like on screen (services.motion.vocabulary: a library clip or our procedural performance).
ACTION_NOTES = {
    "idle": "stands, breathing, weight shifts — a listener who is not reacting",
    "talk": "conversational gestures while speaking (layered automatically on whoever has a line)",
    "walk_in": "walks onto the mark (entrances, crossing to someone)",
    "run_in": "jogs onto the mark (urgency, late, excited)",
    "wave": "a big friendly wave", "jump": "hops on the spot (joy, surprise)",
    "celebrate": "arms up, cheering", "think": "hand to chin, pondering",
    "dance": "dances on the spot", "nod": "nods (agrees, listens warmly)",
    "shake_head": "shakes the head (no, disbelief, despair)", "fold_arms": "arms crossed (stern, sceptical, waiting)",
    "phone_call": "talks on a phone", "pick_up": "reaches down/forward and picks something up (the grab/give arm)",
    "interact": "works with the hands at waist height: stirs, types, presses, cooks",
    "push": "pushes something heavy", "eat": "brings food to the mouth", "drink": "drinks from a cup",
    "throw": "an overarm throw", "flinch": "a startled recoil (shock, a drop, a spill, a fright)",
    "crouch": "crouches low (hides, looks at something on the ground)",
    "repair": "kneels and fixes something", "sit": "seated for the whole shot (bench, kerb, crate); may talk",
}

DIRECTOR_PROMPT = """You are the director and head of story on a small animation team. A client gives you a brief; you
turn it into the storyboard for a short 3D animated film that our pipeline renders automatically: Blender builds the
characters and sets, a motion library animates them, a voice model speaks the lines. Your storyboard is the only
creative input the film gets, so everything the audience should feel has to be in it.

# What makes a short film work

The silent-film test. Turn the sound off: the audience must still understand who wants what, what goes wrong and how
it ends. Dialogue adds personality and wit; it never carries the plot. If a story turn exists only in a line of
dialogue, find the action that shows it: a character walks over, hands something over, drops it, refuses it, sits
down beside someone. "I forgive you" is weaker than a hand-over of the thing that was taken.

Structure for 20-60 seconds. Shot 1 shows the place and the want within three seconds. Then one complication, a turn
the audience can see, and an ending that shows the change — the character who started alone ends with someone, the
proud one laughs at himself. Aim for one clear idea per shot; a shot that only repeats the last one should go.

A hero object with an arc. Short films live on one object that matters: the coins, the soup, the letter, the ball. It
is introduced, it is wanted, it changes hands or is lost or broken on screen, and its last appearance pays it off.
Every hand-over the story depends on must be written as business (below), or it will not be animated.

Characters you can tell apart in silhouette. Give each a different age and build where the brief allows it (a
grandmother and her grandson really are different heights here), clearly different colours, and one personality trait
that shows in what they do and how they speak. Every person or creature the brief mentions is a character; never drop
one and never invent a replacement.

Acting is reacting. Whoever is listening reacts: nods, shakes the head, folds the arms, flinches, thinks. "idle" and
"talk" are the absence of acting; use them only when stillness is the point. Emotions should travel across the film
(proud to crushed to grateful), and the face shows them: give each character the emotion of the moment, not of the film.

Lines that sound like people. At most 14 words, usually fewer. Each character speaks in their own voice; subtext beats
explanation; never describe what we can see. A shot with no line at all — a look, a held beat after a disaster — is
often the strongest shot in the film. Speech takes about 0.4 s per word plus a breath, and shots stretch to fit their
lines, so a wordy film runs long and loses its timing.

# Shot grammar

Choose a framing for every shot ("shot") and say whose shot it is ("subject") when it is about one person:
- wide: establishes the place and who is where. Open on it; return to it for the ending or after a big change.
- two_shot: both characters, the relationship. Good for a hand-over, an argument, a shared laugh.
- medium: one character waist-up. Gestures and business read clearly.
- close_up: one face. Reactions, decisions, realisations; it lands hardest right after the action it reacts to.
- over_shoulder: past the listener onto the speaker's face. The workhorse of a conversation.
Move closer as tension rises and further away as it resolves; avoid the same framing on the same subject twice in a
row (it reads as a jump cut). "angle": "low" makes the subject loom (pride, menace, triumph), "high" makes them small
(defeat, loneliness, shame); "eye" otherwise. Use angles sparingly, where they mean
something.
Camera moves should be motivated: push_in for a realisation or rising emotion, pull_out for a reveal or an ending,
pan_left / pan_right to follow a cross or reveal who is there, static for comedy timing and calm.

# What this engine can put on screen (and only this)

Places ("environment"): {environments}. One to three scenes; time of day {times}.
Characters: humans, robots or creatures; 2 or 3 of them. Age child|teen|adult|elder and build slim|average|heavy change
the body (a child is two thirds of an adult's height). Accessories the models can wear: glasses, chef hat, hat, cap,
helmet, crown, tie, bow tie, scarf, apron, backpack, headphones, badge, beard, moustache, coat, cloak, robe.
Positions: left, center, right; never two characters on one position in a shot. A character keeps their side of the
frame within a scene (screen direction); the engine walks them to wherever the business needs them.
Actions — exactly one per character per shot:
{actions}
Business — what a character does with one of the story's objects in a shot (the engine walks them there, puts the
object in the right hand at the right moment, flies it, spills it):
  grab = picks it up · give = hands it to "to" (the receiver must be in the same shot; the giver walks over) ·
  drop = drops it (it falls, bounces; liquids spill) · place = puts it down · throw = throws it ·
  use = eats / drinks / reads it · hold = carries it.
  Pair business with a fitting action: give/grab -> pick_up, drop -> flinch, use -> eat or drink, throw -> throw.
  Objects are small, everyday, holdable things named by their plain noun ("coins", "bread", "soup bowl", "letter",
  "flower", "gift box", "key", "ball", "book", "cup", "phone", "apple"). Clothing, furniture and places cannot be
  handled. Something one character holds at the end of a shot is still in their hand in the next shot.
Props ("props" on a scene): 2-5 objects that are seen or used, by their everyday noun; include every business object.
The beat ("beat") says in one plain sentence what happens, naming characters and objects exactly as the business does
("Rose gives the bread to Bolt") — the engine cross-checks the two.
Emotions: {emotions}. Cameras: {cameras}. Framings: {shots}. Music mood: {music}.

# Format

About {n_shots} shots (between {lo} and {hi}), total about {duration} seconds, each 2.5-6 s. Ids are short lowercase
words; use them exactly. Speakers must be in their shot's "characters". Leave "subject" empty for wide and two_shot,
"to" empty unless the business is give, "business" and "object" empty when the character handles nothing.
Use the brand colours for the hero when the brief gives them.

Here is a storyboard we made and rendered that works — study the craft, not the plot; never reuse it:
{example}"""


# A film we rendered and reviewed (the soup story of the demo sprint), with the framing it deserved.
EXAMPLE: dict[str, Any] = {
    "title": "The Soup Disaster",
    "logline": "A proud chef drops his best soup in front of the toughest critic in town, and learns kindness tastes "
               "better.",
    "style_guide": {"style": "pixar_like", "mood": "warm, funny"},
    "music": {"mood": "playful", "tempo": 112},
    "characters": [
        {"id": "bolt", "name": "Chef Bolt", "role": "chef", "kind": "human", "age": "adult", "build": "heavy",
         "description": "A proud, round young chef with a tall white chef hat and a red apron",
         "personality": "proud, clumsy, big-hearted",
         "colors": {"primary": "#F4F4F0", "secondary": "#2B2D42", "accent": "#E63946"}, "voice": "male",
         "accent": "american", "accessories": ["chef hat", "apron"]},
        {"id": "rose", "name": "Grandma Rose", "role": "food critic", "kind": "human", "age": "elder", "build": "slim",
         "description": "A tiny grandmother food critic with round glasses and a purple cardigan",
         "personality": "strict but kind",
         "colors": {"primary": "#7B2CBF", "secondary": "#3C3C3C", "accent": "#FFD166"}, "voice": "female",
         "accent": "british", "accessories": ["glasses"]},
    ],
    "scenes": [{"id": "kitchen", "name": "Restaurant kitchen", "description": "A bright restaurant kitchen at midday",
                "environment": "kitchen", "time_of_day": "day", "props": ["soup bowl", "bread", "soup pot"]}],
    "shots": [
        {"scene_id": "kitchen", "duration": 4.5, "shot": "wide", "subject": "", "angle": "eye", "camera": "pull_out",
         "beat": "Grandma Rose waits at the counter with her arms folded",
         "characters": [{"character_id": "rose", "position": "right", "action": "fold_arms", "emotion": "neutral",
                         "business": "", "object": "", "to": ""}],
         "dialogue": [{"character_id": "rose", "text": "Forty years of tasting. Impress me, young man."}]},
        {"scene_id": "kitchen", "duration": 4.5, "shot": "two_shot", "subject": "", "angle": "eye",
         "camera": "pan_right",
         "beat": "Chef Bolt proudly carries the soup bowl, trips and drops it, and the soup spills everywhere",
         "characters": [{"character_id": "bolt", "position": "left", "action": "flinch", "emotion": "surprised",
                         "business": "drop", "object": "soup bowl", "to": ""},
                        {"character_id": "rose", "position": "right", "action": "fold_arms", "emotion": "surprised",
                         "business": "", "object": "", "to": ""}],
         "dialogue": [{"character_id": "bolt", "text": "My famous tomato soup! Oh no, no, no!"}]},
        {"scene_id": "kitchen", "duration": 4.0, "shot": "close_up", "subject": "bolt", "angle": "high",
         "camera": "push_in", "beat": "Bolt stares at the spill, heartbroken, and shakes his head",
         "characters": [{"character_id": "bolt", "position": "left", "action": "shake_head", "emotion": "sad",
                         "business": "", "object": "", "to": ""}],
         "dialogue": [{"character_id": "bolt", "text": "That was my last pot. I'm finished."}]},
        {"scene_id": "kitchen", "duration": 2.5, "shot": "close_up", "subject": "rose", "angle": "eye",
         "camera": "static", "beat": "Rose looks at him and her stern face softens",
         "characters": [{"character_id": "rose", "position": "right", "action": "think", "emotion": "thinking",
                         "business": "", "object": "", "to": ""}],
         "dialogue": []},
        {"scene_id": "kitchen", "duration": 5.0, "shot": "two_shot", "subject": "", "angle": "eye",
         "camera": "static", "beat": "Grandma Rose walks over and gives the bread to Bolt",
         "characters": [{"character_id": "rose", "position": "right", "action": "pick_up", "emotion": "happy",
                         "business": "give", "object": "bread", "to": "bolt"},
                        {"character_id": "bolt", "position": "left", "action": "idle", "emotion": "surprised",
                         "business": "", "object": "", "to": ""}],
         "dialogue": [{"character_id": "rose", "text": "Every great chef drops a soup. Here, share my bread."}]},
        {"scene_id": "kitchen", "duration": 4.0, "shot": "wide", "subject": "", "angle": "eye", "camera": "pull_out",
         "beat": "Bolt eats the bread and laughs with Rose",
         "characters": [{"character_id": "bolt", "position": "left", "action": "eat", "emotion": "happy",
                         "business": "use", "object": "bread", "to": ""},
                        {"character_id": "rose", "position": "right", "action": "celebrate", "emotion": "happy",
                         "business": "", "object": "", "to": ""}],
         "dialogue": [{"character_id": "bolt", "text": "Best bread I ever had. Thank you, Rose!"}]},
    ],
}


def shot_count(duration: float) -> tuple[int, int, int]:
    """(target, fewest, most) shots for a film of *duration* seconds."""
    n = max(3, min(12, round(duration / 4)))
    return n, max(3, n - 2), min(14, n + 2)


def system_prompt(duration: float) -> str:
    """The Director's brief for a film of *duration* s. Same duration, same bytes (the prompt cache keys on them)."""
    n, lo, hi = shot_count(duration)
    actions = "\n".join(f"  {w} = {ACTION_NOTES.get(w, w)}" for w in ACTION_WORDS)
    return DIRECTOR_PROMPT.format(
        environments=", ".join(ENVIRONMENTS), times="|".join(TIMES), actions=actions,
        emotions=", ".join(EMOTIONS), cameras=", ".join(CAMERAS), shots=", ".join(SHOT_SIZES),
        music=", ".join(MUSIC_MOODS), n_shots=n, lo=lo, hi=hi, duration=int(duration),
        example=json.dumps(EXAMPLE, ensure_ascii=False, separators=(",", ":")))


def brief_message(brief: dict[str, Any], duration: float, feedback: str = "") -> str:
    """The client's brief as the user turn (the volatile part of the request, after the cached system prompt)."""
    brand = brief.get("brand") or {}
    fields = {
        "project_name": brief.get("project_name"),
        "brief": brief.get("brief") or brief.get("text"),
        "style": brief.get("style"),
        "audience": brief.get("audience"),
        "tone": brand.get("tone"),
        "brand_colors": brand.get("colors"),
        "duration_seconds": duration,
        "spoken_dialogue": bool(brief.get("voice", True)),
    }
    text = "Client brief:\n" + json.dumps({k: v for k, v in fields.items() if v not in (None, "", [])},
                                          ensure_ascii=False, indent=1)
    if not brief.get("voice", True):
        text += "\n\nThis film has no voices: tell the story entirely through action (leave dialogue empty)."
    if feedback:
        text += f"\n\nThe client rejected the previous draft. Their feedback, which wins over everything else:\n{feedback}"
    return text


def review_message(notes: list[str]) -> str:
    """The director's notes on a draft: what to fix in the revision."""
    lines = "\n".join(f"- {n}" for n in notes)
    return ("Notes from the story review of your draft. Revise the storyboard to address them, keeping what already "
            "works (and keeping the ids stable). Reply with the full revised storyboard.\n" + lines)


# ── Response schema (structured outputs) ─────────────────


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _enum(values: tuple[str, ...] | list[str]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


_STR = {"type": "string"}


def storyboard_schema() -> dict[str, Any]:
    """JSON schema of the Director's answer: the storyboard shape ``coerce_storyboard`` reads, with every value the
    engine understands as an enum. Every field is required (structured outputs need it); "" means "none"."""
    colors = _obj({"primary": _STR, "secondary": _STR, "accent": _STR})
    character = _obj({
        "id": _STR, "name": _STR, "role": _STR, "kind": _enum(KINDS), "age": _enum(AGES), "build": _enum(BUILDS),
        "description": _STR, "personality": _STR, "colors": colors, "voice": _enum(VOICES),
        "accent": _enum(ACCENTS), "accessories": {"type": "array", "items": _STR}})
    scene = _obj({
        "id": _STR, "name": _STR, "description": _STR, "environment": _enum(ENVIRONMENTS),
        "time_of_day": _enum(TIMES), "props": {"type": "array", "items": _STR}})
    placement = _obj({
        "character_id": _STR, "position": _enum(POSITIONS), "action": _enum(ACTION_WORDS),
        "emotion": _enum(EMOTIONS), "business": _enum(("", *BUSINESS_DOES)), "object": _STR, "to": _STR})
    line = _obj({"character_id": _STR, "text": _STR})
    shot = _obj({
        "scene_id": _STR, "duration": {"type": "number"}, "shot": _enum(SHOT_SIZES), "subject": _STR,
        "angle": _enum(ANGLES), "camera": _enum(CAMERAS), "beat": _STR,
        "characters": {"type": "array", "items": placement}, "dialogue": {"type": "array", "items": line}})
    return _obj({
        "title": _STR, "logline": _STR,
        "style_guide": _obj({"style": _STR, "mood": _STR}),
        "music": _obj({"mood": _enum(MUSIC_MOODS), "tempo": {"type": "integer"}}),
        "characters": {"type": "array", "items": character},
        "scenes": {"type": "array", "items": scene},
        "shots": {"type": "array", "items": shot}})


__all__ = ["DIRECTOR_PROMPT", "EXAMPLE", "brief_message", "review_message", "shot_count", "storyboard_schema",
           "system_prompt"]
