"""Continuity across cuts: nobody jumps, nobody swaps sides."""

from __future__ import annotations

import pytest

from services.story import continuity as cont

pytestmark = pytest.mark.unit

FRONT = {"pos": [0.0, -4.0, 1.0], "look_at": "at:0.0,0.0,1.0"}   # looking +y: screen right is +x
BEHIND = {"pos": [0.0, 4.0, 1.0], "look_at": "at:0.0,0.0,1.0"}   # the other side of the line: screen right is -x


def shot(sid, scene, start, end, cam_first=FRONT, cam_last=FRONT):
    return {"id": sid, "scene": scene, "start": start, "end": end, "cam_first": cam_first, "cam_last": cam_last}


def test_a_character_who_ends_where_the_next_shot_starts_is_continuous():
    a = shot("s1", "home", {"mimi": (0, 0, 0)}, {"mimi": (1.0, 0, 0)})
    b = shot("s2", "home", {"mimi": (1.1, 0.1, 0)}, {"mimi": (1.1, 0.1, 0)})
    assert cont.check([a, b]) == []


def test_a_jump_across_a_cut_is_named():
    a = shot("s1", "home", {"mimi": (0, 0, 0)}, {"mimi": (0, 0, 0)})
    b = shot("s2", "home", {"mimi": (1.5, 0, 0)}, {"mimi": (1.5, 0, 0)})
    notes = cont.check([a, b])
    assert len(notes) == 1 and "mimi jumps 1.50 m" in notes[0]


def test_crossing_the_line_swaps_sides_and_is_named_but_a_new_scene_is_free():
    two = {"mimi": (-0.6, 0, 0), "biscuit": (0.6, 0, 0)}
    assert cont.screen_order(FRONT, two) == ["mimi", "biscuit"] and cont.screen_order(BEHIND, two) == ["biscuit", "mimi"]
    notes = cont.check([shot("s1", "home", two, two), shot("s2", "home", two, two, cam_first=BEHIND)])
    assert len(notes) == 1 and "swap sides" in notes[0]
    assert cont.check([shot("s1", "home", two, two), shot("s2", "park", two, two, cam_first=BEHIND)]) == []
