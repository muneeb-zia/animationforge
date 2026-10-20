"""AnimationForge core — domain event helpers."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from pydantic import BaseModel, Field

from core.logging import get_logger

logger = get_logger(__name__)


class DomainEvent(BaseModel):
    """Immutable record of something that happened in the system."""

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str
    timestamp: str = Field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc).isoformat()
    )
    payload: dict[str, Any] = Field(default_factory=dict)


# ── Simple in-process event bus (Redis pub/sub in later sprints) ─────


_subscribers: dict[str, list[Any]] = {}


def subscribe(event_type: str, handler: Any) -> None:
    """Register *handler* for *event_type*."""
    _subscribers.setdefault(event_type, []).append(handler)


def publish(event: DomainEvent) -> None:
    """Dispatch *event* to all registered handlers (fire-and-forget) and to live per-project streams."""
    logger.info("event.published", event_type=event.event_type, event_id=event.event_id)
    for handler in _subscribers.get(event.event_type, []):
        try:
            handler(event)
        except Exception:
            logger.exception(
                "event.handler_error",
                event_type=event.event_type,
                handler=str(handler),
            )
    project_id = event.payload.get("project_id")
    if project_id:
        hub.publish(str(project_id), event)


def clear() -> None:
    """Remove all subscribers (useful in tests)."""
    _subscribers.clear()


# ── Live per-project event streams (feeds the SSE endpoint) ──────────
#
# In-process fan-out: right for one API process. A multi-worker deployment puts Redis/Valkey pub/sub behind
# the same ``publish``/``subscribe`` surface (Phase 6/7) without changing callers.

import asyncio  # noqa: E402
import json  # noqa: E402
from collections.abc import AsyncIterator, Awaitable, Callable  # noqa: E402


class Subscription:
    """One consumer's bounded inbox. When it overflows the *oldest* event is dropped: a slow browser tab
    must never stall the pipeline, and fresh progress matters more than stale progress."""

    def __init__(self, hub: EventHub, project_id: str, maxsize: int) -> None:
        self._hub, self._project_id = hub, project_id
        self.loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[DomainEvent] = asyncio.Queue(maxsize=maxsize)

    def _deliver(self, event: DomainEvent) -> None:
        if self._queue.full():
            self._queue.get_nowait()
        self._queue.put_nowait(event)

    async def get(self) -> DomainEvent:
        return await self._queue.get()

    def empty(self) -> bool:
        return self._queue.empty()

    def close(self) -> None:
        self._hub._remove(self._project_id, self)


class EventHub:
    def __init__(self, maxsize: int = 256) -> None:
        self._maxsize = maxsize
        self._subs: dict[str, list[Subscription]] = {}

    def subscribe(self, project_id: str) -> Subscription:
        sub = Subscription(self, project_id, self._maxsize)
        self._subs.setdefault(project_id, []).append(sub)
        return sub

    def _remove(self, project_id: str, sub: Subscription) -> None:
        subs = self._subs.get(project_id, [])
        if sub in subs:
            subs.remove(sub)
        if not subs:
            self._subs.pop(project_id, None)

    def subscriber_count(self, project_id: str) -> int:
        return len(self._subs.get(project_id, []))

    def publish(self, project_id: str, event: DomainEvent) -> None:
        """Safe from any thread: delivery is scheduled onto each subscriber's own event loop."""
        try:
            here: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        for sub in list(self._subs.get(project_id, [])):
            if sub.loop is here:
                sub._deliver(event)
            else:
                sub.loop.call_soon_threadsafe(sub._deliver, event)


hub = EventHub()


def format_sse(event: DomainEvent) -> str:
    """One Server-Sent Events frame. ``id`` lets a client report where it left off."""
    data = {"event_id": event.event_id, "timestamp": event.timestamp, **event.payload}
    return f"id: {event.event_id}\nevent: {event.event_type}\ndata: {json.dumps(data, default=str)}\n\n"


async def sse_stream(
    event_hub: EventHub, project_id: str, is_disconnected: Callable[[], Awaitable[bool]], heartbeat_s: float = 15.0
) -> AsyncIterator[str]:
    """SSE body for one project: events as they happen, a comment heartbeat when idle (keeps proxies from
    closing the connection), and clean unsubscription when the client goes away."""
    sub = event_hub.subscribe(project_id)
    try:
        yield "retry: 3000\n\n"
        while True:
            try:
                event = await asyncio.wait_for(sub.get(), heartbeat_s)
                yield format_sse(event)
            except TimeoutError:
                yield ": keepalive\n\n"
            if await is_disconnected():
                break
    finally:
        sub.close()
