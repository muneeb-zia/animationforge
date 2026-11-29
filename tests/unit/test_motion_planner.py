"""Motion planning, foot locking and the foot-sliding QC (services.motion.planner, forge_blender_runtime.footlock,
forge_blender_runtime.footqc) on a synthetic library. The real retargeted clips: tests/integration."""

from __future__ import annotations

import copy
import json
import math

import pytest

from forge_blender_runtime import clips, footlock, footqc, motion
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.rig import SCALE
from forge_servers.blender.schemas import ShotSpec
from services.motion import planner
from services.motion.library import MotionLibrary
from tests.fixtures.motion_lib import build_library
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit


@pytest.fixture
def lib(tmp_path):
    return MotionLibrary(build_library(tmp_path))


def weights_sum(block, t):
    return sum(clips.weight(s, t, block["fade"]) for s in block["segments"])


# ── library ─────────────────────────────────────────────


def test_a_clip_whose_file_does_not_match_the_index_is_treated_as_missing(lib):
    assert lib.get("idle") is not None
    path = lib.root / "clips" / "dance.json"
    path.write_text(path.read_text().replace('"loop":true', '"loop":false'))
    assert lib.get("dance") is None  # edited on disk: never animated


def test_search_puts_the_directors_action_first_then_tags(lib):
    assert lib.search("she picks up the cup")[0]["id"] == "pick_up"
    assert lib.search("waters the garden")[0]["id"] == "water_plants"  # not a Director word: by tags
    assert lib.search("", tags=["run"])[0]["id"] == "jog"
    assert lib.search("xyzzy") == []


# ── planning ────────────────────────────────────────────


def test_procedural_actions_and_missing_clips_are_left_to_the_procedural_animator(lib):
    assert planner.plan_actor("wave", duration=4, library=lib) is None  # better procedurally
    assert planner.plan_actor("fold_arms", duration=4, library=lib) is None  # clip not installed
    assert planner.plan_actor("not-a-word", duration=4, library=lib) is None


def test_a_loop_covers_the_whole_shot_and_two_characters_are_not_in_lockstep(lib):
    a = planner.plan_actor("dance", duration=4, library=lib, seed=1)
    b = planner.plan_actor("dance", duration=4, library=lib, seed=2)
    assert a["segments"][0]["end"] > 4 and a["segments"][0]["open_end"]
    assert a["segments"][0]["offset"] != b["segments"][0]["offset"]
    assert all(abs(weights_sum(a, t / 10) - 1) < 1e-9 for t in range(40))


def test_a_one_shot_grows_out_of_the_idle_and_settles_back_with_weights_that_always_sum_to_one(lib):
    b = planner.plan_actor("pick_up", duration=5, library=lib, seed=3)
    names = [s["clip"] for s in b["segments"]]
    assert names == ["idle", "pick_up", "idle"]
    start = b["segments"][1]["start"]
    assert planner.MIN_ONE_SHOT_LEAD <= start and b["segments"][1]["end"] <= 5  # seen first, finished in shot
    assert all(abs(weights_sum(b, t / 20) - 1) < 1e-9 for t in range(100))


def test_a_walk_in_arrives_on_its_mark_and_moves_exactly_as_fast_as_the_legs_step(lib):
    b = planner.plan_actor("walk_in", duration=5, library=lib, seed=0)
    walk = b["segments"][0]
    assert walk["clip"] == "walk" and walk["speed"] == pytest.approx(0.7 * SCALE, abs=1e-4)
    assert all(abs(weights_sum(b, t / 20) - 1) < 1e-9 for t in range(100))
    actor = motion.Actor(id="a", mark=(1.5, 0.0, 0.0), facing_yaw=0.0, duration=5, motion=b)
    end = b["travel"]["end"]
    start, _ = motion.travel_path(actor, 0.0)
    arrived, yaw = motion.travel_path(actor, end + 0.5)
    assert start[0] > 2.0  # enters from the right of frame, off its mark
    assert arrived == pytest.approx((1.5, 0.0, 0.0), abs=1e-3) and yaw == pytest.approx(0.0)
    # speed along the path = the blended clip speed (numerically, over the cruise)
    p0, _ = motion.travel_path(actor, 0.5)
    p1, _ = motion.travel_path(actor, 0.6)
    assert ((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2) ** 0.5 / 0.1 == pytest.approx(walk["speed"], rel=1e-3)


def test_a_run_in_brakes_through_a_walk_before_it_stops(lib):
    b = planner.plan_actor("run_in", duration=6, library=lib, seed=0)
    assert [s["clip"] for s in b["segments"]] == ["jog", "walk", "idle"]
    assert b["segments"][0]["speed"] > b["segments"][1]["speed"] > 0
    short = planner.plan_actor("run_in", duration=1.5, library=lib, seed=0)
    assert [s["clip"] for s in short["segments"]] == ["walk", "idle"]  # no time to run: walk in


def test_plan_shot_gives_every_actor_a_procedural_stand_in_and_obeys_the_render_schema(lib):
    shot = specs(demo_storyboard())[0]
    shot["actors"][0]["action"] = "pick_up"
    shot["actors"][1]["action"] = "wave"
    planned, rows = planner.plan_shot(shot, lib)
    assert [r["source"] for r in rows] == ["library", "procedural"]
    assert planned["actors"][0]["procedural"] == "idle" and "motion" in planned["actors"][0]
    assert planned["actors"][1]["procedural"] == "wave" and "motion" not in planned["actors"][1]
    spec = ShotSpec.model_validate(planned).runtime()
    assert spec["actors"][0]["motion"]["clips"]["pick_up"]["frames"] == 20
    assert all(None not in s.values() for s in spec["actors"][0]["motion"]["segments"])
    actor = motion.Actor(id="a", duration=4.0, motion=spec["actors"][0]["motion"])
    assert motion.pose_at(actor, 1.0)  # what forge-blender receives plays
    assert "motion" not in spec["actors"][1]  # absent, not null
    assert shot["actors"][0].get("motion") is None  # the input is not modified


def test_the_render_schema_rejects_malformed_motion(lib):
    shot = specs(demo_storyboard())[0]
    planned, _ = planner.plan_shot({**shot, "actors": [{**shot["actors"][0], "action": "dance"}]}, lib)
    bad = copy.deepcopy(planned)
    bad["actors"][0]["motion"]["segments"][0]["clip"] = "nope"
    with pytest.raises(ValueError, match="does not contain"):
        ShotSpec.model_validate(bad)
    bad = copy.deepcopy(planned)
    bad["actors"][0]["motion"]["clips"]["dance"]["rot"][0] = [0.0, float("nan")]
    with pytest.raises(ValueError):
        ShotSpec.model_validate(bad)
    bad = copy.deepcopy(planned)
    bad["actors"][0]["motion"]["clips"]["dance"]["joints"][0] = "tail"
    with pytest.raises(ValueError, match="unknown joints"):
        ShotSpec.model_validate(bad)


def test_plans_are_deterministic(lib):
    shot = {**specs(demo_storyboard())[0]}
    a = json.dumps(planner.plan_shot(shot, lib), sort_keys=True)
    assert a == json.dumps(planner.plan_shot(shot, lib), sort_keys=True)


# ── foot lock ───────────────────────────────────────────


def test_two_bone_ik_puts_the_ankle_on_a_reachable_target_and_keeps_the_foot_rotation():
    pose = motion.Pose(location=(0.0, 0.0, 0.0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, -0.05))
    target = k.add(k.Posed(pose.joints, pose.hips_offset).head["foot.L"], (0.0, -0.08, 0.02))
    solved = footlock.solve_leg(pose, "foot.L", target)
    posed = k.Posed(solved.joints, solved.hips_offset)
    assert posed.head["foot.L"] == pytest.approx(target, abs=1e-6)
    before = k.Posed(pose.joints, pose.hips_offset).w["foot.L"]
    assert all(a == pytest.approx(b, abs=1e-6) for ra, rb in zip(posed.w["foot.L"], before, strict=True)
               for a, b in zip(ra, rb, strict=True))
    assert posed.head["shin.L"][1] < k.REST_HEAD["shin.L"][1]  # a straight leg bends its knee forward, never back


def test_the_floor_clamp_lifts_a_sinking_pose_and_leaves_a_standing_one():
    sunk = motion.Pose(location=(0, 0, 0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, -0.04))
    assert k.Posed({}, footlock.clamp_to_floor(sunk).hips_offset).lowest_contact() == pytest.approx(0.0, abs=1e-9)
    standing = motion.Pose(location=(0, 0, 0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, 0.1))
    assert footlock.clamp_to_floor(standing) is standing


def skating(n=48, speed=0.1, bend=12.0):
    """A body gliding forward while its (slightly bent) legs stay still: both feet skate at *speed*."""
    j = {"thigh.L": (-bend, 0, 0), "shin.L": (2 * bend, 0, 0), "foot.L": (-bend, 0, 0),
         "thigh.R": (-bend, 0, 0), "shin.R": (2 * bend, 0, 0), "foot.R": (-bend, 0, 0)}
    drop = -k.Posed(j).lowest_contact()
    return [motion.Pose(location=(0.0, -speed * i / 24, 0.0), yaw=0.0, joints=j, hips_offset=(0, 0, drop))
            for i in range(n)]


def test_the_foot_lock_pins_a_skating_foot_and_reports_how_much_it_corrected():
    raw = skating()
    report: dict = {}
    fixed = footlock.stabilize(raw, report)
    def toe(p):
        return k.to_world(k.Posed(p.joints, p.hips_offset).contacts()["foot.L"]["toe"], p.location, p.yaw, SCALE)
    raw_move = abs(toe(raw[30])[1] - toe(raw[10])[1])
    fixed_move = abs(toe(fixed[30])[1] - toe(fixed[10])[1])
    assert raw_move > 0.05 and fixed_move < 0.005
    assert max(report["corrections"]) > 0.05


def test_a_correct_still_pose_is_left_untouched():
    still = [motion.Pose(location=(0, 0, 0), yaw=0.0, joints={}, hips_offset=(0.0, 0.0, 0.0))] * 30
    report: dict = {}
    assert footlock.stabilize(still, report) == still and not report.get("corrections")


def turning(turn=-35.0, frames=5, n=48, start=10, bend=12.0):
    """A body standing on its mark that turns *turn* degrees in *frames* frames (a fast turn: ~1 m/s at the feet) while
    its legs do not move."""
    j = {"thigh.L": (-bend, 0, 0), "shin.L": (2 * bend, 0, 0), "foot.L": (-bend, 0, 0),
         "thigh.R": (-bend, 0, 0), "shin.R": (2 * bend, 0, 0), "foot.R": (-bend, 0, 0)}
    drop = -k.Posed(j).lowest_contact()
    yaw = [30.0 + turn * min(1.0, max(0.0, (i - start) / frames)) for i in range(n)]
    return [motion.Pose(location=(0.0, 0.0, 0.0), yaw=y, joints=j, hips_offset=(0, 0, drop)) for y in yaw]


def soles(p):
    """Each foot's sole midpoint (world) and its lowest point's height."""
    out = {}
    for foot, pts in k.Posed(p.joints, p.hips_offset).contacts().items():
        h, t = (k.to_world(pts[n], p.location, p.yaw, SCALE) for n in ("heel", "toe"))
        out[foot] = ((h[0] + t[0]) / 2, (h[1] + t[1]) / 2, min(h[2], t[2]))
    return out


def test_a_fast_turn_on_the_spot_keeps_the_feet_planted_then_steps_them_round_one_at_a_time():
    raw = turning()
    report: dict = {}
    fixed = footlock.stabilize(raw, report)
    track = [soles(p) for p in fixed]
    before = track[9]
    for foot in ("foot.L", "foot.R"):
        assert math.dist(soles(raw[16])[foot][:2], before[foot][:2]) > 0.06  # unlocked, each foot swings ~7 cm round
        air = [i for i, s in enumerate(track) if s[foot][2] > footlock.CONTACT_HEIGHT]
        assert air, f"{foot} never stepped"
        down = [i for i in range(air[0]) if i >= 9]
        assert max(math.dist(track[i][foot][:2], before[foot][:2]) for i in down) < 0.005  # planted until it lifts
        assert math.dist(track[-1][foot][:2], soles(raw[-1])[foot][:2]) < 0.005  # lands where the turned body puts it
        assert max(track[i][foot][2] for i in air) > 0.025                      # a real lift, not a shuffle
    lifted = [{i for i, s in enumerate(track) if s[f][2] > footlock.CONTACT_HEIGHT} for f in ("foot.L", "foot.R")]
    assert not lifted[0] & lifted[1]  # one foot at a time
    assert report["steps"] == 2


def test_a_whip_turn_never_lifts_both_feet_and_never_holds_a_foot_beyond_the_cap():
    raw = turning(turn=90.0, frames=4)
    report: dict = {}
    track = [soles(p) for p in footlock.stabilize(raw, report)]
    assert all(min(s["foot.L"][2], s["foot.R"][2]) < footlock.CONTACT_HEIGHT for s in track)  # never floats
    assert max(report["corrections"]) <= footlock.STEP_CAP * 1.1  # a foot just lifting off trails a little while the body turns
    assert report["steps"] >= 2
    for foot in ("foot.L", "foot.R"):
        assert math.dist(track[-1][foot][:2], soles(raw[-1])[foot][:2]) < 0.005


def test_a_small_turn_on_the_spot_pivots_on_planted_feet_without_a_step():
    raw = turning(turn=12.0)
    report: dict = {}
    track = [soles(p) for p in footlock.stabilize(raw, report)]
    for foot in ("foot.L", "foot.R"):
        assert max(math.dist(s[foot][:2], track[0][foot][:2]) for s in track) < 0.005
        assert max(s[foot][2] for s in track) < footlock.CONTACT_HEIGHT
    assert "steps" not in report


def test_a_spin_turns_on_the_spot_with_its_feet():
    raw = turning(turn=360.0, frames=12)
    fixed = footlock.stabilize(raw, {}, spinning=[True] * len(raw))
    assert [soles(p) for p in fixed] == pytest.approx([soles(p) for p in raw])
    assert footlock.spinning(motion.Actor(id="a", acting=[{"t": 1.0, "spin": 2}]), 24.0, 48)[30]


def test_a_fast_turn_on_the_spot_passes_the_foot_qc():
    for speed in ("normal", "snappy"):
        turn = motion.Actor(id="a", duration=3.0, acting=[{"t": 1.0, "turn": -35, "speed": speed}])
        qc = footqc.analyze(turn)
        assert qc["pass"] and qc["slide_p95"] < 0.02, (speed, qc)


# ── foot QC ─────────────────────────────────────────────


def test_idle_passes_and_the_phase_2_procedural_walk_is_reported_as_skating():
    idle = footqc.analyze(motion.Actor(id="a", action="idle", duration=3.0))
    assert idle["pass"] and idle["slide_p95"] < 0.02
    walk = footqc.analyze(motion.Actor(id="a", action="walk_in", mark=(1.5, 0, 0), duration=4.0, seed=3))
    assert not walk["pass"] and walk["slide_p95"] > footqc.SLIDE_LIMIT  # a known Phase-2 limitation, now measured


def test_a_body_moving_faster_than_its_legs_step_fails_the_qc(lib):
    b = planner.plan_actor("walk_in", duration=5, library=lib, seed=0)
    assert footqc.analyze(motion.Actor(id="a", mark=(1.5, 0, 0), duration=5.0, motion=b))["pass"]
    fast = copy.deepcopy(b)
    for s in fast["segments"]:
        s["speed"] = s.get("speed", 0.0) * 6
    q = footqc.analyze(motion.Actor(id="a", mark=(1.5, 0, 0), duration=5.0, motion=fast))
    assert not q["pass"]  # too fast for the lock to treat as contact: it shows as sliding, not as repaired
    assert q["slide_p95"] > footqc.SLIDE_LIMIT or q["lock_unreached_frames"] > footqc.UNREACHED_MIN


@pytest.mark.parametrize(("mark", "others", "facing", "side"), [
    (0.0, {"b": 1.5}, "b", -1),     # co-star on the right: come in from the left (regression: walked through her)
    (0.0, {"b": -1.5}, "b", 1),
    (1.5, {"b": 0.0}, "b", 1),      # already right of everyone: nearer edge
    (0.0, {"b": -1.5, "c": 1.5}, "c", -1),  # blocked both ways: walk towards the one it faces
    (-1.5, {}, "camera", -1),
])
def test_a_walk_in_never_walks_through_a_co_star(mark, others, facing, side):
    actor = {"character": "a", "mark": [mark, 0, 0], "facing": facing}
    actors = [actor] + [{"character": c, "mark": [x, 0, 0]} for c, x in others.items()]
    assert planner.entry_side_for(actor, actors) == side


def test_plan_shot_writes_the_entry_side_into_the_travel_and_the_path_obeys_it(lib):
    shot = specs(demo_storyboard())[0]
    shot["actors"][0].update(action="walk_in", mark=[0.0, 0.0, 0.0], facing=shot["actors"][1]["character"])
    shot["actors"][1]["mark"] = [1.5, 0.0, 0.0]
    planned, _ = planner.plan_shot(shot, lib)
    block = planned["actors"][0]["motion"]
    assert block["travel"]["side"] == -1
    start, _ = motion.travel_path(motion.Actor(id="a", mark=(0.0, 0.0, 0.0), duration=4.0, motion=block), 0.0)
    assert start[0] < -1.0  # starts left of the mark, away from the co-star at x = 1.5
