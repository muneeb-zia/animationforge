"""forge-comfy against the REAL pinned ComfyUI + Stable Diffusion 1.5 (skips itself until they are installed).

These are the checks the fake engine cannot make: the engine really starts on this GPU and driver, it accepts every
flag we launch it with, every node our workflows use exists in it, and the pictures it makes are valid, different per
seed, reproducible for a seed, and produced within the memory of a 4 GB card.

Install:  python scripts/fetch_models.py     (picks the ComfyUI build that matches the NVIDIA driver)
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

from core.comfy import find_comfyui
from core.hardware import detect_vram_mb
from core.modelstore import models_root
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_servers.comfy.catalog import Catalog
from forge_servers.comfy.process import ComfyRuntime, launch_args

pytestmark = pytest.mark.integration
CHECKPOINT = "comfy-models/checkpoints/v1-5-pruned-emaonly.safetensors"
needs_comfy = pytest.mark.skipif(
    find_comfyui() is None or not (models_root() / CHECKPOINT).exists() or not detect_vram_mb(),
    reason="ComfyUI + SD 1.5 not installed, or no NVIDIA GPU (python scripts/fetch_models.py)")
WORKFLOWS = Path(__file__).resolve().parents[2] / "forge_servers" / "comfy" / "workflows"


def gpu_used_mb() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=15).stdout
    return int(out.strip().splitlines()[0])


@needs_comfy
def test_the_pinned_build_accepts_every_flag_we_launch_it_with(tmp_path):
    """Flags were read from ComfyUI's master branch; this checks them against the build we actually ship."""
    install = find_comfyui()
    assert install is not None
    help_text = subprocess.run([str(install.python), "-s", str(install.main), "--help"], capture_output=True, text=True,
                               timeout=300, cwd=str(install.root)).stdout
    cmd = launch_args(install, port=1, scratch=tmp_path, extra_models=tmp_path / "x.yaml")
    flags = sorted({a for a in cmd if a.startswith("--")})
    missing = [f for f in flags if f not in help_text]
    assert not missing, f"this ComfyUI build does not know {missing}"
    print(f"\nComfyUI {install.version} ({install.source}) accepts all {len(flags)} launch flags")


@needs_comfy
async def test_every_node_our_workflows_use_exists_in_the_real_engine():
    runtime = ComfyRuntime()
    try:
        client = await runtime.client()
        info = await client.object_info()
        stats = await client.system_stats()
        print(f"\ndevice: {stats['devices'][0]['name']}  vram_total={stats['devices'][0]['vram_total'] // 2**20} MiB")
        problems = []
        for wf in Catalog.load(WORKFLOWS).workflows:
            for node_id, node in wf.graph.items():
                cls = node["class_type"]
                if cls not in info:
                    problems.append(f"{wf.id}: node {node_id} uses '{cls}', which this ComfyUI does not have")
                    continue
                accepted = set(info[cls]["input"].get("required", {})) | set(info[cls]["input"].get("optional", {}))
                for name in node["inputs"]:
                    if name not in accepted:
                        problems.append(f"{wf.id}: {cls}.{name} is not an input of this ComfyUI's node")
        assert not problems, "\n".join(problems)
        ckpts = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        assert "v1-5-pruned-emaonly.safetensors" in ckpts, f"ComfyUI cannot see our checkpoint: {ckpts}"
    finally:
        await runtime.stop()


@needs_comfy
async def test_concept_options_on_this_gpu(tmp_path, monkeypatch):
    work = tmp_path / "data" / "projects" / "p1"
    work.mkdir(parents=True)
    monkeypatch.setenv("COMFYUI_URL", "")  # managed mode: the server starts the real engine itself
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    try:
        health = await p.health()
        assert health["status"] == "healthy", health
        subject = "a friendly orange robot barista wearing an apron"
        t0 = time.perf_counter()
        out = await p.invoke("concept.character", {"prompt": subject, "style": "pixar_like", "seeds": [101, 102, 103],
                                                   "out_path": str(work / "concepts.png")})
        first = time.perf_counter() - t0
        sheet = Image.open(out["path"])
        assert sheet.width >= 3 * 256 and sheet.height > 256
        palettes = [o["palette"] for o in out["options"]]
        assert len({tuple(p.values()) for p in palettes}) == 3  # three different looks
        after = gpu_used_mb()
        print(f"\nconcept sheet {sheet.size}, {out['metrics']['seconds_per_image']} s/image, first call {first:.0f} s "
              f"(incl. engine start + weight load), GPU used after the call: {after} MiB")
        assert after < 1500, "weights should have been handed back to the GPU budget on a small card"
        # reproducibility: the same seed again is the same picture up to GPU nondeterminism (and is a cache-free call)
        again = await p.invoke("concept.character", {"prompt": subject, "style": "pixar_like", "seeds": [101],
                                                     "out_path": str(work / "again.png")})
        a = Image.open(out["path"]).crop((0, 56, 384, 56 + 384)).convert("RGB")
        b = Image.open(again["path"]).crop((0, 56, 384, 56 + 384)).convert("RGB")
        assert ImageStat.Stat(ImageChops.difference(a, b)).mean[0] < 6, "same seed should give (nearly) the same image"
        (work / "report.json").write_text(json.dumps({"seconds_per_image": out["metrics"]["seconds_per_image"],
                                                      "first_call_s": round(first, 1), "gpu_after_mib": after}))
    finally:
        await p.aclose()


@needs_comfy
async def test_texture_is_seamless_on_the_real_engine(tmp_path, monkeypatch):
    work = tmp_path / "data" / "projects" / "p1"
    work.mkdir(parents=True)
    monkeypatch.setenv("COMFYUI_URL", "")
    manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}
    p = ManifestProvider(manifests["forge-comfy"])
    try:
        out = await p.invoke("image.texture", {"prompt": "weathered red brick wall", "seed": 7, "size": 512,
                                               "out_path": str(work / "tex.png")})
        img = Image.open(out["path"])
        assert img.size == (512, 512)
        assert out["metrics"]["seam_after"] < 25, out["metrics"]  # a visible seam on a photo-like texture is > 40
        assert out["workflow"] == "texture_tileable_sd15@1.0.0"
    finally:
        await p.aclose()
