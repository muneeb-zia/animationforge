"""Shorts, phase 1: vertical cut grammar, the Shorts QC, kinetic captions and the busy stereo soundtrack."""

from __future__ import annotations

import copy
import math
from pathlib import Path

import numpy as np
import pytest

from services.audio import doc_sfx
from services.audio import shorts_audio as sa
from services.ir.from_storyboard import _statures, storyboard_to_ir
from services.ir.shorts import CUT_MAX, CUT_MIN, plan_cuts, qc_shorts, vertical_fov
from services.render.kinetic_captions import caption_state, render_caption
from services.story.director import EXAMPLE
from services.story.schemas import coerce_storyboard

pytestmark = pytest.mark.unit
LIB = Path(__file__).resolve().parents[2] / "assets_library"
FONT = LIB / "fonts" / "LuckiestGuy-Regular.ttf"


def board(captions: bool = True):
    raw = copy.deepcopy(EXAMPLE)
    if captions:
        for i, sh in enumerate(raw["shots"]):
            sh["caption"] = f"beat {i + 1}"
    return coerce_storyboard(raw, duration=24.5)


def shorts_ir(sb=None):
    sb = sb or board()
    return sb, storyboard_to_ir(sb, project_id="p", brief={"format": "9:16", "style": "vinyl_toy"})


def test_a_vertical_film_is_covered_by_cuts_of_one_and_a_half_to_three_seconds():
    _, ir = shorts_ir()
    cuts = [c for s in ir.shots for c in s.camera.cuts]
    assert len(cuts) >= 10 and all(CUT_MIN - 0.15 <= c["t1"] - c["t0"] <= CUT_MAX + 0.01 for c in cuts)
    assert ir.shots[0].camera.cuts[0]["why"] == "establishing"
    assert ir.project.style_preset == "vinyl_toy"


def test_every_gag_gets_its_reaction_close_up_and_no_jump_cuts():
    _, ir = shorts_ir()
    drop = ir.shots[1].camera.cuts  # Bolt drops the soup
    assert drop[-2]["subject"] == "bolt" and drop[-1] == {**drop[-1], "size": "close_up", "subject": "rose"}
    for s in ir.shots:
        for a, b in zip(s.camera.cuts, s.camera.cuts[1:], strict=False):
            assert (a["size"], a["subject"]) != (b["size"], b["subject"])


def test_a_cut_is_an_instant_camera_jump_inside_one_shot():
    _, ir = shorts_ir()
    keys = ir.shots[1].camera.keys
    jumps = [(a, b) for a, b in zip(keys, keys[1:], strict=False) if b.t - a.t < 0.06]
    assert jumps and all(a.pos != b.pos for a, b in jumps)
    assert all(k.lens_mm for k in keys)


def test_the_classic_16_9_film_has_no_cuts():
    sb = board()
    ir = storyboard_to_ir(sb, project_id="p", brief={"format": "16:9"})
    assert all(s.camera.cuts is None and all(k.lens_mm is None for k in s.camera.keys) for s in ir.shots)


def test_shorts_qc_wants_a_hook_caption_and_short_cuts():
    sb, ir = shorts_ir()
    rep = qc_shorts(ir, sb.shots, _statures(sb))
    assert rep.ok and 1.8 <= rep.mean_cut <= 2.6, rep.findings
    bare = board(captions=False)
    _, ir2 = shorts_ir(bare)
    assert any("hook caption" in f for f in qc_shorts(ir2, bare.shots, _statures(bare)).findings)
    long = board()
    long.shots[3].one_take = False
    shots = [type("S", (), {"caption": "x", "one_take": False})()]
    fake = copy.deepcopy(ir)
    fake.shots[0].camera.cuts = [{"t0": 0.0, "t1": 4.5, "size": "medium", "subject": "rose", "why": "x"}]
    assert any("4.5 s cut" in f for f in qc_shorts(fake, shots, _statures(long)).findings)


def test_a_one_take_shot_holds_one_set_up():
    raw = copy.deepcopy(EXAMPLE)
    raw["shots"][4]["one_take"] = True
    _, ir = shorts_ir(coerce_storyboard(raw, duration=24.5))
    assert len(ir.shots[4].camera.cuts) == 1


def test_the_vertical_frame_uses_the_tall_side_for_the_sensor():
    assert vertical_fov(50, 720, 1280) == pytest.approx(2 * math.atan(18 / 50))
    assert vertical_fov(50, 1280, 720) < vertical_fov(50, 720, 1280)


def test_plan_cuts_keeps_the_size_mix_moving_across_the_film():
    sb = board()
    counter = [0]
    sizes = [c.size for sh in sb.shots
             for c in plan_cuts(sh, first=False, lines=[], line_end={}, counter=counter)]
    assert {"medium", "close_up"} <= set(sizes)


@pytest.mark.skipif(not FONT.is_file(), reason="caption font not installed (scripts/fetch_assets.py)")
def test_captions_are_big_but_fit_the_frame():
    img = render_caption("The biggest soup in the whole wide world", 720, FONT)
    assert img.width <= 720 * 0.9 + 40 and img.height < 1280 * 0.3
    assert render_caption("Hi", 720, FONT).height > 60  # big and bold, even for one word


def test_captions_pop_in_with_an_overshoot_and_fade_out():
    assert caption_state(0.0, 1.0, 3.0) == (0.0, 0.0)
    scales = [caption_state(1.0 + i * 0.02, 1.0, 3.0)[0] for i in range(12)]
    assert max(scales) > 1.02 and scales[0] < 0.5  # overshoot, then settle
    assert caption_state(2.0, 1.0, 3.0) == (1.0, 1.0)
    assert caption_state(2.97, 1.0, 3.0)[1] < 0.5


def test_sound_cues_follow_cuts_captions_and_gags():
    sb, ir = shorts_ir()
    shots = []
    t = 0.0
    for s, src in zip(ir.shots, sb.shots, strict=True):
        actors = [{"action": a.tracks[0].clip.split("/")[-1], "business": {}} for a in s.actors]
        for a, p in zip(actors, src.characters, strict=False):
            if p.business:
                a["business"] = {"do": p.business}
        shots.append({"start": t, "duration": s.duration_s, "shot3d": {
            "camera": s.camera.model_dump(mode="json"), "actors": actors}})
        t += s.duration_s
    cues = sa.cues_for(shots, [{"text": "x", "start": 0.08, "end": 2.0}])
    tags = [c["tag"] for c in cues]
    assert tags.count("whoosh_soft") >= 8 and "splash" in tags and "ding" in tags
    jingle = next(c for c in cues if c["tag"] == "jingle")
    assert jingle["start"] == pytest.approx(t - 2.2)  # the button at the end
    assert "pop" in tags and cues == sorted(cues, key=lambda c: c["start"])


@pytest.mark.parametrize("tag", sa.SYNTH_TAGS)
def test_synthesised_effects_are_short_and_never_clip(tag):
    x = sa.synth(tag, seed=3)
    longest = 8.0 if tag in doc_sfx.TAGS else 3.0  # a documentary's boom rolls on under the narrator; a cartoon's does not
    assert 0.04 < len(x) / sa.SR < longest and np.abs(x).max() <= 1.0 and np.abs(x).max() > 0.05


def test_the_stereo_mix_ducks_music_and_never_exceeds_full_scale():
    n = sa.SR * 3
    music = np.full((n, 2), 0.5, dtype=np.float32)
    voice = (np.full(sa.SR, 0.05, dtype=np.float32), 1.0)
    loud = (np.ones((sa.SR, 2), dtype=np.float32) * 3, 0.0, 1.0, 0.4)
    out = sa.mix_stereo(3.0, voice=[voice], music=music, effects=[loud])
    assert out.shape == (n, 2) and np.abs(out).max() <= 1.0
    quiet, ducked = out[int(2.6 * sa.SR), 0], out[int(1.5 * sa.SR), 0] - 0.05 * sa.VOICE_LIFT
    assert ducked < quiet  # music under speech is lower than music alone


def test_sound_effects_step_back_while_someone_speaks():
    bang = (np.full((sa.SR * 3, 2), 0.2, dtype=np.float32), 0.0, 1.0, 0.0)
    voice = (np.full(sa.SR, 0.05, dtype=np.float32), 1.0)
    alone = sa.mix_stereo(3.0, voice=[], music=None, effects=[bang])
    under = sa.mix_stereo(3.0, voice=[voice], music=None, effects=[bang])
    effect_under_speech = under[int(1.5 * sa.SR), 0] - 0.05 * sa.VOICE_LIFT
    assert effect_under_speech < alone[int(1.5 * sa.SR), 0] * 0.7
    assert under[int(2.6 * sa.SR), 0] == pytest.approx(alone[int(2.6 * sa.SR), 0], abs=1e-4)


@pytest.mark.skipif(not (LIB / "audio" / "sfx").is_dir(), reason="sound library not installed")
def test_every_library_tag_resolves_to_a_file():
    missing = [t for t in sa.SFX_TAGS if sa.find_sfx(LIB, t) is None]
    assert not missing, missing
    assert sa.pick_music(LIB, "upbeat") is not None


def test_a_low_angle_cut_of_someone_walking_in_never_goes_under_the_floor():
    """Regression (first Short): fitting a close-up to the subject's far start mark pulled the camera back along a
    downward view axis, under the floor — blank brown frames."""
    from forge_blender_runtime import framing

    marks = {"pip": (-0.75, 0.0, 0.0), "pip~start": (-4.5, 0.4, 0.0)}
    key = {"t": 0.0, "pos": (-0.75, -1.6, 0.5), "look_at": "pip.body", "lens_mm": 40.0, "frame": ["pip"]}
    (fitted,) = framing.fit_marks([key], marks, 40.0, 720, 1280)
    assert fitted["pos"][2] >= framing.MIN_CAMERA_Z
    assert math.dist(fitted["pos"][:2], key["pos"][:2]) < 0.5  # the cut stays a close shot: the walk enters frame
    classic = {"t": 0.0, "pos": (0.0, -1.0, 0.3), "look_at": "set.center"}
    assert framing.fit_marks([classic], marks, 35.0, 720, 1280)[0]["pos"][2] >= framing.MIN_CAMERA_Z


def test_a_cookie_is_a_cookie_and_a_cookie_jar_is_a_jar():
    from forge_blender_runtime.propwords import classify

    assert classify("cookie") == classify("chocolate chip cookies") == "cookie"
    assert classify("cookie jar") == "bottle" and classify("birthday cake") == "cake"


def test_the_fill_check_judges_a_cut_by_its_own_camera_not_the_next_set_up():
    """Regression (Shh! Hiccups!): key times are rounded to 0.1 ms, so a cut ending at 1.58333 s starts the next
    (wide) set-up at 1.5833, inside the close-up; the QC measured the wide's distance and flagged a 21 % close-up."""
    from services.ir.models import CameraKey

    sb, ir = shorts_ir()
    fake = copy.deepcopy(ir)
    shot = fake.shots[0]
    who = shot.actors[0].character
    x, y, _ = shot.actors[0].mark
    t1 = 19 / 12  # 1.58333...: rounds down to 1.5833
    close = {"pos": (x, y - 1.3, 0.8), "look_at": f"{who}.body", "lens_mm": 50.0, "free": True}
    wide = {"pos": (x, y - 4.5, 1.2), "look_at": f"{who}.body", "lens_mm": 24.0, "free": True}
    shot.camera.keys = [CameraKey(t=0.0, **close), CameraKey(t=round(t1 - 1 / 24, 4), **close),
                        CameraKey(t=round(t1, 4), **wide), CameraKey(t=3.0, **wide)]
    shot.camera.cuts = [{"t0": 0.0, "t1": t1, "size": "close_up", "subject": who, "why": "x"},
                        {"t0": t1, "t1": 3.0, "size": "wide", "subject": "", "why": "x"}]
    shots = [type("S", (), {"caption": "", "one_take": False})()]
    findings = qc_shorts(fake, shots, _statures(sb)).findings
    assert not [f for f in findings if "fills" in f], findings
    shot.camera.keys[1] = CameraKey(t=round(t1 - 1 / 24, 4), **wide)  # a close-up that really is too far still fails
    assert any(f"{who} fills" in f for f in qc_shorts(fake, shots, _statures(sb)).findings)
