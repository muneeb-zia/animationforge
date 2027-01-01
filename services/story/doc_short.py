"""A documentary Short as the director writes it, and the review it must pass before anything is filmed.

The director writes what is said and what is seen, in named words like an episode's storyboard:

    {"picture": "door", "until": [0, "and"], "move": "crash_in", "weather": ["rain"], "lightning": [0.2]}

``expand`` turns that into the settings forge-plates films. ``until`` is ``[line, word]``, ``[line]`` for the end of a line, or ``null`` for the end of the
film. A shot that names no move gets one here, never the same as the shot before. A shot may still carry a raw ``doc``: the older Blender films do.
"""

from __future__ import annotations

import copy
import re
from typing import Any

MOVES: dict[str, dict[str, Any]] = {
    "crash_in": {"zoom": [1.02, 1.42], "parallax": 0.05, "dolly": 0.2},
    "push_in": {"zoom": [1.05, 1.22], "parallax": 0.04},
    "slow_push": {"zoom": [1.04, 1.12], "parallax": 0.025},
    "pull_out": {"zoom": [1.26, 1.06], "parallax": 0.03},
    "drift_left": {"zoom": [1.14, 1.18], "pan": [[0.03, 0.0], [-0.03, 0.0]], "parallax": 0.06},
    "drift_right": {"zoom": [1.14, 1.18], "pan": [[-0.03, 0.0], [0.03, 0.0]], "parallax": 0.06},
    "rise": {"zoom": [1.14, 1.18], "pan": [[0.0, 0.04], [0.0, -0.04]], "parallax": 0.03},
    "sink": {"zoom": [1.14, 1.18], "pan": [[0.0, -0.04], [0.0, 0.04]], "parallax": 0.03},
    "vertigo": {"zoom": [1.04, 1.26], "parallax": 0.02, "dolly": 0.38},
    "hold": {"zoom": [1.08, 1.1], "parallax": 0.015},
}
AUTO_MOVES = ("push_in", "drift_right", "pull_out", "rise", "slow_push", "drift_left", "sink")

WEATHER: dict[str, dict[str, Any]] = {
    "rain": {"kind": "rain", "amount": 1.0, "gain": 0.34},
    "light_rain": {"kind": "rain", "amount": 0.5, "gain": 0.25},
    "snow": {"kind": "snow", "amount": 0.8, "gain": 0.4},
    "mist": {"kind": "mist", "amount": 0.4, "speed": 1.0},
    "sea_spray": {"kind": "mist", "amount": 0.45, "speed": 2.2},
    "haze": {"kind": "mist", "amount": 0.3, "speed": 0.7, "low": False},
    "dust": {"kind": "dust", "amount": 0.8, "gain": 0.4},
    "embers": {"kind": "embers", "amount": 0.8, "gain": 0.5},
}

DEFAULTS: dict[str, Any] = {
    # calmer than it was (0.55 exaggeration, 8% faster): the Shorts' sound was "too much" (2026-11-15)
    "voice": {"character": "doc_narrator", "kokoro": "bm_george", "exaggeration": 0.35, "cfg_weight": 0.5, "temperature": 0.6, "post_speed": 1.0},
    "font": "fonts/Anton-Regular.ttf",
    "captions_y": 0.63,
    "resolution": [1080, 1920],
    "output": [1080, 1920],
    "made_with": "Images made with AI (Z-Image Turbo) and animated by computer. Narrated with a synthetic voice.",
    "ai_note": "the pictures and voice are AI generated",
}
STORY: dict[str, Any] = {  # ``"style": "story"``: a storybook cartoon for children, told rather than reported
    "voice": {"character": "narrator", "kokoro": "bf_emma", "exaggeration": 0.5, "cfg_weight": 0.4, "temperature": 0.7, "post_speed": 0.97},
    "font": "fonts/LuckiestGuy-Regular.ttf",
    "captions_y": 0.745,  # below the characters, above the Shorts title
    "made_with": "3D animation made in Blender with original characters and original music. Spoken with synthetic voices.",
    "ai_note": "the voices are AI generated",
    "grade": "soft",
}
MADE_3D = "3D scenes made in Blender. Photographs and film, where shown, are the real ones. Narrated with a synthetic voice."
# The calmer narrator measured 2.83 and 2.96 words a second (Molasses, Dyatlov, 6 Dec 2026). At the lighthouse film's 3.4 the
# review passed both scripts, and they came out at 64 and 67 seconds.
WORDS_PER_SECOND = 2.85  # for a review before any voice exists
MAX_SHOT = 3.6           # a picture held longer than this loses people
MAX_FIRST_CUT = 3.0
MAX_FILM = 60.0          # YouTube blocks worldwide any Short over a minute that gets a Content ID claim, even a false one
FILM_TAIL = 0.6          # the picture holds this long after the last line (doc_film.TAIL)
_PEOPLE = re.compile(r"\b(man|men|woman|women|person|people|crew|sailors?|captain|child|children|boy|girl|figure|portrait)\b", re.I)
_EVENTFUL = re.compile(r"\b(spray|splash\w*|burst\w*|explo\w+|flash\w*|flicker\w*|crash\w*|lightning)\b", re.I)  # in testing these words made Wan invent sudden foam and light
_STOP = {"the", "a", "an", "and", "of", "to", "in", "on", "was", "were", "is", "it", "this", "that", "from", "with", "for", "but", "so", "what", "who", "why", "still"}


def _anchor(value: Any) -> dict[str, Any]:
    if value is None:
        return {"line": None}
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and len(value) == 1:
        return {"line": int(value[0]), "end": True}
    if isinstance(value, list) and len(value) == 2:
        return {"line": int(value[0]), "word": str(value[1])}
    raise ValueError(f"until must be [line, word], [line] or null, not {value!r}")


def _scaled(move: dict[str, Any], amount: float) -> dict[str, Any]:
    out = copy.deepcopy(move)
    out["zoom"] = [1.0 + (z - 1.0) * amount for z in out["zoom"]]
    out["parallax"] = out["parallax"] * amount
    if "pan" in out:
        out["pan"] = [[p * amount for p in row] for row in out["pan"]]
    return out


def _weather(items: list[Any]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append(dict(item))
        elif item in WEATHER:
            out.append(dict(WEATHER[item]))
        else:
            raise ValueError(f"unknown weather {item!r}; valid: {', '.join(WEATHER)}")
    return out


def expand_shot(shot: dict[str, Any], index: int, total: int, previous: str) -> tuple[dict[str, Any], str]:
    """One written shot as forge-plates' settings, and the move it ended up with."""
    if "doc" in shot:
        return {**shot, "until": _anchor(shot.get("until"))}, previous
    if shot.get("view"):  # a named view of a 3D world (forge-blender): ``"room:beds"`` is one of its rooms
        view = str(shot["view"])
        world = str(shot.get("world", "isle"))
        doc: dict[str, Any] = {"kind": f"{world}_room", "view": view.split(":", 1)[1]} if view.startswith("room:") else {"kind": world, "view": view}
        if shot.get("lightning"):
            doc["lightning_u"] = [[float(u)] for u in shot["lightning"]]
        if shot.get("take"):  # a higher number films the shot again, after its world has changed
            doc["take"] = int(shot["take"])
        if shot.get("cues"):  # ``{"iron": [8, "iron"]}``: what the picture does on a spoken word
            doc["cues"] = {str(k): _anchor(v) for k, v in shot["cues"].items()}
        done: dict[str, Any] = {"until": _anchor(shot.get("until")), "doc": doc}
        if shot.get("weather"):
            done["overlay"] = {"fx": _weather(list(shot["weather"]))}
        return done, previous
    if shot.get("film"):  # real film from the archive, cut and framed but never altered
        return {"until": _anchor(shot.get("until")), "doc": {"kind": "film", "film": str(shot["film"]), "from": float(shot.get("from", 0.0)),
                                                             **{k: copy.deepcopy(shot[k]) for k in ("frame", "speed", "take") if k in shot}}}, previous
    if shot.get("motion"):  # real motion from the model: it brings its own camera, so only the weather and lightning laid on top still apply
        doc = {"kind": "plate", "image": shot["picture"], "motion": " ".join(str(shot["motion"]).split()), "motion_seed": int(shot.get("seed", 11))}
        if shot.get("weather"):
            doc["fx"] = _weather(list(shot["weather"]))
        if shot.get("lightning"):
            doc["flash_u"] = [[float(u)] for u in shot["lightning"]]
        return {"until": _anchor(shot.get("until")), "doc": doc}, previous
    name = shot.get("move") or ("crash_in" if index == 0 else "pull_out" if index == total - 1 else "")
    if not name:
        ring = [m for m in AUTO_MOVES if m != previous]
        name = ring[index % len(ring)]
    if name not in MOVES:
        raise ValueError(f"unknown move {name!r}; valid: {', '.join(MOVES)}")
    doc = {"kind": "plate", "image": shot["picture"], **_scaled(MOVES[name], float(shot.get("amount", 1.0)))}
    if shot.get("weather"):
        doc["fx"] = _weather(list(shot["weather"]))
    if shot.get("sky"):
        doc["sky_drift"] = 0.03 if shot["sky"] is True else float(shot["sky"])
    if shot.get("lightning"):
        doc["flash_u"] = [[float(u)] for u in shot["lightning"]]
    if shot.get("lamp"):
        doc["flicker"] = 0.12 if shot["lamp"] is True else float(shot["lamp"])
    for key in ("water", "shake", "dim", "focus"):
        if key in shot:
            doc[key] = copy.deepcopy(shot[key])
    return {"until": _anchor(shot.get("until")), "doc": doc}, name


def expand(raw: dict[str, Any]) -> dict[str, Any]:
    """The whole film, with the house defaults filled in."""
    cfg = copy.deepcopy(raw)
    if cfg.get("plates") or any(s.get("view") or s.get("film") for s in cfg.get("shots", [])):
        for key, value in {**DEFAULTS, **(STORY if raw.get("style") == "story" else {})}.items():
            cfg.setdefault(key, copy.deepcopy(value))
        if raw.get("style") != "story" and not any(p.get("prompt") for p in cfg.get("plates", {}).values()) and "made_with" not in raw:  # nothing in it was painted by a model
            cfg["made_with"], cfg["ai_note"] = MADE_3D, "the narrator's voice is AI generated"
    previous, shots = "", []
    for i, shot in enumerate(cfg["shots"]):
        done, previous = expand_shot(shot, i, len(cfg["shots"]), previous)
        shots.append(done)
    cfg["shots"] = shots
    return cfg


def _spoken(line: dict[str, Any]) -> float:
    return len(line["text"].split()) / WORDS_PER_SECOND + float(line.get("lead", 0.0)) + float(line.get("gap", 0.16))


def _content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']+", text.lower()) if w not in _STOP and len(w) > 2}


def review(cfg: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(must fix, worth a look). Nothing is painted until the first list is empty: every rule in it came from a film that did not work."""
    must: list[str] = []
    notes: list[str] = []
    filmed = [s for s in cfg["shots"] if s["doc"].get("kind") in ("plate", "film") or "view" in s["doc"]]
    if not filmed:
        return must, notes
    plated = [s for s in filmed if s["doc"].get("kind") == "plate"]
    story = cfg.get("style") == "story"
    for key in ("title", "description", "tags", "lines", *(() if story else ("sources",))):
        if not cfg.get(key):
            must.append(f"the film has no {key}")
    if not story and len(cfg.get("sources", [])) < 2:
        must.append("every claim needs checking against at least two sources: list them under sources")
    if not cfg.get("score") and not (cfg.get("music") or {}).get("mood"):
        must.append("name the music's mood under music: one piece runs under the whole film")
    for key in ("sfx", "ambience", "dropouts", "cut_whoosh"):
        if cfg.get(key) and not story:  # a storybook has its own small sounds
            must.append(f"take out {key}: one simple track and nothing else, viewers hated the mixed-up sound")
    if cfg.get("grade"):
        from services.render.grade import GRADES

        if cfg["grade"] not in GRADES:
            must.append(f"no grade is called {cfg['grade']}; there are: {', '.join(GRADES)}")
    heights = [cfg.get("captions_y", 0.63), *(ln["captions_y"] for ln in cfg.get("lines", []) if "captions_y" in ln)]
    if wrong_y := [y for y in heights if not 0.1 <= float(y) <= 0.8]:
        must.append(f"captions_y {wrong_y[0]} is off the usable picture: keep it 0.1-0.8")
    if cfg.get("sfx"):
        from services.audio import doc_sfx, shorts_audio

        known = {*doc_sfx.TAGS, *shorts_audio.SFX_TAGS, *shorts_audio.SYNTH_TAGS}
        if wrong := sorted({str(s.get("tag")) for s in cfg["sfx"]} - known):
            must.append(f"no sound is called {', '.join(wrong)}; there are: {', '.join(sorted(known))}")
    plates = cfg.get("plates", {})
    used = [s["doc"]["image"] for s in plated]
    for name in sorted(set(used) - set(plates)):
        must.append(f"shot uses picture '{name}', which plates does not describe")
    for name in sorted(set(plates) - set(used)):
        notes.append(f"picture '{name}' is painted but never used")
    for name in sorted({n for n in used if used.count(n) > 1}):
        notes.append(f"picture '{name}' is used {used.count(name)} times: a new picture holds people better")
    if not cfg.get("people"):
        for name, plate in plates.items():
            if plate.get("people"):  # asked for on purpose: a figure from behind or far off
                continue
            if plate.get("photo"):  # a real photograph shows whoever was there
                continue
            clean = re.sub(r"\b(no|without|nobody|empty of)\s+[\w']+", "", plate["prompt"], flags=re.I)
            if (m := _PEOPLE.search(clean)):
                notes.append(f"picture '{name}' asks for '{m.group(0)}': the model draws people badly, and these films show none")
    for s in plated:
        motion = s["doc"].get("motion", "")
        if (m := _EVENTFUL.search(motion)):
            notes.append(f"the motion for '{s['doc']['image']}' asks for '{m.group(0)}': the model overdoes events, so say what moves gently and what stays the same")
    if (real := [n for n, p in plates.items() if p.get("photo")] + [s["doc"]["film"] for s in filmed if s["doc"].get("kind") == "film"]) and not cfg.get("credits"):
        must.append(f"real pictures need their source under credits: {', '.join(real[:3])}")
    lines = cfg.get("lines", [])
    if not lines:
        return must, notes
    first = len(lines[0]["text"].split())
    if first > 14:
        notes.append(f"the first line is {first} words: the question has to land in about three seconds")
    total = sum(_spoken(ln) for ln in lines) + FILM_TAIL
    if total > MAX_FILM:
        must.append(f"the script runs about {total:.0f} s; keep it under {MAX_FILM:.0f}")
    if len(cfg["shots"]) < total / MAX_SHOT:
        notes.append(f"{len(cfg['shots'])} shots for about {total:.0f} s: the picture should change every two or three seconds")
    if not story and not (_content(lines[0]["text"]) & _content(lines[-1]["text"])) and not lines[-1]["text"].rstrip().endswith(("?", "...")):
        notes.append("the last line neither returns to the first nor leaves a question: an ending that loops gets watched again")
    if len(cfg.get("title", "")) > 70:
        notes.append("the title is long: most of it will be cut off on a phone")
    return must, notes


def too_long(seconds: float) -> str | None:
    """The spoken film's real length, checked once the voices exist and before anything is filmed (the voices are kept)."""
    if seconds > MAX_FILM:
        return (f"the spoken film runs {seconds:.1f} s: YouTube blocks worldwide a Short over a minute if a Content ID claim "
                f"lands on it, even a false one on CC music; cut a line or shorten some (the voices already made are kept)")
    return None


def pacing(shots: list[dict[str, Any]]) -> list[str]:
    """Checks only the real voice can answer."""
    notes = []
    if shots and shots[0]["seconds"] > MAX_FIRST_CUT:
        notes.append(f"the first cut comes at {shots[0]['seconds']:.1f} s: it should be under {MAX_FIRST_CUT:.0f}")
    for s in shots:
        if s["seconds"] > MAX_SHOT:
            notes.append(f"shot {s['index']} holds {s['seconds']:.1f} s on {s['doc'].get('image', s['doc'].get('kind'))}")
    return notes
