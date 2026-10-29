"""The previs mannequin sits on the real skeleton and follows its motion."""

from __future__ import annotations

import pytest

from forge_blender_runtime import kinematics as k
from services.previs import rigparts

pytestmark = pytest.mark.unit


def test_every_part_rides_a_real_bone_and_has_a_known_colour_role():
    assert {p.bone for p in rigparts.PARTS} <= set(k.ORDER)
    assert {p.role for p in rigparts.PARTS} <= set(rigparts.ROLES)
    assert len({p.name for p in rigparts.PARTS}) == len(rigparts.PARTS) == 16


def test_limb_capsules_are_centred_on_their_bone_and_a_little_longer_than_it():
    for p in rigparts.PARTS:
        if p.shape != "capsule":
            continue
        head, tail = k.REST_HEAD[p.bone], k.REST_TAIL[p.bone]
        assert p.center == pytest.approx(k.scale(k.add(head, tail), 0.5), abs=1e-9)
        assert p.size[1] > k.norm(k.sub(tail, head))  # overlaps at the joints: no gaps when it bends


def test_the_shoe_box_is_the_foot_locks_contact_geometry():
    for s in "LR":
        shoe = next(p for p in rigparts.PARTS if p.name == f"foot.{s}")
        toe = k.CONTACT_POINTS[f"foot.{s}"]["toe"]
        heel = k.CONTACT_POINTS[f"foot.{s}"]["heel"]
        length = shoe.size[2]  # Godot z = our y
        assert shoe.center[1] + length / 2 == pytest.approx(heel[1], abs=1e-9)
        assert shoe.center[1] - length / 2 == pytest.approx(toe[1], abs=1e-9)
        assert shoe.center[2] - shoe.size[1] / 2 == pytest.approx(0.0, abs=1e-9)  # its sole is on the floor


def test_the_nose_is_in_front_and_the_figure_is_the_right_height():
    nose = next(p for p in rigparts.PARTS if p.name == "nose")
    assert nose.center[1] < -0.2  # our characters face -Y
    top = max(p.center[2] + (p.size[0] if p.shape == "sphere" else 0) for p in rigparts.PARTS)
    assert top == pytest.approx(1.55, abs=0.05)  # rig.HEIGHT = 1.56


def test_descriptor_scales_sizes_and_stays_json_ready():
    import json

    d = rigparts.descriptor(1.12)
    assert json.loads(json.dumps(d)) == d
    head = next(x for x in d if x["name"] == "head")
    assert head["size"] == [0.28]
