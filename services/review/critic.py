"""The picture critic: Qwen3-VL-2B (Apache 2.0) asked one plain question about a frame.

R&D on 12 pictures with known faults (2026-11-15): the 2B model found the man the video model walked into an empty ocean
and raised no false alarm on people in eleven other pictures, but it missed modern headphones, a modern bed, garbled dials
and ships on dry land. So it is trusted with one job only: is there a person where the picture had none. Period and
history stay with the director's own eyes.

It runs as ``tools/critic/worker.py`` in ComfyUI's Python (torch and a transformers that knows Qwen3-VL are already there),
on the CPU when the card cannot hold it: about 30-80 s a frame.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "tools" / "critic" / "worker.py"
MODEL_DIR = ROOT / "models" / "critic" / "qwen3-vl-2b-instruct"
PEOPLE_PROMPT = ("Look carefully at the whole picture, its edges and corners too. Is any person, human face, head, hand or other "
                 "part of a human body visible anywhere? Answer with one word: yes or no.")
SIDE = 640  # px of the long side the model sees: a figure walking in at an edge is still plain at this size


def _python() -> Path | None:
    from core.comfy import find_comfyui

    found = find_comfyui()
    return found.python if found and found.python.is_file() else None


def available() -> bool:
    return MODEL_DIR.is_dir() and (MODEL_DIR / "model.safetensors").is_file() and _python() is not None


def says_yes(answer: str) -> bool:
    words = answer.strip().lower().replace(".", " ").replace(",", " ").split()
    return bool(words) and words[0] == "yes"


def ask(images: Sequence[Path], prompt: str, *, max_new_tokens: int = 6, timeout: float = 900.0) -> list[str]:
    """One answer per image, from one worker started for the batch."""
    py = _python()
    if py is None or not MODEL_DIR.is_dir():
        raise RuntimeError("the picture critic is not installed (models/critic/qwen3-vl-2b-instruct and ComfyUI's Python)")
    env = {**os.environ, "CRITIC_MODEL": str(MODEL_DIR), "CRITIC_IDLE_EXIT": "30", "PYTHONIOENCODING": "utf-8"}
    jobs = "".join(json.dumps({"image": str(p), "prompt": prompt, "max_new_tokens": max_new_tokens, "side": SIDE}) + "\n" for p in images)
    done = subprocess.run([str(py), "-I", str(WORKER)], input=jobs, capture_output=True, text=True, encoding="utf-8",
                          env=env, timeout=timeout, check=False)
    lines = [json.loads(x) for x in done.stdout.splitlines() if x.strip().startswith("{")]
    if not lines or not lines[0].get("ready"):
        raise RuntimeError(f"the picture critic did not start: {(done.stderr or '')[-400:]}")
    answers = lines[1:]
    if len(answers) != len(images) or not all(a.get("ok") for a in answers):
        raise RuntimeError(f"the picture critic failed: {answers[-1] if answers else (done.stderr or '')[-400:]}")
    return [str(a["text"]) for a in answers]


def people_in(images: Sequence[Path]) -> list[bool]:
    return [says_yes(a) for a in ask(images, PEOPLE_PROMPT)]


__all__ = ["MODEL_DIR", "PEOPLE_PROMPT", "available", "ask", "people_in", "says_yes"]
