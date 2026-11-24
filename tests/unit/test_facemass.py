"""Faces with mass under the painted face (forge_blender_runtime/facemass.py): the jaw drops as the mouth opens, the cheeks rise
into a smile, and the head squashes into a take and stretches on its accent."""

from __future__ import annotations

import pytest

from forge_blender_runtime import facemass

pytestmark = pytest.mark.unit
HEAD = {"rx": 0.25, "ry": 0.23, "rz": 0.26, "z": 1.3}


def test_the_jaw_moves_the_chin_down_and_leaves_the_crown_and_the_back_alone():
    chin = facemass.offsets((0.0, -0.18, 1.3 - 0.2), HEAD)["jaw"]
    crown = facemass.offsets((0.0, -0.05, 1.3 + 0.25), HEAD)["jaw"]
    back = facemass.offsets((0.0, 0.22, 1.3 - 0.2), HEAD)["jaw"]
    assert chin[2] < -0.02  # a few centimetres at a wide-open mouth
    assert crown == pytest.approx((0.0, 0.0, 0.0), abs=1e-6)
    assert back == pytest.approx((0.0, 0.0, 0.0), abs=1e-6)


def test_the_cheeks_rise_and_push_out_on_both_sides_alike():
    left = facemass.offsets((0.14, -0.17, 1.3 - 0.03), HEAD)["cheeks"]
    right = facemass.offsets((-0.14, -0.17, 1.3 - 0.03), HEAD)["cheeks"]
    assert left[0] > 0.004 and left[2] > 0.004
    assert right[0] == pytest.approx(-left[0]) and right[2] == pytest.approx(left[2])
    nose = facemass.offsets((0.0, -0.23, 1.3), HEAD)["cheeks"]
    assert abs(nose[0]) < 1e-6


def test_speech_opens_the_jaw_a_frame_early_and_a_smile_lifts_the_cheeks_slowly():
    cells = [{"mouth": "v_a", "eyes": "open"}] * 6 + [{"mouth": "v_d", "eyes": "open"}] * 6 + \
            [{"mouth": "big_smile", "eyes": "happy"}] * 12
    out = facemass.track(cells, fps=24.0)
    assert out[5][0] > 0.3  # the jaw starts opening the frame before the wide mouth appears
    assert max(v[0] for v in out[6:12]) > 0.85
    assert out[13][1] < out[23][1]  # the cheeks keep rising
    assert out[23][1] > 0.9


def test_a_takes_head_squashes_into_the_wind_up_and_stretches_on_the_accent():
    beats = [{"t": 1.0, "pose": "shock"}]
    assert facemass.head_take(0.98, beats) < 0.93
    assert max(facemass.head_take(1.0 + i / 200, beats) for i in range(20)) > 1.1
    assert facemass.head_take(2.0, beats) == pytest.approx(1.0)
    assert facemass.head_take(1.0, [{"t": 1.0, "pose": "cheer"}]) == 1.0
