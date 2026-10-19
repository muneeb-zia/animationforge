"""Failure handling and human-in-the-loop loops: retry, permanent failure, resume, reject/regenerate."""

from __future__ import annotations

import asyncio
import time

import pytest

from core.errors import ProviderInvocationError
from forge_gateway.providers.builtin import ProceduralRenderProvider

pytestmark = pytest.mark.e2e

BRIEF = {"name": "Resilience", "brief": "A friendly robot waters a garden of talking flowers.",
         "duration_seconds": 6, "voice": False}


async def wait(client, pid, pred, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if pred(s):
            return s
        await asyncio.sleep(0.2)
    raise AssertionError(f"timeout, last: {s['run_state']} {s['project_status']} {s['error']}")


async def test_transient_failure_is_retried(client, monkeypatch):
    real = ProceduralRenderProvider.invoke
    calls = {"n": 0}

    async def flaky(self, capability, payload):
        if capability == "character.concept_sheet":
            calls["n"] += 1
            if calls["n"] < 3:  # fail twice, succeed on the 3rd attempt (max_retries=3)
                raise ProviderInvocationError("transient glitch")
        return await real(self, capability, payload)

    monkeypatch.setattr(ProceduralRenderProvider, "invoke", flaky)
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate", json={"quality": "preview", "resolution": "320x180"})
    await wait(client, pid, lambda s: s["awaiting"] == "story")
    await client.post(f"/api/v1/projects/{pid}/artifacts/story/approve")
    s = await wait(client, pid, lambda s: s["awaiting"] == "characters")
    job = next(j for j in s["jobs"] if j["stage"] == "CHARACTERS_GENERATED")
    assert job["status"] == "SUCCEEDED" and job["attempts"] >= 1 and calls["n"] >= 3


async def test_permanent_failure_then_resume(client, monkeypatch):
    real = ProceduralRenderProvider.invoke
    state = {"broken": True}

    async def broken(self, capability, payload):
        if capability == "scene.concept" and state["broken"]:
            raise ProviderInvocationError("renderer crashed")
        return await real(self, capability, payload)

    monkeypatch.setattr(ProceduralRenderProvider, "invoke", broken)
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate", json={"quality": "preview", "resolution": "320x180",
                                                                 "auto_approve": True})
    s = await wait(client, pid, lambda s: s["run_state"] == "failed")
    assert "renderer crashed" in s["error"] and "Building scenes" in s["error"]
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/story/approve")).status_code == 409

    state["broken"] = False  # operator fixes the problem -> resume continues from the failed step
    assert (await client.post(f"/api/v1/projects/{pid}/resume")).status_code == 200
    s = await wait(client, pid, lambda s: s["run_state"] == "completed")
    assert s["final_output"]["video"].endswith(".mp4") and s["error"] is None


async def test_reject_regenerates_with_new_version(client):
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate", json={"quality": "preview", "resolution": "320x180"})
    s1 = await wait(client, pid, lambda s: s["awaiting"] == "story")
    v1 = s1["artifacts"]["story"]
    r = await client.post(f"/api/v1/projects/{pid}/artifacts/story/reject", json={"feedback": "make it funnier"})
    assert r.status_code == 200
    s2 = await wait(client, pid, lambda s: s["awaiting"] == "story" and s["artifacts"]["story"] != v1)
    assert v1.endswith("_v1.json") and s2["artifacts"]["story"].endswith("_v2.json")
    # rejecting something not under review is refused
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/scenes/reject", json={})).status_code == 409


async def test_interrupted_runs_are_recovered_on_restart(client):
    from sqlalchemy import update

    from core.database import get_session_factory
    from core.models import Project
    from services.orchestrator import runner

    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    async with get_session_factory()() as s:
        await s.execute(update(Project).values(run_state="running"))
        await s.commit()
    assert await runner.recover_interrupted() == 1
    st = (await client.get(f"/api/v1/projects/{pid}/status")).json()
    assert st["run_state"] == "interrupted" and "Resume" in st["step_label"]
