"""Collision / overlap report (architecture §15 Phase 5): characters walking through props or through each other."""

from __future__ import annotations

import pytest

from services.previs import collisions as c

pytestmark = pytest.mark.unit
DT = 1 / 24


def line(x0, y0, x1, y1, n=48):
    """A character walking in a straight line over n samples."""
    return [(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * i / (n - 1)) for i in range(n)]


def box(name, x0, y0, x1, y1, z0=0.0, z1=1.0):
    return {"name": name, "min": [x0, y0, z0], "max": [x1, y1, z1]}


def test_a_character_walking_through_a_prop_is_caught_with_its_time_window_and_depth():
    found = c.analyze_shot({"pip": line(-2, 0, 2, 0)}, DT, [box("crate", -0.4, -0.4, 0.4, 0.4)], shot="s1")
    assert [(o.kind, o.a, o.b) for o in found] == [("character-prop", "pip", "crate")]
    o = found[0]
    assert 0.5 < o.t0 < 1.0 and 1.0 < o.t1 < 1.5  # while x is within the box widened by the body (about +-0.65)
    assert o.depth == pytest.approx(0.7, abs=0.06)  # up to its centre inside a 0.8 m crate with a 0.3 m body


def test_walking_past_a_prop_with_room_to_spare_is_clean():
    assert c.analyze_shot({"pip": line(-2, 0, 2, 0)}, DT, [box("table", -0.4, 0.5, 0.4, 1.3)], shot="s") == []


def test_a_grazing_touch_below_the_depth_threshold_is_not_reported():
    # body radius 0.30, the box edge 0.27 m from the path: 3 cm of contact, within tolerance
    assert c.analyze_shot({"pip": line(-2, 0, 2, 0)}, DT, [box("t", -0.4, 0.27, 0.4, 1.0)], shot="s") == []


def test_props_the_body_passes_under_or_over_do_not_block():
    ceiling_light = box("light", -1, -1, 1, 1, z0=2.4, z1=2.6)
    rug = box("rug", -1, -1, 1, 1, z0=0.0, z1=0.04)
    assert c.analyze_shot({"pip": line(-2, 0, 2, 0)}, DT, [ceiling_light, rug], shot="s") == []


def test_two_characters_walking_through_each_other_are_caught_and_two_standing_apart_are_not():
    found = c.analyze_shot({"a": line(-2, 0, 0, 0), "b": line(2, 0, 0, 0)}, DT, [], shot="s")
    assert [(o.kind, o.a, o.b) for o in found] == [("character-character", "a", "b")]
    assert found[0].depth > 0.3
    assert c.analyze_shot({"a": [(-0.75, 0)] * 24, "b": [(0.75, 0)] * 24}, DT, [], shot="s") == []
    assert c.analyze_shot({"a": [(-0.3, 0)] * 24, "b": [(0.3, 0)] * 24}, DT, [], shot="s") == []  # shoulder to shoulder


def test_the_regression_a_walk_in_through_a_co_star_is_what_this_check_exists_for():
    """Phase 4 shipped a centre-marked character entering from the right, straight through the character there."""
    walker = line(4.9, 0, 0, 0)  # enters from the right of frame, mark at the origin
    standing = [(1.5, 0)] * len(walker)
    found = c.analyze_shot({"pip": walker, "juno": standing}, DT, [], shot="s")
    assert found and found[0].depth > 0.3
    from_left = line(-4.9, 0, 0, 0)  # the planner's fix: enter from the free side
    assert c.analyze_shot({"pip": from_left, "juno": standing}, DT, [], shot="s") == []


def test_overlaps_with_short_gaps_are_one_event_and_long_gaps_are_two():
    path = line(-2, 0, 2, 0, n=96) + line(2, 0, -2, 0, n=96)  # through the crate, away, and back through it
    crate = [box("crate", -0.4, -0.4, 0.4, 0.4)]
    assert len(c.analyze_shot({"pip": path}, DT, crate, shot="s")) == 2
    wobble = [(0.0, 0.0)] * 10 + [(1.2, 0.0)] * 3 + [(0.0, 0.0)] * 10  # steps out for 0.12 s and back
    assert len(c.analyze_shot({"pip": wobble}, DT, crate, shot="s")) == 1


def test_the_report_carries_film_time_and_a_caption_for_the_animatic():
    found = c.analyze_shot({"pip": line(-2, 0, 2, 0)}, DT, [box("crate", -0.4, -0.4, 0.4, 0.4)], shot="s4", start=10.0)
    o = found[0]
    assert o.t0 > 10.5 and o.shot == "s4"
    row = o.as_dict()
    assert row["text"] == "pip walks through crate" and row["kind"] == "character-prop"
    both = c.analyze_shot({"a": line(-2, 0, 0, 0), "b": line(2, 0, 0, 0)}, DT, [], shot="s")
    assert both[0].as_dict()["text"] == "a and b overlap"


def test_a_character_starting_inside_a_prop_is_caught_at_depth_and_unequal_track_lengths_are_rejected():
    inside = c.analyze_shot({"pip": [(0.0, 0.0)] * 12}, DT, [box("crate", -0.4, -0.4, 0.4, 0.4)], shot="s")
    assert inside and inside[0].depth > 0.6
    with pytest.raises(ValueError, match="same length"):
        c.analyze_shot({"a": [(0, 0)] * 3, "b": [(0, 0)] * 4}, DT, [], shot="s")
