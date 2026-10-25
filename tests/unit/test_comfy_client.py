"""ComfyClient against the protocol-faithful fake: submit, progress, outputs, and every way a job can go wrong."""

from __future__ import annotations

import asyncio
import io

import pytest
from PIL import Image

from core.errors import ErrorCode
from core.hardware import Tier
from forge_servers.comfy.catalog import Catalog
from forge_servers.comfy.client import ComfyClient, ComfyError
from tests.fixtures.fake_comfy import FakeComfy

pytestmark = pytest.mark.unit


@pytest.fixture
def fake():
    f = FakeComfy().start()
    yield f
    f.stop()


@pytest.fixture
async def client(fake):
    c = ComfyClient(fake.url)
    yield c
    await c.aclose()


def graph(seed=1, prompt="a robot", w=320, h=256, steps=8, ckpt=None):
    from pathlib import Path

    wf = Catalog.load(Path(__file__).resolve().parents[2] / "forge_servers" / "comfy" / "workflows").get("concept_art_sd15")
    g = wf.instantiate({"prompt": prompt, "seed": seed, "width": w, "height": h, "steps": steps}, tier=Tier.T1)
    if ckpt:
        g["1"]["inputs"]["ckpt_name"] = ckpt
    return g


def pixels(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGB")


async def test_a_job_returns_the_decoded_image_and_it_is_the_one_we_asked_for(client, fake):
    (img,) = await client.run(graph(seed=7, w=320, h=256))
    assert pixels(img.data).size == (320, 256) and img.filename.endswith(".png")
    assert fake.submitted[-1]["5"]["inputs"]["seed"] == 7  # the parameter reached the sampler node
    same = (await client.run(graph(seed=7, w=320, h=256)))[0]
    other = (await client.run(graph(seed=8, w=320, h=256)))[0]
    assert same.data == img.data and other.data != img.data  # deterministic per graph, different per seed


async def test_progress_is_monotonic_ends_at_one_and_names_the_step(client):
    seen: list[tuple[float, str]] = []

    async def on_progress(fraction: float, message: str) -> None:
        seen.append((fraction, message))

    await client.run(graph(steps=8), progress=on_progress)
    fractions = [f for f, _ in seen]
    assert fractions == sorted(fractions) and 0 < fractions[0] and fractions[-1] <= 1.0
    assert any("sampling 4/8" in m for _, m in seen)


async def test_a_validation_rejection_names_the_node_and_maps_a_missing_model_to_engine_unavailable(client):
    with pytest.raises(ComfyError) as e:
        await client.run(graph(ckpt="not-installed.safetensors"))
    assert e.value.code == ErrorCode.ENGINE_UNAVAILABLE
    assert "ckpt_name" in str(e.value) and "CheckpointLoaderSimple" in str(e.value)


async def test_an_unknown_node_is_an_engine_error_not_a_crash(client):
    g = graph()
    g["6"]["class_type"] = "NoSuchNode"
    with pytest.raises(ComfyError) as e:
        await client.run(g)
    assert e.value.code == ErrorCode.ENGINE_ERROR and "NoSuchNode" in str(e.value)


async def test_an_error_while_executing_is_reported_with_the_engines_own_message(client, fake):
    fake.fail_next = "execution_error"
    with pytest.raises(ComfyError) as e:
        await client.run(graph())
    assert e.value.code == ErrorCode.ENGINE_ERROR and "CUDA out of memory" in str(e.value)
    assert (await client.run(graph()))[0].data  # the engine is still usable afterwards


async def test_a_job_that_never_finishes_times_out_and_is_interrupted(client, fake):
    fake.hang = True
    with pytest.raises(TimeoutError):
        await client.run(graph(), timeout=0.4)
    assert fake.interrupts, "the engine must be told to stop, or it keeps burning the GPU for nobody"


async def test_cancelling_the_caller_interrupts_the_engine(client, fake):
    fake.hang = True
    task = asyncio.create_task(client.run(graph()))
    await asyncio.sleep(0.3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.1)
    assert fake.interrupts


async def test_wait_ready_succeeds_for_a_live_engine_and_times_out_for_a_dead_port(client):
    stats = await client.wait_ready(timeout=5)
    assert stats["devices"][0]["name"].startswith("cuda")
    dead = ComfyClient("http://127.0.0.1:9")
    try:
        with pytest.raises(ComfyError) as e:
            await dead.wait_ready(timeout=0.6)
        assert e.value.code == ErrorCode.ENGINE_UNAVAILABLE
    finally:
        await dead.aclose()


async def test_free_upload_and_node_listing(client, fake):
    await client.free(unload_models=True)
    assert fake.frees == [{"unload_models": True, "free_memory": True}]
    name = await client.upload_image("frame_001.png", b"\x89PNG fake")
    assert name == "frame_001.png" and fake.uploads == ["frame_001.png"]
    info = await client.object_info()
    assert "KSampler" in info and info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]


async def test_a_corrupt_output_is_rejected_not_passed_downstream(client, fake):
    fake.corrupt_output = True
    with pytest.raises(ComfyError, match="not a valid image"):
        await client.run(graph())
