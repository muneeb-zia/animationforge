"""The cartoon orchestra: samples found by name, retuned right, stings in the music's own harmony, a hole for each hit."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from services.audio import orchestra as o

SR = o.SR
LIB = Path(__file__).resolve().parents[2] / "assets_library"
PACK = pytest.mark.skipif(not o.available(LIB), reason="VSCO 2 CE samples are not installed")


def test_note_names_are_read_with_c4_as_60_and_files_without_a_note_have_none():
    assert o.note_of("Sum_SHTrumpet_stac_A#3_v1_rr1") == 58
    assert o.note_of("glock_medium_C5") == 72
    assert o.note_of("Xylo_Medium_C4_ff_01_far") == 60
    assert o.note_of("KSHarp_A2_mf") == 45
    assert o.note_of("Trombone_Fall_A#1_1") == 34
    assert o.note_of("Timpani1_Hit_v1_rr1_Sum") is None


def _s(midi: int, v: int, name: str) -> o.Sample:
    return o.Sample(midi, v, Path(name))


def test_pick_takes_the_nearest_note_the_loud_layer_for_hits_and_rotates_round_robins():
    pack = [_s(60, 1, "a"), _s(60, 2, "b"), _s(60, 3, "c1"), _s(60, 3, "c2"), _s(64, 3, "e")]
    assert o.pick(pack, 61, loud=True).path.name == "c1"
    assert o.pick(pack, 61, loud=True, seed=1).path.name == "c2"
    assert o.pick(pack, 61, loud=False).path.name == "b"  # a middle layer for anything that is not a hit
    assert o.pick(pack, 63, loud=True).midi == 64
    assert o.pick(pack, 70, loud=True) is None  # never bent further than MAX_SHIFT


def _freq(x: np.ndarray) -> float:
    crossings = np.flatnonzero((x[:-1] < 0) & (x[1:] >= 0))
    return SR * (len(crossings) - 1) / (crossings[-1] - crossings[0])


def test_bending_an_octave_doubles_the_pitch_and_halves_the_length():
    t = np.arange(SR) / SR
    a = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    up = o.bend(a, 12.0)
    assert abs(_freq(up) - 880) < 2
    assert abs(up.size - SR / 2) < 3
    assert abs(_freq(o.bend(a, -3.0)) - 440 * 2 ** (-3 / 12)) < 2


def test_near_finds_the_closest_note_of_a_pitch_class():
    assert o.near(7, 79) == 79
    assert o.near(0, 79) == 84
    assert o.near(4, 75) == 76
    assert o.near(9, 38) == 33


def _chord_audio(root: int, major: bool, seconds: float) -> np.ndarray:
    """A plain organ chord: root, third and fifth over three octaves, a little louder on the root."""
    t = np.arange(int(seconds * SR)) / SR
    out = np.zeros_like(t)
    for pc, g in zip(o.triad((root, major)), (1.0, 0.7, 0.8), strict=True):
        for octave in (3, 4, 5):
            f = 440.0 * 2 ** ((pc - 9) / 12 + octave - 4)
            out += g * np.sin(2 * np.pi * f * t)
    return np.stack([out, out], axis=1).astype(np.float32) * 0.1


def test_the_chord_under_a_moment_is_found_among_the_keys_own_chords():
    song = np.concatenate([_chord_audio(0, True, 3.0), _chord_audio(7, True, 3.0), _chord_audio(9, False, 3.0),
                           _chord_audio(5, True, 3.0), _chord_audio(0, True, 3.0)])
    assert o.key_of(o.chroma(song.mean(axis=1))) == (0, True)
    assert o.chord_at(song, 2.5) == (0, True)
    assert o.chord_at(song, 5.5) == (7, True)
    assert o.chord_at(song, 8.5) == (9, False)
    assert o.chord_at(song, 11.5) == (5, True)
    assert o.chord_at(None, 3.0) == (0, True)  # no music: plain C major


def test_the_music_steps_back_for_a_hit_smoothly_and_only_around_it():
    total = 4 * SR
    g = o.hit_dips(total, [2.0])
    floor = 10 ** (-o.DIP_DB / 20)
    assert abs(g[int(2.0 * SR)] - floor) < 1e-3
    assert g[int(1.0 * SR)] == 1.0 and g[int(3.5 * SR)] == 1.0
    assert g[int((2.0 - o.DIP_LEAD - 0.01) * SR)] == 1.0  # nothing moves before the lead-in
    assert float(np.abs(np.diff(g)).max()) < 5e-4  # no click: never more than a tiny step per sample
    assert np.array_equal(o.hit_dips(total, []), np.ones(total, dtype=np.float32))


@PACK
def test_every_sting_plays_in_every_key():
    for tag, fn in o.STINGS.items():
        for root in range(12):
            for major in (True, False):
                x, lead = fn(LIB, (root, major), 0, True)
                assert float(np.abs(x).max()) > 1e-3, (tag, root, major)
                assert lead >= 0.0


def heard_chord(c: np.ndarray) -> tuple[int, bool]:
    """Which of the 24 major and minor triads a chroma vector fits best: how an ear names a chord."""
    c = c / c.sum()
    return max(((r, m) for r in range(12) for m in (True, False)),
               key=lambda ch: sum(c[pc] * w for pc, w in zip(o.triad(ch), (1.0, 0.8, 0.9), strict=True)))


@PACK
@pytest.mark.parametrize("chord", [(r, m) for r in range(12) for m in (True, False)])
def test_a_brass_stab_sounds_the_chord_it_was_asked_for_in_every_key(chord):
    for sting in (o.take, o.tada):
        x, _ = sting(LIB, chord, 0, True)
        assert heard_chord(o.chroma(x[: int(0.4 * SR)])) == chord, sting.__name__


@PACK
def test_a_sting_played_over_music_is_in_that_musics_chord():
    song = _chord_audio(2, True, 8.0)  # D major
    got = o.play(LIB, "sting_take", song, 4.0)
    assert got is not None
    assert heard_chord(o.chroma(got[0][: int(0.4 * SR)].mean(axis=1))) == (2, True)


def test_without_the_pack_nothing_is_played_and_each_new_sting_has_a_fallback(tmp_path):
    assert o.play(tmp_path, "sting_take", None, 0.0) is None
    for tag in ("sting_take", "sting_land", "sting_dash", "sting_fall", "sting_hop"):
        assert tag in o.FALLBACK


@PACK
def test_a_ta_da_resolves_home_even_when_the_music_is_passing_through_another_chord():
    song = np.concatenate([_chord_audio(2, True, 4.0), _chord_audio(7, True, 2.0), _chord_audio(2, True, 4.0),
                           _chord_audio(4, False, 2.0)])  # D major, and at the moment of the win an E minor
    assert o.chord_at(song, 11.5) == (4, False) and o.key_at(song, 11.5) == (2, True)
    got = o.play(LIB, "tada", song, 11.5)
    assert got is not None
    assert heard_chord(o.chroma(got[0][int(0.2 * SR): int(0.6 * SR)].mean(axis=1))) == (2, True)
