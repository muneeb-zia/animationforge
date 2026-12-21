"""3D eyes and brows (forge_blender_runtime/rigface.py): they follow every cell the painted face uses, and ease."""

from __future__ import annotations

import pytest

from forge_blender_runtime import rigface, toonface

pytestmark = pytest.mark.unit
FPS = 24.0


def test_every_painted_eye_and_brow_cell_has_a_3d_pose_or_stays_a_drawing() -> None:
    for cell in toonface.EYES:
        assert cell in rigface.EYES or cell in rigface.PAINTED_EYES, cell
    for cell in toonface.BROWS:
        assert cell == "none" or cell in rigface.BROWS, cell


def test_a_blink_from_the_face_track_shuts_the_lids_and_opens_them_again() -> None:
    face = toonface.frames_track(24, FPS, emotion="neutral", beats=[], lines=[], blinks=[0.25], eye_angles=[])
    lids = [f["eyes"]["L"]["up"] for f in rigface.track(face, FPS)]
    assert max(lids[6:11]) > 0.85            # shut while the face track says closed
    assert lids[0] < 0.1 and lids[-1] < 0.1  # open before and after


def test_a_wink_shuts_one_eye_only() -> None:
    eyes = rigface.eye_targets("wink")
    assert eyes["L"]["up"] == 1.0 and eyes["R"]["up"] < 0.2


def test_a_change_of_expression_eases_over_several_frames_instead_of_snapping() -> None:
    face = [{"eyes": "open", "brows": "neutral"}] * 4 + [{"eyes": "angry", "brows": "angry"}] * 10
    out = rigface.track(face, FPS)
    tilts = [f["eyes"]["L"]["tilt"] for f in out[3:]]
    raises = [f["brows"]["L"]["raise"] for f in out[3:]]
    assert all(b < a for a, b in zip(tilts, tilts[1:6], strict=False))  # moving down, frame by frame
    assert tilts[1] > -20.0 * 0.8                                       # not there in one frame
    assert tilts[-1] == pytest.approx(-20.0, abs=1.0)                   # and it arrives
    assert raises[1] > raises[-1] and raises[-1] == pytest.approx(-0.14, abs=0.01)


def test_a_drawn_eye_hides_the_3d_eyes_and_coming_back_is_a_cut() -> None:
    face = [{"eyes": "heart", "brows": "soft"}, {"eyes": "heart", "brows": "soft"}, {"eyes": "wide", "brows": "high"}]
    out = rigface.track(face, FPS)
    assert out[0]["painted"] and out[0]["eyes"] is None and out[0]["brows"] is not None
    assert not out[2]["painted"] and out[2]["eyes"]["L"]["size"] == pytest.approx(1.14)  # snaps to the new eye


def test_lids_shut_at_zero_cover_as_much_as_asked_and_tuck_away_when_open() -> None:
    import math

    assert rigface.lid_angle(1.0, upper=True) == 0.0 and rigface.lid_angle(1.0, upper=False) == 0.0
    assert rigface.lid_angle(0.0, upper=True) == -(90.0 + rigface.OPEN_EXTRA)
    assert rigface.lid_angle(0.0, upper=False) == 90.0 + rigface.OPEN_EXTRA
    for closure in (0.25, 0.5, 0.75):  # the lid's front edge stands at height 1 - closure of its half of the eye
        edge = math.sin(math.radians(-rigface.lid_angle(closure, upper=True)))
        assert edge == pytest.approx(1.0 - closure, abs=0.01)


def test_a_look_rolls_the_iris_the_right_way_and_as_far_as_asked() -> None:
    import math

    turn_x, turn_z = rigface.look_angles(0.42, 0.0)  # to the picture's right: a turn about Z
    assert turn_x == 0.0 and math.sin(math.radians(turn_z)) == pytest.approx(0.42 * rigface.LOOK_REACH)
    turn_x, turn_z = rigface.look_angles(0.0, 0.38)  # up: the front (-y) turns towards +z, a negative turn about X
    assert turn_z == 0.0 and turn_x < 0.0


def test_a_bigger_or_smaller_iris_stays_on_the_ball_so_the_lids_still_cover_it() -> None:
    import math

    radius = 1.006
    for co in ((0.5, -math.sqrt(radius**2 - 0.5**2), 0.0), (0.2, -math.sqrt(radius**2 - 0.2**2 - 0.6**2), 0.6)):
        for scale in (rigface.PUPIL_SMALL, rigface.PUPIL_BIG):
            x, y, z = rigface.resize_on_ball(co, scale)
            assert math.sqrt(x * x + y * y + z * z) == pytest.approx(radius, rel=1e-6)
            assert y < 0.0
    assert rigface.pupil_keys(1.0) == (0.0, 0.0)
    assert rigface.pupil_keys(rigface.PUPIL_SMALL) == (1.0, 0.0) and rigface.pupil_keys(rigface.PUPIL_BIG) == (0.0, 1.0)
