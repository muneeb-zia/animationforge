"""The vehicle pipeline's plumbing without an engine: routing, the step list, planning, the soundtrack and the
revision note (services.orchestrator.vehicle_steps)."""

from __future__ import annotations

import asyncio
import json
import wave
from pathlib import Path

import pytest

from core.storage import project_dir
from services.orchestrator import graph as g
from services.orchestrator.states import PipelineStage, PipelineState
from services.orchestrator.vehicle_steps import VEHICLE_STEPS, is_vehicle, plan_vehicle, steps_for

pytestmark = pytest.mark.unit


def ctx_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, brief: dict, feedback: dict | None = None):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from core.config import get_settings

    get_settings.cache_clear()
    state = PipelineState(project_id="p1", brief={"format": "16:9", "music": True, "kind": "vehicle", **brief})
    state.feedback = feedback or {}
    return g.StageContext(project_id="p1", router=None, state=state)  # type: ignore[arg-type]


def test_a_vehicle_brief_walks_the_vehicle_steps_and_a_story_brief_the_story_steps():
    assert steps_for({"kind": "vehicle"})[0] is VEHICLE_STEPS
    assert steps_for({"kind": "story"})[0] is g.STEPS and steps_for({})[0] is g.STEPS and steps_for(None)[0] is g.STEPS
    assert is_vehicle({"kind": "vehicle"}) and not is_vehicle({"kind": "story"})


def test_the_vehicle_pipeline_is_a_valid_walk_with_one_approval_before_the_final_render():
    stages = [s.stage for s in VEHICLE_STEPS]
    assert stages == [PipelineStage.BRIEF_VALIDATED, PipelineStage.STORY_DRAFTED, PipelineStage.PREVIEWS_RENDERED,
                      PipelineStage.FINAL_RENDERING, PipelineStage.AUDIO_MIXED, PipelineStage.EXPORTED,
                      PipelineStage.COMPLETED]
    assert [s.gate for s in VEHICLE_STEPS if s.gate] == ["preview"]
    order = {s: i for i, s in enumerate(PipelineStage)}
    assert [order[s] for s in stages] == sorted(order[s] for s in stages)   # stage order never goes backwards


def test_planning_writes_the_spec_the_timeline_stand_in_and_a_soundtrack_of_the_right_length(tmp_path, monkeypatch):
    ctx = ctx_for(tmp_path, monkeypatch, {"brief": "a Toyota AE86 drifting through a mountain road at night",
                                          "duration_seconds": 6.0})
    asyncio.run(plan_vehicle(ctx))
    spec = ctx.state.story["vehicle"]
    assert (spec["body"], spec["mode"], spec["time_of_day"], spec["duration_s"]) == ("hatchback", "drift", "night", 6.0)
    assert ctx.state.story["characters"] == [] and ctx.state.story["title"]
    assert any("generic design" in w for w in ctx.state.warnings)             # the trademark note reaches the user
    tl = json.loads((project_dir("p1") / ctx.state.artifacts["timeline"]).read_text())
    assert tl["duration"] == 6.0 and tl["shots"] == []                            # what mix/export/QC read
    with wave.open(ctx.state.audio["music_path"]) as w:
        assert abs(w.getnframes() / w.getframerate() - 6.0) < 0.05 and w.getnchannels() == 1
    assert ctx.state.audio["music"] and ctx.state.audio["sfx"]


def test_music_off_still_gives_engine_and_tyre_sound(tmp_path, monkeypatch):
    ctx = ctx_for(tmp_path, monkeypatch, {"brief": "a red coupe drifting", "duration_seconds": 5.0, "music": False})
    asyncio.run(plan_vehicle(ctx))
    with wave.open(ctx.state.audio["music_path"]) as w:
        assert w.getnframes() > 0


def test_explicit_options_beat_the_words(tmp_path, monkeypatch):
    ctx = ctx_for(tmp_path, monkeypatch, {"brief": "a red coupe drifting at night", "duration_seconds": 5.0,
                                          "vehicle": {"time_of_day": "day", "color": "#112233", "camera": "aerial"}})
    asyncio.run(plan_vehicle(ctx))
    spec = ctx.state.story["vehicle"]
    assert (spec["time_of_day"], spec["color"], spec["camera"]) == ("day", "#112233", "aerial")


def test_a_revision_note_changes_only_what_it_names_and_picks_a_new_road(tmp_path, monkeypatch):
    base = {"brief": "a red coupe drifting at sunset", "duration_seconds": 6.0}
    first = ctx_for(tmp_path, monkeypatch, base)
    asyncio.run(plan_vehicle(first))
    again = ctx_for(tmp_path, monkeypatch, base, {"preview": "make it night"})
    again.state.versions = {"shots": 1}
    asyncio.run(plan_vehicle(again))
    a, b = first.state.story["vehicle"], again.state.story["vehicle"]
    assert a["time_of_day"] == "evening" and b["time_of_day"] == "night"
    assert (a["body"], a["color"], a["mode"], a["duration_s"]) == (b["body"], b["color"], b["mode"], b["duration_s"])
    assert a["seed"] != b["seed"]


def test_the_api_routes_briefs_by_kind():
    from apps.api.schemas import ProjectCreate

    assert ProjectCreate(name="x", brief="a car drifting").kind == "auto"
    with pytest.raises(ValueError):
        ProjectCreate(name="x", brief="a car drifting", kind="movie")
    with pytest.raises(ValueError):
        ProjectCreate(name="x", brief="a car drifting", vehicle={"color": "red"})
