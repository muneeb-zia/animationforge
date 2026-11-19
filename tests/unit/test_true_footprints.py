"""True footprints and body sizes in the walk-through check (forge_blender_runtime/footprint.py, services/previs/collisions.py),
and the episode line's walk-through gate (services/orchestrator/episode_steps.preview_episode)."""

from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path

import pytest

from core.errors import ValidationError
from forge_blender_runtime.footprint import bands_of, hull_2d
from services.previs.collisions import BODY_HEIGHT, BODY_RADIUS, analyze_shot, body_size

pytestmark = pytest.mark.unit


def box_tris(x0, y0, z0, x1, y1, z1):
    """The 12 triangles of an axis-aligned box."""
    c = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    return [t for a, b, cc, d in faces for t in ((c[a], c[b], c[cc]), (c[a], c[cc], c[d]))]


def lamp(base: bool = True):
    """A standing lamp: a 0.3 m base plate, a 0.06 m pole to 1.6 m, a 0.6 m shade from 1.3 to 1.6 m, centred on (0, 0)."""
    plate = box_tris(-0.15, -0.15, 0.0, 0.15, 0.15, 0.04) if base else []
    return plate + box_tris(-0.03, -0.03, 0.0, 0.03, 0.03, 1.6) + box_tris(-0.3, -0.3, 1.3, 0.3, 0.3, 1.6)


def layout(tris, name="lamp"):
    xs, ys, zs = zip(*[p for t in tris for p in t], strict=True)
    return {"name": name, "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)], "bands": bands_of(tris)}


def test_a_lamp_is_a_pole_low_down_and_a_shade_up_high():
    bands = {tuple(b["z"]): b["hull"] for b in bands_of(lamp())}
    widths = {z: round(max(p[0] for p in h) - min(p[0] for p in h), 2) for z, h in bands.items()}
    assert widths[(0.0, 0.2)] == 0.3                                  # the base plate (and the pole's foot)
    assert {widths[(z, round(z + 0.2, 2))] for z in (0.2, 0.4, 0.6, 0.8, 1.0)} == {0.06}  # only the pole
    assert widths[(1.2, 1.4)] == 0.6 and widths[(1.4, 1.6)] == 0.6   # the shade
    assert max(z[1] for z in bands) == 1.6                           # nothing above the lamp


def test_hull_is_the_convex_outline():
    assert hull_2d([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)]) == [(0, 0), (1, 0), (1, 1), (0, 1)]
    assert hull_2d([(0, 0), (1, 1)]) == [(0, 0), (1, 1)]


def test_bodies_are_their_own_size():
    child, adult = body_size(0.739), body_size(1.12)
    assert adult == pytest.approx((BODY_RADIUS, 1.792), abs=0.01)
    assert child[0] == pytest.approx(0.198, abs=0.01) and child[1] == pytest.approx(1.18, abs=0.01)


def still(x, y, n=24):
    return [(x, y)] * n


def test_a_child_behind_the_pole_is_clear_where_the_box_said_she_walked_through():
    tris = lamp()
    true = layout(tris)
    boxed = {k: v for k, v in true.items() if k != "bands"}
    track = {"mimi": still(0.0, 0.32)}  # 0.32 m behind the pole: inside the shade's box, under the shade
    child = {"mimi": body_size(0.739)}
    assert analyze_shot(track, 1 / 24, [boxed], shot="s01", sizes=child)        # the old box: a walk-through
    assert not analyze_shot(track, 1 / 24, [true], shot="s01", sizes=child)     # the true footprint: clear
    tall = {"mimi": (BODY_RADIUS, BODY_HEIGHT)}
    assert analyze_shot(track, 1 / 24, [true], shot="s01", sizes=tall)          # an adult's head is in the shade


def test_a_body_through_the_pole_is_still_found():
    found = analyze_shot({"mimi": still(0.05, 0.0)}, 1 / 24, [layout(lamp(base=False))], shot="s02", sizes={"mimi": body_size(0.739)})
    assert [(o.kind, o.a, o.b) for o in found] == [("character-prop", "mimi", "lamp")]
    assert found[0].depth == pytest.approx(body_size(0.739)[0] + 0.03 - 0.05, abs=0.02)   # the pole only: she is under the shade


def test_two_small_bodies_need_to_come_closer_to_overlap_than_two_adults():
    tracks = {"mimi": still(0.0, 0.0), "biscuit": still(0.4, 0.0)}
    assert analyze_shot(tracks, 1 / 24, [], shot="s03")                                         # two adults: 0.2 m deep
    small = {"mimi": body_size(0.739), "biscuit": body_size(0.59)}
    assert not analyze_shot(tracks, 1 / 24, [], shot="s03", sizes=small)


def test_a_rug_is_stepped_over_even_with_its_true_footprint():
    rug = layout(box_tris(-1, -1, 0.0, 1, 1, 0.02), "rug")
    assert not analyze_shot({"mimi": still(0, 0)}, 1 / 24, [rug], shot="s04")


# ── the episode's walk-through gate ─────────────────────


ROOT = Path(__file__).resolve().parents[2]
E07 = json.loads((ROOT / "config" / "series" / "episodes" / "e07_oops_biscuit.json").read_text(encoding="utf-8"))


def gate_ctx(tmp_path, monkeypatch, overlaps, **brief):
    from core.config import get_settings
    from services.orchestrator import graph as g
    from services.orchestrator.states import PipelineState

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()

    async def previews(ctx):
        ctx.state.previs = {"engine": "godot", "overlaps": overlaps, "warnings": []}
    monkeypatch.setattr(g, "render_previews", previews)
    state = PipelineState(project_id="p1", brief={"kind": "episode", "episode": E07, **brief})
    return g.StageContext(project_id="p1", router=None, state=state)  # type: ignore[arg-type]


def overlap(shot, who, prop, depth=0.1):
    return {"shot": shot, "kind": "character-prop", "a": who, "b": prop, "t0": 3.0, "t1": 3.5, "depth": depth, "text": f"{who} walks through {prop}"}


def test_a_walk_through_refuses_the_final_render(tmp_path, monkeypatch):
    from services.orchestrator.episode_steps import preview_episode

    ctx = gate_ctx(tmp_path, monkeypatch, [overlap("s02", "mimi", "prop_table_low", 0.21)])
    with pytest.raises(ValidationError, match="1 walk-through.*mimi walks through prop_table_low in s02.*21 cm"):
        asyncio.run(preview_episode(ctx))
    report = json.loads((ctx.dir / ctx.state.artifacts["walkthrough_report"]).read_text(encoding="utf-8"))
    assert report["walkthroughs"][0]["allowed"] is None


def test_the_episodes_own_allowance_lets_its_gag_through_with_its_reason(tmp_path, monkeypatch):
    from services.orchestrator.episode_steps import preview_episode

    ctx = gate_ctx(tmp_path, monkeypatch, [overlap(s, "biscuit", "prop_lamp_standing") for s in ("s05", "s07", "s08")])
    asyncio.run(preview_episode(ctx))
    report = json.loads((ctx.dir / ctx.state.artifacts["walkthrough_report"]).read_text(encoding="utf-8"))
    assert all("hiding gag" in r["allowed"] for r in report["walkthroughs"])
    other = gate_ctx(tmp_path, monkeypatch, [overlap("s09", "biscuit", "prop_lamp_standing")])   # the same lamp, another shot
    with pytest.raises(ValidationError):
        asyncio.run(preview_episode(other))


def test_force_renders_anyway_and_without_an_animatic_it_says_nothing_was_checked(tmp_path, monkeypatch):
    from services.orchestrator import graph as g
    from services.orchestrator.episode_steps import preview_episode

    ctx = gate_ctx(tmp_path, monkeypatch, [overlap("s02", "mimi", "prop_table_low")], force=True)
    asyncio.run(preview_episode(ctx))
    assert any(w.startswith("Walk-through: mimi walks through prop_table_low") for w in ctx.state.warnings)

    async def no_previs(c):
        c.state.previs = {"engine": "none", "reason": "Godot is not installed"}
    monkeypatch.setattr(g, "render_previews", no_previs)
    blind = gate_ctx(tmp_path, monkeypatch, [])
    monkeypatch.setattr(g, "render_previews", no_previs)
    asyncio.run(preview_episode(blind))
    assert any(w.startswith("Walk-throughs not checked") for w in blind.state.warnings)
    assert not math.isnan(0.0)
