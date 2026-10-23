"""Shared 3D fixtures: the repo's demo story as storyboard -> voice-timed timeline -> IR -> shot specs."""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from typing import Any

from services.ir.compile3d import build_ir, shot_specs
from services.render.characters import make_identity
from services.shot import build_timeline
from services.story.schemas import Storyboard, coerce_storyboard

ROOT = Path(__file__).resolve().parents[2]


def demo_storyboard() -> Storyboard:
    spec = importlib.util.spec_from_file_location("demo_story", ROOT / "scripts" / "demo_story.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("demo_story", mod)
    spec.loader.exec_module(mod)
    return coerce_storyboard(mod.STORYBOARD, duration=66, brief_text=mod.BRIEF)


def identities(sb: Storyboard) -> dict[str, dict[str, Any]]:
    return {c.id: make_identity(c.model_dump(), 0).to_dict() for c in sb.characters}


def timeline(sb: Storyboard, line_durations: dict[str, float] | None = None) -> dict[str, Any]:
    return build_timeline(sb, identities(sb), width=1280, height=720, fps=24, line_durations=line_durations or {})


def specs(sb: Storyboard, *, style: str = "pixar") -> list[dict[str, Any]]:
    tl = timeline(sb)
    ir = build_ir(sb.model_dump(), tl, project_id="demo", brief={"format": "16:9", "style": style})
    return shot_specs(ir, tl, identities(sb))


def edit_line(sb: Storyboard, shot_index: int, text: str) -> Storyboard:
    data = copy.deepcopy(sb.model_dump())
    data["shots"][shot_index]["dialogue"][0]["text"] = text
    return Storyboard.model_validate(data)


def tiny(spec: dict[str, Any], seconds: float = 1.0) -> dict[str, Any]:
    """A shortened copy of a shot spec for fast render tests (dialogue clipped to the new length)."""
    s = copy.deepcopy(spec)
    s["duration_s"] = seconds
    for k in s["camera"]["keys"]:
        k["t"] = min(k["t"], seconds)
    s["dialogue"] = [{**d, "start": min(d["start"], seconds), "end": min(d["end"], seconds)} for d in s["dialogue"]]
    return s
