"""Story prop text -> prop builder kind (forge_blender_runtime.propwords)."""

from __future__ import annotations

import pytest

from forge_blender_runtime.propwords import KINDS, TABLETOP, classify

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(("text", "kind"), [
    # the chef run (qwen3:4b story) — both were silently dropped before
    ("soup pot", "pot"), ("burnt spoon", "utensil"),
    ("soup bowl", "bowl"),  # the most specific word wins: a bowl of soup is a bowl
    ("Frying Pan", "pan"), ("pans", "pan"), ("kitchen stove", "stove"), ("old oven", "stove"),
    ("fridge", "fridge"), ("dinner plates", "plate"), ("birthday cake", "cake"), ("a loaf of bread", "bread"),
    ("red apples", "fruit"), ("ketchup bottle", "bottle"), ("delivery boxes", "box"), ("beach ball", "ball"),
    ("coffee cup", "cup"), ("potted plant", "plant"), ("bookshelf", "shelf"), ("taxi", "car"),
])
def test_story_props_map_to_builders(text, kind):
    assert classify(text) == kind


@pytest.mark.parametrize("text", ["pancake", "pancakes"])
def test_whole_words_only_pan_is_not_pancake(text):
    assert classify(text) == "cake"


@pytest.mark.parametrize("text", ["dragon", "spaceship engine", "panel", "japan flag", "", "  "])
def test_unknown_props_are_reported_not_guessed(text):
    assert classify(text) is None


def test_tabletop_kinds_are_real_kinds():
    assert TABLETOP <= set(KINDS)
