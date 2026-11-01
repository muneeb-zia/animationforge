"""E2E: director mode (MVP 2) calls no story model; the director's storyboard comes in at the story gate."""

from __future__ import annotations

import pytest

from services.story.director import EXAMPLE
from tests.conftest import _running_app
from tests.e2e.test_pipeline import wait_for

pytestmark = pytest.mark.e2e


async def test_director_mode_waits_for_the_directors_storyboard(tmp_path, monkeypatch):
    monkeypatch.setenv("STORY_MODE", "director")
    async with _running_app(tmp_path, monkeypatch, servers=False) as client:
        health = (await client.get("/health")).json()
        assert health["providers"]["ollama"]["status"] == "disabled"  # no Ollama anywhere
        r = await client.post("/api/v1/projects", json={"name": "Soup", "brief": "A chef drops his soup.",
                                                        "duration_seconds": 24, "voice": False})
        pid = r.json()["id"]
        await client.post(f"/api/v1/projects/{pid}/generate", json={"quality": "preview", "resolution": "640x360"})
        s = await wait_for(client, pid, lambda s: s["awaiting"] == "story")
        assert any("Director mode" in w for w in s["warnings"])
        r = await client.put(f"/api/v1/projects/{pid}/storyboard", json=EXAMPLE)
        board = r.json()
        assert r.status_code == 200 and board["title"] == "The Soup Disaster"
        assert [sh["shot"] for sh in board["shots"]][:3] == ["wide", "two_shot", "close_up"]
