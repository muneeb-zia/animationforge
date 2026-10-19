"""AnimationForge core — API-key auth and filesystem sandboxing."""

from __future__ import annotations

import hmac
from pathlib import Path

from fastapi import Header, HTTPException, Query

from core.config import get_settings


async def require_api_key(
    x_api_key: str | None = Header(default=None),
    api_key: str | None = Query(default=None),
) -> None:
    """FastAPI dependency: enforce an API key only when API_KEY is configured.

    The key may be sent as the ``X-API-Key`` header (API clients) or ``?api_key=``
    (so ``<video>``/``<img>`` tags in the web UI can load protected files).
    """
    expected = get_settings().api_key
    if not expected:
        return
    supplied = x_api_key or api_key
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def safe_join(base: Path, relative: str) -> Path:
    """Resolve *relative* under *base*, refusing any path that escapes it."""
    base = base.resolve()
    target = (base / relative).resolve()
    if target != base and base not in target.parents:
        raise PermissionError(f"Path escapes sandbox: {relative}")
    return target
