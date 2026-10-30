"""The shared actor construction: the render, the foot QC and the previs must animate the same actor."""

from __future__ import annotations

import pytest

from forge_blender_runtime import cast, motion
from services.motion.actors import shot_actors
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit


def shot():
    s = specs(demo_storyboard())[1]
    s["dialogue"] = [{"character": s["actors"][0]["character"], "start": 0.5, "end": 1.5, "text": "hi", "mouth": None}]
    return s


def test_an_actor_gets_its_marks_facing_gaze_seed_and_speech_windows():
    s = shot()
    a, b = (cast.make_actor(s, x, duration=3.0) for x in s["actors"])
    assert a.mark == tuple(s["actors"][0]["mark"]) and a.seed == s["characters"][a.id]["seed"]
    assert a.speaking == [(0.5, 1.5)] and a.listening == [] and b.speaking == [] and b.listening == [(0.5, 1.5)]
    other = s["actors"][1]["mark"]  # gazes at the other character's head, wherever the blocking put them
    assert a.gaze == (pytest.approx(other[0]), pytest.approx(other[1]), pytest.approx(1.4616, abs=1e-3))
    s["actors"][0]["gaze"] = "camera"
    assert cast.make_actor(s, s["actors"][0], duration=3.0).gaze == tuple(s["camera"]["keys"][0]["pos"])
    s["actors"][0]["gaze"] = None
    assert cast.make_actor(s, s["actors"][0], duration=3.0).gaze is None
    assert a.facing_yaw != 0.0  # faces the other character (with the film cheat towards the camera)


def test_procedural_stand_in_is_used_when_the_action_is_not_a_procedural_word():
    assert cast.procedural_action({"action": "dance", "procedural": "celebrate"}) == "celebrate"
    assert cast.procedural_action({"action": "wave", "procedural": "idle"}) == "wave"
    assert cast.procedural_action({"action": "xyz"}) == "idle"


def test_shot_actors_matches_the_job_construction_and_defaults_to_the_spec_duration():
    s = shot()
    actors = shot_actors(s)
    assert [x.id for x in actors] == [a["character"] for a in s["actors"]]
    assert all(isinstance(x, motion.Actor) and x.duration == s["duration_s"] for x in actors)
    assert shot_actors(s, duration=2.5)[0].duration == 2.5
