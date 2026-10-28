"""Prompt composition: framing + style + negatives in one place, and honest limits."""

from __future__ import annotations

import pytest

from forge_servers.comfy import prompts
from forge_servers.common.errors import ForgeToolError

pytestmark = pytest.mark.unit


def test_a_character_prompt_keeps_the_subject_first_and_adds_framing_and_style():
    pos, neg = prompts.compose("character", "a friendly orange robot barista", "pixar_like")
    assert pos.startswith("a friendly orange robot barista, ")
    assert "full body" in pos and "Pixar" in pos and "plain light grey background" in pos
    assert "extra limbs" in neg and "multiple characters" in neg


def test_a_description_that_mentions_a_second_person_still_asks_for_one_character_on_a_plain_backdrop():
    """Found on the real engine: the hero's description was the whole brief ("... and a rushed customer ...") and the
    picture showed two figures in front of a magenta wall, whose colours then became the character's colours."""
    pos, neg = prompts.compose("character", "a robot, a cheerful barista robot and a rushed customer", "pixar_like")
    assert "(solo:1.3)" in pos and "(single character:1.2)" in pos
    assert "(two people:1.4)" in neg and "(multiple characters:1.4)" in neg and "colorful background" in neg


@pytest.mark.parametrize("style", sorted(prompts.STYLES))
def test_every_style_changes_the_look_words(style):
    pos, _ = prompts.compose("character", "a fox", style)
    assert prompts.STYLES[style] in pos


def test_textures_get_no_character_style_and_backgrounds_exclude_people():
    tex, tex_neg = prompts.compose("texture", "red brick", "pixar_like")
    assert "Pixar" not in tex and "seamless" in tex and "perspective" in tex_neg
    bg, bg_neg = prompts.compose("background", "a quiet street at night")
    assert "no people" in bg and "people" in bg_neg


def test_whitespace_is_normalised_and_limits_are_errors_not_silent_truncation():
    pos, _ = prompts.compose("character", "  a   robot \n with   an apron ")
    assert pos.startswith("a robot with an apron,")
    with pytest.raises(ForgeToolError, match="limit"):
        prompts.compose("character", "x" * 601)
    with pytest.raises(ForgeToolError, match="empty"):
        prompts.compose("character", "   ")
