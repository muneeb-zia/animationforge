"""Room light: which layers are on, where each window's light is aimed, and set colours no brighter than paint."""

from __future__ import annotations

import math

import pytest

from forge_blender_runtime import roomlight as rl
from forge_blender_runtime.colors import PAINT_MAX, paint


def test_the_default_room_light_is_window_and_lamp_and_bounce_is_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORGE_ROOMLIGHT", raising=False)
    assert rl.layers() == {"window", "practical"}  # bounce changed the living room by nothing, at 32 s a shot
    monkeypatch.setenv("FORGE_ROOMLIGHT", "window, bounce, sunbeam")
    assert rl.layers() == {"window", "bounce"}  # an unknown layer is ignored
    monkeypatch.setenv("FORGE_ROOMLIGHT", "none")
    assert rl.layers() == set()  # the old look, for A/B


def test_each_window_lights_the_middle_of_the_stage_not_the_floor_in_front_of_the_camera() -> None:
    wall = 2.46 - rl.WINDOW_IN
    for z in (1.55, 1.75, 3.7, 3.75):  # the low and the high windows of the series' rooms
        tilt = rl.window_tilt(wall, z)
        lands = wall - z / math.tan(math.radians(tilt))
        assert rl.WINDOW_TILT[0] <= tilt <= rl.WINDOW_TILT[1]
        assert abs(lands - rl.WINDOW_AIM_Y) < 0.05, (z, tilt, lands)
    # a fixed 35 degrees sent a 3.7 m window's light to y = -3.8, in front of the camera
    assert 3.7 / math.tan(math.radians(35)) > wall + 3.0
    assert rl.window_tilt(0.0, 3.0) == rl.WINDOW_TILT[1]  # straight above the aim: as steep as allowed, never vertical


def test_no_set_colour_is_brighter_than_white_paint_and_its_hue_is_kept() -> None:
    assert paint("#FFFFFF") == f"#{PAINT_MAX:02X}{PAINT_MAX:02X}{PAINT_MAX:02X}"
    r, g, b = (int(paint("#FFE3B8").lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    assert r == PAINT_MAX and abs(g / r - 0xE3 / 0xFF) < 0.01 and abs(b / r - 0xB8 / 0xFF) < 0.01
    assert paint("#D98F4E") == "#D98F4E"  # darker colours are untouched
    assert paint("not a colour") == "not a colour"
