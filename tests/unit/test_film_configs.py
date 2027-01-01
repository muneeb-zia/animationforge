"""Every film's file is complete before anybody waits an hour for it: its views exist, its models are credited, its story passes."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from services.story import doc_short

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = sorted((ROOT / "config" / "faceless").glob("*.json"))
WORLDS = {"moon": "moonworld", "porsche": "porscheworld", "benz": "benzworld", "snowstory": "snowstory", "flystory": "flystory", "pondstory": "pondstory", "catseye": "catseye"}
MODELS = {"moon": ("lunar_rover",), "porsche": ("porsche_930", "porsche_911_early"), "benz": ("benz_motorwagen",),
          "catseye": ("ford_model_t", "ford_model_t_saloon")}


def _words(module: str) -> set[str]:
    """Every string in a world's module: its views are keys there. Blender's own Python is not needed to read them."""
    tree = ast.parse((ROOT / "forge_blender_runtime" / f"{module}.py").read_text(encoding="utf-8"))
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", [p for p in CONFIGS if any(s.get("world") in WORLDS for s in _load(p)["shots"])], ids=lambda p: p.stem)
def test_every_view_in_a_film_exists_and_its_models_are_credited(path):
    cfg = _load(path)
    worlds = {s["world"] for s in cfg["shots"] if "world" in s}
    for world in worlds & set(WORLDS):
        known = _words(WORLDS[world])
        missing = [s["view"] for s in cfg["shots"] if s.get("world") == world and s["view"] not in known]
        assert not missing, f"{path.name}: no view {missing} in {world}"
    credit = " ".join(cfg.get("credits", []))
    models = {m["slug"]: m for m in _load(ROOT / "config" / "models3d.json")["models"]}
    for world in worlds & set(MODELS):
        for slug in MODELS[world]:
            assert models[slug]["source"] in credit, f"{path.name}: {slug} is not credited"


@pytest.mark.parametrize("name", ["moon_cars", "line_911", "bertha_benz", "snowflake_who_stayed", "one_whole_second", "moon_in_the_pond", "cats_eyes"])
def test_a_new_film_passes_its_own_review(name):
    cfg = doc_short.expand(_load(ROOT / "config" / "faceless" / f"{name}.json"))
    must, _notes = doc_short.review(cfg)
    assert must == []
    assert cfg["shots"][-1]["until"] == {"line": None}  # filmed to the very end
    assert cfg.get("score") or cfg.get("music")
