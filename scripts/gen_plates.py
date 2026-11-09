"""Paint the plates of a faceless Short with Z-Image Turbo (Apache-2.0) through a local ComfyUI, one model at a time on the 4 GB card.

    python scripts/gen_plates.py config/faceless/flannan.json                  every plate not yet painted
    python scripts/gen_plates.py config/faceless/flannan.json --only door --seeds 3

The config's ``plates`` maps a name to ``{"prompt": "...", "seed": 7}``. Pictures land in data/projects/faceless-<slug>/plates/<name>.png;
with ``--seeds N`` the takes are <name>_s<seed>.png so one can be chosen by eye. ComfyUI is started as a separate process and stopped afterwards.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.comfy import find_comfyui, write_extra_model_paths  # noqa: E402

PORT = 8199
WIDTH, HEIGHT = 832, 1472
STYLE = ("Cinematic 35mm film still, photorealistic, moody natural light, deep shadows, rich texture and fine detail, shallow haze, anamorphic look, 1900 period accurate, "
         "no people, no text, no watermark. ")


def post(path: str, doc: dict) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(doc).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def get(path: str) -> bytes:
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=60) as r:
        return r.read()


def workflow(prompt: str, seed: int, prefix: str, steps: int) -> dict:
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z_image_turbo_int8_convrot.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_4b_fp4_mixed.safetensors", "type": "lumina2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.0}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": STYLE + prompt}},
        "6": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["5", 0]}},
        "7": {"class_type": "EmptySD3LatentImage", "inputs": {"width": WIDTH, "height": HEIGHT, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0], "seed": seed, "steps": steps, "cfg": 1.0,
                                                    "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}},
    }


def wait_ready(proc: subprocess.Popen, log: Path) -> None:
    for _ in range(240):
        if proc.poll() is not None:
            raise SystemExit("ComfyUI stopped while starting:\n" + log.read_text(encoding="utf-8", errors="replace")[-2500:])
        try:
            get("/system_stats")
            return
        except (urllib.error.URLError, OSError):
            time.sleep(1)
    raise SystemExit("ComfyUI did not start in 4 minutes")


def paint(prompt: str, seed: int, out: Path, steps: int) -> float:
    t0 = time.time()
    r = post("/prompt", {"prompt": workflow(prompt, seed, uuid.uuid4().hex, steps), "client_id": "gen_plates"})
    if r.get("node_errors"):
        raise SystemExit(json.dumps(r["node_errors"])[:1500])
    pid = r["prompt_id"]
    while True:
        hist = json.loads(get(f"/history/{pid}").decode())
        if pid in hist:
            entry = hist[pid]
            if entry.get("status", {}).get("status_str") == "error":
                raise SystemExit(json.dumps(entry["status"])[:2500])
            image = next(iter(entry["outputs"].values()))["images"][0]
            data = get(f"/view?filename={image['filename']}&subfolder={image.get('subfolder', '')}&type={image.get('type', 'output')}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            return time.time() - t0
        time.sleep(1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("--only", default="", help="comma-separated plate names")
    ap.add_argument("--seeds", type=int, default=0, help="paint this many takes of each, named by seed")
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}"
    wanted = set(a.only.split(",")) if a.only else None
    install = find_comfyui()
    if install is None:
        raise SystemExit("ComfyUI is not installed")
    scratch = ROOT / "data" / "comfy_plates"
    for sub in ("input", "output", "temp", "user"):
        (scratch / sub).mkdir(parents=True, exist_ok=True)
    extra = write_extra_model_paths(scratch / "extra_model_paths.yaml")
    log = scratch / "comfy.log"
    cmd = [str(install.python), "-s", str(install.main), "--listen", "127.0.0.1", "--port", str(PORT), "--disable-auto-launch", "--disable-all-custom-nodes", "--disable-metadata", "--lowvram",
           "--extra-model-paths-config", str(extra), "--input-directory", str(scratch / "input"), "--output-directory", str(scratch / "output"), "--temp-directory", str(scratch / "temp"),
           "--user-directory", str(scratch / "user"), "--database-url", "sqlite:///:memory:"]
    with log.open("w", encoding="utf-8") as sink:
        proc = subprocess.Popen(cmd, stdout=sink, stderr=subprocess.STDOUT, cwd=str(install.root))
        try:
            wait_ready(proc, log)
            for name, plate in cfg["plates"].items():
                if wanted and name not in wanted:
                    continue
                base = int(plate.get("seed", 7))
                seeds = [base + 11 * k for k in range(a.seeds)] if a.seeds else [base]
                for seed in seeds:
                    out = folder / "plates" / (f"{name}_s{seed}.png" if a.seeds else f"{name}.png")
                    if out.is_file() and not a.force:
                        continue
                    print(f"{out.name}: {paint(plate['prompt'], seed, out, a.steps):.0f} s", flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
