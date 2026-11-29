"""Business on the real retargeted clips (skips until the motion library is installed): the working hand and contact
time of each clip, and shots planned so the story's object actions read on screen."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from forge_blender_runtime import business, footlock
from forge_blender_runtime.cast import make_actor, scales_of
from forge_servers.blender.schemas import ShotSpec
from services.motion.library import MotionLibrary
from services.motion.planner import plan_shot

ROOT = Path(__file__).resolve().parents[2] / "assets_library" / "motion"
LIB = MotionLibrary(ROOT)
pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(not LIB.has("pick_up") or not LIB.has("walk"), reason="motion library not installed")]
CAM = {"lens_mm": 35, "rig": "static", "keys": [{"t": 0, "pos": [0, -5.5, 1.6], "look_at": "set.center"}]}


def ident(**kw):
    return {"primary": "#FFCC00", "secondary": "#224466", "accent": "#FF6600", "seed": 7, **kw}


def test_the_pick_up_and_use_clips_act_with_the_left_hand():
    """Props used to hang in the RIGHT hand while these clips reached with the left: the bowl never moved."""
    for clip_id in ("pick_up", "interact", "eat"):
        hand, t = business.reach_of({**LIB.get(clip_id), "id": clip_id})
        assert hand == "L" and t > 0.1, clip_id
    hand, t = business.reach_of({**LIB.get("throw"), "id": "throw"})
    assert t == pytest.approx(0.38, abs=0.1)  # the release, at full extension forward


def _track(shot):
    out, _ = plan_shot(shot, LIB)
    doc = ShotSpec.model_validate(out).runtime()
    fps, frames = 24, int(shot["duration_s"] * 24)
    poses = {a["character"]: footlock.track(make_actor(doc, a, duration=frames / fps), fps=fps, frames=frames)
             for a in doc["actors"]}
    holds = {a["character"]: a.get("holds", []) for a in doc["actors"]}
    obj = {**doc["objects"][0], "half_h": 0.06}
    return doc, poses, business.object_frames(obj, poses, scales_of(doc), fps=fps, frames=frames, holds=holds), obj


def test_a_hand_over_waits_for_the_receiver_and_the_object_ends_in_their_palm():
    shot = {"id": "s1", "duration_s": 4.5, "environment": {"template": "street"},
            "characters": {"mom": ident(gender="female"), "boy": ident(age="child", gender="male", seed=5)},
            "camera": CAM, "dialogue": [],
            "actors": [{"character": "mom", "mark": [0.5, 0, 0], "facing": "boy", "face": "full", "action": "talk",
                        "business": {"do": "give", "object": "coins", "to": "boy"}},
                       {"character": "boy", "mark": [-0.55, -0.1, 0], "facing": "mom", "face": "full",
                        "start": [-2.0, 0.3, 0]}],
            "objects": [{"name": "coins", "holder": "mom"}]}
    doc, poses, track, obj = _track(shot)
    boy = next(a for a in doc["actors"] if a["character"] == "boy")
    give = obj["events"][0]
    assert give["do"] == "give" and give["t"] >= boy["motion"]["travel"]["end"]  # he is there before she reaches
    f = len(track) - 1
    palm = business.palm_world(poses["boy"][f], give["to_hand"], scales_of(doc)["boy"])
    assert math.dist(track[f][0], palm) < 0.1


def test_a_held_object_stays_up_until_the_hand_over():
    """The give clip starts from a hanging arm: letting go of the hold as it started dropped the held thing ~26 cm
    before the reach brought it back up (Update 6's cookie)."""
    shot = {"id": "s1", "duration_s": 4.5, "environment": {"template": "street"},
            "characters": {"mom": ident(gender="female"), "boy": ident(age="child", gender="male", seed=5)},
            "camera": CAM, "dialogue": [],
            "actors": [{"character": "mom", "mark": [0.5, 0, 0], "facing": "boy", "face": "full", "action": "talk",
                        "business": {"do": "give", "object": "coins", "to": "boy"}},
                       {"character": "boy", "mark": [-0.55, -0.1, 0], "facing": "mom", "face": "full"}],
            "objects": [{"name": "coins", "holder": "mom"}]}
    _doc, _poses, track, obj = _track(shot)
    give = round(obj["events"][0]["t"] * 24)
    held = [track[f][0][2] for f in range(give)]
    assert min(held) > held[0] - 0.06, f"the object dips {held[0] - min(held):.2f} m before the hand-over"


def test_a_carried_bowl_is_dropped_early_enough_to_see_it_spill():
    shot = {"id": "s2", "duration_s": 4.0, "environment": {"template": "kitchen"},
            "characters": {"chef": ident(build="heavy")}, "camera": CAM, "dialogue": [],
            "actors": [{"character": "chef", "mark": [0.8, 0, 0], "action": "flinch", "start": [-1.2, 0.2, 0],
                        "business": {"do": "drop", "object": "soup bowl"}}],
            "objects": [{"name": "soup bowl", "holder": "chef", "two_hands": True, "liquid": "#D9822B"}]}
    doc, _, track, obj = _track(shot)
    land = business.landing(obj, track, 24)
    assert land is not None and land[0] <= 4.0 - 1.0  # a second of spill and reaction on screen
    assert doc["actors"][0]["start"][0] < 0.3          # and he really crossed the kitchen first


def test_a_grab_puts_the_object_where_the_hand_reaches_then_lifts_it():
    shot = {"id": "s3", "duration_s": 4.5, "environment": {"template": "park"},
            "characters": {"kid": ident(age="child")}, "camera": CAM, "dialogue": [],
            "actors": [{"character": "kid", "mark": [0.3, 0.3, 0], "start": [-1.5, 0, 0],
                        "business": {"do": "grab", "object": "ball"}}],
            "objects": [{"name": "ball"}]}
    _, _, track, obj = _track(shot)
    grab = obj["events"][0]
    f = int(grab["t"] * 24)
    assert track[0][0] == track[f - 1][0]                  # waits where it is ...
    assert track[-1][0][2] > track[0][0][2] + 0.15         # ... and ends up lifted in the hand
