"""Kit characters, the plan: a locked identity -> the free CC0 kit parts, colours and body plan (no Blender needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

from forge_blender_runtime.kitplan import BODIES, OUTFITS, kit_installed, plan_kit, skin_ratio, srgb_to_linear
from services.render.characters import make_identity

pytestmark = pytest.mark.unit
LIB = Path(__file__).resolve().parents[2] / "assets_library"


def ident(**kw):
    base = {"id": "x", "name": "X", "kind": "human", "description": "", "accessories": []}
    return make_identity({**base, **kw}).to_dict()


def test_gender_and_age_choose_body_hair_and_stature():
    gran = plan_kit(ident(name="Grandma Rose", age="elder", voice="female", description="a grandmother"))
    boy = plan_kit(ident(name="Sami", age="child", voice="male", description="an eight-year-old boy"))
    chef = plan_kit(ident(name="Bolt", age="adult", voice="male", build="heavy", accessories=["chef hat", "apron"]))
    assert gran.body == BODIES["female"] and gran.hair[0].name == "Hair_Buns.gltf"
    assert boy.scale < gran.scale < chef.scale and boy.head_gain > 1.2
    assert chef.torso > 1.0 and set(chef.accessories) == {"chef hat", "apron"}


def test_outfit_follows_the_description_and_hides_the_hood_unless_asked():
    peasant = plan_kit(ident(voice="female"))
    ranger = plan_kit(ident(voice="male"), "a hunter in a green cloak")
    hooded = plan_kit(ident(voice="male"), "a ranger with his hood up")
    assert peasant.outfit == OUTFITS / "Female_Peasant.gltf"
    assert ranger.outfit == OUTFITS / "Male_Ranger.gltf" and "Head_Hood" in ranger.hide
    assert "Head_Hood" not in hooded.hide


def test_beards_brows_and_unmapped_accessories():
    p = plan_kit(ident(voice="male", age="elder", accessories=["beard", "umbrella", "glasses"]))
    names = [h.name for h in p.hair]
    assert "Hair_Beard.gltf" in names and "Eyebrows_Regular.gltf" in names
    assert p.accessories == ["glasses"] and p.unmapped == ["umbrella"]
    assert "Hair_Beard.gltf" not in [h.name for h in plan_kit(ident(voice="female", accessories=["beard"])).hair]


def test_colour_maths():
    assert srgb_to_linear("#FFFFFF") == pytest.approx((1.0, 1.0, 1.0))
    assert srgb_to_linear("#000000") == pytest.approx((0.0, 0.0, 0.0))
    dark, light = skin_ratio("#5A3A29"), skin_ratio("#FDDDC3")
    assert all(d < 1 < li for d, li in zip(dark, light, strict=True))
    assert all(0.25 <= v <= 1.6 for v in skin_ratio("#000000") + skin_ratio("#FFFFFF"))


def test_the_kit_is_installed_on_this_machine_or_reports_it():
    assert isinstance(kit_installed(LIB), bool)
    assert not kit_installed(LIB / "nowhere")
