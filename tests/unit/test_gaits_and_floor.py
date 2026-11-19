"""The keyed walk and run, and feet on the floor: what the frames showed (walking in the air, stiff legs) must not come back."""

from __future__ import annotations

from dataclasses import replace

import pytest

from forge_blender_runtime import footlock, gaits, motion
from forge_blender_runtime import kinematics as k

pytestmark = pytest.mark.unit


def sample(run: bool = False, n: int = 48) -> list[dict]:
    return [gaits.cycle(i / n, run=run)[0] for i in range(n)]


def test_the_walk_strikes_with_the_heel_bends_the_knee_in_the_swing_and_swings_the_opposite_arm():
    at = lambda u: gaits.cycle(u)[0]  # noqa: E731
    contact = at(0.0)
    assert contact["thigh.L"][0] < -15                     # left leg reaching forward
    sole = contact["thigh.L"][0] + contact["shin.L"][0] + contact["foot.L"][0]
    assert sole < -8                                        # toes up: the heel lands first
    swing = max(at(u / 48)["shin.L"][0] for u in range(24, 48))
    assert swing > 45                                       # the free leg folds to clear the floor
    assert contact["upper_arm.L"][0] > 10 and contact["upper_arm.R"][0] < -10  # left leg forward, left arm back
    assert contact["upper_arm.L"][1] < 0 < contact["upper_arm.R"][1]           # both held out, clear of the body


def test_both_cycles_are_smooth_with_no_pops():
    for run in (False, True):
        frames = sample(run)
        for a, b in zip(frames, frames[1:] + frames[:1], strict=True):
            for joint in a:
                assert max(abs(x - y) for x, y in zip(a[joint], b[joint], strict=True)) < 15, (run, joint)


def test_a_run_takes_longer_strides_than_a_walk():
    assert gaits.RUN_STRIDE > gaits.WALK_STRIDE * 1.5


def _floating() -> motion.Pose:
    j = {"thigh.L": (-30.0, 0.0, 0.0), "shin.L": (60.0, 0.0, 0.0), "foot.L": (-30.0, 0.0, 0.0),  # knees bent, soles flat
         "thigh.R": (-30.0, 0.0, 0.0), "shin.R": (60.0, 0.0, 0.0), "foot.R": (-30.0, 0.0, 0.0)}
    return motion.Pose(location=(0.0, 0.0, 0.0), yaw=0.0, joints=j, hips_offset=(0.0, 0.0, 0.0))


def test_a_body_with_bent_knees_is_put_down_on_the_floor_when_it_stands_or_walks():
    pose = _floating()
    assert k.Posed(pose.joints, pose.hips_offset).lowest_contact() > 0.02   # bent knees, the body held up: walking in the air
    for settled in (footlock.settle(pose, grounded=True), footlock.settle(replace(pose, gait=1.0))):
        assert abs(k.Posed(settled.joints, settled.hips_offset).lowest_contact()) < 1e-6


def test_a_hop_a_tumble_and_a_real_leap_stay_in_the_air():
    pose = _floating()
    assert footlock.settle(pose) == pose                                     # not walking, not marked as on the ground
    assert footlock.settle(replace(pose, pitch=40.0), grounded=True).hips_offset == pose.hips_offset
    leap = replace(pose, hips_offset=(0.0, 0.0, 0.3))
    assert footlock.settle(leap, grounded=True, max_drop=footlock.CLIP_SETTLE) == leap


def test_nothing_is_pushed_below_the_floor():
    sunk = replace(_floating(), hips_offset=(0.0, 0.0, -0.4))
    assert footlock.settle(sunk, grounded=True) == sunk                      # settling only ever lowers a floating body
    assert k.Posed(*(lambda p: (p.joints, p.hips_offset))(footlock.clamp_to_floor(sunk))).lowest_contact() >= -1e-6
