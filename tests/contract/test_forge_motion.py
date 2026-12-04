"""forge-motion as a real MCP server subprocess behind the gateway, on a synthetic motion library.

The server must: plan a shot so the renderer's schema accepts it and every actor has a stand-in; report the
foot-sliding QC per actor; answer text-to-motion from the library and *say so*; reject bad input before doing
any work; and degrade (not crash) without a library.
"""

from __future__ import annotations

import pytest

from core.errors import ErrorCode, ProviderInvocationError
from forge_blender_runtime import RUNTIME_VERSION
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_servers.blender.schemas import ShotSpec
from tests.fixtures.motion_lib import build_library
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.contract


async def provider(tmp_path, monkeypatch, *, library: bool = True) -> ManifestProvider:
    from core import config

    assets = tmp_path / "assets"
    if library:
        build_library(assets)
    monkeypatch.setenv("ASSET_LIBRARY", str(assets))
    config.get_settings.cache_clear()
    variables = {**default_variables(), "DATA_DIR": str(tmp_path / "data")}
    return ManifestProvider({m.name: m for m in load_manifests(variables=variables)}["forge-motion"])


@pytest.fixture
async def motion_server(tmp_path, monkeypatch):
    p = await provider(tmp_path, monkeypatch)
    yield p
    await p.aclose()


async def test_health_reports_the_library_and_that_text_to_motion_is_not_generative(motion_server):
    h = await motion_server.health()
    assert h["status"] == "healthy" and h["library"]["clips"] == 7
    assert h["text_to_motion"] == {"generative": None, "fallback": "library-search"}
    # the library, the planner's code and the runtime are all part of the cache key
    assert "+motionlib-synthetic01+plan-" in h["provider_version"]
    assert h["provider_version"].endswith(f"+rt-{RUNTIME_VERSION}")


async def test_plan_shot_attaches_library_motion_and_reports_foot_qc_for_every_actor(motion_server):
    shot = specs(demo_storyboard())[0]
    shot["actors"][0]["action"] = "walk_in"
    shot["actors"][1]["action"] = "think"
    out = await motion_server.invoke("motion.plan", {"shot3d": shot})
    planned = ShotSpec.model_validate(out["shot3d"]).runtime()  # what forge-blender will accept
    walker, thinker = planned["actors"]
    assert walker["motion"]["travel"] is not None and walker["procedural"] == "walk_in"
    assert "motion" not in thinker and thinker["procedural"] == "think"
    assert [r["source"] for r in out["actors"]] == ["library", "procedural"]
    assert {q["character"] for q in out["qc"]} == {walker["character"], thinker["character"]}
    assert all({"pass", "slide_p95", "pivot_slip_p95", "lock_unreached_frames"} <= set(q) for q in out["qc"])
    assert out["assets_used"] == [{"id": "synthetic-pack", "license": {"class": "permissive", "spdx": "CC0-1.0",
                                                                       "engine": "synthetic test clip"}}]


async def test_analyze_shot_judges_the_shot_as_it_would_render(motion_server):
    shot = specs(demo_storyboard())[0]
    shot["actors"][0]["action"] = "walk_in"  # procedural walk-in: the Phase-2 animator skates
    out = await motion_server.invoke("motion.qc", {"shot3d": shot})
    assert not out["qc"][0]["pass"] and out["metrics"]["qc_failed"] == [shot["actors"][0]["character"]]


async def test_text_to_motion_answers_from_the_library_and_says_so(motion_server):
    out = await motion_server.invoke("motion.text", {"text": "she picks up the parcel", "duration_s": 3})
    assert out["action"] == "pick_up" and out["generator"] == "library-search" and "licensed" in out["note"]
    out = await motion_server.invoke("motion.text", {"text": "he waters the garden", "duration_s": 3})
    assert out["action"] is None and out["clip"] == "water_plants"


async def test_search_and_get_clip(motion_server):
    out = await motion_server.invoke("motion.search", {"query": "rushes in", "limit": 3})
    assert out["clips"][0]["id"] == "jog" and "rot" not in out["clips"][0]  # metadata only
    clip = (await motion_server.invoke("motion.clip", {"clip_id": "jog"}))["clip"]
    assert clip["format"] == "animationforge.clip/1" and clip["travel_speed"] == 3.7


@pytest.mark.parametrize(("capability", "payload"), [
    ("motion.search", {"query": "x", "limit": 0}),
    ("motion.search", {"query": "x" * 301}),
    ("motion.clip", {"clip_id": "nope"}),
    ("motion.text", {"text": ""}),
    ("motion.text", {"text": "walk", "duration_s": 500}),
    ("motion.text", {"text": "xyzzy plugh"}),
    ("motion.plan", {"shot3d": {"id": "s"}}),
])
async def test_bad_input_is_invalid_input(motion_server, capability, payload):
    with pytest.raises(ProviderInvocationError) as e:
        await motion_server.invoke(capability, payload)
    assert e.value.details["code"] == ErrorCode.INVALID_INPUT.value


async def test_without_a_library_the_server_degrades_and_planning_falls_back_to_procedural(tmp_path, monkeypatch):
    p = await provider(tmp_path, monkeypatch, library=False)
    try:
        h = await p.health()
        assert h["status"] == "degraded" and "fetch_assets" in h["library"]["note"]
        shot = specs(demo_storyboard())[0]
        out = await p.invoke("motion.plan", {"shot3d": shot})
        assert all(r["source"] == "procedural" for r in out["actors"])
        assert all("procedural" in a and "motion" not in a for a in out["shot3d"]["actors"])
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("motion.text", {"text": "dance"})
        assert e.value.details["code"] == ErrorCode.ENGINE_UNAVAILABLE.value
    finally:
        await p.aclose()
