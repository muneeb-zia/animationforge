"""A small synthetic motion library (same files and index format as scripts/build_motion_library.py).

Clips are generated from the canonical skeleton, not retargeted from a pack, so unit and contract tests run on
any machine; tests/integration/test_motion_library.py exercises the real retargeted Quaternius clips.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from forge_blender_runtime import kinematics as k
from forge_blender_runtime.retarget import CLIP_FORMAT, CLIP_JOINTS

CC0 = {"class": "permissive", "spdx": "CC0-1.0", "engine": "synthetic test clip"}


def clip(frames: int, *, fps: float = 24.0, loop: bool = True, travel_speed: float = 0.0,
         pose=lambda u: {}) -> dict[str, Any]:
    """*pose(u)* -> joints dict for phase u in [0, 1); feet are ground-locked so soles touch the floor."""
    rot, hips = [], []
    for i in range(frames):
        u = i / frames if loop else i / max(1, frames - 1)
        joints = pose(u)
        low = k.Posed(joints).lowest_contact()
        rot.append([round(v, 3) for b in CLIP_JOINTS for v in joints.get(b, (0.0, 0.0, 0.0))])
        hips.append([0.0, 0.0, round(-low, 4)])
    return {"format": CLIP_FORMAT, "fps": fps, "loop": loop, "frames": frames, "joints": CLIP_JOINTS,
            "rot": rot, "hips": hips, "travel_speed": travel_speed}


def _breathe(u: float) -> dict:
    return {"spine": (1.5 * math.sin(2 * math.pi * u), 0.0, 0.0)}


def _swing(u: float) -> dict:
    a = 25 * math.sin(2 * math.pi * u)
    return {"thigh.L": (-a, 0, 0), "thigh.R": (a, 0, 0), "upper_arm.L": (a, 0, 0), "upper_arm.R": (-a, 0, 0)}


def _arms_up(u: float) -> dict:
    a = 120 * math.sin(math.pi * u)
    return {"upper_arm.L": (0, -a, 0), "upper_arm.R": (0, a, 0)}


CLIPS = {
    "idle": ({"loop": True}, _breathe, 48, ["idle", "stand", "wait"]),
    "talk": ({"loop": True}, _breathe, 48, ["talk", "speak"]),
    "walk": ({"loop": True, "travel_speed": 0.7}, _swing, 32, ["walk", "enter"]),
    "jog": ({"loop": True, "travel_speed": 3.7}, _swing, 22, ["run", "jog"]),
    "dance": ({"loop": True}, _arms_up, 24, ["dance", "party"]),
    "pick_up": ({"loop": False}, _arms_up, 20, ["pick up", "grab"]),
    "water_plants": ({"loop": False}, _arms_up, 30, ["water plants", "garden"]),
}


def build_library(asset_root: Path) -> Path:
    """Write ``<asset_root>/motion/{library.json, clips/*.json}``; returns the motion directory."""
    root = asset_root / "motion"
    (root / "clips").mkdir(parents=True, exist_ok=True)
    rows = []
    for cid, (opts, pose, frames, tags) in CLIPS.items():
        data = {**clip(frames, pose=pose, **opts), "id": cid}
        raw = json.dumps(data, separators=(",", ":")).encode()
        (root / "clips" / f"{cid}.json").write_bytes(raw)
        rows.append({"id": cid, "pack": "synthetic", "action": cid, "loop": data["loop"],
                     "travel": data["travel_speed"] > 0, "tags": tags, "frames": frames, "fps": data["fps"],
                     "duration": round(frames / data["fps"], 3), "travel_speed": data["travel_speed"],
                     "sha256": hashlib.sha256(raw).hexdigest(), "license": CC0,
                     "source": {"asset": "synthetic-pack", "sha256": "0" * 64}})
    index = {"schema": "animationforge.motion_index/1", "fingerprint": "synthetic01", "clips": rows}
    (root / "library.json").write_text(json.dumps(index), encoding="utf-8")
    return root
