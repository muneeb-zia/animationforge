"""MVP Storyboard -> AnimationIR conversion (architecture §7, 'Migration')."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from services.ir.from_storyboard import ACTION_CLIPS, storyboard_to_ir
from services.ir.hashing import ir_hash, shot_hashes
from services.ir.models import AnimationIR
from services.ir.patching import dirty_shots
from services.story.schemas import ACTIONS, CAMERAS, Storyboard, coerce_storyboard, template_storyboard

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def demo_storyboard() -> Storyboard:
    """The repo's hand-written 12-shot / 3-character story (what Phase 2's acceptance test renders)."""
    spec = importlib.util.spec_from_file_location("demo_story", ROOT / "scripts" / "demo_story.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("demo_story", mod)
    spec.loader.exec_module(mod)
    return coerce_storyboard(mod.STORYBOARD, duration=66, brief_text=mod.BRIEF)


def convert(sb: Storyboard, **kw) -> AnimationIR:
    return storyboard_to_ir(sb, project_id="proj-1", brief={"format": "16:9", "style": "pixar", **kw})


def test_demo_story_converts_to_valid_ir():
    sb = demo_storyboard()
    ir = convert(sb)
    assert isinstance(ir, AnimationIR) and ir.ir_version == "2.0"
    assert len(ir.shots) == len(sb.shots) == 12
    assert [c.id for c in ir.characters] == [c.id for c in sb.characters]
    assert [e.id for e in ir.environments] == [s.id for s in sb.scenes]
    assert ir.project.fps == 24 and ir.project.resolution == (1280, 720)
    # AnimationIR must survive a JSON round trip unchanged
    assert AnimationIR.model_validate(ir.to_json_dict()) == ir


def test_shot_timeline_is_contiguous_and_matches_storyboard_durations():
    sb = demo_storyboard()
    ir = convert(sb)
    t = 0.0
    for shot, src in zip(ir.shots, sb.shots, strict=True):
        assert shot.start_s == pytest.approx(t)
        assert shot.duration_s == pytest.approx(src.duration)
        t += src.duration
    assert ir.project.duration_target_s == pytest.approx(t)


def test_conversion_is_deterministic():
    sb = demo_storyboard()
    assert ir_hash(convert(sb)) == ir_hash(convert(sb))


def test_every_storyboard_action_and_camera_move_maps_to_ir():
    """Phase 4 criterion in embryo: no Director vocabulary may be left without a clip / camera rig."""
    assert set(ACTION_CLIPS) == set(ACTIONS)
    assert all(uri.startswith("motion://lib/") for uri in ACTION_CLIPS.values())
    sb = demo_storyboard()
    used_cameras = {s.camera for s in sb.shots}
    assert used_cameras <= set(CAMERAS)
    ir = convert(sb)
    assert {s.camera.rig for s in ir.shots} <= {"static", "dolly"}
    pushes = [s for s, src in zip(ir.shots, sb.shots, strict=True) if src.camera == "push_in"]
    assert pushes, "demo story should contain a push_in"
    for s in pushes:  # camera really moves closer
        assert s.camera.keys[-1].pos[1] > s.camera.keys[0].pos[1]


def test_dialogue_actors_and_voice_are_carried_over():
    sb = demo_storyboard()
    ir = convert(sb)
    # Pick the multi-line shot by property: the MVP's coerce step trims lines to fit durations, so don't
    # hard-code which shot keeps two.
    i = next(i for i, s in enumerate(sb.shots) if len(s.dialogue) >= 2 and len(s.characters) >= 2)
    src, shot = sb.shots[i], ir.shots[i]
    assert [d.text for d in shot.dialogue] == [d.text for d in src.dialogue]
    assert [d.character for d in shot.dialogue] == [d.character_id for d in src.dialogue]
    assert shot.dialogue[0].t < shot.dialogue[1].t  # lines are sequential, not stacked
    assert {a.character for a in shot.actors} == {p.character_id for p in src.characters}
    pip = next(c for c in ir.characters if c.id == "pip")
    assert pip.archetype == "robot" and pip.voice and pip.voice.provider_voice == "legacy:male"
    assert pip.customisation.materials["primary"].base_color == "#F2A33A"


def test_two_actor_shots_look_at_each_other():
    ir = convert(demo_storyboard())
    shot = ir.shots[1]
    gaze = {a.character: [t for t in a.tracks if t.type == "gaze"] for a in shot.actors}
    assert all(len(g) == 1 for g in gaze.values())
    assert gaze["amara"][0].target == "pip.head" and gaze["pip"][0].target == "amara.head"


def test_style_preset_comes_from_the_brief_style():
    sb = template_storyboard("a robot makes coffee", duration=10)
    presets = {"storybook 2D": "storybook2d", "cel toon look": "toon", "claymation": "clay",
               "friendly 3D-cartoon look": "pixar_like", "": "pixar_like"}
    for style, expected in presets.items():
        ir = storyboard_to_ir(sb, project_id="p", brief={"style": style})
        assert ir.project.style_preset == expected, style


def test_brief_format_and_brand_colours_map_to_the_project():
    sb = template_storyboard("a robot makes coffee", duration=10)
    ir = storyboard_to_ir(sb, project_id="p", brief={"format": "9:16", "brand": {"colors": ["#112233", "#445566"]}})
    assert ir.project.format == "9:16" and ir.project.resolution == (720, 1280)
    assert ir.project.brand.colors == ["#112233", "#445566"]


def test_editing_one_storyboard_line_dirties_exactly_one_shot():
    """The acceptance story for Phase 2, proven at the IR layer: change one line -> one shot to re-render."""
    sb = demo_storyboard()
    before = convert(sb)
    edited = sb.model_copy(deep=True)
    edited.shots[4].dialogue[0].text = "The new system can't restart itself, and the backup is gone too."
    after = convert(edited)
    assert dirty_shots(before, after) == ["s05"]
    h0, h1 = shot_hashes(before), shot_hashes(after)
    assert [k for k in h0 if h0[k] != h1[k]] == ["s05"]


def test_template_storyboard_also_converts():
    ir = storyboard_to_ir(template_storyboard("a barista robot saves the morning", duration=8), project_id="t")
    assert len(ir.shots) == 3 and ir.characters[0].archetype == "robot"


def test_marks_never_coincide_even_when_the_storyboard_says_so():
    """A storyboard edited in the UI skips coerce_storyboard; the IR must still keep actors apart."""
    sb = template_storyboard("a barista robot saves the morning", duration=8)
    shot = next(s for s in sb.shots if len(s.characters) == 2)
    for p in shot.characters:
        p.position = "center"
    ir = storyboard_to_ir(sb, project_id="t")
    marks = [a.mark[0] for s in ir.shots for a in s.actors if s.beat == shot.beat]
    assert len(marks) == 2 and abs(marks[0] - marks[1]) >= 1.5
