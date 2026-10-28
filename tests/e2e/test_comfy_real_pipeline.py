"""Phase 3 acceptance on real hardware: the REAL ComfyUI + Stable Diffusion 1.5 and the REAL Blender, through the API.

Skips itself until both engines (and an NVIDIA GPU) are installed:  python scripts/fetch_models.py

What only this test can show: the AI concept art reaches the character gate, the picked option's colours drive the
3D characters, and ComfyUI and Blender take turns on one 4 GB GPU without running out of memory.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from core.blender import find_blender
from core.comfy import find_comfyui
from core.hardware import detect_vram_mb
from core.modelstore import models_root
from services.orchestrator.concepts import apply_palette

pytestmark = pytest.mark.e2e
needs_both = pytest.mark.skipif(
    find_comfyui() is None or not find_blender().supported or not detect_vram_mb()
    or not (models_root() / "comfy-models/checkpoints/v1-5-pruned-emaonly.safetensors").exists(),
    reason="needs ComfyUI + SD 1.5 + Blender + an NVIDIA GPU (python scripts/fetch_models.py)")

BRIEF = {"name": "Real Engines Film", "brief": "A cheerful barista robot and a rushed customer share a funny moment.",
         "duration_seconds": 6, "style": "friendly 3D cartoon", "voice": False, "music": False}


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


@needs_both
async def test_real_ai_concepts_drive_real_3d_characters_and_the_film_completes(blender_client, monkeypatch):
    monkeypatch.setenv("COMFYUI_URL", "")  # managed mode: the gateway starts the real engine itself
    client = blender_client
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    await client.post(f"/api/v1/projects/{pid}/generate",
                      json={"quality": "preview", "resolution": "320x180", "auto_approve": False})
    await until(client, pid, lambda s: s["awaiting"] == "story")
    await client.post(f"/api/v1/projects/{pid}/artifacts/story/approve")
    s = await until(client, pid, lambda s: s["awaiting"] == "characters" and s["run_state"] == "awaiting_approval")

    assert not any("AI concept art" in w for w in s["warnings"]), s["warnings"]
    for ch in s["characters"]:
        assert ch["concept_source"] == "ai" and len(ch["concept_options"]) == 3, ch["name"]
        img = await client.get(f"/api/v1/projects/{pid}/files/{ch['concept_image']}")
        assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
        for variant, option in zip(ch["variants"], ch["concept_options"], strict=True):
            assert variant == apply_palette(variant, option["palette"], ch["kind"])
        print(f"\n{ch['name']}: {ch['concept_image']}  palettes={[list(o['palette'].values()) for o in ch['concept_options']]}")

    first = s["characters"][0]
    assert (await client.post(f"/api/v1/projects/{pid}/characters/{first['id']}/select", json={"variant": 2})).status_code == 200
    assert (await client.post(f"/api/v1/projects/{pid}/artifacts/characters/approve")).status_code == 200
    s = await until(client, pid, lambda s: s["awaiting"] == "scenes")
    locked = next(c for c in s["characters"] if c["id"] == first["id"])
    assert locked["identity"] == locked["variants"][2]

    # approve the remaining gates (scenes, preview) and let the 3D film render while the AI engine's memory is handed back
    for gate in ("scenes", "preview"):
        s = await until(client, pid, lambda s, g=gate: s["awaiting"] == g or s["run_state"] in ("completed", "failed"))
        if s["run_state"] == "completed":
            break
        await client.post(f"/api/v1/projects/{pid}/artifacts/{gate}/approve")
    s = await until(client, pid, lambda s: s["run_state"] in ("completed", "failed"), timeout=1800)
    assert s["run_state"] == "completed", s["error"]
    assert s["final_output"]["video"].endswith(".mp4")
