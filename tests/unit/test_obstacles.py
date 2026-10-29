"""Director-placed props (IR ``Prop`` with a transform) become obstacles: rendered by Blender, checked by the previs."""

from __future__ import annotations

import pytest

from forge_servers.blender.schemas import EnvironmentSpec, Obstacle, ShotSpec
from services.ir.compile3d import build_ir, shot_spec
from services.ir.models import Prop, Transform
from tests.fixtures.story3d import demo_storyboard, identities, timeline

pytestmark = pytest.mark.unit


def spec_with(props):
    sb = demo_storyboard()
    tl = timeline(sb)
    ir = build_ir(sb.model_dump(), tl, project_id="demo", brief={"format": "16:9", "style": "pixar"})
    env = next(e for e in ir.environments if e.id == ir.shots[0].environment)
    env.props.extend(props)
    return shot_spec(ir, 0, tl, identities(sb))


def test_a_prop_with_a_position_becomes_an_obstacle_and_a_plain_tag_stays_a_feature_prop():
    s = spec_with([Prop(tag="Wooden Crate!", transform=Transform(loc=(2.6, 0.0, 0.0), scale=1.5)),
                   Prop(tag="plant")])
    env = s["environment"]
    assert env["obstacles"] == [{"name": "wooden_crate", "loc": [2.6, 0.0, 0.0], "size": [1.2, 1.2, 1.5]}]
    assert "plant" in env["props"] and "Wooden Crate!" not in env["props"]  # not also placed by the slot rules


def test_shots_without_placed_props_keep_the_exact_spec_they_had_before_phase_5():
    s = spec_with([])
    assert "obstacles" not in s["environment"]  # render cache keys of existing projects do not change


def test_the_render_schema_accepts_obstacles_and_omits_them_when_empty():
    s = spec_with([Prop(tag="crate", transform=Transform(loc=(1.0, 2.0, 0.0)))])
    out = ShotSpec.model_validate(s).runtime()
    assert out["environment"]["obstacles"][0]["name"] == "crate"
    s2 = spec_with([])
    assert "obstacles" not in ShotSpec.model_validate(s2).runtime()["environment"]


@pytest.mark.parametrize("bad", [
    {"name": "x", "loc": [99, 0, 0], "size": [1, 1, 1]},
    {"name": "x", "loc": [0, 0, 0], "size": [0, 1, 1]},
    {"name": "x", "loc": [0, 0, 0], "size": [1, 1, 50]},
    {"name": "Not A Slug", "loc": [0, 0, 0], "size": [1, 1, 1]},
])
def test_obstacles_are_bounded(bad):
    with pytest.raises(ValueError):
        Obstacle.model_validate(bad)


def test_at_most_eight_obstacles_per_set():
    ok = {"name": "x", "loc": [0, 0, 0], "size": [1, 1, 1]}
    EnvironmentSpec.model_validate({"obstacles": [ok] * 8})
    with pytest.raises(ValueError):
        EnvironmentSpec.model_validate({"obstacles": [ok] * 9})
