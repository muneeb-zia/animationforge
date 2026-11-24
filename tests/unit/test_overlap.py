"""Overlapping action in the acting layer (forge_blender_runtime/acting.py): in a pose change the hips lead and the hands
arrive last, instead of every joint starting and stopping on the same frame (the "procedural" look)."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import acting
from forge_blender_runtime.motion import Pose

pytestmark = pytest.mark.unit
FPS = 24.0


def body() -> Pose:
    return Pose(location=(0.0, 0.0, 0.0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, 0.0))


def angle(pose: Pose, joint: str) -> float:
    x, y, z = pose.joints.get(joint, (0.0, 0.0, 0.0))
    return math.sqrt(x * x + y * y + z * z)


def progress(beats, joint: str, t: float, t_end: float) -> float:
    """How far a joint has come towards its end pose (0 at rest, 1 at the end)."""
    end = angle(acting.apply(body(), beats, t_end), joint)
    return angle(acting.apply(body(), beats, t), joint) / end if end else 1.0


def test_the_hands_arrive_after_the_shoulders_in_a_pose_change():
    beats = [{"t": 0.5, "pose": "cheer"}]
    mid = 0.5 + 0.12
    upper = progress(beats, "upper_arm.L", mid, 3.0)
    hand = progress(beats, "hand.L", mid, 3.0) if angle(acting.apply(body(), beats, 3.0), "hand.L") else None
    fore = progress(beats, "forearm.L", mid, 3.0)
    assert fore < upper - 0.05  # the forearm trails the upper arm
    if hand is not None:
        assert hand <= fore + 1e-9
    for joint in ("upper_arm.L", "forearm.L"):  # and everything arrives
        assert progress(beats, joint, 1.5, 3.0) == pytest.approx(1.0, abs=1e-6)


def test_a_face_change_during_a_move_leaves_the_body_alone():
    """A beat that only changes the face inherits the pose; it used to restart the move and snap the arms to the end pose.
    The body must now move exactly as it would without that beat."""
    plain = [{"t": 0.5, "pose": "cheer"}]
    with_face = [{"t": 0.5, "pose": "cheer"}, {"t": 0.62, "face": "happy"}, {"t": 0.7, "look": "camera"}]
    for f in range(int(1.6 * FPS)):
        a, b = acting.apply(body(), plain, f / FPS), acting.apply(body(), with_face, f / FPS)
        for joint in set(a.joints) | set(b.joints):
            assert a.joints.get(joint) == pytest.approx(b.joints.get(joint), abs=1e-9), (joint, f)


def spikes(series: list[float]) -> list[int]:
    """Frames where the motion jumps: a step much larger than the steps on both sides of it (a pop, not a fast move)."""
    steps = [abs(series[f] - series[f - 1]) for f in range(1, len(series))]
    return [f for f in range(1, len(steps) - 1) if steps[f] > 20.0 and steps[f] > 2.5 * max(steps[f - 1], steps[f + 1])]


@pytest.mark.parametrize("gap", [0.2, 0.35, 0.6, 1.0])
def test_back_to_back_poses_never_pop(gap):
    beats = [{"t": 0.4, "pose": "cheer"}, {"t": 0.4 + gap, "pose": "shrug"}, {"t": 0.4 + 2 * gap, "pose": None}]
    frames = [acting.apply(body(), beats, f / FPS) for f in range(int((0.4 + 3 * gap + 0.8) * FPS))]
    joints = {j for p in frames for j in p.joints}
    for joint in joints:
        for axis in range(3):
            series = [p.joints.get(joint, (0.0, 0.0, 0.0))[axis] for p in frames]
            assert not spikes(series), (joint, axis, gap)


def test_lags_grow_from_the_hips_out_to_the_hands():
    assert acting.joint_lag("hips", "normal") == 0.0
    assert 0 < acting.joint_lag("spine", "normal") < acting.joint_lag("forearm.L", "normal") < acting.joint_lag("hand.L", "normal")
    assert acting.joint_lag("hand.L", "snappy") < acting.joint_lag("hand.L", "normal") < acting.joint_lag("hand.L", "slow")


def test_a_quick_new_pose_starts_from_where_the_body_really_is():
    """Two poses 0.2 s apart: the second used to start from the first pose's end, and a forearm leapt 70 degrees."""
    beats = [{"t": 0.4, "pose": "cheer"}, {"t": 0.6, "pose": "shrug"}]
    frames = [acting.apply(body(), beats, f / FPS) for f in range(int(1.6 * FPS))]
    for joint in ("forearm.R", "upper_arm.L", "spine"):
        for axis in range(3):
            assert not spikes([p.joints.get(joint, (0.0, 0.0, 0.0))[axis] for p in frames]), (joint, axis)
