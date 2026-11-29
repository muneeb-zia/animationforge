"""Outdoor light by day: the sun is the key, so the cast has a shadow; rooms and nights keep their own balance."""

from __future__ import annotations

import pytest

from forge_blender_runtime import outdoorlight as ol

pytestmark = pytest.mark.unit
PARK = {"key": 0.85, "fill": 0.5, "rim": 1.9, "sun": 1.3, "key_color": "#FFE0B0"}  # config/sets/playground.json


def test_by_day_outdoors_the_sun_outshines_the_lamps_and_the_set_mood_rides_on_top() -> None:
    m = ol.balance("day", False, "vinyl_toy", PARK)
    assert m["sun"] == pytest.approx(1.3 * 3.4) and m["key"] == pytest.approx(0.85 * 0.18)
    assert m["rim"] == pytest.approx(1.9 * 0.55) and m["fill"] == pytest.approx(0.5 * 0.6)
    assert m["sky"] == pytest.approx(0.5) and m["key_color"] == "#FFE0B0"
    assert m["sun_elevation"] == 38.0  # a mid-afternoon sun: shadows long enough for the low camera to see
    # the sun gains ~19x on the area key: that is what makes the shadow show
    assert (m["sun"] / m["key"]) / (PARK["sun"] / PARK["key"]) > 10
    assert PARK == {"key": 0.85, "fill": 0.5, "rim": 1.9, "sun": 1.3, "key_color": "#FFE0B0"}  # the set is not changed


def test_a_set_can_still_place_its_own_sun_and_morning_and_evening_keep_their_low_suns() -> None:
    assert ol.balance("day", False, "vinyl_toy", {"sun_elevation": 60})["sun_elevation"] == 60
    for tod in ("morning", "evening"):
        m = ol.balance(tod, False, "vinyl_toy", None)
        assert "sun_elevation" not in m and m["sun"] == pytest.approx(3.4)


@pytest.mark.parametrize(("tod", "interior", "style"), [("night", False, "vinyl_toy"), ("day", True, "vinyl_toy"),
                                                         ("day", False, "pixar_like")])
def test_rooms_nights_and_other_styles_are_lit_as_before(tod: str, interior: bool, style: str) -> None:
    assert ol.balance(tod, interior, style, PARK) == PARK
    assert ol.balance(tod, interior, style, None) == {}
