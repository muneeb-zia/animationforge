"""What the first full viewing of Episode 5 found, kept fixed: captions with the line, a blink that is not sunglasses,
fireflies off the faces, an ending that goes to black."""

from __future__ import annotations

import numpy as np
from PIL import Image

from forge_blender_runtime import acting, gagplan
from forge_blender_runtime.toonface import EXPRESSIONS
from services.audio import shorts_audio as sa
from services.ir.focus import FACE_AHEAD, focus_notes
from services.orchestrator.graph import _caption_beats
from services.render.face_atlas import eyes_cell, mouth_cell
from services.render.overlays import overlays_for
from services.render.stickers import draw_overlays


def _shot(**kw):
    return {"start": 10.0, "duration": 8.0, "caption": "Balloons go up!", **kw}


def test_a_caption_with_no_timing_fills_its_shot():
    assert _caption_beats({"shots": [_shot()]}) == [{"text": "Balloons go up!", "start": 10.08, "end": 17.98}]


def test_a_caption_comes_up_with_the_line_and_leaves():
    beats = _caption_beats({"shots": [_shot(caption_at=4.2, caption_dur=2.0)]})
    assert beats == [{"text": "Balloons go up!", "start": 14.2, "end": 16.2}]


def test_a_caption_never_outlives_its_shot():
    assert _caption_beats({"shots": [_shot(caption_at=7.0, caption_dur=5.0)]})[0]["end"] == 17.98


def test_a_shot_with_no_caption_has_no_beat():
    assert _caption_beats({"shots": [_shot(caption="  ")]}) == []


def test_a_blink_has_no_dark_oval():
    """It reads as sunglasses for two frames: the lid is a line, with far less ink than an open eye."""
    ink = lambda name: float((np.asarray(eyes_cell(name).convert("RGBA"))[:, :, 3] > 128).mean())  # noqa: E731
    assert ink("blink") < ink("open") * 0.25
    assert ink("blink") < ink("half") * 0.5


def test_fireflies_stay_off_the_faces_over_the_action():
    pieces = gagplan.plan_weather("fireflies", frames=48, fps=24.0, center=(0.0, 0.0), seed=3)
    over_cast = 0
    for p in pieces:
        (x, y, _), _, _ = p["track"][0]
        if abs(x) < 2.5 and y < 1.5:
            over_cast += 1
            assert max(s[0][2] for s in p["track"]) < 0.4, p["name"]
    assert over_cast > 0


def test_the_fade_goes_to_black_and_keeps_what_was_drawn_before_it(tmp_path):
    frame = Image.new("RGBA", (64, 64), (200, 180, 160, 255))
    fade = {"kind": "fade", "text": "", "icon": "", "scale": 1.0, "t0": 10.0, "t1": 12.0, "track": [[10.0, 0.5, 0.5]]}
    start = draw_overlays(frame.copy(), [fade], 10.0, tmp_path / "none.ttf")
    middle = draw_overlays(frame.copy(), [fade], 11.0, tmp_path / "none.ttf")
    end = draw_overlays(frame.copy(), [fade], 11.999, tmp_path / "none.ttf")
    assert start.getpixel((5, 5))[0] == 200
    assert 60 < middle.getpixel((5, 5))[0] < 140
    assert end.getpixel((5, 5))[0] < 3
    assert end.mode == "RGBA" and end.getpixel((5, 5))[3] == 255


def test_the_music_goes_down_at_the_very_end_and_only_there():
    music = np.full((sa.SR * 6, 2), 0.3, dtype=np.float32)
    out = sa.mix_stereo(6.0, voice=[], music=music, effects=[])
    assert abs(float(out[sa.SR * 3, 0]) - float(out[sa.SR * 4, 0])) < 1e-4  # untouched in the middle
    assert abs(float(out[-1, 0])) < 1e-3


def _close_up(aim_y):
    return [{"characters": [{"mark": [0.0, 0.0], "acting": []}], "setups": [{"at": 0.0, "pos": [0.0, -1.0, 0.8], "aim": [0.0, aim_y, 0.8], "lens": 46}]}]


def test_a_close_up_aimed_at_the_body_has_soft_eyes():
    assert "out of focus" in focus_notes(_close_up(0.0))[0]


def test_a_close_up_aimed_at_the_eyes_is_sharp():
    assert focus_notes(_close_up(-FACE_AHEAD)) == []


def test_a_face_outside_the_picture_is_not_a_focus_problem():
    shots = _close_up(0.0)
    shots[0]["characters"][0]["mark"] = [3.0, 0.0]
    assert focus_notes(shots) == []


def test_focus_notes_follow_a_walk_and_a_turn():
    shots = _close_up(0.0)
    shots[0]["characters"][0] = {"mark": [5.0, 5.0], "acting": [{"t": -1.0, "to": [0.0, 0.0], "yaw": 180}]}
    assert focus_notes(shots)  # she has walked there and turned away: her face is on the far side of the aim
    shots[0]["setups"][0]["aim"] = [0.0, FACE_AHEAD, 0.8]
    assert focus_notes(shots) == []


def test_a_camera_looking_past_someone_at_the_sky_is_left_alone():
    shots = _close_up(0.0)
    shots[0]["setups"][0]["aim"] = [0.0, 26.0, 12.0]
    assert focus_notes(shots) == []


def test_gold_snow_never_drifts_down_over_a_close_up():
    pieces = gagplan.plan_weather("gold_snow", frames=48, fps=24.0, center=(0.0, 0.0), seed=3)
    assert pieces
    for p in pieces:
        for (x, y, _), _, _ in p["track"]:
            assert not (abs(x) < 0.7 and -0.45 < y < 1.45), p["name"]


def test_a_grin_is_a_smile_and_not_a_box_of_teeth():
    alpha = np.asarray(mouth_cell("grin").convert("RGBA"))[:, :, 3] > 128
    rows = np.flatnonzero(alpha.any(axis=1))
    width = lambda r: int(alpha[r].sum())  # noqa: E731
    top, bottom = rows[len(rows) // 5], rows[-len(rows) // 5]
    assert width(bottom) < width(top) * 0.8


def test_a_wink_comes_with_a_smile():
    assert EXPRESSIONS["wink"][2] == "big_smile"


def _squash_over(hop, seconds=1.2):
    return [acting.hop_state(i / 24.0, [{"t": 0.3, "hop": hop}])[1] for i in range(int(seconds * 24))]


def test_a_small_hop_is_a_small_squash():
    assert min(_squash_over(0.05)) > 0.94  # it read as the whole body dropping by a quarter for two frames
    assert min(_squash_over(0.4)) < 0.85


def test_a_hop_has_no_step_in_it():
    for hop, most in ((0.05, 0.04), (0.12, 0.08), (0.24, 0.15)):  # it used to step by a quarter of the body in one frame, at any size
        heights = _squash_over(hop)
        assert max(abs(a - b) for a, b in zip(heights, heights[1:], strict=False)) < most


def test_a_fade_is_a_kind_the_storyboard_can_ask_for():
    out = overlays_for([{"start": 100.0, "duration": 6.0, "scene_id": "home", "fx": [{"at": 4.5, "kind": "fade", "dur": 1.5}]}], width=72, height=128)
    assert [(o["kind"], o["t0"], o["t1"]) for o in out] == [("fade", 104.5, 106.0)]
