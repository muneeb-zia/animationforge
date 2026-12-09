"""A documentary Short is written in named words, and the review stops the mistakes that already cost a film."""

import numpy as np
import pytest

from services.audio import score
from services.render import plates as engine
from services.story import doc_short as ds


def film(**kw):
    base = {
        "slug": "x", "title": "A Film", "description": "About it.", "tags": ["#a", "#shorts"], "sources": ["http://a", "http://b"], "music": {"mood": "mysterious"},
        "plates": {"door": {"prompt": "A heavy door.", "seed": 1}, "sea": {"prompt": "An empty sea.", "seed": 2}},
        "lines": [{"text": "The door was shut."}, {"text": "Nobody knows why the door was shut?"}],
        "shots": [{"picture": "door", "until": [0, "was"], "move": "crash_in"}, {"picture": "sea", "until": None}],
    }
    return {**base, **kw}


def test_named_words_become_plate_settings():
    cfg = ds.expand(film(shots=[{"picture": "door", "until": [0, "was"], "move": "drift_left", "weather": ["rain", "mist"], "sky": True, "lightning": [0.2], "lamp": 0.2, "shake": 2}]))
    shot = cfg["shots"][0]
    assert shot["until"] == {"line": 0, "word": "was"}
    doc = shot["doc"]
    assert doc["kind"] == "plate" and doc["image"] == "door" and doc["pan"][0][0] > 0 > doc["pan"][1][0]
    assert [f["kind"] for f in doc["fx"]] == ["rain", "mist"]
    assert doc["sky_drift"] == 0.03 and doc["flash_u"] == [[0.2]] and doc["flicker"] == 0.2 and doc["shake"] == 2


def test_a_shot_can_ask_for_real_motion_instead_of_a_camera_move():
    shot, previous = ds.expand_shot({"picture": "sea", "until": [1], "motion": "The waves  roll.", "seed": 3, "move": "crash_in", "sky": True}, 2, 5, "push_in")
    assert shot["doc"] == {"kind": "plate", "image": "sea", "motion": "The waves roll.", "motion_seed": 3} and previous == "push_in"
    assert set(shot["doc"]) <= engine.DOC_KEYS


def test_a_named_view_of_the_3d_world_becomes_a_blender_shot_with_its_weather_laid_on_top():
    shot, _ = ds.expand_shot({"view": "hero", "until": [0, "and"], "weather": ["rain"], "lightning": [0.2]}, 0, 5, "")
    assert shot["doc"] == {"kind": "isle", "view": "hero", "lightning_u": [[0.2]]} and shot["overlay"] == {"fx": [ds.WEATHER["rain"]]}
    room, _ = ds.expand_shot({"view": "room:beds", "until": [1]}, 1, 5, "")
    assert room["doc"] == {"kind": "isle_room", "view": "beds"} and "overlay" not in room


def test_a_3d_film_gets_the_house_defaults_and_the_same_review():
    cfg = ds.expand(film(shots=[{"view": "hero", "until": [0, "was"]}, {"view": "calm", "until": None}], plates={}))
    assert cfg["voice"]["kokoro"] == ds.DEFAULTS["voice"]["kokoro"]
    must, _ = ds.review({**cfg, "sources": ["https://a"]})
    assert any("two sources" in m for m in must)


def test_a_picture_may_ask_for_a_figure_on_purpose():
    shots = [{"picture": "walk", "until": None}]
    _, notes = ds.review(ds.expand(film(shots=shots, plates={"walk": {"prompt": "A man walking away", "people": True}})))
    assert not any("asks for" in n for n in notes)
    _, notes = ds.review(ds.expand(film(shots=shots, plates={"walk": {"prompt": "A man walking away"}})))
    assert any("asks for 'man'" in n for n in notes)


def test_a_moving_shot_keeps_its_weather_and_lightning():
    shot, _ = ds.expand_shot({"picture": "sea", "until": [1], "motion": "The waves roll.", "weather": ["rain"], "lightning": [0.3]}, 0, 5, "")
    assert shot["doc"]["fx"] == [ds.WEATHER["rain"]] and shot["doc"]["flash_u"] == [[0.3]] and "zoom" not in shot["doc"]


def test_every_named_setting_is_one_the_engine_accepts():
    for move in ds.MOVES.values():
        assert set(move) <= engine.DOC_KEYS
    assert {w["kind"] for w in ds.WEATHER.values()} <= engine.FX_KINDS


@pytest.mark.parametrize(("until", "anchor"), [([3], {"line": 3, "end": True}), ([3, "and"], {"line": 3, "word": "and"}), (None, {"line": None})])
def test_a_shot_ends_on_a_word_a_line_or_the_film(until, anchor):
    assert ds.expand_shot({"picture": "a", "until": until}, 1, 3, "")[0]["until"] == anchor


def test_shots_with_no_move_never_repeat_the_last_one_and_the_film_opens_hard():
    shots = [{"picture": f"p{i}", "until": [i]} for i in range(12)]
    previous, names = "", []
    for i, s in enumerate(shots):
        _, previous = ds.expand_shot(s, i, len(shots), previous)
        names.append(previous)
    assert names[0] == "crash_in" and names[-1] == "pull_out"
    assert all(a != b for a, b in zip(names, names[1:], strict=False))


def test_an_unknown_move_or_weather_is_refused_with_the_valid_names():
    with pytest.raises(ValueError, match="push_in"):
        ds.expand(film(shots=[{"picture": "door", "move": "zoomy", "until": None}]))
    with pytest.raises(ValueError, match="rain"):
        ds.expand(film(shots=[{"picture": "door", "weather": ["hail"], "until": None}]))


def test_a_good_film_passes_the_review():
    must, _ = ds.review(ds.expand(film()))
    assert must == []


@pytest.mark.parametrize(("change", "word"), [({"sources": ["http://a"]}, "two sources"), ({"music": {}}, "mood"), ({"sfx": [{"tag": "boom"}]}, "one simple track"), ({"cut_whoosh": 0.3}, "one simple track"),
                                              ({"dropouts": [{"from": 0}]}, "one simple track"), ({"plates": {"door": {"prompt": "x"}}}, "does not describe")])
def test_the_review_stops_what_already_failed(change, word):
    must, _ = ds.review(ds.expand(film(**change)))
    assert any(word in m for m in must)


def test_a_long_script_is_refused():
    long_line = {"text": " ".join(["word"] * 300)}
    must, _ = ds.review(ds.expand(film(lines=[long_line, {"text": "The end?"}])))
    assert any("under" in m for m in must)


def test_the_script_estimate_uses_the_calm_narrators_pace():
    # Dyatlov's first script: 188 words in 18 lines passed the old 3.4 words a second and came out at 66.9 seconds.
    lines = [{"text": " ".join(["word"] * 10)} for _ in range(17)] + [{"text": " ".join(["word"] * 18) + "?"}]
    must, _ = ds.review(ds.expand(film(lines=lines)))
    assert any("under 60" in m for m in must)


def test_a_spoken_film_over_a_minute_stops_before_filming():
    assert ds.too_long(60.4) and "Content ID" in ds.too_long(60.4)
    assert ds.too_long(59.6) is None


def test_asking_for_people_is_noted_but_saying_there_are_none_is_not():
    plates = {"door": {"prompt": "A sailor at a door."}, "sea": {"prompt": "An empty deck, no crew, nobody there."}}
    _, notes = ds.review(ds.expand(film(plates=plates)))
    assert any("door" in n and "sailor" in n for n in notes) and not any("'sea'" in n for n in notes)


def test_motion_that_asks_for_a_sudden_event_is_noted():
    shots = [{"picture": "door", "until": [0, "was"], "motion": "Waves burst over the bow."}, {"picture": "sea", "until": None, "motion": "Long slow swells move gently."}]
    _, notes = ds.review(ds.expand(film(shots=shots)))
    assert any("'door'" in n and "burst" in n for n in notes) and not any("the motion for 'sea'" in n for n in notes)


def test_pacing_needs_the_real_voice():
    shots = [{"index": 0, "seconds": 4.0, "doc": {"image": "a"}}, {"index": 1, "seconds": 2.0, "doc": {"image": "b"}}]
    notes = ds.pacing(shots)
    assert any("first cut" in n for n in notes) and any("shot 0" in n for n in notes) and not any("shot 1" in n for n in notes)


def test_credit_comes_from_the_licence_record():
    record = {"license": {"engine": "Kevin MacLeod, 'Lightless Dawn' (incompetech.com) - CREDIT REQUIRED"}}
    credit = score.credit_for(record)
    assert '"Lightless Dawn" Kevin MacLeod (incompetech.com)' in credit and "creativecommons.org/licenses/by/4.0" in credit
    assert score.credit_for({"license": {"engine": "someone"}}) == ""


def test_music_prefers_a_piece_the_last_films_did_not_use():
    tracks = [{"id": "a", "tags": ["dark"]}, {"id": "b", "tags": ["dark"]}, {"id": "c", "tags": ["calm"]}]
    assert score.choose(tracks, "dark")["id"] == "a"
    assert score.choose(tracks, "dark", ["a"])["id"] == "b"
    assert score.choose(tracks, "dark", ["a", "b"])["id"] == "a"
    assert score.choose(tracks, "angry") is None


def test_music_starts_where_it_has_really_begun():
    sr = 100
    x = np.concatenate([np.zeros(3 * sr), np.ones(60 * sr) * 0.3])
    assert score.strong_start(x, sr, 20.0) == 3.0
    assert score.strong_start(x, sr, 62.5) <= 0.5  # never so late that the film runs out of music


def test_voice_over_music_is_speech_level_against_the_gaps():
    sr = 1000
    x = np.ones(3 * sr) * 0.01
    x[100:1000] = 0.5
    x[1200:2000] = 0.5
    m = score.under_voice_db(x, sr, [(0.1, 1.0), (1.2, 2.0)])
    assert m["difference_db"] == pytest.approx(34.0, abs=0.5)
