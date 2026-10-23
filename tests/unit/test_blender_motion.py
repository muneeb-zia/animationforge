"""forge_blender_runtime motion/face/rig: the animation model, tested without Blender (pure Python)."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import face, motion, rig

pytestmark = pytest.mark.unit


def actor(**kw) -> motion.Actor:
    base = {"id": "a", "duration": 4.0, "seed": 7}
    return motion.Actor(**{**base, **kw})


def frames(a: motion.Actor, fps: int = 24) -> list[motion.Pose]:
    return [motion.pose_at(a, i / fps) for i in range(int(a.duration * fps))]


@pytest.mark.parametrize("action", motion.ACTIONS)
def test_every_action_is_continuous(action):
    """No pops: between consecutive frames no joint rotates more than ~25° and the root never teleports."""
    a = actor(action=action, mark=(1.5, 0, 0), speaking=[(0.4, 2.0)], listening=[(2.2, 3.5)],
              gaze=(-1.5, 0, 1.4))
    poses = frames(a)
    for p, q in zip(poses, poses[1:], strict=False):
        assert math.dist(p.location, q.location) < 0.2
        assert abs(p.yaw - q.yaw) < 12
        for name in set(p.joints) | set(q.joints):
            pj, qj = p.joints.get(name, (0, 0, 0)), q.joints.get(name, (0, 0, 0))
            assert max(abs(x - y) for x, y in zip(pj, qj, strict=True)) < 25, (action, name)


def test_poses_are_deterministic_and_seeded():
    a = actor(action="talk", speaking=[(0.3, 3.0)])
    assert frames(a) == frames(a)
    b = actor(action="talk", speaking=[(0.3, 3.0)], seed=8)
    assert frames(a) != frames(b)  # two characters never move in lockstep


def test_walk_in_starts_off_mark_and_arrives_on_it():
    a = actor(action="walk_in", mark=(1.5, 0, 0), facing_yaw=-30, duration=5.0)
    start, _end = motion.walk_window(a)
    first = motion.pose_at(a, 0.0)
    assert first.location[0] == pytest.approx(1.5 + motion.ENTRY_DISTANCE)  # enters from the right edge
    last = motion.pose_at(a, 4.9)
    assert last.location[0] == pytest.approx(1.5, abs=1e-6)
    assert last.yaw == pytest.approx(-30)  # finishes facing where the shot wants


def test_walk_has_no_foot_skate():
    """Gait phase is derived from distance travelled: one full leg cycle per STRIDE metres."""
    a = actor(action="walk_in", mark=(0.0, 0, 0), duration=6.0)
    _, w1 = motion.walk_window(a)
    p0, p1 = motion.pose_at(a, 0.2), motion.pose_at(a, 0.2 + 1 / 24)
    travelled = abs(p1.location[0] - p0.location[0])
    assert travelled < motion.STRIDE / 4  # never more than a quarter cycle per frame
    assert w1 <= a.duration


def test_walking_drops_the_hips_to_keep_feet_planted():
    a = actor(action="walk_in", duration=5.0)
    drops = [motion.pose_at(a, t / 24).hips_offset[2] for t in range(40)]
    assert min(drops) < -0.01  # a straight-legged slide would never drop


def test_jump_leaves_the_ground_and_lands():
    a = actor(action="jump", duration=3.0)
    heights = [p.location[2] for p in frames(a)]
    assert max(heights) > 0.2
    assert heights[0] == 0 and heights[-1] == 0


def test_wave_raises_the_frame_edge_arm():
    left = actor(action="wave", mark=(-1.5, 0, 0))
    p = motion.pose_at(left, 1.2)
    assert abs(p.joints["upper_arm.R"][1]) > 90  # character on the left waves with its outer (right) arm
    right = actor(action="wave", mark=(1.5, 0, 0))
    assert abs(motion.pose_at(right, 1.2).joints["upper_arm.L"][1]) > 90


def test_facing_cheats_towards_camera():
    assert motion.facing_yaw((-1.5, 0, 0), (1.5, 0, 0)) == pytest.approx(motion.CHEAT_YAW)
    assert motion.facing_yaw((1.5, 0, 0), (-1.5, 0, 0)) == pytest.approx(-motion.CHEAT_YAW)
    assert motion.facing_yaw((0, 0, 0), None) == 0


def test_gaze_turns_head_and_eyes_toward_target_within_limits():
    a = actor(gaze=(5.0, 0.0, 1.5))
    head, eyes = motion.gaze_angles(a, (0, 0, 0), 0.0)
    assert 0 < head[2] <= 45 and 0 < eyes[2] <= 22  # target on the character's left (+X) -> positive yaw


def test_blinks_are_seeded_and_human_paced():
    times = motion.blink_times(3, 20.0)
    assert times == motion.blink_times(3, 20.0)
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert all(2.2 <= g <= 4.8 + 1e-9 for g in gaps)
    assert motion.eyelid_open(times[0] + 0.08, times) < 0.1
    assert motion.eyelid_open(times[0] + 0.5, times) == 1.0


# ── face ────────────────────────────────────────────────


def test_visemes_drive_the_mouth_and_lead_the_audio():
    line = {"start": 0.5, "end": 1.5, "mouth": [[0.0, "X"], [0.2, "D"], [0.6, "A"]]}
    track = face.mouth_track(48, 24, [line], "neutral", 0)
    wide_open = max(track["open"][int(0.5 * 24 + 0.2 * 24): int(0.5 * 24 + 0.6 * 24)])
    assert wide_open > 0.6  # "D" = wide open
    lead_frame = int((0.5 + 0.2 - face.LEAD_S) * 24)
    assert track["open"][lead_frame + 1] > track["open"][lead_frame - 3]  # opening starts before the sound


def test_no_visemes_falls_back_to_flap_not_a_frozen_face():
    track = face.mouth_track(48, 24, [{"start": 0.2, "end": 1.8, "mouth": None}], "neutral", 0)
    assert max(track["open"]) > 0.3


def test_emotion_sets_the_resting_mouth():
    happy = face.mouth_track(24, 24, [], "happy", 0)
    sad = face.mouth_track(24, 24, [], "sad", 0)
    assert happy["smile"][-1] > 0.5 and sad["frown"][-1] > 0.5


def test_every_rhubarb_shape_is_mapped():
    assert set(face.VISEMES) == set("ABCDEFGHX")


# ── rig ─────────────────────────────────────────────────


def test_skeleton_is_a_tree_with_mirrored_limbs():
    names = {b[0] for b in rig.SKELETON}
    for name, parent, head, tail in rig.SKELETON:
        assert parent is None or parent in names
        if name.endswith(".L"):
            mirror = rig.bone(name[:-2] + ".R")
            assert mirror[2] == (-head[0], head[1], head[2]) and mirror[3] == (-tail[0], tail[1], tail[2])


def test_target_points():
    marks = {"a": (-1.5, 0, 0), "b": (1.5, 0, 0)}
    assert rig.target_point("set.center", marks)[0] == 0
    assert rig.target_point("a.head", marks)[2] > rig.target_point("a.body", marks)[2]
