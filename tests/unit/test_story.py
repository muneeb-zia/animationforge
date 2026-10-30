import json
from pathlib import Path

import pytest

from core.errors import ValidationError
from services.story.schemas import (
    Placement,
    acts_from_beat,
    coerce_storyboard,
    guess_environment,
    scene_environment,
    shot_speech_need,
    template_storyboard,
)

pytestmark = pytest.mark.unit


def test_coerce_repairs_messy_llm_output():
    raw = {
        "title": "T",
        "characters": [{"name": "Bot Barista", "kind": "Robot Barista", "voice": "Male voice",
                        "colors": {"primary": "ff7a00"}}],
        "scenes": [{"name": "Coffee shop", "environment": "Coffee Shop", "time_of_day": "Morning!"}],
        "shots": [{"scene_id": "does-not-exist", "duration": "4",
                   "characters": [{"character_id": "ghost"}, {"name": "Bot Barista", "action": "Walking In"}],
                   "dialogue": [{"character": "nobody", "text": "Hello"}]}] * 3,
    }
    sb = coerce_storyboard(raw, duration=12)
    assert sb.characters[0].kind == "robot" and sb.characters[0].voice == "male"
    assert sb.characters[0].colors.primary == "#FF7A00"
    assert sb.scenes[0].time_of_day == "morning"
    assert all(s.scene_id == sb.scenes[0].id for s in sb.shots)  # dangling ref repaired
    assert all(p.character_id == sb.characters[0].id for s in sb.shots for p in s.characters)
    assert sb.shots[0].characters[0].action in ("walk_in", "talk")  # fuzzy enum
    assert abs(sb.total_duration - 12) < 0.5


@pytest.mark.parametrize("bad", [None, [], "text", {}, {"characters": [{"name": "a"}], "scenes": []}])
def test_coerce_rejects_unusable(bad):
    with pytest.raises(ValidationError):
        coerce_storyboard(bad, duration=10)


def test_require_dialogue():
    raw = template_storyboard("x robot", duration=15).model_dump()
    for s in raw["shots"]:
        s["dialogue"] = []
    coerce_storyboard(raw, duration=15)  # a silent film is fine by default
    with pytest.raises(ValidationError, match="dialogue"):
        coerce_storyboard(raw, duration=15, require_dialogue=True)


@pytest.mark.parametrize("duration", [5, 8, 15, 30, 60])
def test_duration_respected_with_dialogue(duration):
    sb = template_storyboard("A robot barista makes coffee", duration=duration)
    stretched = sum(max(s.duration, shot_speech_need(s)) for s in sb.shots)
    assert abs(sum(s.duration for s in sb.shots) - duration) < 0.6
    # a very short film cannot hold even one spoken line in <2 s, so allow a fixed 2 s overrun
    assert stretched <= max(duration * 1.2, duration + 2)
    assert all(s.duration >= 1.5 for s in sb.shots)


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "stories"


def _one_shot(*positions):
    return {
        "characters": [{"id": f"c{i}", "name": f"C{i}"} for i in range(len(positions))],
        "scenes": [{"id": "main", "environment": "cafe"}],
        "shots": [{"scene_id": "main", "duration": 4,
                   "characters": [{"character_id": f"c{i}", "position": p} for i, p in enumerate(positions)]}],
    }


@pytest.mark.parametrize(("given", "expected"), [
    (("center", "center"), ["left", "right"]),
    (("right", "right"), ["left", "right"]),
    (("left", "left", "left"), ["left", "center", "right"]),
    (("right", "center", "center"), ["right", "left", "center"]),  # order on stage kept where it was stated
    (("left", "right"), ["left", "right"]),  # already distinct: untouched
    (("center",), ["center"]),
])
def test_two_characters_never_share_a_position(given, expected):
    sb = coerce_storyboard(_one_shot(*given), duration=4)
    assert [p.position for p in sb.shots[0].characters] == expected


def test_chef_story_from_a_real_run_has_no_shared_marks():
    """The qwen3:4b story from the user's chef run put both characters at "center" in shot 6 (they overlapped)."""
    raw = json.loads((FIXTURES / "chef_soup_llm.json").read_text(encoding="utf-8"))
    sb = coerce_storyboard(raw, duration=30)
    for sh in sb.shots:
        positions = [p.position for p in sh.characters]
        assert len(set(positions)) == len(positions), sh.id


def test_a_scene_that_names_its_place_gets_that_set():
    """The chef run: qwen3:4b called the scene "Kitchen Chaos" but chose environment "home" (a living room)."""
    raw = json.loads((FIXTURES / "chef_soup_llm.json").read_text(encoding="utf-8"))
    sb = coerce_storyboard(raw, duration=30)
    assert sb.scenes[0].environment == "kitchen"


@pytest.mark.parametrize(("name", "description", "llm", "expected"), [
    ("Kitchen Chaos", "", "home", "kitchen"),
    ("Morning rush", "Bolt hurries through the café", "home", "cafe"),
    ("The Lab", "", "lab", "lab"),
    ("Night shift", "an empty laboratory", "office", "lab"),
    ("Opening", "the hero arrives", "park", "park"),  # no place named: the model's choice stands
    ("Opening", "the hero arrives", "volcano", "generic"),  # unknown and nothing to go on
    ("Labrador walk", "", "park", "park"),  # whole words only: "Labrador" is not a lab
])
def test_scene_environment(name, description, llm, expected):
    assert scene_environment(llm, name, description) == expected


def test_the_beat_sets_the_action_the_model_left_at_talk():
    """In the chef run 5 of 7 shots were "talk" although the beats said stir, panic, fix and serve."""
    raw = json.loads((FIXTURES / "chef_soup_llm.json").read_text(encoding="utf-8"))
    sb = coerce_storyboard(raw, duration=30)
    acts = [{p.character_id: p.action for p in sh.characters} for sh in sb.shots]
    assert acts[0]["hero"] == "interact"       # "Bolt starts preparing soup with nervous energy"
    assert acts[1]["hero"] == "interact"       # "Bolt stirs soup but it starts to burn" (stirring comes first)
    assert acts[2]["hero"] == "flinch"         # "Bolt panics, drops the spoon"
    assert acts[3] == {"hero": "repair", "customer": "talk"}  # chosen by the model; "Mia laughs" is no action
    assert acts[4]["hero"] == "pick_up"        # "Bolt serves the soup with a big smile"
    assert acts[5] == {"hero": "dance", "customer": "dance"}
    assert acts[6]["hero"] == "talk"           # "Bolt beams with confidence": nothing to act, so talk stays


@pytest.mark.parametrize(("beat", "actions", "expected"), [
    ("Mia waves at Bolt", ("talk", "talk"), ("talk", "wave")),  # the first name in a clause is its subject
    ("Mia waves", ("talk", "talk"), ("talk", "wave")),
    ("Bolt panics, drops the spoon; Mia gasps", ("talk", "idle"), ("flinch", "flinch")),
    ("Bolt drinks coffee", ("think", "talk"), ("think", "talk")),  # a specific choice is never replaced
    ("", ("talk", "idle"), ("talk", "idle")),
])
def test_acts_from_beat(beat, actions, expected):
    placements = [Placement(character_id="hero", action=actions[0]),
                  Placement(character_id="customer", action=actions[1])]
    acts_from_beat(beat, placements, {"hero": "Bolt", "customer": "Mia"})
    assert tuple(p.action for p in placements) == expected


def test_environment_guess():
    assert guess_environment("A shy robot chef rushes to finish an order, burns the soup") == "kitchen"
    assert guess_environment("a family evening in the living room") == "home"
    assert guess_environment("a barista makes coffee") == "cafe"
    assert guess_environment("astronauts on a planet") == "space"
    assert guess_environment("something abstract") == "generic"


@pytest.mark.parametrize(("given", "expected"), [
    ("British", "british"), ("UK English", "british"), ("posh London", "british"), ("American English", "american"),
    ("US", "american"), (None, "american"), ("", "american"), ("Brooklyn", "american"),
])
def test_accent_is_read_from_loose_model_output(given, expected):
    raw = {"characters": [{"name": "A", "accent": given}], "scenes": [{"environment": "cafe"}],
           "shots": [{"duration": 3, "characters": [{"character_id": "a"}]}]}
    assert coerce_storyboard(raw, duration=3).characters[0].accent == expected


def test_the_prompt_offers_every_set_and_asks_for_the_briefs_whole_cast():
    from services.story import build_messages
    from services.story.schemas import ENVIRONMENTS

    system = build_messages({"brief": "a chef and the boss"}, 20)[0]["content"]
    assert "|".join(ENVIRONMENTS) in system and "kitchen" in system
    assert "EVERY person or creature the brief mentions" in system
    assert '"accent": "american|british"' in system and "{shots}" not in system and "ENVIRONMENTS" not in system


def test_objects_named_in_the_beats_join_the_scenes_props_after_the_models_own():
    raw = {"characters": [{"name": "A"}, {"name": "B"}],
           "scenes": [{"id": "k", "name": "Kitchen", "environment": "kitchen", "props": ["soup pot"]}],
           "shots": [{"scene_id": "k", "duration": 4, "beat": "A stirs the soup with a spoon and serves a bowl of it",
                      "characters": [{"character_id": "a"}], "dialogue": [{"character_id": "a", "text": "Try this cake!"}]}]}
    props = coerce_storyboard(raw, duration=4).scenes[0].props
    assert props[0] == "soup pot" and props[1:4] == ["spoon", "bowl", "cake"]   # soup is the model's pot: no duplicate


def test_a_sparse_scene_still_gets_objects_for_its_set():
    raw = {"characters": [{"name": "A"}], "scenes": [{"id": "k", "name": "Kitchen", "environment": "kitchen"}],
           "shots": [{"scene_id": "k", "duration": 4, "beat": "A waits", "characters": [{"character_id": "a"}]}]}
    sb = coerce_storyboard(raw, duration=4)
    assert len(sb.scenes[0].props) == 4 and "bowl" in sb.scenes[0].props
    office = coerce_storyboard({**raw, "scenes": [{"id": "k", "name": "Office", "environment": "office"}]}, duration=4)
    assert "laptop" in office.scenes[0].props


def test_a_character_walks_in_the_first_time_they_appear_and_a_chosen_action_is_kept():
    raw = {"characters": [{"name": "A"}, {"name": "B"}], "scenes": [{"id": "s", "environment": "cafe"}],
           "shots": [{"scene_id": "s", "duration": 4, "characters": [{"character_id": "a", "action": "idle"}]},
                     {"scene_id": "s", "duration": 4, "characters": [{"character_id": "a", "action": "talk"},
                                                                       {"character_id": "b", "action": "talk"}]},
                     {"scene_id": "s", "duration": 4, "characters": [{"character_id": "b", "action": "dance"}]}]}
    sb = coerce_storyboard(raw, duration=12)
    acts = [{p.character_id: p.action for p in sh.characters} for sh in sb.shots]
    assert acts[0] == {"a": "walk_in"} and acts[1] == {"a": "talk", "b": "walk_in"} and acts[2] == {"b": "dance"}


def test_an_all_static_film_gets_camera_movement_and_the_models_own_moves_are_kept():
    shots = [{"scene_id": "s", "duration": 3, "camera": "static", "characters": [{"character_id": "a"}]} for _ in range(6)]
    raw = {"characters": [{"name": "A"}], "scenes": [{"id": "s", "environment": "cafe"}], "shots": shots}
    cams = [sh.camera for sh in coerce_storyboard(raw, duration=18).shots]
    assert cams[0] == "pull_out" and len(set(cams)) >= 4 and cams.count("static") <= 2
    shots[2]["camera"], shots[4]["camera"] = "pan_left", "push_in"
    assert [sh.camera for sh in coerce_storyboard(raw, duration=18).shots][2] == "pan_left"   # the model's choice stands
    few = [{"scene_id": "s", "duration": 3, "camera": "static", "characters": [{"character_id": "a"}]}] * 2
    assert {sh.camera for sh in coerce_storyboard({**raw, "shots": few}, duration=6).shots} == {"static"}   # too short
