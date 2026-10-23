"""forge-blender against the real pinned Blender (skips itself when Blender 5.2 is not installed).

* concept / expression / turnaround sheets and a shot video come back as valid files of the right shape;
* the character exports as a rigged GLB (for the web 3D viewer);
* Phase 2 acceptance: editing one dialogue line re-renders exactly one shot — verified via cache hits;
* a missing Blender is a clean ENGINE_UNAVAILABLE, never a hang or a crash.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from core.blender import find_blender
from core.errors import ErrorCode, ProviderInvocationError
from forge_gateway.cache import ResultCache
from forge_gateway.circuit import BreakerBoard
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_gateway.registry import MCPRegistry
from forge_gateway.router import MCPRouter
from tests.fixtures.story3d import demo_storyboard, edit_line, identities, specs, tiny

pytestmark = pytest.mark.integration
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed "
                                   "(python scripts/fetch_models.py --only blender-5.2.2-<platform>)")


def provider(data_dir: Path) -> ManifestProvider:
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(data_dir)})}
    return ManifestProvider(manifests["forge-blender"])


@pytest.fixture
def work(tmp_path) -> Path:
    d = tmp_path / "data" / "projects" / "p1"
    d.mkdir(parents=True)
    return d


@pytest.fixture
async def blender(tmp_path, work):
    p = provider(tmp_path / "data")
    yield p
    await p.aclose()


def busy(path: str) -> float:
    """Pixel standard deviation: a blank or single-colour render scores ~0."""
    return sum(ImageStat.Stat(Image.open(path).convert("L")).stddev)


@needs_blender
async def test_concept_and_expression_sheets_are_real_3d_renders(blender, work):
    sb = demo_storyboard()
    ident = identities(sb)["pip"]
    out = await blender.invoke("character.concept_sheet", {
        "variants": [ident, {**ident, "primary": "#3A86FF"}, {**ident, "primary": "#06D6A0"}],
        "out_path": str(work / "concepts.png"), "label": "Pip"})
    img = Image.open(out["path"])
    assert img.size == (900, 476) and busy(out["path"]) > 20 and out["_artifacts"][0]["mime"] == "image/png"
    exp = await blender.invoke("character.expression_sheet", {"identity": identities(sb)["amara"],
                                                              "out_path": str(work / "expressions.png")})
    assert Image.open(exp["path"]).size == (260 * 6, 340)


@needs_blender
async def test_character_exports_a_rigged_glb_and_a_turnaround(blender, work):
    ident = identities(demo_storyboard())["juno"]
    out = await blender.invoke("character.build", {"identity": ident, "out_path": str(work / "juno_turn.png"),
                                                   "glb_path": str(work / "juno.glb")})
    data = (work / "juno.glb").read_bytes()
    assert data[:4] == b"glTF" and struct.unpack("<I", data[4:8])[0] == 2  # glTF 2.0 binary
    length = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + length])
    assert doc["skins"] and len(doc["skins"][0]["joints"]) == len(out["skeleton"]) == 21
    assert Image.open(out["path"]).size == (320 * 4, 460)


@needs_blender
async def test_render_shot_returns_an_mp4_of_the_shot_length(blender, work):
    spec = tiny(specs(demo_storyboard())[1], 1.0)
    out = await blender.invoke("render.shot", {"shot3d": spec, "out_path": str(work / "s.mp4"), "fps": 8,
                                               "resolution": [256, 144], "quality": "preview"})
    assert out["frames"] == 8 and abs(out["duration"] - 1.0) < 0.15
    assert out["_artifacts"][0]["mime"] == "video/mp4" and out["engine"] == "blender-eevee"
    assert out["provider_version"].startswith("0.1.0+blender-5.2")


@needs_blender
async def test_changing_one_dialogue_line_rerenders_exactly_one_shot(tmp_path, work):
    """Phase 2 acceptance: the result cache is keyed by each shot's self-contained spec."""
    p = provider(tmp_path / "data")
    reg = MCPRegistry()
    reg.register(p)
    router = MCPRouter(reg, breakers=BreakerBoard(), cache=ResultCache(tmp_path / "cache"))
    try:
        async def render_all(sb, tag):
            results = []
            for i, spec in enumerate(specs(sb)[:3]):
                results.append(await router.invoke("render.playblast", {
                    "shot3d": tiny(spec, 0.5), "out_path": str(work / tag / f"s{i}.mp4"), "fps": 4,
                    "resolution": [160, 90]}))
            return [r.get("_cache") == "hit" for r in results]

        sb = demo_storyboard()
        assert await render_all(sb, "v1") == [False, False, False]
        edited = edit_line(sb, 1, "Pip, I changed exactly this one line.")
        assert await render_all(edited, "v2") == [True, False, True]  # only shot 1 is rendered again
        assert all((work / "v2" / f"s{i}.mp4").stat().st_size > 0 for i in range(3))
    finally:
        await reg.aclose()


async def test_a_missing_blender_is_a_clean_engine_unavailable(tmp_path, work, monkeypatch):
    from core import config

    monkeypatch.setenv("BLENDER_BINARY", str(tmp_path / "no-blender.exe"))
    config.get_settings.cache_clear()
    p = provider(tmp_path / "data")
    try:
        assert (await p.health())["status"] == "unhealthy"
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("render.shot", {"shot3d": tiny(specs(demo_storyboard())[0], 0.5),
                                           "out_path": str(work / "x.mp4")})
        assert e.value.details["code"] == ErrorCode.ENGINE_UNAVAILABLE.value
        assert "fetch_models.py" in str(e.value)
    finally:
        await p.aclose()
        config.get_settings.cache_clear()
