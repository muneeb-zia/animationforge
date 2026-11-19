"""forge-comfy through the real gateway: a real MCP server subprocess talking to a protocol-faithful fake ComfyUI.

These prove the server's own behaviour (parameter handling, licence gate, error mapping, progress, caching, VRAM
release). That the actual ComfyUI + Stable Diffusion produce good images is proven by the integration tests, which
skip themselves until ComfyUI is installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from core.errors import ErrorCode, ProviderInvocationError
from forge_gateway import context
from forge_gateway.cache import ResultCache
from forge_gateway.circuit import BreakerBoard
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_gateway.registry import MCPRegistry
from forge_gateway.router import MCPRouter
from tests.fixtures.fake_comfy import FakeComfy

pytestmark = pytest.mark.contract


@pytest.fixture
def fake():
    f = FakeComfy().start()
    yield f
    f.stop()


def configure(monkeypatch, tmp_path, fake, *, tier="T1", commercial="true", weights=True, url=None):
    models = tmp_path / "models"
    if weights:
        w = models / "comfy-models" / "checkpoints" / "v1-5-pruned-emaonly.safetensors"
        w.parent.mkdir(parents=True)
        w.write_bytes(b"weights")
    monkeypatch.setenv("MODELS_DIR", str(models))
    monkeypatch.setenv("COMFYUI_URL", url if url is not None else fake.url)
    monkeypatch.setenv("WORKER_TIER", tier)
    monkeypatch.setenv("COMMERCIAL_MODE", commercial)
    monkeypatch.setenv("GPU_BUDGET_MB", "-1")
    from core import config, hardware

    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()


@pytest.fixture
def work(tmp_path) -> Path:
    d = tmp_path / "data" / "projects" / "p1"
    d.mkdir(parents=True)
    return d


@pytest.fixture
async def comfy(tmp_path, monkeypatch, fake, work):
    configure(monkeypatch, tmp_path, fake)
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    yield p
    await p.aclose()
    from core import config, hardware

    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()


def code(exc: ProviderInvocationError) -> str:
    return exc.details["code"]


async def test_concept_options_come_back_as_a_labelled_sheet_with_a_palette_per_option(comfy, work, fake):
    out = await comfy.invoke("concept.character", {
        "prompt": "a friendly orange robot barista wearing an apron", "style": "pixar_like", "seeds": [11, 12, 13],
        "out_path": str(work / "concepts.png"), "width": 256, "height": 256, "steps": 8})
    sheet = Image.open(out["path"])
    assert sheet.size == (256 * 3, 256 + 56) and out["_artifacts"][0]["mime"] == "image/png"
    assert [o["seed"] for o in out["options"]] == [11, 12, 13]
    for o in out["options"]:
        assert set(o["palette"]) == {"primary", "secondary", "accent"} and all(c.startswith("#") for c in o["palette"].values())
    assert len({o["palette"]["primary"] for o in out["options"]}) == 3  # three seeds, three different looks
    # the seeds reached the sampler node, and the subject reached the prompt node together with style and framing
    assert [g["5"]["inputs"]["seed"] for g in fake.submitted] == [11, 12, 13]
    text = fake.submitted[0]["2"]["inputs"]["text"]
    assert "orange robot barista" in text and "Pixar" in text and "full body" in text
    assert "extra limbs" in fake.submitted[0]["3"]["inputs"]["text"]
    assert out["workflow"] == "concept_art_sd15@1.0.0"
    assert out["models"][0]["license_class"] == "open-rail"


async def test_progress_is_reported_across_all_options(comfy, work):
    seen: list[tuple[float, str | None]] = []
    token = context.progress_sink.set(lambda p, total, msg: seen.append((p, msg)))
    try:
        await comfy.invoke("concept.character", {"prompt": "a robot", "seeds": [1, 2], "out_path": str(work / "p.png"),
                                                 "width": 256, "height": 256, "steps": 8})
    finally:
        context.progress_sink.reset(token)
    values = [p for p, _ in seen]
    assert values == sorted(values) and values[-1] <= 1.0 and values[0] < 0.5
    assert any("option 2/2" in (m or "") for _, m in seen)


async def test_the_same_request_is_served_from_the_cache_without_touching_the_engine(tmp_path, comfy, work, fake):
    reg = MCPRegistry()
    reg.register(comfy)
    router = MCPRouter(reg, breakers=BreakerBoard(), cache=ResultCache(tmp_path / "cache"))
    payload = {"prompt": "a robot", "seeds": [5], "width": 256, "height": 256, "steps": 8}
    first = await router.invoke("concept.character", {**payload, "out_path": str(work / "a.png")})
    n = len(fake.submitted)
    second = await router.invoke("concept.character", {**payload, "out_path": str(work / "b.png")})
    assert second["_cache"] == "hit" and len(fake.submitted) == n  # no second job
    assert (work / "a.png").read_bytes() == (work / "b.png").read_bytes()
    assert second["options"] == first["options"]
    changed = await router.invoke("concept.character", {**payload, "seeds": [6], "out_path": str(work / "c.png")})
    assert changed.get("_cache") != "hit" and len(fake.submitted) == n + 1


async def test_vram_is_handed_back_after_a_call_on_a_small_gpu(comfy, work, fake):
    await comfy.invoke("concept.character", {"prompt": "x robot", "seeds": [1], "width": 256, "height": 256, "steps": 8,
                                             "out_path": str(work / "f.png")})
    assert fake.frees == [{"unload_models": True, "free_memory": True}]  # tier T1 shares the card with Blender


async def test_textures_report_the_seam_and_have_the_requested_size(comfy, work):
    out = await comfy.invoke("image.texture", {"prompt": "red brick wall", "seed": 3, "size": 256,
                                               "out_path": str(work / "tex.png")})
    assert Image.open(out["path"]).size == (256, 256) and out["metrics"]["seam_after"] >= 0
    assert out["workflow"] == "texture_tileable_sd15@1.0.0"


async def test_backgrounds_default_to_widescreen_and_exclude_people(comfy, work, fake):
    out = await comfy.invoke("image.background", {"prompt": "a cosy coffee shop interior", "out_path": str(work / "bg.png"),
                                                  "width": 448, "height": 256})
    assert Image.open(out["path"]).size == (448, 256)
    assert "no people" in fake.submitted[-1]["2"]["inputs"]["text"]
    assert "people" in fake.submitted[-1]["3"]["inputs"]["text"]


# ── refusals and failures: each has the right code ──────


async def test_flux_dev_is_refused_in_commercial_mode_with_the_licence_as_the_reason(comfy, work, fake):
    with pytest.raises(ProviderInvocationError) as e:
        await comfy.invoke("workflow.run", {"workflow": "concept_art_flux_dev", "params": {"prompt": "a robot"},
                                            "out_path": str(work / "flux.png")})
    assert code(e.value) == ErrorCode.INVALID_INPUT.value  # not a tier message, not an outage
    assert "FLUX.1-dev" in str(e.value) and "COMMERCIAL_MODE" in str(e.value)
    assert fake.submitted == []  # nothing ever reached the engine


async def test_with_commercial_mode_off_flux_is_judged_on_tier_and_files_instead(tmp_path, monkeypatch, fake, work):
    configure(monkeypatch, tmp_path, fake, commercial="false")
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    try:
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("workflow.run", {"workflow": "concept_art_flux_dev", "params": {"prompt": "x"},
                                            "out_path": str(work / "flux.png")})
        assert code(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value and "T3" in str(e.value)
    finally:
        await p.aclose()


async def test_a_workflow_above_the_workers_tier_is_unavailable_before_anything_is_uploaded(comfy, work, fake):
    src = work / "frame.png"
    Image.new("RGB", (64, 64), "red").save(src)
    with pytest.raises(ProviderInvocationError) as e:
        await comfy.invoke("image.restyle", {"image_path": str(src), "prompt": "x", "out_path": str(work / "r.png")})
    assert code(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value and "T2" in str(e.value)
    assert fake.uploads == []


async def test_missing_weights_are_engine_unavailable_with_the_fix(tmp_path, monkeypatch, fake, work):
    configure(monkeypatch, tmp_path, fake, weights=False)
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    try:
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("concept.character", {"prompt": "x", "out_path": str(work / "x.png")})
        assert code(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value and "fetch_models.py --only sd15-emaonly" in str(e.value)
        health = await p.health()
        assert health["status"] == "degraded" and "concept_art_sd15" in health["workflows"]["unavailable"]
    finally:
        await p.aclose()


async def test_an_engine_that_is_not_running_is_engine_unavailable_so_the_router_can_fall_back(tmp_path, monkeypatch, fake, work):
    configure(monkeypatch, tmp_path, fake, url="http://127.0.0.1:9")
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    try:
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("concept.character", {"prompt": "x", "out_path": str(work / "x.png")})
        assert code(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value
    finally:
        await p.aclose()


async def test_an_error_while_sampling_is_engine_error_and_the_server_recovers(comfy, work, fake):
    fake.fail_next = "execution_error"
    with pytest.raises(ProviderInvocationError) as e:
        await comfy.invoke("concept.character", {"prompt": "a robot", "seeds": [1], "width": 256, "height": 256,
                                                 "steps": 8, "out_path": str(work / "e.png")})
    assert code(e.value) == ErrorCode.ENGINE_ERROR.value and "out of memory" in str(e.value).lower()
    ok = await comfy.invoke("concept.character", {"prompt": "a robot", "seeds": [1], "width": 256, "height": 256,
                                                  "steps": 8, "out_path": str(work / "ok.png")})
    assert Image.open(ok["path"]).width == 256


@pytest.mark.parametrize("bad", [
    {"seeds": []}, {"seeds": [1, 2, 3, 4, 5]}, {"seeds": [-1]}, {"style": "oil painting of cats"},
    {"width": 4096}, {"steps": 1000}, {"prompt": "x" * 4000},
])
async def test_bad_arguments_are_invalid_input_and_never_reach_the_engine(comfy, work, fake, bad):
    with pytest.raises(ProviderInvocationError) as e:
        await comfy.invoke("concept.character", {"prompt": "a robot", "out_path": str(work / "b.png"), **bad})
    assert code(e.value) == ErrorCode.INVALID_INPUT.value
    assert fake.submitted == []


async def test_list_workflows_reports_what_can_run_here(comfy):
    out = await comfy.invoke("workflow.list", {})
    rows = {w["id"]: w for w in out["workflows"]}
    assert rows["concept_art_sd15"]["available"] and not rows["restyle_controlnet_sd15"]["available"]
    assert "COMMERCIAL_MODE" in rows["concept_art_flux_dev"]["reason"]
    assert rows["concept_art_sd15"]["params"]["steps"]["max"] == 60


PLATE_WEIGHTS = ("unet/z_image_turbo_int8_convrot.safetensors", "clip/qwen_3_4b_fp4_mixed.safetensors", "vae/ae.safetensors", "upscale_models/RealESRGAN_x4plus.safetensors")


def plate_weights(tmp_path):
    for rel in PLATE_WEIGHTS:
        f = tmp_path / "models" / "comfy-models" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"weights")


async def test_plates_are_painted_sharpened_and_only_repainted_when_their_prompt_changes(tmp_path, comfy, work, fake):
    plate_weights(tmp_path)
    folder = work / "plates"
    plates = [{"name": "door", "prompt": "A heavy door.", "seed": 3}, {"name": "sea", "prompt": "An empty sea.", "seed": 4}]
    first = await comfy.invoke("image.plates", {"plates": plates, "folder": str(folder), "era": "1872", "width": 256 * 2, "height": 256 * 2, "upscale": True, "upscale_size": [512, 512]})
    assert first["painted"] == ["door", "sea"] and (folder / "door.png").is_file()
    paint = fake.submitted[0]
    assert paint["5"]["inputs"]["text"].endswith("A heavy door.") and "1872 period accurate" in paint["5"]["inputs"]["text"] and "no people" in paint["5"]["inputs"]["text"]
    assert paint["8"]["inputs"]["seed"] == 3 and paint["8"]["inputs"]["cfg"] == 1.0
    assert any(g["3"]["class_type"] == "ImageUpscaleWithModel" for g in fake.submitted if "3" in g)
    n = len(fake.submitted)
    again = await comfy.invoke("image.plates", {"plates": plates, "folder": str(folder), "era": "1872", "width": 512, "height": 512, "upscale": True, "upscale_size": [512, 512]})
    assert again["painted"] == [] and sorted(again["kept"]) == ["door", "sea"] and len(fake.submitted) == n
    plates[1]["prompt"] = "A calm sea."
    third = await comfy.invoke("image.plates", {"plates": plates, "folder": str(folder), "era": "1872", "width": 512, "height": 512, "upscale": True, "upscale_size": [512, 512]})
    assert third["painted"] == ["sea"] and third["kept"] == ["door"]


async def test_plate_names_cannot_climb_out_of_the_folder(tmp_path, comfy, work):
    plate_weights(tmp_path)
    with pytest.raises(ProviderInvocationError):
        await comfy.invoke("image.plates", {"plates": [{"name": "../evil", "prompt": "x"}], "folder": str(work / "plates")})


WAN_WEIGHTS = ("unet/wan2.2_ti2v_5B_fp16.safetensors", "clip/umt5_xxl_fp8_e4m3fn_scaled.safetensors", "vae/wan2.2_vae.safetensors")


@pytest.mark.parametrize(("seconds", "frames"), [(1.0, 29), (2.0, 53), (0.2, 9)])
async def test_a_plate_gets_real_motion_at_a_length_wan_can_make(tmp_path, comfy, work, fake, seconds, frames):
    for rel in WAN_WEIGHTS:
        f = tmp_path / "models" / "comfy-models" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"weights")
    Image.new("RGB", (544, 960), (40, 50, 60)).save(work / "ship.png")
    out = await comfy.invoke("video.animate_plate", {"image_path": str(work / "ship.png"), "motion": "The sails flap.", "out_path": str(work / "clip.mp4"), "seconds": seconds, "seed": 5})
    assert (work / "clip.mp4").stat().st_size > 100 and out["frames"] >= 1 and out["workflow"] == "plate_wan_i2v@1.0.0"
    graph = fake.submitted[-1]
    assert graph["8"]["inputs"]["length"] == frames and (frames - 1) % 4 == 0
    assert graph["5"]["inputs"]["text"].startswith("The sails flap.") and graph["9"]["inputs"]["seed"] == 5


async def test_motion_needs_its_weights_and_a_description(comfy, work):
    Image.new("RGB", (544, 960), (40, 50, 60)).save(work / "ship.png")
    with pytest.raises(ProviderInvocationError, match="model files missing"):
        await comfy.invoke("video.animate_plate", {"image_path": str(work / "ship.png"), "motion": "The sails flap.", "out_path": str(work / "c.mp4"), "seconds": 1.0})
    with pytest.raises(ProviderInvocationError, match="what moves"):
        await comfy.invoke("video.animate_plate", {"image_path": str(work / "ship.png"), "motion": "  ", "out_path": str(work / "c.mp4"), "seconds": 1.0})
