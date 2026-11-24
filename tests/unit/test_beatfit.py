"""Music that hits the gags: the beat finder, the tempo map, the re-timed track, and the music's stop before a take."""

from __future__ import annotations

import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pytest

from services.audio import beatfit as bf
from services.audio import orchestra
from services.audio import shorts_audio as sa

SR = bf.SR
CLICK = (np.sin(2 * np.pi * 1500 * np.arange(400) / SR) * np.exp(-np.arange(400) / 60)).astype(np.float32)


def clicks(bpm: float, phase: float, seconds: float, off: float = 0.0) -> np.ndarray:
    """A click on every beat; with *off*, a softer click (that loud) on every off-beat too."""
    x = np.zeros(int(seconds * SR), np.float32)
    p = 60 / bpm
    for t in np.arange(phase, seconds - 0.1, p):
        i = int(round(t * SR))
        x[i:i + 400] += CLICK
        j = int(round((t + p / 2) * SR))
        if off and j + 400 < len(x):
            x[j:j + 400] += off * CLICK
    return x


def first_onset_near(mono: np.ndarray, t: float, win: float = 0.15) -> float:
    a = int((t - win) * SR)
    seg = np.abs(mono[a:a + int(2 * win * SR)])
    idx = np.nonzero(seg > 0.3 * seg.max())[0]
    starts = (a + idx[np.insert(np.diff(idx) > 50, 0, True)]) / SR  # the first sample of each click
    return float(starts[np.argmin(np.abs(starts - t))])


def test_the_beat_of_a_steady_track_is_found_to_the_millisecond() -> None:
    g = bf.grid(clicks(117.0, 0.23, 60))
    assert g.bpm == pytest.approx(117.0, abs=0.05)
    assert g.phase == pytest.approx(0.23, abs=0.003)
    assert g.steady == 1.0


def test_a_beat_is_not_mistaken_for_its_off_beat_or_half_tempo() -> None:
    g = bf.grid(clicks(96.0, 0.1, 40, off=0.5))
    assert g.bpm == pytest.approx(96.0, abs=0.05)  # not 192 (every click) or 48
    assert abs(g.off(0.1)) < 0.003


def test_every_reachable_hit_lands_on_a_strong_beat_with_a_gentle_bend() -> None:
    g = bf.grid(clicks(120.0, 0.0, 40))
    hits = [2.13, 4.7, 4.75, 9.31, 14.02]  # 4.7: 2.57 s after the first, reachable within an 8% bend at 120 BPM
    pieces, report = bf.tempo_map(g, hits, 16.0)
    aligned = [r for r in report if r["aligned"]]
    assert [r["t"] for r in report] == hits
    assert report[2] == {"t": 4.75, "aligned": False, "rate": None, "why": "too close to the hit before"}
    assert len(aligned) == 4
    for p in pieces:  # the track time reached at the end of each piece is a beat, at a tempo within the bend
        end = p.src + p.rate * (p.t1 - p.t0)
        if p.t1 in hits:
            assert abs(g.off(end)) < 1e-6
        assert abs(p.rate - 1) <= bf.MAX_BEND + 1e-9
    assert pieces[0].t0 == 0 and pieces[-1].t1 == 16.0
    assert all(a.t1 == b.t0 for a, b in zip(pieces, pieces[1:], strict=False))


def test_a_hit_no_beat_can_reach_is_left_off_the_beat_and_said_so() -> None:
    g = bf.grid(clicks(60.0, 0.0, 40))  # one beat a second: two hits 0.4 s apart cannot both be on one
    _, report = bf.tempo_map(g, [3.0, 3.4], 8.0)
    assert sum(r["aligned"] for r in report) == 1
    assert "beat" in next(r for r in report if not r["aligned"])["why"]


def test_a_passage_that_accents_the_and_gets_its_hits_on_the_and() -> None:
    x = clicks(100.0, 0.0, 30) * 0.4 + clicks(100.0, 0.3, 30)  # the clicks 0.3 s after each beat are the loud ones
    g = bf.grid(x)
    loud = 0.3 % g.period
    for p in bf.strong_pulses(g, 5.0, 12.0):
        assert abs(((p - loud) % g.period + 0.05) % g.period - 0.05) < 0.01


def test_the_retimed_track_puts_a_click_on_every_aligned_hit_to_the_frame() -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    x = clicks(110.0, 0.05, 30)
    track = np.stack([x, x], axis=1)
    hits = [1.9, 4.4, 7.05, 10.6]
    out, info = bf.fitted(track, hits, 12.0, ff)
    assert info["fitted"] and info["bpm"] == pytest.approx(110.0, abs=0.05)
    assert len(out) == 12 * SR
    for r in info["hits"]:
        if r["aligned"]:
            assert abs(first_onset_near(out.mean(axis=1), r["t"]) - r["t"]) < 1 / bf.FPS / 4  # a quarter of a frame
    assert sum(r["aligned"] for r in info["hits"]) >= 3


def test_a_track_with_no_steady_beat_is_left_as_it_is() -> None:
    rng = np.random.default_rng(1)
    noise = (rng.normal(0, 0.1, 20 * SR) * np.repeat(rng.uniform(0, 1, 20 * 7), SR // 7 + 1)[: 20 * SR]).astype(np.float32)
    track = np.stack([noise, noise], axis=1)
    out, info = bf.fitted(track, [3.0, 6.0], 10.0, "ffmpeg", bf.Grid(0.5, 0.0, 0.2))
    assert not info["fitted"]
    assert np.array_equal(out, track[: 10 * SR])


def test_the_music_bed_is_retimed_only_when_there_are_hits(tmp_path: Path) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    x = (clicks(110.0, 0.05, 20) * 32000).astype(np.int16)
    f = tmp_path / "steady.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())
    plain = sa.music_bed(f, 8.0, ff)
    report: list[dict] = []
    assert np.array_equal(sa.music_bed(f, 8.0, ff, report=report), plain) and not report
    fitted = sa.music_bed(f, 8.0, ff, hits=[2.0, 5.3], report=report)
    assert report[0]["track"] == "steady" and report[0]["fitted"]
    assert fitted.shape == plain.shape and not np.array_equal(fitted, plain)
    assert bf.beat_at(report, 4.0) == pytest.approx(60 / 110 / next(p for p in report[0]["pieces"] if p["t0"] <= 4.0 <= p["t1"])["rate"])
    assert bf.beat_at(report, 99.0) == 0.0


def test_the_music_stops_dead_a_beat_before_a_take_and_is_back_on_the_next_beat() -> None:
    g = orchestra.take_stops(10 * SR, [(4.0, 0.5)])
    at = lambda t: float(g[int(t * SR)])  # noqa: E731
    assert at(3.45) == 1.0 and at(4.55) == 1.0              # untouched outside the beat either side
    assert at(3.6) == 0.0 and at(4.0) == 0.0 and at(4.4) == 0.0  # silent through the whistle and the stab
    assert at(4.5 - orchestra.STOP_IN / 2) == pytest.approx(0.5, abs=0.05)  # back just before the next beat
    slow = orchestra.take_stops(10 * SR, [(4.0, 2.0), (8.0, 0.0)])
    assert float(slow[int((4.0 - orchestra.STOP_MAX - 0.02) * SR)]) == 1.0  # a slow beat never makes a long silence
    assert float(slow[int(7.7 * SR)]) == 0.0                     # an unknown beat uses 120 BPM


def test_the_mix_silences_the_music_around_a_take_but_not_the_effects() -> None:
    music = np.full((6 * SR, 2), 0.3, np.float32)
    stab = np.full((SR // 4, 2), 0.5, np.float32)
    kw = {"voice": [], "music": music, "effects": [(stab, 3.0, 1.0, 0.0)], "hits": [3.0]}
    plain = sa.mix_stereo(6.0, **kw)
    stopped = sa.mix_stereo(6.0, **kw, stops=[(3.0, 0.5)])
    assert np.abs(stopped[int(2.7 * SR)]).max() < 1e-4 < np.abs(plain[int(2.7 * SR)]).max()
    assert np.abs(stopped[int(3.1 * SR)]).max() > 0.1  # the stab still plays
    assert np.allclose(stopped[: int(2.4 * SR)], plain[: int(2.4 * SR)])


def test_the_hit_check_finds_a_stab_on_its_frame_under_music() -> None:
    from scripts.hit_check import attack_near

    rng = np.random.default_rng(5)
    film = rng.normal(0, 0.02, 6 * SR).astype(np.float32) + clicks(130.0, 0.1, 6) * 0.1  # music, stepped back for the hit
    stab = (rng.normal(0, 0.5, SR // 4) * np.exp(-np.arange(SR // 4) / 4000)).astype(np.float32)  # a brass stab: broadband
    at = int(3.217 * SR)
    film[at:at + len(stab)] += stab
    env = bf.onset_envelope(film)
    assert abs(attack_near(env, 3.217) - 3.217) < 0.5 / bf.FPS     # within half a frame
    assert abs(attack_near(env, 3.217 + 1.5 / bf.FPS) - 3.217) < 0.5 / bf.FPS  # and reports one placed 1.5 frames early


def test_the_hit_check_takes_its_hits_from_the_timeline_as_the_mixer_does() -> None:
    from scripts.hit_check import hits_of

    shot = {"start": 2.0, "duration": 4.0, "shot3d": {"actors": [{"id": "biscuit", "acting": [
        {"t": 1.0, "pose": "shock", "squash": 0.8}, {"t": 2.5, "squash": 0.7}]}]}}
    got = hits_of({"shots": [shot]})
    assert [tag for tag, _ in got] == ["sting_take", "sting_land"]
    assert got[1][1] == pytest.approx(4.5)


def test_the_music_stops_only_for_takes_spaced_well_apart() -> None:
    assert orchestra.spaced([30.0, 3.0, 6.5, 11.5, 12.0]) == [3.0, 11.5, 30.0]
    assert orchestra.spaced([]) == []


def test_two_characters_hits_at_one_moment_are_one_hit_the_bigger() -> None:
    # Episode 7 at 79.55 s: one character lands, another takes, 10 ms apart
    cues = [{"tag": "bonk", "start": 79.55, "gain": 0.24}, {"tag": "sting_land", "start": 79.55, "gain": 0.21},
            {"tag": "sting_take", "start": 79.56, "gain": 0.32}, {"tag": "sting_land", "start": 81.0, "gain": 0.3},
            {"tag": "sting_land", "start": 81.1, "gain": 0.4}, {"tag": "tada", "start": 90.0, "gain": 0.3}]
    out = sa.one_hit_per_moment(cues)
    assert [(c["tag"], c["start"]) for c in out] == [("bonk", 79.55), ("sting_take", 79.56), ("sting_land", 81.1), ("tada", 90.0)]
