"""Shot grammar: a storyboard's framing (wide / two_shot / medium / close_up / over_shoulder, low / high angle) becomes
camera keys a film crew would recognise, the same in the render and the previs; storyboards that name no framing keep
the classic camera byte for byte; and the story review reads a board like a head of story.
"""

from __future__ import annotations

import copy
import math

import pytest

from forge_blender_runtime import framing
from forge_servers.blender.schemas import CameraSpec
from services.ir.from_storyboard import FRAMING, _camera, eye_heights, storyboard_to_ir
from services.story.craft import review
from services.story.director import EXAMPLE
from services.story.schemas import Placement, _framing, coerce_storyboard

pytestmark = pytest.mark.unit


def board(**shot_fields) -> dict:
    """Bolt (adult, left) and Pip (child, right) in one shot; *shot_fields* set its framing."""
    b = copy.deepcopy(EXAMPLE)
    b["characters"][1].update(id="pip", name="Pip", age="child", description="a small boy", voice="male")
    b["shots"] = [{"scene_id": "kitchen", "duration": 4.0, "camera": "static", "beat": "Bolt talks to Pip",
                   "characters": [{"character_id": "bolt", "position": "left", "action": "talk", "emotion": "happy"},
                                  {"character_id": "pip", "position": "right", "action": "nod", "emotion": "happy"}],
                   "dialogue": [{"character_id": "bolt", "text": "Hello there, little chef."}], **shot_fields}]
    return b


def camera_of(**shot_fields) -> tuple[dict, dict]:
    sb = coerce_storyboard(board(**shot_fields), duration=4.0)
    shot = storyboard_to_ir(sb, project_id="p").shots[0]
    marks = {a.character: tuple(a.mark) for a in shot.actors}
    return shot.camera.model_dump(mode="json", exclude_none=True), marks


def test_a_board_without_framing_keeps_the_classic_camera():
    cam, _ = camera_of()
    rig, keys = _camera("static", "set.center", 4.0)
    assert cam == {"lens_mm": 35.0, "rig": rig, "keys": keys}  # no "frame": the render-cache keys do not move


def test_close_up_frames_one_face_at_its_own_eye_level():
    cam, marks = camera_of(shot="close_up", subject="pip")
    heights = eye_heights(coerce_storyboard(board(), duration=4.0))
    assert cam["lens_mm"] == FRAMING["close_up"][0] and cam["frame"] == ["pip"]
    (k0, k1) = cam["keys"]
    assert k0["look_at"] == "pip.head" and k0["pos"] == k1["pos"]
    x, y, z = k0["pos"]
    assert x == pytest.approx(marks["pip"][0]) and z == pytest.approx(heights["pip"])  # a child's eye level
    assert heights["pip"] < heights["bolt"] - 0.3
    assert math.hypot(x - marks["pip"][0], y - marks["pip"][1]) == pytest.approx(FRAMING["close_up"][1] * heights["pip"], abs=0.01)


def test_medium_is_further_than_a_close_up_and_aims_at_the_chest():
    close, marks = camera_of(shot="close_up", subject="bolt")
    medium, _ = camera_of(shot="medium", subject="bolt")
    d = lambda c: math.dist(c["keys"][0]["pos"][:2], marks["bolt"][:2])  # noqa: E731
    assert d(medium) > d(close) and medium["keys"][0]["look_at"] == "bolt.body"


def test_over_the_shoulder_sits_behind_the_listener_on_the_camera_side():
    cam, marks = camera_of(shot="over_shoulder", subject="bolt")
    x, y, _ = cam["keys"][0]["pos"]
    bx, px = marks["bolt"][0], marks["pip"][0]
    assert cam["frame"] == ["bolt"] and cam["keys"][0]["look_at"] == "bolt.head"
    assert (x - px) * (bx - px) < 0  # behind Pip, looking past him at Bolt
    assert y < marks["pip"][1]  # on the audience's side: the 180-degree line holds


def test_wide_and_two_shot_frame_everyone():
    wide, _ = camera_of(shot="wide")
    two, _ = camera_of(shot="two_shot")
    assert "frame" not in wide and "frame" not in two
    assert wide["keys"][0]["look_at"] == two["keys"][0]["look_at"] == "set.center"
    assert abs(wide["keys"][0]["pos"][1]) > abs(two["keys"][0]["pos"][1])


def test_angles_raise_or_lower_the_lens():
    eye, _ = camera_of(shot="close_up", subject="bolt")
    low, _ = camera_of(shot="close_up", subject="bolt", angle="low")
    high, _ = camera_of(shot="close_up", subject="bolt", angle="high")
    z = lambda c: c["keys"][0]["pos"][2]  # noqa: E731
    assert z(low) < z(eye) < z(high)


def test_moves_scale_with_the_framing():
    push, marks = camera_of(shot="close_up", subject="bolt", camera="push_in")
    k0, k1 = push["keys"]
    d0, d1 = (math.dist(k["pos"][:2], marks["bolt"][:2]) for k in (k0, k1))
    assert push["rig"] == "dolly" and d1 < d0 < 3.5 and d0 - d1 < 1.2  # a creep on a face, not a 2.5 m dolly
    pan, _ = camera_of(shot="medium", subject="bolt", camera="pan_right")
    assert pan["keys"][1]["pos"][0] > pan["keys"][0]["pos"][0]


def test_fit_only_the_framed_characters():
    marks = {"a": (0.0, 0.0, 0.0), "b": (6.0, 0.0, 0.0), "a~start": (0.5, 0.0, 0.0)}
    assert framing.framed(marks, ["a"]) == {"a": (0.0, 0.0, 0.0), "a~start": (0.5, 0.0, 0.0)}
    assert framing.framed(marks, None) == marks and framing.framed(marks, ["nobody"]) == marks
    key = [{"t": 0, "pos": (0.0, -1.7, 1.46), "look_at": "a.head"}]
    still = {n: m for n, m in marks.items() if n != "a~start"}  # a close-up of someone standing still
    close = framing.fit_marks(key, framing.framed(still, ["a"]), 50.0, 1280, 720)
    everyone = framing.fit_marks(key, still, 50.0, 1280, 720)
    assert close[0]["pos"] == key[0]["pos"]  # the close-up stays close ...
    assert abs(everyone[0]["pos"][1]) > 5  # ... where fitting both would have pulled back to a wide


def test_the_render_schema_accepts_the_frame():
    cam, _ = camera_of(shot="close_up", subject="bolt")
    assert CameraSpec.model_validate(cam).frame == ["bolt"]


@pytest.mark.parametrize(("said", "size"), [("closeup", "close_up"), ("Close-Up", "close_up"), ("OTS", "over_shoulder"),
                                            ("over the shoulder", "over_shoulder"), ("establishing shot", "wide"),
                                            ("medium shot", "medium"), ("two shot", "two_shot"), ("dutch", "")])
def test_framing_words_from_any_model_are_understood(said, size):
    two = [Placement(character_id="a"), Placement(character_id="b")]
    assert _framing({"shot": said, "subject": "b"}, two)["shot"] == size


def test_framing_is_repaired_to_what_the_shot_can_show():
    one = [Placement(character_id="a")]
    two = [Placement(character_id="a"), Placement(character_id="b")]
    assert _framing({"shot": "over_shoulder", "subject": "a"}, one) == {"shot": "close_up", "subject": "a", "angle": ""}
    assert _framing({"shot": "two_shot"}, one) == {"shot": "medium", "subject": "a", "angle": ""}
    assert _framing({"shot": "close_up", "subject": "zed", "dialogue": [{"character_id": "b"}]}, two)["subject"] == "b"
    assert _framing({"shot": "wide", "subject": "a", "angle": "eye"}, two) == {"shot": "wide", "subject": "", "angle": ""}


# ── the story review ──


def notes_for(raw: dict, duration: float = 24.0) -> list[str]:
    return review(raw, coerce_storyboard(raw, duration=duration, require_dialogue=True), duration=duration)


def test_the_rendered_example_needs_no_notes():
    assert notes_for(EXAMPLE) == []


def test_a_hand_over_to_someone_absent_is_caught():
    raw = copy.deepcopy(EXAMPLE)
    raw["shots"][4]["characters"] = [raw["shots"][4]["characters"][0]]  # Bolt is no longer in the shot
    assert any("not in that shot" in n and "gives the bread" in n for n in notes_for(raw))


def test_a_close_up_of_someone_absent_is_caught():
    raw = copy.deepcopy(EXAMPLE)
    raw["shots"][3]["subject"] = "bolt"
    assert any("close up is about Chef Bolt" in n for n in notes_for(raw))


def test_wordy_films_and_long_lines_are_caught():
    raw = copy.deepcopy(EXAMPLE)
    long = "I really cannot believe that you of all people would come here today and say that"
    for sh in raw["shots"]:
        sh["dialogue"] = [{"character_id": sh["characters"][0]["character_id"], "text": long}]
    notes = notes_for(raw)
    assert any("keep lines under 14" in n for n in notes) and any("Too much talk" in n for n in notes)


def test_a_run_of_wides_is_caught():
    """E7's ending held the same wide for four shots (audit, 2026-11-24)."""
    raw = copy.deepcopy(EXAMPLE)
    for sh in raw["shots"]:
        sh.pop("setups", None)
    raw["shots"][0]["shot"] = "wide"
    for i in (1, 2, 3):
        raw["shots"][i]["shot"] = "wide"
    if len(raw["shots"]) > 4:
        raw["shots"][4]["shot"] = "close_up"
    notes = notes_for(raw)
    assert any("wides in a row" in n for n in notes), notes


def test_opening_close_and_repeated_framing_are_caught():
    raw = copy.deepcopy(EXAMPLE)
    raw["shots"][0].update(shot="close_up", subject="rose")
    raw["shots"][3].update(shot="close_up", subject="bolt")  # shots 3 and 4: Bolt's close-up twice
    raw["shots"][3]["characters"] = [dict(raw["shots"][2]["characters"][0])]
    notes = notes_for(raw)
    assert any("opens close" in n for n in notes) and any("Shots 3 and 4 repeat" in n for n in notes)


def test_the_review_reads_the_directors_set_ups_at_each_cut():
    """Regression (Shh! Hiccups!): the review read only shot labels, so a close-up inside a shot's set-ups did not count
    and two "two_shot" labels in a row read as a jump cut although the first shot's set-ups end on a wide."""
    raw = copy.deepcopy(EXAMPLE)
    for sh in raw["shots"]:
        if sh["shot"] == "close_up":
            sh.update(shot="two_shot", subject="")
    assert any("no close-up" in n for n in notes_for(raw))
    raw["shots"][1]["setups"] = [{"at": 0, "size": "two_shot", "move": "drift"},
                                 {"at": 1.5, "size": "close_up", "move": "push", "subject": "bolt"},
                                 {"at": 3.0, "size": "wide", "move": "drift"}]
    notes = notes_for(raw)
    assert not any("no close-up" in n or "repeat" in n for n in notes), notes
    raw["shots"][2]["setups"] = [{"at": 0, "size": "wide", "move": "drift"}]  # the cut 2 -> 3 is wide to wide: allowed
    raw["shots"][1]["setups"][-1] = {"at": 3.0, "size": "medium", "move": "push", "subject": "bolt"}
    raw["shots"][2]["setups"] = [{"at": 0, "size": "medium", "move": "hold", "subject": "bolt"}]
    assert any("Shots 2 and 3 repeat the same medium of Chef Bolt" in n for n in notes_for(raw))
