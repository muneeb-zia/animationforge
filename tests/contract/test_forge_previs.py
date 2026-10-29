"""forge-previs as a real MCP server subprocess driving the real Godot (skips itself when Godot is not installed).

What only the real engine can show: it starts on this GPU, plays our scene file, writes every frame, the picture is
not blank, shots cut where the compiler said, and a flagged overlap is visibly red on screen.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from core.errors import ErrorCode, ProviderInvocationError
from core.godot import find_godot
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from services.previs import compile as pc
from services.render.ffmpeg import ffmpeg_exe, probe_duration
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.contract
needs_godot = pytest.mark.skipif(not find_godot().supported, reason="Godot 4.7 not installed (fetch_models.py)")


def provider(tmp_path) -> ManifestProvider:
    variables = {**default_variables(), "DATA_DIR": str(tmp_path / "data")}
    return ManifestProvider({m.name: m for m in load_manifests(variables=variables)}["forge-previs"])


@pytest.fixture
async def previs(tmp_path):
    (tmp_path / "data" / "projects" / "p1").mkdir(parents=True)
    p = provider(tmp_path)
    yield p
    await p.aclose()


def write(tmp_path, *, crate: bool = False, seconds=2.0, shots=1, size=(320, 180)):
    work = tmp_path / "data" / "projects" / "p1"
    ins = []
    for i, spec in enumerate(specs(demo_storyboard())[:shots]):
        spec["duration_s"] = seconds
        spec["camera"]["keys"] = spec["camera"]["keys"][:1]
        for a in spec["actors"]:
            a.update(action="idle", procedural="idle")
        spec["dialogue"] = [{"character": spec["actors"][0]["character"], "start": 0.2, "end": 1.5, "text": "Hello",
                             "mouth": None}]
        layout = [{"name": "crate", "min": [-0.3, -0.3, 0.0], "max": [0.3, 0.3, 1.0]}] if crate else []
        ins.append(pc.ShotInput(spec, i * seconds, layout))
    c = pc.compile_previs(ins, fps=12, size=size)
    (work / "previs.json").write_text(json.dumps(c.document))
    (work / "tracks.bin").write_bytes(c.tracks)
    return work, c


def frame(video, t, tmp_path):
    out = tmp_path / f"f{t}.png"
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", str(out)],
                   check=True)
    from PIL import Image

    return Image.open(out).convert("RGB")


@needs_godot
async def test_health_reports_the_engine_and_its_version(previs):
    h = await previs.health()
    assert h["status"] == "healthy" and h["engines"]["godot"]["version"].startswith("4.7")
    assert h["provider_version"].startswith("0.1.0+godot-4.7") and "+rt-" in h["provider_version"]


@needs_godot
async def test_a_previs_renders_to_an_mp4_of_the_right_size_and_length_with_every_frame(previs, tmp_path):
    work, c = write(tmp_path, shots=2)
    out = await previs.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                               "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
    assert out["frames"] == 48 and abs(out["duration"] - 4.0) < 0.1 and out["engine"] == "godot-previs"
    assert out["metrics"]["width"] == 320 and out["metrics"]["height"] == 180 and out["metrics"]["fps"] == 12
    assert out["_artifacts"][0]["mime"] == "video/mp4"
    assert abs(probe_duration(str(work / "p.mp4")) - 4.0) < 0.1
    print(f"\n{out['metrics']['frames']} frames in {out['metrics']['render_seconds']} s "
          f"({out['metrics']['frames_per_second']} frames/s)")


@needs_godot
async def test_the_picture_is_a_lit_scene_with_the_shot_cut_where_the_compiler_said(previs, tmp_path):
    work, _ = write(tmp_path, shots=2)
    await previs.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                          "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
    from PIL import ImageStat

    a, b = frame(work / "p.mp4", 0.5, tmp_path), frame(work / "p.mp4", 2.5, tmp_path)
    assert sum(ImageStat.Stat(a).stddev) > 15 and sum(ImageStat.Stat(b).stddev) > 15  # not blank, has content
    from PIL import ImageChops

    assert ImageChops.difference(a, b).getbbox() is not None  # shot 1 and shot 2 are different pictures


@needs_godot
async def test_a_flagged_overlap_is_visible_on_screen_as_a_red_prop_and_a_warning_line(previs, tmp_path):
    work, c = write(tmp_path, crate=True)
    # stand a character in the crate so the report flags it for the whole shot
    assert c.overlaps, "the fixture must produce an overlap"
    await previs.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                          "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
    img = frame(work / "p.mp4", 1.0, tmp_path)
    red = sum(1 for r, g, b in img.getdata() if r > 200 and g < 110 and b < 110)
    assert red > 40  # the warning text and/or the red-glowing prop


@needs_godot
async def test_an_identical_request_is_served_from_the_cache_with_the_file_restored(tmp_path):
    from forge_gateway.cache import ResultCache
    from forge_gateway.circuit import BreakerBoard
    from forge_gateway.registry import MCPRegistry
    from forge_gateway.router import MCPRouter

    (tmp_path / "data" / "projects" / "p1").mkdir(parents=True)
    work, _ = write(tmp_path)
    p = provider(tmp_path)
    reg = MCPRegistry()
    reg.register(p)
    router = MCPRouter(reg, breakers=BreakerBoard(), cache=ResultCache(tmp_path / "cache"))
    payload = {"previs_path": str(work / "previs.json"), "tracks_path": str(work / "tracks.bin"),
               "out_path": str(work / "a.mp4")}
    try:
        first = await router.invoke("previs.render", payload)
        second = await router.invoke("previs.render", {**payload, "out_path": str(work / "b.mp4")})
    finally:
        await p.aclose()
    assert first.get("_cache") != "hit" and second.get("_cache") == "hit"
    assert (work / "b.mp4").is_file() and (work / "b.mp4").stat().st_size == (work / "a.mp4").stat().st_size


@pytest.mark.parametrize("damage", ["json", "schema", "short_binary", "crf"])
async def test_bad_input_is_invalid_input_and_never_starts_the_engine(previs, tmp_path, damage):
    work, c = write(tmp_path)
    payload = {"previs_path": str(work / "previs.json"), "tracks_path": str(work / "tracks.bin"),
               "out_path": str(work / "p.mp4")}
    if damage == "json":
        (work / "previs.json").write_text("{not json")
    elif damage == "schema":
        (work / "previs.json").write_text(json.dumps({**c.document, "schema": "other/1"}))
    elif damage == "short_binary":
        (work / "tracks.bin").write_bytes(c.tracks[:-8])
    else:
        payload["crf"] = 99
    with pytest.raises(ProviderInvocationError) as e:
        await previs.invoke("previs.render", payload)
    assert e.value.details["code"] == ErrorCode.INVALID_INPUT.value
    assert not (work / "p.mp4").exists()


async def test_without_godot_the_server_says_how_to_install_it_and_the_pipeline_can_fall_back(tmp_path, monkeypatch):
    from core import config

    monkeypatch.setenv("GODOT_BINARY", str(tmp_path / "no-godot.exe"))
    config.get_settings.cache_clear()
    (tmp_path / "data" / "projects" / "p1").mkdir(parents=True)
    work, _ = write(tmp_path)
    p = provider(tmp_path)
    try:
        assert (await p.health())["status"] == "unhealthy"
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                             "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
        assert e.value.details["code"] == ErrorCode.ENGINE_UNAVAILABLE.value and "fetch_models.py" in str(e.value)
    finally:
        await p.aclose()
        config.get_settings.cache_clear()
