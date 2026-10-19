import pytest

from core.errors import ValidationError
from services.story.schemas import (
    coerce_storyboard,
    guess_environment,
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


def test_environment_guess():
    assert guess_environment("a barista makes coffee") == "cafe"
    assert guess_environment("astronauts on a planet") == "space"
    assert guess_environment("something abstract") == "generic"
