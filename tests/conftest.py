"""Shared fixtures: isolated data dir + SQLite, Ollama pointed at a dead port (deterministic)."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# A test run never spends money, whatever the developer's .env says: the paid story writer (Claude) stays off and the
# Claude tests use a fake client (tests/unit/test_claude_story.py). Environment variables outrank the .env file.
os.environ["CLAUDE_ENABLED"] = "false"
# The tested MVP renders the toy skeleton; the kit profile (MVP 2) is tested in subprocesses that set it themselves.
os.environ["FORGE_SKELETON"] = "toy"
os.environ["STORY_MODE"] = "llm"  # the tested MVP pipeline; director mode has its own tests


@asynccontextmanager
async def _running_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, servers: bool,
                       tier: str = "auto") -> AsyncGenerator:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")  # unreachable -> template fallback
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "0")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("OBJECT_LIBRARY", "false")  # no network in tests; tests/unit/test_object_library.py covers it
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.setenv("FORGE_SERVERS_ENABLED", "true" if servers else "false")
    monkeypatch.setenv("WORKER_TIER", tier)
    from core import config, database, hardware

    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()
    await database.reset_engine()

    import httpx

    from apps.api.main import app

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    await database.reset_engine()
    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()


@pytest_asyncio.fixture
async def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator:
    """API with the in-process Tier-0 providers only. The MVP tests use this, so they double as the
    "every MCP server is down" regression suite."""
    async with _running_app(tmp_path, monkeypatch, servers=False) as c:
        yield c


@pytest_asyncio.fixture
async def mcp_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator:
    """API with the forge-* MCP servers enabled (spawned lazily, stopped when the app shuts down).

    Pinned to hardware tier T0, so the T1 3D renderer (forge-blender) is not offered: these tests exercise
    the audio/assembly servers and the 2D fallback quickly. ``blender_client`` runs the 3D path."""
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T0") as c:
        yield c


@pytest_asyncio.fixture
async def blender_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator:
    """API with every forge-* server including forge-blender (needs Blender 5.2 and a T1+ GPU)."""
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="auto") as c:
        yield c
