"""The SSE endpoint over a real HTTP connection (ASGI test transports buffer streams, so this uses uvicorn)."""

from __future__ import annotations

import asyncio
import json
import socket

import httpx
import pytest
import uvicorn

from core.events import DomainEvent, publish

pytestmark = pytest.mark.e2e


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def live_server(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("FORGE_SERVERS_ENABLED", "false")
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    monkeypatch.setenv("API_KEY", "s3cret")
    from core import config, database

    config.get_settings.cache_clear()
    await database.reset_engine()
    from apps.api.main import app

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.05)
    assert server.started, "uvicorn did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    await asyncio.wait_for(task, 20)
    await database.reset_engine()
    config.get_settings.cache_clear()


async def make_project(base: str) -> str:
    async with httpx.AsyncClient(base_url=base, headers={"X-API-Key": "s3cret"}) as c:
        r = await c.post("/api/v1/projects", json={"name": "sse", "brief": "A robot makes coffee for a friend."})
        return r.json()["id"]


async def test_events_stream_live_with_auth_and_correct_headers(live_server):
    pid = await make_project(live_server)
    async with httpx.AsyncClient(base_url=live_server, timeout=15) as c:
        assert (await c.get(f"/api/v1/projects/{pid}/events")).status_code == 401                 # no key
        assert (await c.get(f"/api/v1/projects/{pid}/events?api_key=wrong")).status_code == 401
        assert (await c.get("/api/v1/projects/not-a-uuid/events?api_key=s3cret")).status_code == 404
        missing = "00000000-0000-0000-0000-000000000000"
        assert (await c.get(f"/api/v1/projects/{missing}/events?api_key=s3cret")).status_code == 404

        async with c.stream("GET", f"/api/v1/projects/{pid}/events?api_key=s3cret") as r:   # EventSource-style
            assert r.status_code == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            assert r.headers["cache-control"] == "no-cache"
            lines = r.aiter_lines()
            assert await asyncio.wait_for(anext(lines), 5) == "retry: 3000"

            # events for THIS project arrive; another project's do not
            publish(DomainEvent(event_type="job.progress", payload={
                "project_id": "someone-else", "capability": "voice.synthesize", "progress": 1}))
            publish(DomainEvent(event_type="job.progress", payload={
                "project_id": pid, "capability": "voice.synthesize", "provider": "forge-audio",
                "progress": 0.5, "total": 1.0, "message": "synthesising"}))
            seen: dict[str, str] = {}
            while "data" not in seen:
                line = await asyncio.wait_for(anext(lines), 5)
                if ": " in line:
                    k, v = line.split(": ", 1)
                    seen[k] = v
            assert seen["event"] == "job.progress"
            data = json.loads(seen["data"])
            assert data["project_id"] == pid and data["provider"] == "forge-audio" and data["progress"] == 0.5


async def test_disconnecting_clients_are_unsubscribed(live_server):
    from core.events import hub

    pid = await make_project(live_server)
    async with httpx.AsyncClient(base_url=live_server, timeout=15) as c:
        async with c.stream("GET", f"/api/v1/projects/{pid}/events?api_key=s3cret") as r:
            await asyncio.wait_for(anext(r.aiter_lines()), 5)
            assert hub.subscriber_count(pid) == 1
        # leaving the stream closes the connection; the generator notices on its next wake-up
        for _ in range(100):
            publish(DomainEvent(event_type="job.progress", payload={"project_id": pid, "progress": 1}))
            await asyncio.sleep(0.05)
            if hub.subscriber_count(pid) == 0:
                break
        assert hub.subscriber_count(pid) == 0
