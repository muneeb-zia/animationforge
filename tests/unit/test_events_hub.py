"""Event hub + SSE framing: per-project fan-out used by the live progress stream."""

from __future__ import annotations

import asyncio
import json
import threading

import pytest

from core import events
from core.events import DomainEvent, EventHub, publish

pytestmark = pytest.mark.unit


def ev(project="p1", kind="job.progress", **payload) -> DomainEvent:
    return DomainEvent(event_type=kind, payload={"project_id": project, **payload})


async def test_subscribers_only_receive_their_projects_events():
    hub = EventHub()
    a, b = hub.subscribe("a"), hub.subscribe("b")
    hub.publish("a", ev("a", n=1))
    hub.publish("b", ev("b", n=2))
    assert (await asyncio.wait_for(a.get(), 1)).payload["n"] == 1
    assert (await asyncio.wait_for(b.get(), 1)).payload["n"] == 2
    assert a.empty() and b.empty()


async def test_several_subscribers_to_one_project_all_get_each_event():
    hub = EventHub()
    s1, s2 = hub.subscribe("p"), hub.subscribe("p")
    hub.publish("p", ev(n=7))
    assert (await s1.get()).payload["n"] == 7 and (await s2.get()).payload["n"] == 7


async def test_a_slow_consumer_loses_the_oldest_events_not_the_newest_and_never_blocks_publishers():
    hub = EventHub(maxsize=3)
    s = hub.subscribe("p")
    for i in range(10):
        hub.publish("p", ev(n=i))
    await asyncio.sleep(0)
    got = [(await s.get()).payload["n"] for _ in range(3)]
    assert got == [7, 8, 9]


async def test_close_unsubscribes():
    hub = EventHub()
    s = hub.subscribe("p")
    s.close()
    hub.publish("p", ev())
    await asyncio.sleep(0)
    assert s.empty() and hub.subscriber_count("p") == 0


async def test_publishing_from_another_thread_is_safe():
    hub = EventHub()
    s = hub.subscribe("p")
    threading.Thread(target=lambda: hub.publish("p", ev(n=42))).start()
    assert (await asyncio.wait_for(s.get(), 2)).payload["n"] == 42


async def test_module_level_publish_routes_by_project_id_in_the_payload():
    s = events.hub.subscribe("proj-x")
    try:
        publish(ev("proj-x", kind="stage.started", stage="STORY_DRAFTED"))
        publish(ev("someone-else", kind="stage.started"))
        got = await asyncio.wait_for(s.get(), 1)
    finally:
        s.close()
    assert got.event_type == "stage.started" and got.payload["stage"] == "STORY_DRAFTED" and s.empty()


def test_sse_frame_format():
    e = ev(n=1)
    frame = events.format_sse(e)
    lines = frame.split("\n")
    assert lines[0] == f"id: {e.event_id}" and lines[1] == "event: job.progress"
    data = json.loads(lines[2].removeprefix("data: "))
    assert data["n"] == 1 and data["project_id"] == "p1" and data["event_id"] == e.event_id and "timestamp" in data
    assert frame.endswith("\n\n")


async def test_sse_stream_yields_events_then_heartbeats_and_cleans_up():
    hub = EventHub()
    chunks: list[str] = []

    async def disconnected() -> bool:
        return len(chunks) >= 4

    async def consume():
        async for chunk in events.sse_stream(hub, "p", disconnected, heartbeat_s=0.05):
            chunks.append(chunk)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.01)
    hub.publish("p", ev(n=5))
    await asyncio.wait_for(task, 3)
    assert chunks[0].startswith("retry:")
    assert any(c.startswith("id:") and '"n": 5' in c for c in chunks)
    assert any(c.startswith(": keepalive") for c in chunks)
    assert hub.subscriber_count("p") == 0
