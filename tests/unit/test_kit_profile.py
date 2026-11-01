"""The skeleton profile (MVP 2): one process animates one skeleton — the toy (MVP) or the kit's human proportions.

The profile is read once, when ``rig`` is imported, so the kit side is checked in a fresh interpreter."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from forge_blender_runtime import kinematics, rig

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]

PROBE = r"""
import json
from forge_blender_runtime import rig, kinematics as k
from services.motion.library import library_dir
from services.ir import from_storyboard as fs
legs = {s: k.REST_HEAD[f"thigh.{s}"][2] - k.REST_HEAD[f"foot.{s}"][2] for s in "LR"}
print(json.dumps({"profile": rig.PROFILE, "bones": rig.BONES, "parents": [b[1] for b in rig.SKELETON],
                  "legs": legs, "leg_length": rig.LEG_LENGTH, "scale": rig.SCALE, "library": library_dir().name,
                  "close_up": fs.FRAMING["close_up"][1], "contacts_z": [p[2] for f in k.CONTACT_POINTS.values()
                                                                          for p in f.values()]}))
"""


def probe(profile: str) -> dict:
    env = {**os.environ, "FORGE_SKELETON": profile, "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_tested_mvp_runs_the_toy_skeleton():
    assert rig.PROFILE == "toy" and kinematics.REST_HEAD["hips"][2] == pytest.approx(0.60)


def test_the_kit_profile_has_the_same_bones_with_human_proportions():
    toy, kit = probe("toy"), probe("kit")
    assert kit["profile"] == "kit" and kit["bones"] == toy["bones"] and kit["parents"] == toy["parents"]
    assert kit["legs"]["L"] == pytest.approx(kit["leg_length"], abs=0.01) == pytest.approx(kit["legs"]["R"], abs=0.01)
    assert kit["leg_length"] > 1.5 * toy["leg_length"] and kit["scale"] < toy["scale"]
    assert kit["library"] == "motion_kit" and toy["library"] == "motion"  # clips are retargeted per skeleton
    assert kit["close_up"] < toy["close_up"]  # human heads are smaller: the camera comes closer
    assert all(z == 0.0 for z in kit["contacts_z"])


def test_servers_are_told_the_profile_this_process_resolved():
    from forge_gateway.mcp_provider import _skeleton_profile

    assert _skeleton_profile() == rig.PROFILE == "toy"
