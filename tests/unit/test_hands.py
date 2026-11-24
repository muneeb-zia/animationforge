"""Hands with real fingers (forge_blender_runtime/hands.py): the frame audit of 2026-11-24 found the toon hands non-human,
and held props sat against a mitten or floated beside it. Fingers now curl until they touch what the hand holds."""

from __future__ import annotations

import pytest

from forge_blender_runtime import hands as H
from forge_blender_runtime import kinematics as k

pytestmark = pytest.mark.unit
AT_WRIST = ((0.0, 0.0, 0.0), k.IDENTITY, 1.0)  # a hand with its wrist at the origin, not turned, body scale 1


def test_each_hand_has_a_thumb_and_three_fingers_of_three_bones():
    bones = H.bones()
    assert len(bones) == 2 * 4 * 3
    names = {b[0] for b in bones}
    for side in "LR":
        for finger in H.FINGERS:
            chain = [H.bone_name(finger, i, side) for i in range(3)]
            assert set(chain) <= names
            parents = {b[0]: b[1] for b in bones}
            assert parents[chain[0]] == f"hand.{side}" and parents[chain[1]] == chain[0] and parents[chain[2]] == chain[1]


@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize("finger", ["index", "middle", "ring"])
def test_a_curling_finger_closes_towards_the_palm(side, finger):
    rest_tip = H.finger_points(side, finger, 0.0)[-1]
    half_tip = H.finger_points(side, finger, 0.5)[-1]
    inward = H.inward(side)
    assert k.dot(k.sub(half_tip, rest_tip), inward) > 0.03  # the tip swings in, over the palm
    assert half_tip[2] > rest_tip[2]  # and up, as a finger folds


@pytest.mark.parametrize("side", ["L", "R"])
def test_the_thumb_swings_across_to_meet_the_fingers(side):
    middle = H.finger_points(side, "middle", 0.6)
    rest = H.finger_points(side, "thumb", 0.0)[-1]
    closed = H.finger_points(side, "thumb", 1.0)[-1]
    target = middle[2]
    assert k.norm(k.sub(closed, target)) < k.norm(k.sub(rest, target)) - 0.02


def test_the_right_hand_mirrors_the_left():
    for finger in H.FINGERS:
        a = H.finger_points("L", finger, 0.7, 0.3)
        b = H.finger_points("R", finger, 0.7, 0.3)
        for p, q in zip(a, b, strict=True):
            assert p[0] == pytest.approx(-q[0], abs=1e-9) and p[1] == pytest.approx(q[1]) and p[2] == pytest.approx(q[2])


def test_baked_joint_rotations_reproduce_the_finger_points():
    """``animate`` bakes ``joint_eulers``: chaining them from the hand must land the finger where the solver put it."""
    values = (0.4, 0.7, 0.55, 0.9, 0.3)
    for side in "LR":
        eulers = H.joint_eulers(side, values)
        for n, finger in enumerate(H.FINGERS):
            p = H.finger_root(side, finger)
            d = H.finger_dir(side, finger)
            w = k.IDENTITY
            for i, length in enumerate(H.lengths(finger)):
                w = k.mul(w, k.euler_to_matrix(eulers[H.bone_name(finger, i, side)]))
                p = k.add(p, k.apply(w, k.scale(d, length)))
            want = H.finger_points(side, finger, values[n], values[4])[-1]
            assert k.norm(k.sub(p, want)) < 1e-6


def test_a_balls_size_is_its_radius_and_a_boxs_is_its_edge():
    assert H.prop_half("ball", 0.09) == pytest.approx(0.09)  # a ball held "in the hand" used to sink 4.5 cm into the palm
    assert H.prop_half("box", 0.13) == pytest.approx(0.065)
    assert H.prop_half("cylinder", (0.025, 0.12)) == pytest.approx(0.025)


@pytest.mark.parametrize("side", ["L", "R"])
@pytest.mark.parametrize(("shape", "size"), [("ball", 0.045), ("box", 0.09), ("box", 0.13), ("ball", 0.09),
                                             ("cylinder", (0.025, 0.12))])
def test_a_seated_thing_is_gripped_by_fingers_that_touch_it_without_sinking_in(side, shape, size):
    centre = k.sub(H.seat(side, shape, size), H.HAND_HEAD[side])
    solid = H.solid_of(shape, size, centre)
    pose, touching = H.grasp(AT_WRIST, side, solid)
    assert touching >= 3
    assert H.penetration(AT_WRIST, side, pose, solid) < 0.0005
    for n, finger in enumerate(H.FINGERS):  # every finger that touched rests within a few millimetres of the surface
        gap = H.finger_gap(AT_WRIST, side, finger, pose.values()[n], pose.spread, solid)
        assert gap < 0.01 or pose.values()[n] >= 0.99


def test_a_grip_follows_the_hand_when_the_hand_moves_and_turns():
    turn = k.axis_angle((0.0, 0.0, 1.0), 0.9)
    frame = ((1.2, -0.4, 0.8), k.mul(turn, k.axis_angle((1.0, 0.0, 0.0), -0.7)), 0.8)
    rest = H.seat("R", "ball", 0.045, 0.8)
    centre = H.world_points(frame, "R", [rest])[0]
    solid = H.solid_of("ball", 0.045, centre)
    pose, touching = H.grasp(frame, "R", solid)
    assert touching >= 3 and H.penetration(frame, "R", pose, solid) < 0.0005


def test_an_opening_fist_unfurls_finger_by_finger_and_hand_time_slows_it():
    """Overlapping action: the index leads, the ring follows, the thumb comes last (E5's "finger by finger")."""
    fps = 24.0
    intents = ["grip"] * 12 + ["open"] * 36

    def first_frame_half_open(out, channel):  # half way from its own fist to open
        start, end = out[11][channel], H.POSES["open"].values()[channel]
        return next(f for f in range(12, 72) if out[f][channel] < (start + end) / 2)

    intents = ["grip"] * 12 + ["open"] * 60
    quick = H.track(intents, {}, fps=fps)
    slow = H.track(intents, {}, fps=fps, ramps=[1.0] * 72)
    for out in (quick, slow):
        index, ring, thumb = (first_frame_half_open(out, c) for c in (1, 3, 0))
        assert index <= ring <= thumb
    index, ring, thumb = (first_frame_half_open(slow, c) for c in (1, 3, 0))
    assert index < ring < thumb and ring - index >= 8  # a slow hand: the ring finger a third of a second behind the index
    assert first_frame_half_open(slow, 1) > first_frame_half_open(quick, 1)
    steps = [max(abs(a - b) for a, b in zip(quick[f], quick[f - 1], strict=True)) for f in range(1, 72)]
    assert max(steps) < 0.35  # no pop even at the quickest change


def test_a_hand_eases_into_a_grip_after_opening_wide_and_never_closes_past_the_contact():
    fps = 24.0
    intents = ["relax"] * 20 + ["grip"] * 30
    held = {f: (0.3, 0.4, 0.45, 0.42, 0.0) for f in range(26, 50)}
    out = H.track(intents, held, fps=fps)
    assert len(out) == 50
    wide = min(v[1] for v in out[12:20])
    assert wide < H.POSES["relax"].index - 0.15  # the wind-up: the fingers open before they close
    for f in range(26, 50):
        assert all(out[f][i] <= held[f][i] + 1e-9 for i in range(4))
    steps = [max(abs(a - b) for a, b in zip(out[f], out[f - 1], strict=True)) for f in range(1, 50)]
    assert max(steps) < 0.35  # eased: no frame jumps a whole hand shape
