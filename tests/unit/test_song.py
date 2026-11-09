"""A sung song in a film's sound: when each piece lands, and what makes way for it."""

import numpy as np

from services.audio import song as sung
from services.audio.shorts_audio import SR


def rms(x: np.ndarray) -> float:
    return float(np.sqrt((x**2).mean()))


def at(x: np.ndarray, t0: float, t1: float) -> np.ndarray:
    return x[int(t0 * SR):int(t1 * SR)]


def test_a_piece_lands_where_the_shot_says():
    shots = [{"start": 0.0}, {"start": 10.0, "sing": [{"src": [1, 2], "at": 2.5}]}, {"start": 20.0}]
    assert [p["at"] for p in sung.pieces_for(shots)] == [12.5]


def test_no_plan_without_a_recording_or_without_pieces():
    shots = [{"start": 0.0, "sing": [{"src": [1, 2], "at": 0.0}]}]
    assert sung.plan_for(None, shots) is None
    assert sung.plan_for({"file": "a.wav"}, [{"start": 0.0}]) is None
    plan = sung.plan_for({"file": "a.wav", "air_left": 0.5, "license": {"spdx": "MIT"}}, shots)
    assert plan is not None and plan["air_left"] == 0.5 and "license" not in plan


def run(pieces, seconds=10.0, **plan):
    n = int(seconds * SR)
    bed = np.full((n, 2), 0.1, dtype=np.float32)
    air = np.full((n, 2), 0.2, dtype=np.float32)
    song = np.full((n, 2), 0.5, dtype=np.float32)
    effects = [(np.ones((10, 2), dtype=np.float32), 3.0, 1.0, 0.0), (np.ones((10, 2), dtype=np.float32), 8.0, 1.0, 0.0)]
    return sung.splice(bed, air, effects, song, {"pieces": pieces, **plan})


def test_the_film_music_makes_way_and_comes_back():
    mixed, _, _ = run([{"src": [0, 4], "at": 2.0, "fade_in": 0.2, "fade_out": 0.2}])
    assert abs(rms(at(mixed, 0.5, 1.5)) - 0.1) < 1e-3  # the film's music before it
    assert abs(rms(at(mixed, 3.0, 5.0)) - 0.5) < 1e-3  # only the song during it
    assert abs(rms(at(mixed, 7.0, 9.0)) - 0.1) < 1e-3  # the film's music again


def test_music_back_false_keeps_the_film_music_away():
    mixed, _, _ = run([{"src": [0, 2], "at": 2.0, "fade_out": 0.1, "music_back": False}])
    assert rms(at(mixed, 6.0, 9.0)) < 1e-6


def test_the_air_and_the_effects_sink_under_singing():
    _, air, fx = run([{"src": [0, 4], "at": 2.0}], air_left=0.25, fx_left=0.5)
    assert air is not None
    assert abs(rms(at(air, 3.0, 5.0)) - 0.05) < 1e-3
    assert abs(rms(at(air, 8.0, 9.0)) - 0.2) < 1e-3
    assert fx[0][2] == 0.5  # during the singing
    assert fx[1][2] == 1.0  # after it


def test_a_chord_that_is_not_sung_leaves_the_air_alone():
    _, air, fx = run([{"src": [0, 4], "at": 2.0, "sung": False}], air_left=0.25, fx_left=0.5)
    assert air is not None and abs(rms(at(air, 3.0, 5.0)) - 0.2) < 1e-3
    assert fx[0][2] == 1.0


def test_a_piece_past_the_end_of_the_film_is_cut_short():
    mixed, _, _ = run([{"src": [0, 8], "at": 8.0, "fade_out": 0.1}])
    assert len(mixed) == int(10.0 * SR)
