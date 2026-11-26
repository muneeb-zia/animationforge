"""Eye darts: glances away in the two modes of talking and resting, played on the painted eyes in one frame."""

from __future__ import annotations

from forge_blender_runtime import motion, toonface


def test_glances_are_seeded_spaced_and_never_run_into_each_other() -> None:
    g = motion.glance_times(5, 60.0)
    assert g == motion.glance_times(5, 60.0) and g != motion.glance_times(6, 60.0)
    for (_a0, a1, _), (b0, _b1, _) in zip(g, g[1:], strict=False):
        assert b0 - a1 >= motion.GLANCE_APART
    assert all(0 < a < b <= 60.0 for a, b, _ in g)


def test_at_rest_the_eyes_look_round_every_few_seconds_for_under_a_second() -> None:
    counts = [len(motion.glance_times(seed, 120.0)) for seed in range(20)]
    per_minute = sum(counts) / len(counts) / 2
    assert 9 <= per_minute <= 17  # one every 3.5-6 s, less the ones that would crowd another
    for seed in range(20):
        for a, b, cell in motion.glance_times(seed, 120.0):
            assert motion.GLANCE_REST[0] - 1e-9 <= b - a <= sum(motion.GLANCE_REST) + 1e-9
            assert cell in motion.REST_LOOKS


def test_while_talking_the_eyes_glance_away_to_think_mid_line_and_not_round_the_room() -> None:
    lines = [(1.0, 4.0), (6.0, 6.8), (9.0, 13.0)]
    talk = [g for seed in range(40) for g in motion.glance_times(seed, 14.0, speaking=lines)
            if any(a <= g[0] <= b for a, b in lines)]
    assert talk, "long lines get thinking glances"
    for a, b, cell in talk:
        line = next((s, e) for s, e in lines if s <= a <= e)
        assert line != (6.0, 6.8)  # a short line is too short to look away in
        assert line[0] + 0.3 * (line[1] - line[0]) <= a <= line[0] + 0.6 * (line[1] - line[0])
        assert cell in motion.TALK_LOOKS and b - a <= sum(motion.GLANCE_TALK) + 1e-9


def _track(glances, beats=(), blinks=(), angles=None, frames=48):
    return toonface.frames_track(frames, 24.0, emotion="neutral", beats=list(beats), lines=[], blinks=list(blinks),
                                 eye_angles=angles or [(0.0, 0.0)] * frames, glances=glances)


def test_a_glance_swaps_the_open_eyes_in_one_frame_and_back() -> None:
    eyes = [f["eyes"] for f in _track([(0.5, 1.0, "look_up")])]
    assert eyes[11] == "open" and eyes[12] == "look_up" and eyes[23] == "look_up" and eyes[24] == "open"


def test_a_glance_gives_way_to_a_blink_a_story_look_and_a_change_of_face() -> None:
    blinked = [f["eyes"] for f in _track([(0.5, 1.0, "look_up")], blinks=[0.6])]
    assert blinked[16] == "closed"  # the blink still closes the eyes
    looking = [f["eyes"] for f in _track([(0.5, 1.0, "look_up")], angles=[(15.0, 0.0)] * 48)]
    assert set(looking[12:24]) == {"look_right"}  # the story's look wins
    changed = [f["eyes"] for f in _track([(0.5, 1.0, "look_up")], beats=[{"t": 0.8, "face": "happy"}])]
    assert "look_up" not in changed  # a glance across a change of expression is dropped
