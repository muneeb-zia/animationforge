"""Clip playback: sampling, looping, one-shots and cross-fades (forge_blender_runtime.clips)."""

from __future__ import annotations

import pytest

from forge_blender_runtime import clips

pytestmark = pytest.mark.unit


def make(values, *, fps=10.0, loop=True, joint="head"):
    """A one-joint clip whose head yaw takes *values* (degrees); hips z follows the frame index."""
    return {"format": "animationforge.clip/1", "fps": fps, "loop": loop, "frames": len(values), "joints": [joint],
            "rot": [[0.0, 0.0, v] for v in values], "hips": [[0.0, 0.0, i * 0.01] for i in range(len(values))],
            "travel_speed": 0.0}


def yaw(pose):
    return pose[0]["head"][2]


def test_samples_interpolate_between_frames():
    c = make([0.0, 10.0, 20.0, 30.0])
    assert yaw(clips.sample(c, 0.15)) == pytest.approx(15.0)
    assert clips.sample(c, 0.15)[1][2] == pytest.approx(0.015)


def test_a_loop_wraps_smoothly_from_its_last_frame_to_its_first():
    c = make([0.0, 10.0, 20.0, 10.0])
    assert clips.duration(c) == pytest.approx(0.4)
    assert yaw(clips.sample(c, 0.35)) == pytest.approx(5.0)  # halfway from 10 back to 0
    assert yaw(clips.sample(c, 0.4 + 0.1)) == pytest.approx(10.0)  # second cycle


def test_a_loop_that_turns_through_180_degrees_wraps_without_spinning_back():
    c = make([170.0, 175.0, 180.0, 185.0])  # stored unwrapped; the next cycle starts again at 170 (= -190)
    assert yaw(clips.sample(c, 0.35)) == pytest.approx(177.5)  # between 185 and 170, not through 0


def test_a_one_shot_holds_its_first_and_last_poses():
    c = make([0.0, 30.0, 60.0], loop=False)
    assert clips.duration(c) == pytest.approx(0.2)
    assert yaw(clips.sample(c, -1.0)) == 0.0
    assert yaw(clips.sample(c, 5.0)) == 60.0


def block(*segments, fade=0.2, **extra):
    return {"clips": {"a": make([0.0] * 4), "b": make([90.0] * 4, loop=False)}, "segments": list(segments),
            "fade": fade, **extra}


def test_a_one_shot_fades_in_and_out_of_the_base_without_a_pop():
    b = block({"clip": "a", "start": 0.0, "end": 1.2}, {"clip": "b", "start": 1.0, "end": 2.2},
              {"clip": "a", "start": 2.0, "end": 9.0, "open_end": True})
    samples = [yaw(clips.evaluate(b, i / 100)) for i in range(0, 400)]
    assert samples[0] == 0.0 and samples[150] == pytest.approx(90.0) and samples[399] == 0.0
    assert max(abs(x - y) for x, y in zip(samples, samples[1:], strict=False)) < 10.0  # never jumps


def test_blending_respects_angle_wrap_between_clips():
    b = {"clips": {"a": make([179.0] * 2), "b": make([-179.0] * 2)}, "fade": 0.2,
         "segments": [{"clip": "a", "start": 0.0, "end": 1.1}, {"clip": "b", "start": 1.0, "end": 3.0}]}
    mid = yaw(clips.evaluate(b, 1.05))
    assert abs(mid) > 178.0  # 179 and -179 are 2 degrees apart: the blend stays near 180, it does not pass 0


def test_before_and_after_all_segments_the_nearest_one_holds():
    b = block({"clip": "b", "start": 1.0, "end": 2.0})
    assert yaw(clips.evaluate(b, 0.0)) == 90.0 and yaw(clips.evaluate(b, 5.0)) == 90.0


def test_the_first_segment_starts_at_full_weight_and_an_open_end_never_fades():
    assert clips.weight({"start": 0.0, "end": 1.0}, 0.0, 0.3) == 1.0
    assert clips.weight({"start": 0.0, "end": 1.0, "open_end": True}, 1.0, 0.3) == 1.0
    assert clips.weight({"start": 0.5, "end": 1.0}, 0.5, 0.3) == 0.0


def test_a_null_fade_means_the_blocks_fade():
    """Regression: a segment re-serialised through the shot schema carries ``fade_in: null``; it crashed playback."""
    seg = {"start": 1.0, "end": 2.0, "fade_in": None, "fade_out": None}
    assert clips.weight(seg, 1.15, 0.3) == clips.weight({"start": 1.0, "end": 2.0}, 1.15, 0.3)
