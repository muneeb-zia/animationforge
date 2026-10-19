"""E2E: brief -> storyboard -> characters -> scenes -> preview -> final MP4 through the real API."""

from __future__ import annotations

import asyncio
import time

import pytest

from services.render.ffmpeg import probe_duration

pytestmark = pytest.mark.e2e

BRIEF = {
    "name": "Coffee Brand Ad",
    "brief": "A cheerful barista robot saves a busy morning with fast coffee.",
    "duration_seconds": 8,
    "brand": {"colors": ["#FF7A00", "#111111"], "tone": "energetic"},
    "voice": False,  # keep CI fast & engine-independent; voice has its own test
}


async def wait_for(client, pid, predicate, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if predicate(s):
            return s
        assert s["run_state"] != "failed", s["error"]
        await asyncio.sleep(0.3)
    raise AssertionError(f"timeout; last status: {s}")


async def test_full_pipeline_with_human_gates(client):
    r = await client.post("/api/v1/projects", json=BRIEF)
    assert r.status_code == 201
    pid = r.json()["id"]

    r = await client.post(f"/api/v1/projects/{pid}/generate", json={"quality": "preview", "resolution": "640x360"})
    assert r.status_code == 200

    # gate 1: story
    s = await wait_for(client, pid, lambda s: s["awaiting"] == "story")
    sb = s["story"]
    assert sb["characters"] and sb["scenes"] and sb["shots"]
    assert abs(sum(x["duration"] for x in sb["shots"]) - 8) < 0.2
    # approving the wrong gate is rejected
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/characters/approve")).status_code == 409
    # human edit of the storyboard
    sb["title"] = "Edited Title"
    r = await client.put(f"/api/v1/projects/{pid}/storyboard", json=sb)
    assert r.status_code == 200 and r.json()["title"] == "Edited Title"
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/story/approve")).status_code == 200

    # gate 2: characters (pick a different concept variant)
    s = await wait_for(client, pid, lambda s: s["awaiting"] == "characters")
    cid = s["characters"][0]["id"]
    assert (await client.post(f"/api/v1/projects/{pid}/characters/{cid}/select", json={"variant": 1})).status_code == 200
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/characters/approve")).status_code == 200

    # gate 3: scenes
    s = await wait_for(client, pid, lambda s: s["awaiting"] == "scenes")
    assert s["characters"][0]["selected"] == 1 and s["characters"][0]["identity"]
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/scenes/approve")).status_code == 200

    # gate 4: preview cut
    s = await wait_for(client, pid, lambda s: s["awaiting"] == "preview")
    assert s["artifacts"]["preview"].endswith(".mp4") and s["shots"]
    f = await client.get(f"/api/v1/projects/{pid}/files/{s['artifacts']['preview']}")
    assert f.status_code == 200 and len(f.content) > 1000
    assert (await client.get(f"/api/v1/projects/{pid}/export")).status_code == 409  # not final yet
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/preview/approve")).status_code == 200

    s = await wait_for(client, pid, lambda s: s["run_state"] == "completed")
    assert s["progress"] == 1.0
    exp = await client.get(f"/api/v1/projects/{pid}/export")
    assert exp.status_code == 200 and exp.headers["content-type"] == "video/mp4"
    assert exp.content[4:8] == b"ftyp"  # valid MP4 container

    # every stage produced a job; provider audit trail exists
    assert {j["stage"] for j in s["jobs"]} >= {"STORY_DRAFTED", "EXPORTED", "COMPLETED"}
    m = (await client.get("/api/v1/providers/metrics")).json()
    assert any(x["capability"] == "render.timeline" and x["success_rate"] == 1.0 for x in m)


async def test_auto_approve_and_probe_duration(client, tmp_path):
    pid = (await client.post("/api/v1/projects", json={**BRIEF, "duration_seconds": 6})).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "320x180", "auto_approve": True})
    s = await wait_for(client, pid, lambda s: s["run_state"] == "completed")
    from core.storage import resolve_project_file

    video = resolve_project_file(pid, s["final_output"]["video"])
    assert abs(probe_duration(str(video)) - s["final_output"]["duration"]) < 0.3
    assert abs(s["final_output"]["duration"] - 6) < 1.0


async def test_validation_and_security(client):
    # too-short brief fails permanently with a readable message and is resumable
    r = await client.post("/api/v1/projects", json={"name": "x", "brief": "hi"})
    pid = r.json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate", json={"auto_approve": True})
    for _ in range(50):
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if s["run_state"] == "failed":
            break
        await asyncio.sleep(0.1)
    assert s["run_state"] == "failed" and "too short" in s["error"]

    # path traversal is blocked
    assert (await client.get(f"/api/v1/projects/{pid}/files/..%2f..%2fanimationforge.db")).status_code in (403, 404)
    assert (await client.post("/api/v1/projects", json={"name": "a", "brief": "b" * 5000})).status_code == 422
    assert (await client.get("/api/v1/projects/00000000-0000-0000-0000-000000000000/status")).status_code == 404
