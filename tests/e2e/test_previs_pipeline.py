"""Phase 5 through the API: the Previs gate shows a Godot animatic with an overlap report; without Godot it falls back
to the Blender playblast with a visible warning (skips itself without Blender 5.2 and Godot 4.7)."""

from __future__ import annotations

import asyncio
import time

import pytest

from core.blender import find_blender
from core.godot import find_godot
from services.render.ffmpeg import probe_duration
from tests.conftest import _running_app

pytestmark = pytest.mark.e2e
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")
needs_both = pytest.mark.skipif(not find_blender().supported or not find_godot().supported,
                                reason="needs Blender 5.2 and Godot 4.7")

BRIEF = {"name": "Previs Film", "brief": "A cheerful barista robot and a rushed customer share a funny moment.",
         "duration_seconds": 8, "style": "friendly 3D cartoon", "voice": True, "music": False}


async def until(client, pid, predicate, timeout=900):
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if predicate(s):
            return s
        if s["run_state"] == "failed":
            raise AssertionError(f"run failed: {s['error']}")
        await asyncio.sleep(1)
    raise AssertionError("timed out")


async def to_preview_gate(client) -> tuple[str, dict]:
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "320x180", "auto_approve": False})
    for gate in ("story", "characters", "scenes"):
        await until(client, pid, lambda s, g=gate: s["awaiting"] == g and s["run_state"] == "awaiting_approval")
        assert (await client.post(f"/api/v1/projects/{pid}/artifacts/{gate}/approve")).status_code == 200
    return pid, await until(client, pid, lambda s: s["awaiting"] == "preview" and s["run_state"] == "awaiting_approval")


@needs_both
async def test_the_previs_gate_shows_a_godot_animatic_with_a_motion_and_overlap_report(blender_client, tmp_path):
    pid, s = await to_preview_gate(blender_client)
    previs = s["previs"]
    assert previs["engine"] == "godot" and previs["frames"] > 40 and previs["seconds"] > 0
    assert isinstance(previs["overlaps"], list)
    assert s["motion"]["shots"], "the motion plan (and foot QC) is part of the status"
    assert not any("Previs animatic unavailable" in w for w in s["warnings"])
    rel = s["artifacts"]["preview"]["path"] if isinstance(s["artifacts"]["preview"], dict) else s["artifacts"]["preview"]
    video = await blender_client.get(f"/api/v1/projects/{pid}/files/{rel}")
    assert video.status_code == 200 and video.content[4:8] == b"ftyp"
    (tmp_path / "preview.mp4").write_bytes(video.content)
    assert 4 < probe_duration(str(tmp_path / "preview.mp4")) < 30
    doc = await blender_client.get(f"/api/v1/projects/{pid}/files/{previs['document']}")
    assert doc.status_code == 200 and doc.json()["schema"] == "animationforge.previs/1"


@needs_blender
async def test_without_godot_the_gate_falls_back_to_the_blender_playblast_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("GODOT_BINARY", str(tmp_path / "no-godot.exe"))
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="auto") as client:
        pid, s = await to_preview_gate(client)
    assert s["previs"]["engine"] == "none" and "Godot not found" in s["previs"]["reason"]
    assert any("Previs animatic unavailable" in w and "Blender" in w for w in s["warnings"])
    assert s["artifacts"]["preview"]  # the gate still has its video: the 3D playblast
