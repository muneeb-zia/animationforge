"""services/ir/compile3d: IR + voice timings -> self-contained 3D shot specs (the render-cache unit)."""

from __future__ import annotations

import json

import pytest

from forge_servers.blender.schemas import ShotSpec
from services.ir.compile3d import build_ir, load_cues, shot_spec, uses_3d
from services.ir.hashing import canonical_json
from tests.fixtures.story3d import demo_storyboard, edit_line, identities, specs, timeline

pytestmark = pytest.mark.unit


def test_every_demo_shot_compiles_to_a_valid_spec():
    out = specs(demo_storyboard())
    assert len(out) == 12
    for s in out:
        ShotSpec.model_validate(s)  # exactly what forge-blender accepts


def test_specs_contain_no_paths_and_no_timeline_position():
    """A spec must not change when the project folder or the shot's place in the film changes."""
    blob = json.dumps(specs(demo_storyboard()))
    assert "start_s" not in blob and ":\\\\" not in blob and "/projects/" not in blob


def test_editing_one_line_changes_exactly_one_spec():
    sb = demo_storyboard()
    before = [canonical_json(s) for s in specs(sb)]
    after = [canonical_json(s) for s in specs(edit_line(sb, 4, "A completely different line of dialogue."))]
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert changed == [4]


def test_ir_takes_shot_lengths_and_line_starts_from_the_voice_timed_timeline():
    sb = demo_storyboard()
    key = f"{sb.shots[0].id}_0"
    tl = timeline(sb, {key: 7.5})  # a long recorded line stretches its shot
    ir = build_ir(sb.model_dump(), tl, project_id="demo", brief={"style": "pixar"})
    assert ir.shots[0].duration_s == tl["shots"][0]["duration"] >= 7.5
    assert ir.shots[0].dialogue[0].t == tl["shots"][0]["lines"][0]["start"]
    assert ir.shots[1].start_s == pytest.approx(tl["shots"][1]["start"])


def test_visemes_are_inlined_from_the_lipsync_document(tmp_path):
    sb = demo_storyboard()
    tl = timeline(sb)
    vis = tmp_path / "audio" / "s.visemes.json"
    vis.parent.mkdir(parents=True)
    vis.write_text(json.dumps({"schema": "animationforge.visemes/1", "cues": [
        {"start": 0.0, "end": 0.1, "shape": "X"}, {"start": 0.1, "end": 0.3, "shape": "D"}]}))
    tl["shots"][0]["lines"][0]["visemes"] = "audio/s.visemes.json"
    ir = build_ir(sb.model_dump(), tl, project_id="demo", brief={"style": "pixar"})
    spec = shot_spec(ir, 0, tl, identities(sb), project_dir=tmp_path)
    assert spec["dialogue"][0]["mouth"] == [[0.0, "X"], [0.1, "D"]]
    assert load_cues(None) is None and load_cues(tmp_path / "missing.json") is None


@pytest.mark.parametrize(("style", "three_d"), [("pixar", True), ("toon shaded", True), ("claymation", True),
                                                ("storybook watercolour", False)])
def test_storybook_looks_stay_2d(style, three_d):
    sb = demo_storyboard()
    ir = build_ir(sb.model_dump(), timeline(sb), project_id="demo", brief={"style": style})
    assert uses_3d(ir) is three_d


def test_actions_map_to_runtime_actions():
    from forge_blender_runtime.motion import ACTIONS

    for s in specs(demo_storyboard()):
        for a in s["actors"]:
            assert a["action"] in ACTIONS
