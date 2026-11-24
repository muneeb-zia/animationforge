"""Arms stay out of other people's heads (forge_blender_runtime/touch.py, clear_of_others). The golden film gate caught Papa's arm
6 cm inside Biscuit's head once his gasp became a full take (E3, 2026-11-24): the solver kept an arm out of its own body only."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import kinematics as k
from forge_blender_runtime import touch
from forge_blender_runtime.motion import Pose

pytestmark = pytest.mark.unit
BODY = touch.Body(scale=1.0, head_center=(0.0, 0.0, 1.3), head_r=(0.25, 0.23, 0.26), hair=(), torso_r=(0.2, 0.15, 0.18))


def standing() -> Pose:
    return Pose(location=(0.0, 0.0, 0.0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, 0.0))


def deepest(pose: Pose, side: str, heads) -> float:
    posed = k.Posed(pose.joints, pose.hips_offset)
    pts = ((touch.grip_point(posed, side), touch.HAND_R), (posed.head[f"hand.{side}"], touch.ARM_R),
           (posed.head[f"forearm.{side}"], touch.ARM_R))
    return max(r + rc - math.dist(touch.to_world(pose, p, 1.0), c) for p, r in pts for c, rc in heads)


def test_an_arm_inside_someone_elses_head_is_pushed_out():
    pose = standing()
    hand = touch.to_world(pose, touch.grip_point(k.Posed(pose.joints, pose.hips_offset), "L"), 1.0)
    heads = [((hand[0] + 0.05, hand[1], hand[2]), 0.2)]  # another child's head right where the left hand hangs
    assert deepest(pose, "L", heads) > 0.1
    cleared, moved = touch.clear_of_others(pose, BODY, "L", heads)
    assert moved
    assert deepest(cleared, "L", heads) <= touch.SKIN_TOLERANCE


def test_an_arm_already_clear_is_left_alone_and_a_light_touch_stays():
    pose = standing()
    far = [((3.0, 3.0, 1.3), 0.2)]
    assert touch.clear_of_others(pose, BODY, "R", far) == (pose, False)
    hand = touch.to_world(pose, touch.grip_point(k.Posed(pose.joints, pose.hips_offset), "R"), 1.0)
    resting = [((hand[0] - touch.HAND_R - 0.2 + 0.005, hand[1], hand[2]), 0.2)]  # a pat: 5 mm of contact
    assert touch.clear_of_others(pose, BODY, "R", resting)[1] is False
