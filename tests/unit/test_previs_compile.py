"""The previs compiler: shot specs -> a scene document and a motion track Godot only has to play."""

from __future__ import annotations

import copy
import json
import math

import pytest

from forge_blender_runtime import framing, motion
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.rig import SCALE
from services.previs import compile as pc
from services.previs import rigparts
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit
N = len(rigparts.PARTS)


def shots(count=2, seconds=2.0):
    out = []
    for i, spec in enumerate(specs(demo_storyboard())[:count]):
        s = copy.deepcopy(spec)
        s["duration_s"] = seconds
        s["camera"]["keys"] = [dict(key, t=min(key["t"], seconds)) for key in s["camera"]["keys"]]
        s["dialogue"] = [{"character": s["actors"][0]["character"], "start": 0.4, "end": 1.2, "text": "Hello there",
                          "mouth": None}]
        out.append(pc.ShotInput(s, start=i * seconds))
    return out


def test_the_binary_has_exactly_the_floats_the_document_says_and_is_little_endian_float32():
    c = pc.compile_previs(shots(), fps=12, size=(320, 180))
    d = c.document
    assert len(c.tracks) == 4 * pc.pack_header_check(d)
    assert d["schema"] == "animationforge.previs/1" and d["frames"] == 48 and d["duration"] == 4.0
    assert d["floats_per_camera"] == 7 and d["floats_per_char"] == 7 * N
    assert [s["float0"] for s in d["shots"]] == [0, 24 * (7 + 2 * 7 * N)]
    json.dumps(d)  # plain JSON
    assert len(pc.read_tracks(c.tracks)) == pc.pack_header_check(d)


def test_shots_are_aligned_to_the_timeline_not_to_cumulative_rounding():
    ins = shots(count=2)
    ins[0].spec["duration_s"] = 2.04  # 24.48 frames: the next shot still starts on the audio's frame (round(2.04*12))
    ins[1] = pc.ShotInput(ins[1].spec, start=2.04)
    c = pc.compile_previs(ins, fps=12)
    assert [(s["frame0"], s["frames"]) for s in c.document["shots"]][0] == (0, round(2.04 * 12))
    assert c.document["shots"][1]["frame0"] == round(2.04 * 12)


def test_the_camera_of_frame_zero_is_the_final_renders_camera_in_godot_axes():
    c = pc.compile_previs(shots(count=1), fps=12, size=(854, 480))
    f = pc.read_tracks(c.tracks)
    spec = shots(count=1)[0].spec
    marks = {a["character"]: tuple(a["mark"]) for a in spec["actors"]}
    keys = framing.fit_marks(spec["camera"]["keys"], marks, spec["camera"]["lens_mm"], 854, 480)
    pos, target = framing.camera_at(keys, marks, 0.0)
    life = framing.life(spec["camera"].get("rig", "static"), 0.0, len(spec["id"]))
    want = (*k.to_godot(pos), *k.to_godot(k.add(target, life)),
            math.degrees(framing.horizontal_fov(spec["camera"]["lens_mm"], 854, 480)))
    assert list(f[:7]) == pytest.approx(want, abs=1e-4)
    assert f[2] > 0  # the camera is on Godot's +Z side, looking down -Z, like ours is on -Y looking +Y


def test_a_character_standing_at_its_mark_has_its_head_above_and_its_nose_towards_the_camera():
    ins = shots(count=1)
    for a in ins[0].spec["actors"]:  # standing, not mid walk-in
        a.update(action="idle", procedural="idle")
    c = pc.compile_previs(ins, fps=12)
    f = pc.read_tracks(c.tracks)
    spec = ins[0].spec
    shot = c.document["shots"][0]
    base = 7 + 0 * 7 * N  # first character, frame 0
    names = [p.name for p in rigparts.PARTS]
    head = list(f[base + 7 * names.index("head"): base + 7 * names.index("head") + 3])
    nose = list(f[base + 7 * names.index("nose"): base + 7 * names.index("nose") + 3])
    mark = spec["actors"][0]["mark"]
    assert head[1] == pytest.approx(1.30 * SCALE, abs=0.12)  # up
    assert head[0] == pytest.approx(mark[0], abs=0.35)
    assert nose[2] > head[2]  # faces +Z in Godot = towards the camera, give or take the film cheat turn
    assert shot["chars"][0]["id"] == spec["actors"][0]["character"]


def test_part_transforms_put_the_nose_in_front_for_every_facing():
    for yaw in (0.0, 90.0, 180.0, -90.0):
        pose = motion.Pose(location=(1.0, 2.0, 0.0), yaw=yaw, joints={}, hips_offset=(0.0, 0.0, 0.0))
        t = pc.part_transforms(pose)
        names = [p.name for p in rigparts.PARTS]
        head = t[7 * names.index("head"):7 * names.index("head") + 3]
        nose = t[7 * names.index("nose"):7 * names.index("nose") + 3]
        facing = k.to_godot(k.apply(k.axis_angle((0, 0, 1), math.radians(yaw)), (0.0, -1.0, 0.0)))
        got = [nose[i] - head[i] for i in (0, 2)]
        assert got == pytest.approx([0.3 * SCALE * 0.9 * facing[0], 0.3 * SCALE * 0.9 * facing[2]], abs=0.12)


def test_every_quaternion_in_the_track_is_a_unit_quaternion():
    c = pc.compile_previs(shots(), fps=12)
    f = pc.read_tracks(c.tracks)
    per_frame = 7 + 2 * 7 * N
    for frame in range(0, 24, 5):
        for part in range(2 * N):
            base = frame * per_frame + 7 + part * 7 + 3
            assert sum(v * v for v in f[base:base + 4]) == pytest.approx(1.0, abs=1e-4)


def test_dialogue_becomes_captions_in_frames_with_the_speakers_name():
    d = pc.compile_previs(shots(), fps=12).document["shots"][0]["dialogue"]
    assert d == [{"f0": 5, "f1": 14, "speaker": d[0]["speaker"], "text": "Hello there"}] and d[0]["speaker"]


def test_a_prop_in_a_walkers_path_is_flagged_in_the_report_the_document_and_the_overlay():
    ins = shots(count=1)
    spec = ins[0].spec
    walker = spec["actors"][0]
    walker.update(action="walk_in", mark=[0.0, 0.0, 0.0], procedural="walk_in")
    crate = {"name": "crate", "min": [2.2, -0.5, 0.0], "max": [3.0, 0.5, 1.0]}  # on her way in from the right
    ins[0].layout = [crate, {"name": "far_chair", "min": [3.0, 1.5, 0.0], "max": [3.4, 1.9, 0.9]}]
    c = pc.compile_previs(ins, fps=12)
    assert [(o.kind, o.a, o.b) for o in c.overlaps if o.kind == "character-prop"] == [("character-prop",
                                                                                         walker["character"], "crate")]
    shot = c.document["shots"][0]
    assert [p["flagged"] for p in shot["props"]] == [True, False]
    assert shot["flags"] and "crate" in shot["flags"][0]["text"] and shot["flags"][0]["f1"] > shot["flags"][0]["f0"]
    assert c.document["overlaps"][0]["depth"] > 0.05


def test_without_a_layout_character_overlaps_are_still_checked_and_the_gap_is_reported():
    c = pc.compile_previs(shots(count=1), fps=12)
    assert c.warnings and "no set layout" in c.warnings[0] and c.document["shots"][0]["props"] == []


def test_props_are_exported_in_godot_axes_and_structural_shells_are_left_out():
    ins = shots(count=1)
    ins[0].layout = [{"name": "table", "min": [1.0, 2.0, 0.0], "max": [2.0, 3.0, 0.8]},
                     {"name": "wall", "min": [-40.0, 3.3, 0.0], "max": [40.0, 3.4, 3.4]}]
    props = pc.compile_previs(ins, fps=12).document["shots"][0]["props"]
    assert [p["name"] for p in props] == ["table"]
    assert props[0]["center"] == [1.5, 0.4, -2.5] and props[0]["size"] == [1.0, 0.8, 1.0]


def test_compiling_is_deterministic_and_rejects_nothing_to_compile():
    a, b = pc.compile_previs(shots(), fps=12), pc.compile_previs(shots(), fps=12)
    assert a.tracks == b.tracks and json.dumps(a.document, sort_keys=True) == json.dumps(b.document, sort_keys=True)
    with pytest.raises(ValueError, match="at least one shot"):
        pc.compile_previs([])
