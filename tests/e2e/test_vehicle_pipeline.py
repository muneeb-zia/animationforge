"""Vehicle shots through the API with the real Blender: a plain-language brief becomes a finished MP4 with engine, tyre
and music sound, one approval at the preview, a trademark note, and a licence report (skips itself without
Blender 5.2). Story briefs keep their own pipeline."""

from __future__ import annotations

import asyncio
import subprocess
import time

import pytest

from core.blender import find_blender
from services.render.ffmpeg import ffmpeg_exe, probe_duration

pytestmark = pytest.mark.e2e
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")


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


def has_audio(path) -> bool:
    out = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    return "Audio:" in out


@needs_blender
async def test_a_plain_sentence_becomes_a_finished_drift_film_with_sound(blender_client, tmp_path):
    client = blender_client
    created = (await client.post("/api/v1/projects", json={
        "name": "AE86 drift", "brief": "a Toyota AE86 drifting through a mountain road at dusk",
        "duration_seconds": 5, "format": "16:9"})).json()
    pid = created["id"]
    assert created["brief"]["kind"] == "vehicle"                       # auto-detected: no characters, a car, a drift
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "640x360", "auto_approve": False})

    s = await until(client, pid, lambda s: s["awaiting"] == "preview" and s["run_state"] == "awaiting_approval")
    assert s["story"]["kind"] == "vehicle" and s["characters"] == [] and s["scenes"] == []
    spec = s["story"]["vehicle"]
    assert (spec["body"], spec["mode"], spec["time_of_day"], spec["duration_s"]) == ("hatchback", "drift", "evening", 5.0)
    assert any("generic design" in w and "no logos" in w for w in s["warnings"])      # the trademark note
    assert s["step_label"].startswith("Waiting for your approval")
    rel = s["artifacts"]["preview"]
    video = await client.get(f"/api/v1/projects/{pid}/files/{rel}")
    assert video.status_code == 200 and video.content[4:8] == b"ftyp"
    (tmp_path / "preview.mp4").write_bytes(video.content)
    assert abs(probe_duration(str(tmp_path / "preview.mp4")) - 5.0) < 0.5 and has_audio(tmp_path / "preview.mp4")

    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/preview/approve")).status_code == 200
    done = await until(client, pid, lambda s: s["run_state"] == "completed")
    out = done["final_output"]
    manifest = (await client.get(f"/api/v1/projects/{pid}/files/{out['manifest']}")).json()
    assert done["progress"] == 1.0 and manifest["render"]["kind"] == "vehicle" and manifest["render"]["engine"] == "3d"
    assert manifest["render"]["stage"] == "final" and manifest["qc"]["status"] == "pass"
    final = await client.get(f"/api/v1/projects/{pid}/files/{out['video']}")
    (tmp_path / "final.mp4").write_bytes(final.content)
    assert abs(probe_duration(str(tmp_path / "final.mp4")) - 5.0) < 0.5 and has_audio(tmp_path / "final.mp4")
    assert done["audio"]["music"] is True
    lic = (await client.get(f"/api/v1/projects/{pid}/files/{out['licenses']}")).json()
    assert lic["commercial_mode"] is True and not lic.get("violations")
    assert out.get("captions_srt") is None                              # no dialogue: no captions to write


@needs_blender
async def test_a_revision_note_changes_only_what_it_names(blender_client):
    client = blender_client
    pid = (await client.post("/api/v1/projects", json={
        "name": "Red coupe", "brief": "a red coupe drifting at sunset", "duration_seconds": 5})).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "320x180", "auto_approve": False})
    first = await until(client, pid, lambda s: s["awaiting"] == "preview" and s["run_state"] == "awaiting_approval")
    r = await client.post(f"/api/v1/projects/{pid}/artifacts/preview/reject", json={"feedback": "make it night"})
    assert r.status_code == 200, r.text
    second = await until(client, pid, lambda s: s["awaiting"] == "preview" and s["run_state"] == "awaiting_approval"
                         and s["artifacts"]["preview"] != first["artifacts"]["preview"])
    a, b = first["story"]["vehicle"], second["story"]["vehicle"]
    assert (a["time_of_day"], b["time_of_day"]) == ("evening", "night")
    assert (a["body"], a["color"], a["mode"]) == (b["body"], b["color"], b["mode"]) and a["seed"] != b["seed"]


async def test_a_story_brief_is_not_taken_for_a_vehicle_shot(client):
    p = (await client.post("/api/v1/projects", json={
        "name": "Chef", "brief": "A shy robot chef burns the soup, gets startled by the boss, then fixes it",
        "duration_seconds": 10})).json()
    assert p["brief"]["kind"] == "story"
    v = (await client.post("/api/v1/projects", json={
        "name": "Forced", "brief": "a car drifting", "duration_seconds": 10, "kind": "story"})).json()
    assert v["brief"]["kind"] == "story"
    w = (await client.post("/api/v1/projects", json={
        "name": "Forced2", "brief": "a friendly dragon bakes bread", "duration_seconds": 10, "kind": "vehicle",
        "vehicle": {"color": "#112233"}})).json()
    assert w["brief"]["kind"] == "vehicle" and w["brief"]["vehicle"] == {"color": "#112233"}
