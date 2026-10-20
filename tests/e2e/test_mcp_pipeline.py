"""Phase 1 acceptance: the real pipeline, through the real forge-* MCP servers, on real engines.

* voice via Kokoro through MCP, lip-sync via Rhubarb, EBU R128 mix, captions, QC, licences;
* killing the audio server mid-run falls back to the OS voice and the run still completes;
* a second identical run is served from the result cache.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from core.events import hub
from core.modelstore import find_rhubarb
from forge_gateway.sessions import kill_pid
from forge_servers.audio.kokoro_engine import KokoroEngine
from services.audio.tts import available_engine

pytestmark = pytest.mark.e2e
needs_kokoro = pytest.mark.skipif(not KokoroEngine.status()["available"], reason="Kokoro not installed")
needs_os_voice = pytest.mark.skipif(available_engine() is None, reason="no OS text-to-speech engine")

BRIEF = {
    "name": "MCP Acceptance Film",
    "brief": "A cheerful barista robot saves a busy morning with fast coffee.",
    "duration_seconds": 8,
    "brand": {"colors": ["#FF7A00", "#111111"]},
    "voice": True,
    "music": True,
}


async def start(client, brief=BRIEF):
    pid = (await client.post("/api/v1/projects", json=brief)).json()["id"]
    r = await client.post(f"/api/v1/projects/{pid}/generate",
                          json={"quality": "preview", "resolution": "320x180", "auto_approve": True})
    assert r.status_code == 200
    return pid


async def finished(client, pid, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if s["run_state"] in ("completed", "failed"):
            return s
        await asyncio.sleep(0.4)
    raise AssertionError(f"run did not finish within {timeout}s")


async def read_json(client, pid, rel):
    r = await client.get(f"/api/v1/projects/{pid}/files/{rel}")
    assert r.status_code == 200, (rel, r.status_code)
    return json.loads(r.content)


@needs_kokoro
async def test_pipeline_runs_with_kokoro_voice_through_mcp_and_delivers_captions_qc_and_licences(mcp_client):
    pid = await start(mcp_client)
    s = await finished(mcp_client, pid)
    assert s["run_state"] == "completed", s["error"]
    out = s["final_output"]

    manifest = await read_json(mcp_client, pid, out["manifest"])
    prov = manifest["providers"]
    assert manifest["voice_engine"] == "kokoro"
    assert prov["voice.synthesize"] == "forge-audio" and prov["music.generate"] == "forge-audio"
    assert prov["audio.mix"] == "forge-audio"
    assert prov["video.mux"] == "forge-assembly" and prov["video.thumbnail"] == "forge-assembly"
    assert prov["captions.generate"] == "forge-assembly" and prov["qc.check"] == "forge-assembly"
    # engines still on the in-process Tier-0 path where no server exists yet
    assert prov["render.timeline"] == "procedural2d" and prov["story.generate"] == "template_story"
    if find_rhubarb():
        assert prov["lipsync.visemes"] == "forge-audio"

    # captions: real SRT/VTT built from the dialogue timing
    srt = await mcp_client.get(f"/api/v1/projects/{pid}/files/{out['captions_srt']}")
    vtt = await mcp_client.get(f"/api/v1/projects/{pid}/files/{out['captions_vtt']}")
    assert srt.status_code == 200 and "-->" in srt.text and srt.text.startswith("1\n")
    assert vtt.text.startswith("WEBVTT")

    # QC ran, found a loud-enough EBU R128 mix, and nothing failed
    report = await read_json(mcp_client, pid, out["qc"]["report"])
    assert report["status"] in ("pass", "warn"), report["summary"]
    lufs = report["metrics"]["loudness"]["integrated_lufs"]
    assert lufs is not None and abs(lufs - (-14.0)) < 3.0, f"final mix is {lufs} LUFS"
    assert next(c for c in report["checks"] if c["name"] == "audio_silence")["status"] == "pass"

    # the licence bill of materials names both MCP servers and the GPL-bearing audio server's class
    lic = await read_json(mcp_client, pid, out["licenses"])
    comps = {c["name"]: c for c in lic["components"]}
    assert comps["forge-audio"]["license_class"] == "copyleft" and "forge-assembly" in comps
    assert lic["violations"] == []

    # operators can see breaker state and per-provider counters
    info = (await mcp_client.get("/api/v1/providers")).json()
    assert info["breakers"].get("forge-audio") == "closed" and info["stats"]["forge-audio"]["calls"] > 0
    assert info["worker_tier"] in ("T0", "T1", "T2", "T3")


@needs_kokoro
@needs_os_voice
async def test_killing_the_audio_server_mid_run_falls_back_to_the_os_voice_and_the_run_completes(mcp_client):
    from apps.api import deps

    pid = await start(mcp_client)
    sub = hub.subscribe(pid)
    seen: list[str] = []
    killed = False
    try:
        deadline = time.time() + 240
        while time.time() < deadline:
            ev = await asyncio.wait_for(sub.get(), 120)
            seen.append(ev.event_type)
            p = ev.payload
            if (not killed and ev.event_type == "job.progress" and p.get("provider") == "forge-audio"
                    and p.get("capability") == "voice.synthesize"):
                provider = deps.get_registry().get("forge-audio")
                provider.session._backoff_until = time.monotonic() + 3600  # it will not come back this run
                kill_pid(provider.session.pid)                             # ...and dies *during* synthesis
                killed = True
            if ev.event_type in ("animation.completed", "pipeline.failed"):
                break
    finally:
        sub.close()

    assert killed, "never saw the audio server working, so nothing was killed"
    s = await finished(mcp_client, pid)
    assert s["run_state"] == "completed", s["error"]
    manifest = await read_json(mcp_client, pid, s["final_output"]["manifest"])
    assert manifest["providers"]["voice.synthesize"] == "local_audio"
    assert manifest["voice_engine"] != "kokoro"
    assert "provider.fallback" in seen, "the UI should have been told about the fallback"
    # the film still has audible speech and music: QC would fail a silent track
    report = await read_json(mcp_client, pid, s["final_output"]["qc"]["report"])
    assert next(c for c in report["checks"] if c["name"] == "audio_silence")["status"] == "pass"
    # one narrator: no line was left in a different voice than the others
    assert not any("sound different" in w for w in s["warnings"])


@needs_kokoro
async def test_a_second_identical_run_is_served_from_the_result_cache(mcp_client):
    from apps.api import deps

    first = await finished(mcp_client, await start(mcp_client))
    assert first["run_state"] == "completed", first["error"]
    router = deps.get_router()
    hits_before = router.stats()["forge-audio"]["cache_hits"]
    second = await finished(mcp_client, await start(mcp_client))
    assert second["run_state"] == "completed", second["error"]
    gained = router.stats()["forge-audio"]["cache_hits"] - hits_before
    assert gained >= 3, f"expected the dialogue lines + music to come from cache, got {gained} hits"
