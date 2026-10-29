"""Phase 2 acceptance through the API: the real pipeline renders a 3D film; without Blender it still delivers,
in 2D, and says so.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from core.blender import find_blender

pytestmark = pytest.mark.e2e
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")

BRIEF = {
    "name": "3D Acceptance Film",
    "brief": "A cheerful barista robot and a rushed customer share a funny moment in a coffee shop.",
    "duration_seconds": 6,
    "style": "friendly 3D cartoon",
    "voice": True,
    "music": True,
}


async def run(client, *, resolution="480x270", timeout=900, samples: list[float] | None = None):
    pid = (await client.post("/api/v1/projects", json=BRIEF)).json()["id"]
    r = await client.post(f"/api/v1/projects/{pid}/generate",
                          json={"quality": "preview", "resolution": resolution, "auto_approve": True})
    assert r.status_code == 200
    end = time.time() + timeout
    while time.time() < end:
        s = (await client.get(f"/api/v1/projects/{pid}/status")).json()
        if samples is not None and s["run_state"] == "running":
            samples.append(s["progress"])
        if s["run_state"] in ("completed", "failed"):
            return pid, s
        await asyncio.sleep(0.5)
    raise AssertionError(f"run did not finish within {timeout}s")


async def read_json(client, pid, rel):
    r = await client.get(f"/api/v1/projects/{pid}/files/{rel}")
    assert r.status_code == 200, rel
    return json.loads(r.content)


@needs_blender
async def test_the_pipeline_renders_a_3d_film_with_3d_review_images_and_a_full_bill_of_materials(blender_client):
    seen: list[float] = []
    pid, s = await run(blender_client, samples=seen)
    assert s["run_state"] == "completed", s["error"]
    # The status bar must move *during* the 3D render, not jump between stages: more distinct values than the
    # 13 pipeline steps alone could produce.
    assert len({round(v, 3) for v in seen}) > 13, sorted(set(seen))
    manifest = await read_json(blender_client, pid, s["final_output"]["manifest"])
    assert manifest["render"]["engine"] == "3d", manifest["render"]
    prov = manifest["providers"]
    for cap in ("character.concept_sheet", "character.expression_sheet", "scene.concept", "shot.still",
                "render.shot"):
        assert prov[cap] == "forge-blender", (cap, prov.get(cap))
    # the Previs gate's video: a Godot animatic when Godot is installed (Phase 5), else Blender's playblast
    from core.godot import find_godot

    if find_godot().supported:
        assert prov["previs.render"] == "forge-previs" and prov["scene.layout"] == "forge-blender"
    else:
        assert prov["render.playblast"] == "forge-blender"
    assert prov["assemble.film"] == "forge-assembly"
    assert not any("3D render unavailable" in w for w in manifest["warnings"])
    assert abs(manifest["duration"] - sum(sh["duration"] for sh in s["shots"])) < 0.4
    lic = await read_json(blender_client, pid, s["final_output"]["licenses"])
    names = {c["name"]: c for c in lic["components"]}
    assert "Blender" in names["forge-blender"]["engine"] and lic["violations"] == []
    hdris = [c for c in lic["components"] if c["kind"] == "asset"]
    assert all(c["spdx"] == "CC0-1.0" for c in hdris)  # present when the asset library is installed
    ir = await read_json(blender_client, pid, s["artifacts"]["ir"])
    assert ir["ir_version"] == "2.0" and len(ir["shots"]) == len(s["shots"])


async def test_without_blender_the_film_is_delivered_in_2d_with_a_visible_warning(tmp_path, monkeypatch):
    from tests.conftest import _running_app

    monkeypatch.setenv("BLENDER_BINARY", str(tmp_path / "missing" / "blender.exe"))
    async with _running_app(tmp_path, monkeypatch, servers=True, tier="T3") as client:
        pid, s = await run(client, resolution="320x180", timeout=300)
    assert s["run_state"] == "completed", s["error"]
    assert any("3D render unavailable" in w and "2D fallback" in w for w in s["warnings"])
    assert s["final_output"]["video"].endswith(".mp4")
