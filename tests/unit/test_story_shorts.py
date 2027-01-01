"""A storybook cartoon through the Shorts pipeline: its own voices, its own small sounds, and music written to its cuts."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from services.audio import orchestra, storyscore
from services.story import doc_film, doc_short

CONFIGS = Path(__file__).resolve().parents[2] / "config" / "faceless"


def story() -> dict:
    return json.loads((CONFIGS / "snowflake_who_stayed.json").read_text(encoding="utf-8"))


def spoken(cfg: dict) -> list[dict]:
    """The lines as the narrator would leave them: each word a third of a second."""
    out = []
    for ln in cfg["lines"]:
        words = [{"text": w, "start": i / 3, "end": i / 3 + 0.3} for i, w in enumerate(ln["text"].split())]
        out.append({**ln, "words": words, "seconds": len(words) / 3, "path": "x.wav", "shown": words})
    return out


def test_a_story_may_have_sounds_and_needs_no_sources():
    cfg = doc_short.expand(story())
    must, _ = doc_short.review(cfg)
    assert must == []
    assert cfg["voice"]["character"] == "narrator" and "Luckiest" in cfg["font"]
    report = copy.deepcopy(story())
    del report["style"]
    must, _ = doc_short.review(doc_short.expand(report))
    assert any("sources" in m for m in must) and any("sfx" in m for m in must)


def test_a_sound_that_does_not_exist_is_refused_before_filming():
    cfg = doc_short.expand(story())
    cfg["sfx"].append({"tag": "thud", "line": 1})
    must, _ = doc_short.review(cfg)
    assert len(must) == 1 and "thud" in must[0] and "thump" in must[0]


@pytest.mark.parametrize("shot", [{"world": "moon", "view": "drive"}, {"film": "apollo/x.mp4", "from": 3.0}])
def test_a_new_take_films_the_shot_again(tmp_path, shot):
    """The number was dropped on the way, so a retake quietly used the old picture."""
    files = {doc_film.shot_file(tmp_path, {"index": 0, **doc_short.expand_shot({**shot, **take, "until": [0, "end"]}, 0, 2, "")[0]}, [864, 1536], "1") for take in ({}, {"take": 2}, {"take": 3})}
    assert len(files) == 3


def test_upload_text_says_who_it_is_for():
    assert "viewers: Made for kids." in doc_film.upload_text(doc_short.expand(story()))
    moon = json.loads((CONFIGS / "moon_cars.json").read_text(encoding="utf-8"))
    assert "viewers: Not made for kids." in doc_film.upload_text(doc_short.expand(moon))


def test_a_character_moves_its_mouth_only_in_its_own_lines():
    cfg = doc_short.expand(story())
    clock = doc_film.Clock(spoken(cfg))
    shots = doc_film.plan_shots(cfg, clock)
    said = {s["doc"]["view"]: s["doc"].get("speech") for s in shots}
    assert set(said["hello"]) == {"lumi"} and set(said["shade"]) == {"pom"} and set(said["touch"]) == {"pom"}
    assert said["first_snow"] is None  # the narrator is nobody on the screen
    for s in shots:
        for rows in (s["doc"].get("speech") or {}).values():
            assert all(b > 0 and a < s["seconds"] for a, b in rows)


def test_the_music_turns_where_the_picture_does():
    cfg = doc_short.expand(story())
    clock = doc_film.Clock(spoken(cfg))
    sections = doc_film.sections_of(cfg["score"]["sections"], clock)
    cuts = {round(s["start"], 3) for s in doc_film.plan_shots(cfg, clock)}
    storyscore.check(cfg["score"]["piece"], sections)
    assert all(any(abs(s["t0"] - c) < 0.003 for c in cuts) for s in sections[1:])
    assert sections[-1]["t1"] == pytest.approx(clock.end, abs=0.05)


@pytest.mark.parametrize("piece, rows, said", [("polka", [], "unknown piece"), ("snowflake", [], "sections"), ("snowflake", [{"t0": 0, "t1": 2, "style": "drive"}], "no style"),
                                               ("open_road", [{"t0": 0, "t1": 2, "style": "drive"}, {"t0": 1, "t1": 3, "style": "line"}], "overlaps")])
def test_a_bad_score_is_refused(piece, rows, said):
    with pytest.raises(ValueError, match=said):
        storyscore.check(piece, rows)


def test_whole_bars_fit_every_section():
    for piece, styles in storyscore.STYLES.items():
        for style in styles:
            for seconds in (2.0, 3.7, 8.2):
                ideal = storyscore.BEATS[piece] * 60 / storyscore.BPM[style]
                bar = seconds / storyscore.bars_in(piece, style, seconds)
                assert 0.6 * ideal < bar < 1.55 * ideal


@pytest.mark.parametrize("piece, home", [("snowflake", {7, 9, 11, 0, 2, 4, 6}), ("open_road", {2, 4, 5, 7, 9, 10, 0}), ("first_flight", {0, 2, 4, 5, 7, 9, 11}), ("moonlight", {5, 7, 9, 10, 0, 2, 4})])
def test_the_music_is_in_its_key_and_never_clips(piece, home, monkeypatch):
    """Without the recorded instruments the pads and chimes still carry the harmony."""
    monkeypatch.setattr(orchestra, "note", lambda *a, **k: np.zeros(1, dtype=np.float32))
    monkeypatch.setattr(orchestra, "timpani", lambda *a, **k: np.zeros(1, dtype=np.float32))
    style = {"snowflake": "night", "first_flight": "soar", "moonlight": "whole"}.get(piece, "drive")
    x = storyscore.track(piece, [{"t0": 0.0, "t1": 8.0, "style": style}], 9.0, Path("nowhere"))
    assert x.shape == (9 * 44100, 2) and np.isfinite(x).all() and np.abs(x).max() <= 0.71
    top = set(np.argsort(orchestra.chroma(x.mean(axis=1)))[::-1][:4].tolist())
    assert top <= home
