"""E2E: a documentary Short and a series episode as jobs of the real API (database, runner, gates, files), with the forge
servers replaced by tests/fixtures/fake_forge.py."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest

from services.orchestrator import documentary_steps as ds
from services.orchestrator import graph as g
from tests.conftest import _running_app
from tests.fixtures.fake_forge import FakeForge

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[2]
ROANOKE = json.loads((ROOT / "config" / "faceless" / "roanoke.json").read_text(encoding="utf-8"))
E08 = json.loads((ROOT / "config" / "series" / "episodes" / "e08_tidy_up_time.json").read_text(encoding="utf-8"))
API = "/api/v1/projects"


async def until(client: Any, pid: str, predicate: Any, timeout: float = 120) -> dict[str, Any]:
    end, s = time.time() + timeout, {}
    while time.time() < end:
        s = (await client.get(f"{API}/{pid}/status")).json()
        if predicate(s):
            return s
        await asyncio.sleep(0.2)
    raise AssertionError(f"timeout; last status: {s}")


@pytest.fixture
def forge(monkeypatch: pytest.MonkeyPatch) -> FakeForge:
    fake = FakeForge(refuse={"island"})

    async def call(self: Any, server: str, tool: str, **args: Any) -> dict[str, Any]:
        return fake.tool(tool, args)

    original = g.StageContext.invoke

    async def invoke(self: Any, capability: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
        if capability == "video.thumbnail":
            return {**fake.tool("thumbnail", payload), "_provider": "forge-assembly"}
        return await original(self, capability, payload, **kw)

    monkeypatch.setattr(ds.RouterTools, "call", call)
    monkeypatch.setattr(g.StageContext, "invoke", invoke)
    return fake


async def test_a_short_goes_through_every_review_to_its_export(tmp_path, monkeypatch, forge):
    async with _running_app(tmp_path, monkeypatch, servers=False) as client:
        r = await client.post(API, json={"name": "Roanoke", "documentary": ROANOKE})
        assert r.status_code == 201 and r.json()["brief"]["kind"] == "documentary"
        pid = r.json()["id"]
        await client.post(f"{API}/{pid}/generate", json={"quality": "final"})
        s = await until(client, pid, lambda s: s["awaiting"] == "scenes")
        assert s["story"]["kind"] == "documentary" and len(s["scenes"]) == len(ROANOKE["plates"])
        ships = next(p["seed"] for p in s["scenes"] if p["id"] == "ships")

        assert (await client.post(f"{API}/{pid}/artifacts/scenes/reject", json={"feedback": "repaint the ships"})).status_code == 200
        s = await until(client, pid, lambda s: s["awaiting"] == "scenes" and s["run_state"] == "awaiting_approval")
        assert next(p["seed"] for p in s["scenes"] if p["id"] == "ships") != ships

        assert (await client.post(f"{API}/{pid}/takes/s00/select", json={"take": 1})).status_code == 409   # not at the takes review yet
        await client.post(f"{API}/{pid}/artifacts/scenes/approve")
        s = await until(client, pid, lambda s: s["awaiting"] == "takes")
        island = next(r for r in s["shots"] if r["id"] == "s00")
        assert not island["clean"] and len(island["takes"]) == 3
        r = await client.post(f"{API}/{pid}/takes/s00/select", json={"take": 2})
        assert r.status_code == 200 and r.json()["chosen"] == 2
        assert (await client.post(f"{API}/{pid}/takes/s00/select", json={"take": 7})).status_code == 422
        assert (await client.post(f"{API}/{pid}/takes/s01/select", json={"take": 0})).status_code == 422   # a still picture has no takes

        await client.post(f"{API}/{pid}/artifacts/takes/approve")
        s = await until(client, pid, lambda s: s["awaiting"] == "preview")
        assert next(r for r in s["shots"] if r["id"] == "s00")["chosen"] == 2
        await client.post(f"{API}/{pid}/artifacts/preview/approve")
        s = await until(client, pid, lambda s: s["run_state"] == "completed")
        assert {"video", "thumbnail", "contact_sheet", "upload_text", "manifest", "licenses"} <= set(s["final_output"])
        r = await client.get(f"{API}/{pid}/export")
        assert r.status_code == 200 and r.content == b"the finished short"
        text = (await client.get(f"{API}/{pid}/files/{s['final_output']['upload_text']}")).text
        assert "Kevin MacLeod" in text and ROANOKE["title"] in text
        report = (await client.get(f"{API}/{pid}/files/{s['final_output']['film_report']}")).json()
        takes = next(c for c in report["checks"] if c["check"] == "takes")
        assert report["verdict"] == s["final_output"]["verdict"] == "warn" and takes["status"] == "warn"   # s00 had no clean take
        assert {r["gate"] for r in report["reviews"]} >= {"scenes", "takes", "preview"}
        page = await client.get(f"{API}/{pid}/files/{s['final_output']['film_report_page']}")
        assert page.status_code == 200 and "Verdict" in page.text


async def test_an_episode_on_a_server_with_the_wrong_cast_fails_clearly_and_takes_a_corrected_document(tmp_path, monkeypatch):
    async with _running_app(tmp_path, monkeypatch, servers=False) as client:
        r = await client.post(API, json={"name": "Tidy Up Time", "kind": "episode", "episode": E08})
        assert r.status_code == 201
        pid = r.json()["id"]
        await client.post(f"{API}/{pid}/generate", json={"quality": "final"})
        s = await until(client, pid, lambda s: s["run_state"] == "failed")
        assert "FORGE_SKELETON=toon" in s["error"]                          # the test server animates the toy cast
        fixed = {**E08, "title": "Tidy Up Time, again"}
        r = await client.put(f"{API}/{pid}/source", json=fixed)
        assert r.status_code == 200
        s = (await client.get(f"{API}/{pid}/status")).json()
        assert (s["run_state"], s["project_status"], s["error"]) == ("idle", "CREATED", None)
        assert s["brief"]["episode"]["title"] == "Tidy Up Time, again"


async def test_a_project_is_refused_when_its_document_does_not_fit_its_kind(tmp_path, monkeypatch):
    async with _running_app(tmp_path, monkeypatch, servers=False) as client:
        assert (await client.post(API, json={"name": "x", "kind": "documentary"})).status_code == 422
        assert (await client.post(API, json={"name": "x", "kind": "story"})).status_code == 422              # no brief
        assert (await client.post(API, json={"name": "x", "episode": E08, "documentary": ROANOKE})).status_code == 422
        r = await client.post(API, json={"name": "x", "episode": E08})
        assert r.status_code == 201 and r.json()["brief"]["kind"] == "episode"                         # the document names its line
        story = (await client.post(API, json={"name": "s", "brief": "A chef drops his soup."})).json()["id"]
        assert (await client.put(f"{API}/{story}/source", json=E08)).status_code == 422                  # a story has no document
