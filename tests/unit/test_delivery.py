"""How a line is said: a feeling picks the acting, and the feeling comes from the story if nobody names one."""

from __future__ import annotations

from services.audio.delivery import DELIVERIES, FACE_FEELING, args_for, delivery_for, feeling_of

MIMI_SAD = {"character_id": "mimi", "emotion": "sad", "acting": [{"t": 0.0, "face": "sad"}, {"t": 2.0, "face": "laugh"}]}
SHOT = {"characters": [MIMI_SAD, {"character_id": "papa", "emotion": "happy"}]}


def test_a_named_emotion_wins():
    assert feeling_of({"character_id": "mimi", "emotion": "shout"}, SHOT, offscreen=False) == "shout"


def test_a_line_takes_the_speakers_face_at_that_moment():
    line = {"character_id": "mimi"}
    assert feeling_of(line, SHOT, offscreen=False, t=0.5) == "sad"
    assert feeling_of(line, SHOT, offscreen=False, t=2.5) == "giggly"


def test_with_no_acting_it_takes_the_shots_emotion():
    assert feeling_of({"character_id": "papa"}, SHOT, offscreen=False) == "happy"
    assert feeling_of({"character_id": "ghost"}, SHOT, offscreen=False) == "neutral"


def test_the_narrator_tells_the_feeling_more_gently_than_the_character_has_it():
    assert feeling_of({"character_id": "narrator"}, SHOT, offscreen=True, t=0.5) == "gentle"
    excited = {"characters": [{"character_id": "mimi", "emotion": "excited"}]}
    assert feeling_of({"character_id": "narrator"}, excited, offscreen=True) == "excited"
    assert feeling_of({"character_id": "narrator"}, {"characters": []}, offscreen=True) == "story"


def test_a_nonsense_emotion_falls_back_to_the_story():
    assert feeling_of({"character_id": "papa", "emotion": "hangry"}, SHOT, offscreen=False) == "happy"


def test_sad_is_slower_quieter_and_lower_than_excited():
    sad, excited = delivery_for("sad"), delivery_for("excited")
    assert sad.speed < 1 < excited.speed
    assert sad.gain_db < 0 < excited.gain_db
    assert sad.pitch < 0 < excited.pitch
    assert excited.exaggeration > delivery_for("neutral").exaggeration


def test_every_face_maps_to_a_known_feeling_and_every_setting_is_safe():
    assert set(FACE_FEELING.values()) <= set(DELIVERIES)
    for d in DELIVERIES.values():
        assert 0 <= d.exaggeration <= 2 and 0 < d.cfg_weight <= 1 and 0 < d.temperature <= 1.2
        assert 0.8 <= d.speed <= 1.2 and abs(d.pitch) < 3


def test_the_arguments_carry_the_emotions_name_for_the_report():
    args = args_for("whisper")
    assert args["emotion"] == "whisper" and args["gain_db"] < -3
    assert args_for("nonsense")["exaggeration"] == delivery_for("neutral").exaggeration


def test_turbo_is_acted_with_its_own_tags_and_never_yells_at_small_children():
    from forge_servers.audio.chatterbox_engine import TAGS
    from services.audio.delivery import TURBO_TAGS

    assert set(TURBO_TAGS) <= set(DELIVERIES) and set(TURBO_TAGS.values()) <= set(TAGS)
    assert args_for("whisper")["tag"] == "[whispering]" and args_for("whisper")["model"] == "turbo"
    assert args_for("sad")["tag"] == "[sigh]"
    for loud in ("angry", "shout"):
        assert args_for(loud)["tag"] == ""
    assert args_for("nonsense")["tag"] == ""
    assert "[angry]" not in TURBO_TAGS.values() and "[dramatic]" not in TURBO_TAGS.values()
