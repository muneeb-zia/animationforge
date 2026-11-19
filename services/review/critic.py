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
# Asked for one word, the 2B model said "no" to the man Wan walked into the empty ocean at every size (640-1024 px); asked
# to describe the picture first, it found him every time ("On the far left, a person is visible") and stayed "no" on calm
# frames. The golden test (tests/golden/test_golden_films.py) holds it to that.
PEOPLE_PROMPT = ("Describe this picture in at most three short sentences, looking especially along its left and right edges. "
                 "Then write a last line that says exactly PEOPLE: yes if any person, human head, face, shoulder, hand or other part of "
                 "a human body is visible anywhere, or exactly PEOPLE: no if there is none.")
SIDE = 768  # px of the long side the model sees
RULE = "describe-then-answer@768"  # saved with every verdict: a verdict from an older rule is asked again
ANSWER_TOKENS = 200  # room for the description and the answer line: cut at 90, the answer never came


def _python() -> Path | None:
    from core.comfy import find_comfyui

    found = find_comfyui()
    return found.python if found and found.python.is_file() else None


def available() -> bool:
    return MODEL_DIR.is_dir() and (MODEL_DIR / "model.safetensors").is_file() and _python() is not None


def says_yes(answer: str) -> bool:
    words = answer.strip().lower().replace(".", " ").replace(",", " ").split()
    return bool(words) and words[0] == "yes"


def labelled(answer: str, label: str = "PEOPLE") -> bool | None:
    """The yes or no on the answer's last ``LABEL:`` line; None when the model never wrote one."""
    import re

    found = re.findall(rf"{label}\s*:\s*\**\s*(yes|no)\b", answer, flags=re.IGNORECASE)
    return found[-1].lower() == "yes" if found else None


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
    """Is a person visible in each image. An answer with no PEOPLE line counts as no: a check that cannot tell must not
    refuse a take on its own, and the director still looks at every moving shot."""
    return [bool(labelled(a)) for a in ask(images, PEOPLE_PROMPT, max_new_tokens=ANSWER_TOKENS)]


__all__ = ["MODEL_DIR", "PEOPLE_PROMPT", "RULE", "available", "ask", "labelled", "people_in", "says_yes"]
