"""The status bar must move during a 3D render: per-frame events become a duration-weighted fraction."""

from __future__ import annotations

import asyncio
import json

import pytest

from core.events import DomainEvent, publish
from services.orchestrator.graph import StageContext, _Render3DProgress
from services.orchestrator.states import PipelineState

pytestmark = pytest.mark.unit

SHOTS = [{"id": "shot_1", "duration": 6.0}, {"id": "shot_2", "duration": 2.0}]


def event(shot: str, done: int, total: int, project: str = "p-prog", cap: str = "render.shot") -> None:
    publish(DomainEvent(event_type="job.progress", payload={
        "project_id": project, "capability": cap, "provider": "forge-blender",
        "progress": 0.92 * done / total, "total": 1.0, "message": f"rendering {shot} {done}/{total}"}))


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from core import config

    config.get_settings.cache_clear()
    (tmp_path / "data" / "projects" / "p-prog").mkdir(parents=True)
    yield StageContext(project_id="p-prog", router=None, state=PipelineState(project_id="p-prog"))  # type: ignore[arg-type]
    config.get_settings.cache_clear()


def value(ctx) -> float:
    return json.loads(open(ctx.progress_file()).read())["progress"]


async def test_progress_follows_frames_weighted_by_shot_length(ctx):
    with _Render3DProgress(ctx, SHOTS, "render.shot") as tracker:
        assert value(ctx) == 0.0  # reset: the bar must not inherit the previous stage's value
        event("shot_1", 48, 96)  # half of the 6 s shot = 3 of 8 s
        await settle()
        assert value(ctx) == pytest.approx(0.375 * 0.96, abs=1e-3)
        event("shot_2", 96, 96)
        await settle()
        assert value(ctx) == pytest.approx((3 + 2) / 8 * 0.96, abs=1e-3)
        tracker.done("shot_1")
        assert value(ctx) == pytest.approx(0.96, abs=1e-3)


async def test_progress_never_goes_backwards_and_ignores_other_capabilities(ctx):
    with _Render3DProgress(ctx, SHOTS, "render.shot"):
        event("shot_1", 60, 96)
        await settle()
        high = value(ctx)
        event("shot_1", 10, 96)  # a late, out-of-order event
        event("shot_2", 90, 96, cap="render.playblast")  # a different capability
        event("shot_1", 90, 96, project="someone-else")  # a different project
        await settle()
        assert value(ctx) == pytest.approx(high)
