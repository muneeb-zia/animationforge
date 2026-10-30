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


from forge_blender_runtime.propwords import held_kind, mentioned  # noqa: E402


@pytest.mark.parametrize(("text", "expected"), [
    ("Bolt stirs the soup with a spoon, then serves the bowl", ["soup", "spoon", "bowl"]),
    ("the boss presents the light-hearted plan", []),                       # everyday words are not objects
    ("Pip grabs a cup of coffee and opens the laptop", ["cup", "laptop"]),  # coffee is the same kind as cup
    ("The robot burns the pancakes on the stove while the kettle whistles", ["pancake", "stove", "kettle"]),
    ("", []),
])
def test_objects_a_story_names_are_found_once_per_kind_in_order(text, expected):
    assert mentioned(text) == expected


@pytest.mark.parametrize(("action", "template", "kinds", "expected"), [
    ("interact", "kitchen", [], "utensil"), ("interact", "office", [], None),
    ("pick_up", "kitchen", ["pot", "bowl"], "bowl"), ("pick_up", "kitchen", [], "bowl"), ("pick_up", "office", [], "box"),
    ("pick_up", "cafe", ["cup"], "cup"), ("drink", "cafe", [], "cup"), ("eat", "kitchen", ["cake"], "cake"),
    ("throw", "park", [], "ball"), ("phone_call", "office", [], "phone"), ("repair", "lab", [], "utensil"),
    ("talk", "kitchen", ["bowl"], None), ("idle", "cafe", [], None), ("dance", "kitchen", ["bowl"], None),
])
def test_what_a_character_holds_follows_what_they_do_and_where(action, template, kinds, expected):
    assert held_kind(action, template, kinds) == expected


@pytest.mark.parametrize(("text", "kind"), [("soup_pot", "pot"), ("frying-pan", "pan"), ("Birthday_Cake", "cake"),
                                            ("coffee/cup", "cup"), ("burnt_spoon", "utensil")])
def test_ids_with_underscores_and_hyphens_are_read_as_words(text, kind):
    """The chef film's model wrote the prop id "soup_pot"; the underscore hid the word from the matcher."""
    assert classify(text) == kind
