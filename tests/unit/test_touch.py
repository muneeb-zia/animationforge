"""Contact: hands reach what they reach for, no arm goes through a body, and the check catches what passes through what."""

from __future__ import annotations

import math

import numpy as np
import pytest

from forge_blender_runtime import acting, gagplan, motion, touch
from forge_blender_runtime import kinematics as k
from services.audio import lullaby
from services.audio.shorts_audio import synth

CHILD = {"kind": "human", "age": "child", "gender": "female", "build": "average", "primary": "#8B5CF6", "secondary": "#FFC93C",
         "accent": "#FF6FA8", "design": {"head": "round", "hair": "puffs", "hair_color": "#3A2418"}}
ADULT = {"kind": "human", "age": "adult", "gender": "male", "build": "average", "primary": "#0F9D8A", "secondary": "#222222",
         "accent": "#FF8C42", "design": {"head": "wide", "hair": "flat_top"}}
PUP = {"kind": "creature", "age": "adult", "gender": "neutral", "build": "average", "primary": "#F2C14E", "secondary": "#7A4A12",
       "accent": "#EF4444", "design": {"species": "pup"}}
BODIES = {"child": touch.body_of(CHILD), "adult": touch.body_of(ADULT), "pup": touch.body_of(PUP)}


def _standing(body: touch.Body, seed: int = 0) -> motion.Pose:
    return motion.pose_at(motion.Actor(id="x", scale=body.scale, seed=seed), 1.0)


def _posed(name: str, body: touch.Body) -> motion.Pose:
    return acting.apply(_standing(body), [{"t": 0.0, "pose": name, "speed": "snappy"}], 2.0, scale=body.scale)


def _depth(pose: motion.Pose, body: touch.Body, side: str) -> float:
    return touch._deepest(k.Posed(pose.joints, pose.hips_offset), body, side)[0]


def test_some_library_poses_really_do_go_through_a_childs_head() -> None:
    """The fault this layer exists for: if this stops failing on the raw poses, the test below proves nothing."""
    body = BODIES["child"]
    assert max(_depth(_posed(n, body), body, s) for n in acting.POSES for s in "LR") > 0.1


@pytest.mark.parametrize("who", list(BODIES))
def test_no_library_pose_leaves_an_arm_inside_the_body(who: str) -> None:
    body = BODIES[who]
    for name in acting.POSES:
        pose = _posed(name, body)
        for side in "LR":
            cleared, _ = touch.clear_arm(pose, body, side)
            assert _depth(cleared, body, side) < 0.01, f"{who}, {name}, {side}"


def test_a_pose_already_clear_is_left_exactly_as_it_was() -> None:
    body = BODIES["adult"]
    pose = _posed("open_arms", body)
    cleared, moved = touch.clear_arm(pose, body, "R")
    assert not moved and cleared is pose


@pytest.mark.parametrize("part", ["cheek.L", "chin", "tummy", "chest", "waist.R"])
def test_a_hand_arrives_exactly_where_it_was_sent(part: str) -> None:
    body = BODIES["child"]
    pose = _standing(body)
    target = touch.part_point(k.Posed(pose.joints, pose.hips_offset), body, part)
    side = "L" if not part.endswith(".R") else "R"
    solved, miss = touch.solve_arm(pose, side, target)
    assert miss == 0.0
    assert math.dist(touch.grip_point(k.Posed(solved.joints, solved.hips_offset), side), target) < 1e-3


def test_ik_keeps_the_arm_length() -> None:
    body = BODIES["adult"]
    pose = _standing(body)
    solved, _ = touch.solve_arm(pose, "L", (0.1, -0.3, 1.0))
    posed = k.Posed(solved.joints, solved.hips_offset)
    assert math.dist(posed.head["upper_arm.L"], posed.head["forearm.L"]) == pytest.approx(touch._L1["L"], abs=1e-6)


def _two_people(beats_a: list[dict], beats_b: list[dict], gap: float = 0.95, frames: int = 48) -> tuple[dict, dict]:
    bodies = {"a": BODIES["child"], "b": BODIES["adult"]}
    actors = {"a": motion.Actor(id="a", mark=(gap, 0.0, 0.0), scale=bodies["a"].scale, acting=beats_a),
              "b": motion.Actor(id="b", mark=(0.0, 0.0, 0.0), scale=bodies["b"].scale, acting=beats_b)}
    raw = {c: [motion.pose_at(actors[c], f / 24) for f in range(frames)] for c in actors}
    poses, _report = touch.solve_shot(actors, raw, bodies, fps=24)
    return poses, bodies


def test_two_people_holding_hands_really_hold_them_on_every_frame() -> None:
    poses, bodies = _two_people([{"t": -1.0, "reach": {"R": "b.hand.L"}, "reach_dur": 0.01}], [{"t": -1.0, "reach": {"L": "a.hand.R"}, "reach_dur": 0.01}])
    for f in range(48):
        a = touch.palm_world(poses["a"][f], "R", bodies["a"].scale)
        b = touch.palm_world(poses["b"][f], "L", bodies["b"].scale)
        assert math.dist(a, b) < 0.13


def test_a_hand_follows_a_moving_person() -> None:
    poses, bodies = _two_people([{"t": -1.0, "reach": {"R": "b.waist.L"}, "reach_dur": 0.01}], [{"t": 0.0, "hop": 0.1}], gap=0.7)
    posed = lambda f: k.Posed(poses["b"][f].joints, poses["b"][f].hips_offset)  # noqa: E731
    for f in (0, 8, 16):
        point = touch.to_world(poses["b"][f], touch.part_point(posed(f), bodies["b"], "waist.L", touch.HAND_R * bodies["a"].scale / bodies["b"].scale), bodies["b"].scale)
        assert math.dist(touch.palm_world(poses["a"][f], "R", bodies["a"].scale), point) < 0.08


def test_a_reach_nobody_can_make_is_not_bowed_after_shot_after_shot() -> None:
    """E7: Mimi's hand stayed on Biscuit as he ran off; each solver pass bent her chest 48 degrees more, into a heap."""
    poses, _ = _two_people([{"t": -1.0, "reach": {"R": "b.waist.L"}, "reach_dur": 0.01}], [], gap=3.0)
    raw = _standing(BODIES["child"]).joints["spine"][0]
    assert all(p.joints["spine"][0] - raw < 1.0 for p in poses["a"])  # stand and stretch: a bow cannot get there


def test_a_reach_a_bend_can_make_bends_once_however_many_passes() -> None:
    from dataclasses import replace

    body = BODIES["child"]
    pose = _standing(body)
    sx, sy, sz = pose.joints["spine"]
    stooped = replace(pose, joints={**pose.joints, "spine": (sx + 30.0, sy, sz)})
    stretched, _ = touch.solve_arm(stooped, "R", (0.2, -1.5, 0.2))  # the arm straight out from a 30 degree stoop
    low = touch.grip_point(k.Posed(stretched.joints, stretched.hips_offset), "R")
    assert touch.solve_arm(pose, "R", low)[1] > 0  # standing straight, the arm alone falls short
    bent, miss = touch.lean_to_reach(pose, "R", low)
    lean = bent.joints["spine"][0] - pose.joints["spine"][0]
    assert miss <= 0.0 and 0.0 < lean <= touch.LEAN_MAX
    again, _ = touch.lean_to_reach(bent, "R", low, leaned=lean)
    assert again.joints["spine"][0] - pose.joints["spine"][0] <= touch.LEAN_MAX + 1e-6


def test_a_reach_shows_a_hand_that_is_doing_it() -> None:
    poses, _ = _two_people([{"t": -1.0, "reach": {"R": "b.hand.L"}, "reach_dur": 0.01}], [{"t": 1.0, "reach": {"L": "chest"}, "reach_dur": 0.2}])
    assert poses["a"][0].hands[1] == "grip"  # holding someone's hand is a grip
    assert poses["b"][0].hands[0] == "relax" and poses["b"][47].hands[0] == "open"


def test_the_check_finds_two_heads_in_one_place() -> None:
    bodies = {"a": BODIES["child"], "b": BODIES["child"]}
    together = {c: [motion.pose_at(motion.Actor(id=c, mark=(0.1 * i, 0, 0), scale=bodies[c].scale), 0.5)] * 3 for i, c in enumerate(bodies)}
    apart = {c: [motion.pose_at(motion.Actor(id=c, mark=(1.6 * i, 0, 0), scale=bodies[c].scale), 0.5)] * 3 for i, c in enumerate(bodies)}
    assert any("heads overlap" in line for line in touch.check_contact(together, bodies, fps=24))
    assert touch.check_contact(apart, bodies, fps=24) == []


def test_a_prop_can_be_meant_to_go_into_someone() -> None:
    bodies = {"a": BODIES["pup"]}
    poses = {"a": [motion.pose_at(motion.Actor(id="a", scale=bodies["a"].scale), 0.5)]}
    head = touch.head_world(poses["a"][0], bodies["a"])
    solids = {"star": [(head, 0.08)]}
    assert touch.check_contact(poses, bodies, fps=24, solids=solids)
    assert touch.check_contact(poses, bodies, fps=24, solids=solids, through={"star": ["a"]}) == []


def test_a_beat_with_no_pose_keeps_the_pose_it_had() -> None:
    body = BODIES["child"]
    base = _standing(body)
    beats = [{"t": 0.0, "pose": "cheer", "speed": "snappy"}, {"t": 1.0, "face": "happy"}]
    held = acting.apply(base, beats, 2.0, scale=body.scale)
    assert held.joints["upper_arm.R"] == pytest.approx(acting.apply(base, beats[:1], 2.0, scale=body.scale).joints["upper_arm.R"])
    back = acting.apply(base, [beats[0], {"t": 1.0, "pose": None}], 2.0, scale=body.scale)
    assert back.joints["upper_arm.R"] != pytest.approx(held.joints["upper_arm.R"])


def test_a_lift_holds_until_the_next_one() -> None:
    beats = [{"t": 1.0, "rise": 0.6, "dur": 0.5}, {"t": 3.0, "rise": 0.0, "dur": 0.5}]
    assert acting.rise_state(0.5, beats) == 0.0
    assert acting.rise_state(2.0, beats) == pytest.approx(0.6)
    assert acting.rise_state(4.0, beats) == 0.0


def test_a_stroll_ends_exactly_where_it_was_going_and_never_passes_it() -> None:
    beats = [{"t": 0.0, "to": [2.0, 0.0], "dur": 1.3, "gait": "walk"}]
    xs = [acting.dash_state(i / 24, beats, (0.0, 0.0))[0] for i in range(40)]
    assert max(xs) <= 2.0 + 1e-6
    assert xs[-1] == pytest.approx(2.0)
    assert all(b >= a - 1e-6 for a, b in zip(xs, xs[1:], strict=False))


# ── strings ─────────────────────────────────────────────


def _bunch(**kw) -> dict:
    return {"kind": "tether", "name": "b", "on": "m", "hand": "R", "cord": 0.6, "balloons": [{"color": "#EF4444", "size": 0.2, "len": 0.4, "dir": [-0.2, 0]}, {"color": "#3B82F6", "size": 0.2, "len": 0.4, "dir": [0.2, 0]}], **kw}


def _plan(gag: dict, hand=lambda t: (0.3 * math.sin(t * 3), 0.0, 0.8), frames: int = 72) -> tuple[list[dict], dict]:
    return gagplan.plan_all([gag], frames=frames, fps=24, head_of=lambda who, t: (0.0, 0.0, 1.0), palm_of=lambda who, side, t: hand(t))


def test_the_string_is_tied_to_the_hand_on_every_frame() -> None:
    _, anchors = _plan(_bunch())
    for f, end in enumerate(anchors["b.end"]):
        assert math.dist(end, (0.3 * math.sin(f / 24 * 3), 0.0, 0.8)) < 0.04


def test_balloons_float_above_the_hand_and_never_share_the_same_air() -> None:
    _, anchors = _plan(_bunch())
    for f in range(72):
        a, b = anchors["b.0"][f], anchors["b.1"][f]
        assert a[2] > 0.9 and b[2] > 0.9
        assert math.dist(a, b) >= 0.2 + 0.2 - 0.03


def test_let_go_and_it_rises_with_the_string_trailing() -> None:
    _, anchors = _plan(_bunch(release=1.0), hand=lambda t: (0.0, 0.0, 0.8))
    assert anchors["b.end"][-1][2] > anchors["b.end"][20][2] + 0.5  # the free end has left the hand
    assert anchors["b"][-1][2] > anchors["b"][20][2] + 0.5


def test_a_prop_can_hop_from_the_ground_and_land_exactly_in_a_moving_hand() -> None:
    hand = lambda t: (0.5 + 0.1 * t, 0.2, 0.7)  # noqa: E731
    gag = {"kind": "prop", "name": "star", "shape": "ball", "keys": [{"t": 0.0, "pos": [1.5, 0.0, 0.1], "free": True}, {"t": 1.0, "pos": [0, 0, 0.1], "on": "m", "hand": "R", "arc": 0.3}]}
    _, anchors = _plan(gag, hand=hand, frames=48)
    assert anchors["star"][0] == pytest.approx((1.5, 0.0, 0.1))
    assert anchors["star"][12][2] > 0.5  # it arcs on the way
    assert anchors["star"][36] == pytest.approx((0.5 + 0.1 * 1.5, 0.2, 0.8))


def test_the_quilt_gives_four_corners_and_tosses_its_cargo_high() -> None:
    gag = {"kind": "blanket", "name": "q", "x": 0, "y": 0, "z": 0.7, "w": 1.5, "d": 1.0, "tosses": [{"at": 0.5, "h": 1.0}]}
    pieces, anchors = _plan(gag, frames=48)
    assert all(f"q.{i}" in anchors for i in range(4))
    assert max(p[2] for p in anchors["q.cargo"]) > 1.5
    assert {"sag", "dome", "ripple"} == set(pieces[0]["shape_keys"])


def test_the_heart_in_the_sky_has_its_gap_until_the_star_comes_home() -> None:
    pieces, _ = _plan({"kind": "constellation", "x": 0, "y": 20, "z": 9, "size": 4, "n": 13, "missing": 2, "complete_at": 1.0}, frames=48)
    gap = next(p for p in pieces if p["name"] == "sky_star_2")
    assert gap["track"][10][2] == (0.0, 0.0, 0.0)
    assert gap["track"][40][2] != (0.0, 0.0, 0.0)


# ── what it sounds like ─────────────────────────────────


def test_the_lullaby_is_stereo_and_never_clips() -> None:
    x = lullaby.track(12.0, "lullaby_soft", 1)
    assert x.shape == (int(12 * lullaby.SR), 2)
    assert np.isfinite(x).all() and float(np.abs(x).max()) <= 0.75
    assert not np.allclose(x[:, 0], x[:, 1])


def test_the_lullaby_is_the_same_every_time() -> None:
    assert np.array_equal(lullaby.track(5.0, "curious", 3), lullaby.track(5.0, "curious", 3))


def test_every_bar_of_the_tune_fills_exactly_three_beats() -> None:
    assert len(lullaby.MELODY) == len(lullaby.CHORDS) == 16
    assert all(sum(beats for _, beats in bar) == 3 for bar in lullaby.MELODY)


@pytest.mark.parametrize("tag", ["plink", "tiptoe", "chime_big", "pip_hop", "pip_happy", "pip_sad", "pip_question"])
def test_the_stars_voice_is_there(tag: str) -> None:
    y = synth(tag, 0)
    assert len(y) > 1000 and np.isfinite(y).all() and 0.1 < float(np.abs(y).max()) <= 1.0
