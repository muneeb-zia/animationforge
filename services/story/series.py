"""A series bible (``config/series/<name>.json``): the recurring cast, so an episode only names who is in it.

An episode storyboard says ``"series": "mimi_and_biscuit", "cast": ["mimi", "leo", "biscuit"]`` and this fills in the
full characters, plus the narrator as an off-screen voice, the series' style and its gentle pacing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2] / "config" / "series"
SETS = Path(__file__).resolve().parents[2] / "config" / "sets"


def load_series(name: str) -> dict[str, Any]:
    path = ROOT / f"{Path(name).stem}.json"
    if not path.is_file():
        raise ValueError(f"no series bible at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_set(name: str) -> dict[str, Any]:
    path = SETS / f"{Path(name).stem}.json"
    if not path.is_file():
        known = ", ".join(sorted(p.stem for p in SETS.glob("*.json")))
        raise ValueError(f"no set called {name!r}; sets: {known}")
    return json.loads(path.read_text(encoding="utf-8"))


def _scene_sets(raw: dict[str, Any]) -> dict[str, Any]:
    """A scene may name a set from ``config/sets`` (``"set": "bedroom"``) and add to it (``"add": [items]``)."""
    scenes = []
    for scene in raw.get("scenes") or []:
        name = scene.get("set")
        if isinstance(name, str):
            composed = load_set(name)
            composed["items"] = [*composed.get("items", []), *scene.get("add", [])]
            scene = {**{k: v for k, v in scene.items() if k != "add"}, "set": composed, "environment": "custom",
                     "ambience": scene.get("ambience") or composed.get("ambience") or name}
        scenes.append(scene)
    return {**raw, "scenes": scenes}


def expand_episode(raw: dict[str, Any]) -> dict[str, Any]:
    """The storyboard with its series and named sets filled in. One with neither comes back untouched."""
    raw = _scene_sets(raw) if any(isinstance(s.get("set"), str) for s in raw.get("scenes") or []) else raw
    if not raw.get("series"):
        return raw
    bible = load_series(str(raw["series"]))
    cast = {c["id"]: c for c in bible["characters"]}
    wanted = raw.get("cast") or list(cast)
    unknown = [c for c in wanted if c not in cast and c != "narrator"]
    if unknown:
        raise ValueError(f"not in the series bible: {', '.join(unknown)} (cast: {', '.join(cast)})")
    characters = []
    narrated = raw.get("narrated", True)
    if narrated and bible.get("narrator"):
        narrator = bible["narrator"]
        characters.append({"id": narrator.get("id", "narrator"), "name": narrator.get("name", "Narrator"),
                           "role": "storyteller", "kind": "human", "age": "adult", "voice": narrator.get("voice", "female"),
                           "accent": narrator.get("accent", "british"), "offscreen": True,
                           "description": "The storyteller's voice", "design": narrator.get("design") or {}})
    characters += [cast[c] for c in wanted if c in cast]
    guide = {"style": bible.get("style", "vinyl_toy"), "mood": "warm", "pace": bible.get("pace", "gentle"),
             **(raw.get("style_guide") or {})}
    return {**{k: v for k, v in raw.items() if k not in ("series", "cast", "narrated")},
            "characters": characters, "style_guide": guide}


__all__ = ["expand_episode", "load_series"]
