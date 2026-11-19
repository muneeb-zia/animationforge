"""Run the depth model in its own process: it needs PyTorch, which this server's Python does not have."""

from __future__ import annotations

import subprocess
from pathlib import Path

from core.modelstore import models_root
from forge_servers.common.errors import unavailable
from forge_servers.common.proc import minimal_env

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "tools" / "music" / ".venv" / "Scripts" / "python.exe"
WORKER = Path(__file__).with_name("depth_worker.py")
FILES = ("model.safetensors", "config.json", "preprocessor_config.json")
TIMEOUT_S = 1800.0


def model_folder() -> Path:
    return models_root() / "depth" / "depth-anything-v2-small"


def status() -> dict[str, object]:
    missing = [f for f in FILES if not (model_folder() / f).is_file()]
    if not PYTHON.is_file():
        return {"available": False, "detail": "tools/music/.venv is missing"}
    if missing:
        return {"available": False, "detail": "run: python scripts/fetch_models.py --only depth-anything-v2-small depth-anything-v2-small-config depth-anything-v2-small-processor"}
    return {"available": True, "model": "depth-anything-v2-small"}


def depth_path(image: Path) -> Path:
    return image.with_name(image.stem + "_depth.png")


def stale(image: Path) -> bool:
    d = depth_path(image)
    return not d.is_file() or d.stat().st_mtime_ns < image.stat().st_mtime_ns


def run(images: list[Path]) -> None:
    state = status()
    if not state["available"]:
        raise unavailable(f"depth model: {state['detail']}")
    env = minimal_env({"PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HOME": str(model_folder())})
    done = subprocess.run([str(PYTHON), "-I", str(WORKER), str(model_folder()), *map(str, images)], capture_output=True, text=True, encoding="utf-8", errors="replace",  # noqa: S603
                          timeout=TIMEOUT_S, env=env, cwd=str(model_folder()), check=False)
    if done.returncode != 0:
        raise unavailable(f"the depth model failed: {done.stderr[-700:]}")
