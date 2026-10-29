"""Phase 4 on the real thing: the retargeted Quaternius library, and our kinematics against Blender's.

* The installed library is complete and intact, and every clip the Director's vocabulary uses is in it.
* Our forward kinematics (used by the foot lock and the foot QC) puts every bone where Blender puts it — so the
  QC measures the motion that is actually rendered.
* Calibration of the foot-sliding QC on real clips: every correct walk-in / run-in passes (2 marks x 3 shot
  lengths x 2 seeds), every library action passes, and motion with the body 25 % or 100 % too fast fails.

Skips itself until the library is built (python scripts/fetch_assets.py) / Blender is installed.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import pytest

from core.blender import find_blender
from forge_blender_runtime import footqc, motion
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.rig import SCALE
from services.motion.library import get_library
from services.motion.planner import plan_actor
from services.motion.vocabulary import ACTIONS

pytestmark = pytest.mark.integration
LIB = get_library()
needs_library = pytest.mark.skipif(not LIB.available, reason="motion library not built (scripts/fetch_assets.py)")
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")


@needs_library
def test_the_library_is_intact_and_covers_the_directors_vocabulary():
    assert len(LIB.rows) >= 36
    for cid in LIB.rows:
        clip = LIB.get(cid)
        assert clip is not None, f"{cid}: file does not match its sha256"
        assert clip["format"] == "animationforge.clip/1" and clip["frames"] >= 2
    for spec in ACTIONS.values():
        assert spec.clip is None or LIB.has(spec.clip), spec.word
    assert all(r["license"]["spdx"] == "CC0-1.0" for r in LIB.rows.values())
    walk, jog = LIB.get("walk"), LIB.get("jog")
    assert 0.5 < walk["travel_speed"] * SCALE < 1.2 and jog["travel_speed"] * SCALE > 2 * walk["travel_speed"] * SCALE


@needs_blender
@pytest.mark.parametrize("seed", [1, 2])
def test_our_kinematics_put_every_bone_where_blender_does(seed):
    probe = Path(__file__).with_name("blender_fk_probe.py")
    out = subprocess.run([str(find_blender().path), "--background", "--factory-startup", "-noaudio",
                          "--python-exit-code", "3", "--python", str(probe), "--", str(seed)],
                         capture_output=True, text=True, timeout=300)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("PROBE ")), None)
    assert line, out.stdout[-2000:] + out.stderr[-2000:]
    data = json.loads(line[6:])
    pose = data["pose"]
    posed = k.Posed(data["joints"], tuple(pose["hips_offset"]))
    for bone, head in data["heads"].items():
        if bone in k.REST_HEAD:
            ours = k.to_world(posed.head[bone], tuple(pose["location"]), pose["yaw"], SCALE)
            assert ours == pytest.approx(head, abs=1e-4), bone
    for foot, pts in data["contacts"].items():
        for name, p in pts.items():
            ours = k.to_world(posed.point(foot, k.CONTACT_POINTS[foot][name]), tuple(pose["location"]), pose["yaw"],
                              SCALE)
            assert ours == pytest.approx(p, abs=1e-4), (foot, name)


CASES = [(action, mark, face, dur, seed) for action in ("walk_in", "run_in")
         for mark, face in (((1.5, 0.0, 0.0), 0.0), ((-1.5, 0.0, 0.0), 32.0))
         for dur in (3.0, 4.0, 6.0) for seed in (0, 7)]


@needs_library
@pytest.mark.parametrize(("action", "mark", "face", "dur", "seed"), CASES)
def test_correct_library_locomotion_passes_the_foot_qc(action, mark, face, dur, seed):
    block = plan_actor(action, duration=dur, library=LIB, seed=seed)
    q = footqc.analyze(motion.Actor(id="a", mark=mark, facing_yaw=face, duration=dur, seed=seed, motion=block))
    assert q["pass"], q
    assert q["penetration"] < 0.005  # floor clamp: soles never sink


@needs_library
@pytest.mark.parametrize("word", [w for w, s in ACTIONS.items() if s.clip and s.timing != "travel"])
def test_every_library_action_passes_the_foot_qc(word):
    block = plan_actor(word, duration=4.0, library=LIB, seed=3)
    assert footqc.analyze(motion.Actor(id="a", duration=4.0, seed=3, motion=block))["pass"], word


@needs_library
@pytest.mark.parametrize("action", ["walk_in", "run_in"])
@pytest.mark.parametrize("factor", [1.25, 2.0])
def test_a_body_moving_faster_than_its_legs_step_fails(action, factor):
    block = copy.deepcopy(plan_actor(action, duration=6.0, library=LIB, seed=3))
    for s in block["segments"]:
        if "speed" in s:
            s["speed"] *= factor
    assert not footqc.analyze(motion.Actor(id="a", mark=(1.5, 0.0, 0.0), duration=6.0, seed=3, motion=block))["pass"]


@pytest.mark.skipif(not LIB.rows, reason="motion library not built")
@pytest.mark.parametrize("action", [w for w, a in ACTIONS.items() if a.timing == "once" and a.clip])
@pytest.mark.parametrize("duration", [1.5, 2.0, 3.0, 4.29, 8.0])
def test_every_one_shot_action_plans_a_valid_actor_at_every_shot_length(action, duration):
    """The chef film's 'repair' clip is longer than a 4 s shot: its closing idle segment ended before it began and the
    whole shot lost its library motion."""
    from forge_servers.blender.schemas import ShotSpec
    from services.motion.planner import plan_shot
    from tests.fixtures.story3d import demo_storyboard, specs

    shot = specs(demo_storyboard())[0]
    shot["duration_s"] = duration
    shot["actors"][0]["action"] = action
    planned, rows = plan_shot(shot, LIB)
    assert rows[0]["source"] == "library"
    ShotSpec.model_validate(planned)  # the planner's output must obey the renderer's schema
