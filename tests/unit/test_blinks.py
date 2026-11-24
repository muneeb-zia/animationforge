"""Blinks with a person's rhythm (forge_blender_runtime/motion.py): about 17 a minute at rest, 26 while talking, and one with
every big swing of the head and eyes (Bentivoglio 1997; Evinger 1994; research notes "faces.md")."""

from __future__ import annotations

import pytest

from forge_blender_runtime import motion
from forge_blender_runtime.motion import Pose

pytestmark = pytest.mark.unit


def per_minute(blinks: list[float], seconds: float) -> float:
    return len(blinks) / seconds * 60


def test_people_blink_more_while_they_talk():
    rest = [per_minute(motion.blink_times(seed, 120.0), 120.0) for seed in range(20)]
    talk = [per_minute(motion.blink_times(seed, 120.0, speaking=[(0.0, 120.0)]), 120.0) for seed in range(20)]
    assert 14 <= sum(rest) / len(rest) <= 20
    assert 22 <= sum(talk) / len(talk) <= 30


def test_a_big_gaze_shift_brings_a_blink_with_it():
    blinks = motion.blink_times(7, 10.0, shifts=[4.2])
    assert any(abs(b - 4.2) <= motion.GAZE_BLINK for b in blinks)
    assert all(b2 - b1 >= 0.4 for b1, b2 in zip(blinks, blinks[1:], strict=False))  # blinks never run together


def test_gaze_shifts_are_found_where_the_head_swings_far_and_fast():
    def pose(yaw: float) -> Pose:
        return Pose(location=(0.0, 0.0, 0.0), yaw=yaw, joints={}, hips_offset=(0.0, 0.0, 0.0))

    fps = 24.0
    poses = [pose(0.0)] * 24 + [pose(min(60.0, 10.0 * i)) for i in range(12)] + [pose(60.0)] * 24
    shifts = motion.gaze_shifts(poses, fps)
    assert len(shifts) == 1 and 0.9 <= shifts[0] <= 1.3
    slow = [pose(i * 0.5) for i in range(120)]  # 60 degrees over 5 s: a slow turn, no blink needed
    assert motion.gaze_shifts(slow, fps) == []
