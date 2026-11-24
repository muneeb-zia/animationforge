"""The Tom and Jerry take (forge_blender_runtime/acting.py): a slow squash into the anticipation, a pop into a stretched accent on
ones, a big overshoot and a springy settle. Timing from the research notes (Avery's 5-frame rule; start, anticipation, accent,
settle)."""

from __future__ import annotations

import pytest

from forge_blender_runtime import acting
from forge_blender_runtime.motion import Pose

pytestmark = pytest.mark.unit
FPS = 24.0


def body() -> Pose:
    return Pose(location=(0.0, 0.0, 0.0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, 0.0))


def test_a_surprise_pose_is_played_as_a_take_unless_the_beat_says_otherwise():
    out = acting.takes([{"t": 1.0, "pose": "shock"}, {"t": 2.0, "pose": "gasp", "speed": "slow"},
                        {"t": 3.0, "pose": "cheer"}, {"t": 4.0, "pose": "scared", "speed": "snappy"}])
    assert [b.get("speed") for b in out] == ["take", "slow", None, "take"]


def test_the_take_winds_up_further_pops_faster_and_overshoots_more_than_a_snappy_move():
    t0 = 1.0
    ant, move, _settle = acting.SPEEDS["take"]
    assert ant >= 4 / FPS and move <= 2 / FPS + 1e-9  # several frames of wind-up, the accent in one or two
    deepest = min(acting.blend_curve(t0 - ant + i / 100 * ant, t0, "take") for i in range(101))
    snappy = min(acting.blend_curve(t0 - 0.08 + i / 100 * 0.08, t0, "snappy") for i in range(101))
    assert deepest < snappy - 0.1
    peak = max(acting.blend_curve(t0 + i / 1000, t0, "take") for i in range(600))
    assert peak > 1.2
    assert acting.blend_curve(t0 + 2.0, t0, "take") == 1.0


def test_the_takes_settle_goes_under_the_pose_once_then_lands_on_it():
    t0 = 1.0
    _ant, move, settle = acting.SPEEDS["take"]
    values = [acting.blend_curve(t0 + move + settle * i / 100, t0, "take") for i in range(101)]
    assert min(values) < 1.0 - 0.005  # a springy undershoot
    assert values[-1] == pytest.approx(1.0, abs=1e-6)
    assert all(abs(values[i] - values[i - 1]) < 0.06 for i in range(1, 101))  # no step inside the settle


def test_the_body_squashes_into_the_take_and_stretches_on_the_accent():
    beats = [{"t": 1.0, "pose": "shock"}]
    before = acting.apply(body(), beats, 1.0 - 0.02).squash[2]
    accent = max(acting.apply(body(), beats, 1.0 + i / 100).squash[2] for i in range(0, 12))
    rest = acting.apply(body(), beats, 2.0).squash[2]
    assert before < 0.9
    assert accent > 1.15
    assert rest == pytest.approx(1.0, abs=1e-3)
    sq = acting.apply(body(), beats, 1.0 - 0.02).squash
    assert sq[0] > 1.0 and sq[1] > 1.0  # squashed down, it widens: the volume stays


def test_a_take_reacts_within_avery_s_five_frames():
    """The accent lands at the beat: the eye registers an action in about five frames, so the wind-up may not delay it."""
    ant, move, _settle = acting.SPEEDS["take"]
    assert move * FPS <= 2.0
    assert (ant + move) * FPS <= 8.0  # the whole wind-up and pop together are a third of a second
