"""AI character concepts: how a storyboard character becomes a prompt, deterministic seeds, and palette -> identity."""

from __future__ import annotations

import pytest

from services.orchestrator.concepts import MAX_OPTIONS, apply_palette, concept_seeds, concept_subject
from services.render.characters import luminance, make_identity

pytestmark = pytest.mark.unit

ROBOT = {"id": "pip", "name": "Pip", "role": "hero", "kind": "robot", "voice": "male",
         "description": "Dented, kind old repair robot with a warm amber glow.", "personality": "humble, stubbornly hopeful",
         "colors": {"primary": "#F2A33A", "secondary": "#2B2D42", "accent": "#FFE29A"}, "accessories": ["apron", "glasses"]}


def test_the_subject_describes_kind_look_and_accessories_without_names_or_story():
    s = concept_subject(ROBOT)
    assert s.startswith("a robot")  # SD 1.5 weights the start of the prompt most
    assert "repair robot" in s and "apron" in s and "glasses" in s
    assert "Pip" not in s  # the model has never heard of him: a name is noise (or a real person's name, worse)
    assert len(s) <= 600


def test_each_kind_gets_a_body_plan_the_model_understands():
    assert concept_subject({**ROBOT, "kind": "human"}).startswith("a human character")
    assert concept_subject({**ROBOT, "kind": "creature"}).startswith("a cute creature")
    assert concept_subject({"id": "x", "name": "X"}).startswith("a character")  # sparse LLM output must not crash


def test_very_long_descriptions_are_shortened_on_a_word_boundary():
    s = concept_subject({**ROBOT, "description": "word " * 400})
    assert len(s) <= 600 and not s.endswith("wor")


def test_seeds_are_deterministic_distinct_per_character_and_new_for_every_regeneration():
    a1 = concept_seeds("proj-1", "pip", 1)
    assert a1 == concept_seeds("proj-1", "pip", 1) and len(set(a1)) == MAX_OPTIONS - 1 == 3
    assert concept_seeds("proj-1", "juno", 1) != a1      # two characters never share options
    assert concept_seeds("proj-1", "pip", 2) != a1       # "request changes" must not return the same pictures
    assert concept_seeds("proj-2", "pip", 1) != a1
    assert all(0 <= s < 2**32 for s in a1)


def test_a_palette_recolours_the_identity_but_keeps_everything_else():
    ident = make_identity(ROBOT, 0).to_dict()
    out = apply_palette(ident, {"primary": "#1D6FA5", "secondary": "#22303C", "accent": "#F5D547"}, "robot")
    assert (out["primary"], out["accent"]) == ("#1D6FA5", "#F5D547")
    for keep in ("id", "name", "kind", "skin", "hair", "hair_style", "seed", "accessories"):
        assert out[keep] == ident[keep]
    assert set(out) == set(ident)  # the 2D renderer builds Identity(**dict): no extra keys may sneak in


def test_unreadable_palettes_are_repaired_not_trusted():
    ident = make_identity(ROBOT, 0).to_dict()
    out = apply_palette(ident, {"primary": "#808080", "secondary": "#808080", "accent": "#808080"}, "robot")
    assert abs(luminance(out["secondary"]) - luminance(out["primary"])) >= 0.15  # parts stay distinguishable
    assert luminance(out["accent"]) >= 0.55  # robot eyes glow bright on a dark screen
    assert apply_palette(ident, {"primary": "not-a-colour"}, "robot") == ident  # garbage in, unchanged identity out


def test_a_muddy_concept_palette_keeps_the_storyboard_colour():
    """A real run: the concept image's extracted main colour was brown (#563021) for the pirate girl the story made
    red (#FF6B6B); both characters ended up in brown. Shading in a painting is not a costume colour."""
    from services.orchestrator.concepts import vivid

    ident = {**make_identity(ROBOT, 0).to_dict(), "primary": "#FF6B6B"}
    out = apply_palette(ident, {"primary": "#563021", "secondary": "#E9E7E6", "accent": "#D5926E"}, "human")
    assert out["primary"] == "#FF6B6B"
    assert out == apply_palette(out, {"primary": "#563021", "secondary": "#E9E7E6", "accent": "#D5926E"}, "human")
    assert vivid("#1D6FA5") and not vivid("#563021") and not vivid("#808080")


def test_no_two_characters_wear_the_same_main_colour():
    from services.orchestrator.concepts import MIN_CAST_DISTANCE, _rgb_distance, distinct_cast

    cast = distinct_cast(["#563021", "#4A2A1C", "#5A3022"])
    assert cast[0] == "#563021"  # the lead keeps theirs
    assert all(_rgb_distance(a, b) >= MIN_CAST_DISTANCE for i, a in enumerate(cast) for b in cast[i + 1:])
    assert distinct_cast(["#FF6B6B", "#3A86FF"]) == ["#FF6B6B", "#3A86FF"]  # already distinct: untouched
