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
    """Dispatch *event* to all registered handlers (fire-and-forget)."""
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


def clear() -> None:
    """Remove all subscribers (useful in tests)."""
    _subscribers.clear()
