"""Phase 4 acceptance, by construction: every action word the Director may use maps to a clip or a procedural
motion, in the story schema, the IR, the 3D renderer and the 2D renderer alike."""

from __future__ import annotations

import typing
from pathlib import Path

import pytest
import yaml

from forge_blender_runtime import motion
from forge_servers.blender.schemas import ActorSpec
from services.ir.from_storyboard import ACTION_CLIPS as IR_CLIPS
from services.motion import vocabulary as v
from services.story import build_messages
from services.story.schemas import ACTIONS, Placement, coerce_storyboard

pytestmark = pytest.mark.unit
LIBRARY = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "motion_library.yaml").read_text())


def test_the_story_schema_the_renderer_and_the_vocabulary_agree_on_every_word():
    assert ACTIONS == v.ACTION_WORDS
    assert typing.get_args(Placement.model_fields["action"].annotation) == v.ACTION_WORDS
    for word in v.ACTION_WORDS:
        assert ActorSpec(character="a", action=word).action == word


def test_every_action_maps_to_a_library_clip_or_a_procedural_motion():
    clip_ids = {c["id"] for c in LIBRARY["clips"]}
    for spec in v.ACTIONS.values():
        assert spec.clip in clip_ids or (spec.clip is None and spec.word in motion.ACTIONS), spec.word
        assert spec.fallback in motion.ACTIONS, spec.word  # renders even without the library
        assert spec.fallback in v.PROCEDURAL


def test_the_procedural_repertoire_is_the_animators():
    assert set(v.PROCEDURAL) == set(motion.ACTIONS)


def test_every_word_has_an_ir_clip_uri_and_the_phase_2_uris_are_unchanged():
    assert set(IR_CLIPS) == set(v.ACTION_WORDS)
    assert IR_CLIPS["talk"] == "motion://lib/talk_gesture" and IR_CLIPS["walk_in"] == "motion://lib/walk_in"
    assert {v.ACTION_OF_CLIP[uri.rsplit("/", 1)[-1]] for uri in IR_CLIPS.values()} == set(v.ACTION_WORDS)


@pytest.mark.parametrize(("text", "word"), [
    ("drink", "drink"), ("sips her coffee", "drink"), ("Rushes in!", "run_in"), ("walking_in", "walk_in"),
    ("crosses arms impatiently", "fold_arms"), ("jumps back in fright", "flinch"), ("jumps for joy", "jump"),
    ("nods", "nod"), ("picks up the cup", "pick_up"), ("presses the button", "interact"), ("", None),
    ("contemplates the stars", "think"), ("xyzzy", None),
])
def test_free_text_maps_to_the_closest_action(text, word):
    assert v.match_action(text) == word


def test_the_director_parser_uses_synonyms_instead_of_dropping_to_idle():
    raw = {"title": "t", "characters": [{"id": "a", "name": "A", "kind": "robot"}, {"id": "b", "name": "B"}],
           "scenes": [{"id": "s", "environment": "cafe"}],
           "shots": [{"scene_id": "s", "characters": [{"character_id": "a", "action": "wave"},      # both appear first,
                                                       {"character_id": "b", "action": "wave"}]},     # so no entrance below
                     {"scene_id": "s", "characters": [{"character_id": "a", "action": "sips coffee"},
                                                       {"character_id": "b", "action": "moonwalks"}]}]}
    sb = coerce_storyboard(raw, duration=8)
    actions = {p.character_id: p.action for p in sb.shots[1].characters}
    assert actions == {"a": "drink", "b": "idle"}


def test_the_story_prompt_offers_the_whole_vocabulary():
    system = build_messages({"brief": "two robots"}, 12)[0]["content"]
    assert "|".join(v.ACTION_WORDS) in system and "ACTIONS" not in system


def test_the_2d_renderer_animates_every_word():
    """The 2D fallback renders any word through its procedural stand-in (dance -> celebrate, nod -> talk, ...)."""
    from dataclasses import asdict

    from PIL import ImageChops

    from services.render.characters import make_identity
    from services.render.compositor import Renderer
    from services.shot import build_timeline
    from services.story.schemas import template_storyboard

    sb = template_storyboard("A robot greets a friend.", duration=6)
    idents = {c.id: asdict(make_identity(c.model_dump(), 0)) for c in sb.characters}

    def frame(word: str):
        story = sb.model_copy(deep=True)
        for p in story.shots[0].characters:
            p.action = word
        tl = build_timeline(story, idents, width=160, height=90, fps=12)
        return Renderer(tl, 1.0).frame(0.8).convert("RGB")

    idle = frame("idle")
    for word in v.ACTION_WORDS:
        frame(word)  # every word renders
    assert ImageChops.difference(frame("dance"), idle).getbbox() is not None  # and dance is not idle
