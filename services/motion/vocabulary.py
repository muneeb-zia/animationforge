"""The Director's action vocabulary: every word the story may use for what a character does in a shot.

Phase 4 acceptance (architecture §15): *every action word used by the Director maps to a clip or generated
motion*. This table is where that is true by construction, and ``tests/unit/test_motion_vocabulary.py`` checks
it against the story schema, the motion-library config and the procedural animator:

* ``clip``      — the library clip (``config/motion_library.yaml``) that performs it, or ``None`` when our own
                  procedural animation is the better performance (wave, jump, celebrate, think);
* ``timing``    — ``loop`` (for the whole shot), ``once`` (a one-shot that grows out of the idle and settles
                  back into it), ``travel`` (walk/run onto the mark at the clip's measured stride speed);
* ``fallback``  — the procedural action used when the library is not installed (T0 servers, fresh machines)
                  and by the 2D renderer — so a film always renders, whatever is installed;
* ``arms``      — how much the clip occupies the arms (1 = speech gestures are not layered on top);
* ``synonyms``  — free-text phrases that mean this action (the LLM writes "sips her coffee": that is ``drink``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Timing = Literal["loop", "once", "travel"]

# The procedural animator's own repertoire (forge_blender_runtime.motion.ACTIONS, the 2D renderer's too).
PROCEDURAL = ("idle", "walk_in", "wave", "jump", "talk", "celebrate", "think")


@dataclass(frozen=True)
class ActionSpec:
    word: str
    clip: str | None
    timing: Timing
    fallback: str
    arms: float
    synonyms: tuple[str, ...]


_TABLE = [
    ActionSpec("idle", "idle", "loop", "idle", 0.0, ("stand", "stands", "wait", "waits", "stay", "listen", "rest")),
    ActionSpec("talk", "talk", "loop", "talk", 1.0, ("speak", "say", "says", "explain", "chat", "tell", "ask",
                                                    "reply", "answer", "discuss", "argue")),
    ActionSpec("walk_in", "walk", "travel", "walk_in", 1.0, ("walk", "walks", "walking", "enter", "enters", "arrive",
                                                             "arrives", "come in", "approach", "stroll", "step in")),
    ActionSpec("run_in", "jog", "travel", "walk_in", 1.0, ("run", "runs", "running", "rush", "rushes", "hurry",
                                                           "dash", "sprint", "jog", "race", "burst in")),
    ActionSpec("wave", None, "loop", "wave", 0.8, ("greet", "greets", "hello", "goodbye", "bye", "hi", "waving")),
    ActionSpec("jump", None, "loop", "jump", 0.7, ("hop", "leap", "leaps", "bounce", "jumps", "spring")),
    ActionSpec("celebrate", None, "loop", "celebrate", 1.0, ("cheer", "cheers", "hooray", "victory", "triumph",
                                                             "yay", "rejoice")),
    ActionSpec("think", None, "loop", "think", 1.0, ("ponder", "ponders", "wonder", "consider", "puzzled",
                                                     "contemplate", "contemplates", "thinking")),
    ActionSpec("dance", "dance", "loop", "celebrate", 1.0, ("dances", "dancing", "groove", "boogie", "party")),
    ActionSpec("nod", "nod", "loop", "talk", 0.0, ("nods", "agree", "agrees", "yes", "approve", "nodding")),
    ActionSpec("shake_head", "shake_head", "loop", "talk", 0.0, ("no", "disagree", "disagrees", "refuse", "deny",
                                                                 "decline", "shakes head")),
    ActionSpec("fold_arms", "fold_arms", "loop", "idle", 1.0, ("cross arms", "crosses arms", "arms crossed",
                                                               "impatient", "skeptical", "sulk", "stern")),
    ActionSpec("phone_call", "phone_call", "loop", "talk", 1.0, ("phone", "call", "calls", "on the phone",
                                                                 "telephone", "rings")),
    ActionSpec("pick_up", "pick_up", "once", "idle", 1.0, ("pick", "picks up", "grab", "grabs", "take", "takes",
                                                           "lift", "collect", "serve", "serves", "serving", "offer",
                                                           "offers", "give", "gives", "deliver", "delivers")),
    ActionSpec("interact", "interact", "once", "idle", 1.0, ("press", "presses", "button", "use", "uses",
                                                             "operate", "switch", "open the door", "type",
                                                             "stir", "stirs", "stirring", "cook", "cooks", "cooking",
                                                             "chop", "chops", "chopping", "mix", "mixes", "prepare",
                                                             "prepares", "preparing", "season", "seasons", "pour",
                                                             "pours", "wash", "washes", "work", "working")),
    ActionSpec("push", "push", "loop", "idle", 1.0, ("pushes", "shove", "heave")),
    ActionSpec("eat", "eat", "once", "idle", 1.0, ("eats", "bite", "taste", "snack", "munch")),
    ActionSpec("drink", "eat", "once", "idle", 1.0, ("drinks", "sip", "sips", "gulp", "coffee", "tea")),
    ActionSpec("throw", "throw", "once", "idle", 1.0, ("throws", "toss", "tosses", "pitch", "hurl", "fling")),
    ActionSpec("flinch", "flinch", "once", "idle", 1.0, ("startled", "recoil", "gasp", "shocked", "scared",
                                                         "flinches", "jumps back", "panic", "panics", "drop",
                                                         "drops", "burn", "burns", "spill", "spills", "trip")),
    ActionSpec("crouch", "crouch", "loop", "idle", 1.0, ("hide", "hides", "squat", "duck", "ducks", "sneak")),
    ActionSpec("repair", "repair", "once", "think", 1.0, ("fix", "fixes", "mend", "tinker", "kneel", "build")),
    # seated for the whole shot (on a bench, a crate, the kerb); a seated speaker plays the seated-talk loop
    ActionSpec("sit", "sit_idle", "loop", "idle", 0.0, ("sits", "sitting", "seated", "sit down", "sits down",
                                                        "sat", "huddled", "slumped")),
]

ACTIONS: dict[str, ActionSpec] = {a.word: a for a in _TABLE}
ACTION_WORDS: tuple[str, ...] = tuple(ACTIONS)

# IR clip URIs. The seven Phase-2 words keep their URIs, so stored projects keep their IR and cache keys.
ACTION_CLIPS: dict[str, str] = {w: f"motion://lib/{'talk_gesture' if w == 'talk' else w}" for w in ACTION_WORDS}
ACTION_OF_CLIP: dict[str, str] = {uri.rsplit("/", 1)[-1]: w for w, uri in ACTION_CLIPS.items()}


def procedural_for(word: str) -> str:
    """The procedural action that stands in for *word* without the library (and in the 2D renderer)."""
    spec = ACTIONS.get(word)
    return spec.fallback if spec else "idle"


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z]+", " ", text.lower()).strip() + " "


def match_action(text: str) -> str | None:
    """The action a free-text phrase describes, or None. Exact words win, then the longest synonym found as whole
    words ("crosses arms" beats "arms"), so the choice is deterministic and explainable."""
    t = _norm(text)
    if not t.strip():
        return None
    word = t.strip().replace(" ", "_")
    if word in ACTIONS:
        return word
    best: tuple[int, int, str] | None = None
    for i, spec in enumerate(_TABLE):
        for phrase in (spec.word.replace("_", " "), *spec.synonyms):
            # a verb as stories write it: "waves", "gasps", "reaches" ("s"/"es" on the phrase's last word)
            if any(v in t for v in (_norm(phrase), _norm(phrase + "s"), _norm(phrase + "es"))):
                key = (len(phrase), -i, spec.word)
                if best is None or key > best:
                    best = key
    return best[2] if best else None
