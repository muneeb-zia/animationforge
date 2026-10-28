"""Video-to-motion against ground truth: film the Quaternius mannequin performing a library action in Blender,
track the video with MediaPipe through the real forge-motion server, and compare the recovered limb directions
with the same action retargeted straight from the animation file.

Measured on the dev machine (2026-10-28): every frame tracked; mean limb-direction error 14.7 deg (walk) and
15.4 deg (dance) — typical of single-camera 3D pose; depth (a leg swinging towards the camera) is the hardest.
Skips itself unless Blender, the `.[motion]` extra, the pose model and the motion library are installed.
"""

from __future__ import annotations

import importlib.util
import json
import math
import subprocess
from pathlib import Path

import pytest

from core.blender import find_blender
from core.modelstore import models_root
from forge_blender_runtime import clips, footqc, motion
from forge_blender_runtime import kinematics as k
from forge_blender_runtime import retarget as rt
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_servers.blender.schemas import ClipData
from forge_servers.motion.video import MODEL
from services.motion.library import get_library
from services.render.ffmpeg import ffmpeg_exe

pytestmark = pytest.mark.integration
LIB = get_library()
needs_all = pytest.mark.skipif(
    not find_blender().supported or importlib.util.find_spec("mediapipe") is None
    or not (models_root() / MODEL).is_file() or not LIB.available,
    reason="needs Blender, the .[motion] extra, the pose model and the motion library")
LIMBS = [f"{b}.{s}" for s in "LR" for b in ("upper_arm", "forearm", "thigh", "shin")]
FRAMES = 40


def directions(joints):
    p = k.Posed(joints)
    return {b: k.unit(k.sub(p.point(b, k.REST_TAIL[b]), p.head[b])) for b in LIMBS}


def film(action: str, out: Path) -> Path:
    glb = next(Path(LIB.root).parent.rglob("AnimationLibrary_Godot_Standard.glb"))
    frames = out / action
    frames.mkdir(parents=True)
    script = Path(__file__).with_name("blender_mannequin_video.py")
    subprocess.run([str(find_blender().path), "-b", "--factory-startup", "-noaudio", "--python-exit-code", "3",
                    "--python", str(script), "--", str(glb), action, str(frames), str(FRAMES)],
                   check=True, capture_output=True, timeout=900)
    video = out / f"{action}.mp4"
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-framerate", "24", "-i", str(frames / "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True, timeout=300)
    return video


@needs_all
@pytest.mark.parametrize(("action", "clip_id"), [("Dance_Loop", "dance"), ("Walk_Loop", "walk")])
async def test_video_to_motion_recovers_the_filmed_motion(tmp_path, action, clip_id):
    work = tmp_path / "data" / "projects" / "p1"
    video = film(action, work)
    variables = {**default_variables(), "DATA_DIR": str(tmp_path / "data")}
    p = ManifestProvider({m.name: m for m in load_manifests(variables=variables)}["forge-motion"])
    try:
        out = await p.invoke("motion.video", {"video_path": str(video), "out_path": str(work / "clip.json")})
    finally:
        await p.aclose()
    assert out["metrics"]["detected_share"] >= 0.95
    clip = json.loads((work / "clip.json").read_text())
    ClipData.model_validate(clip)  # what a shot spec can carry
    ref = LIB.get(clip_id)
    best = math.inf
    for lag in range(-3, 4):  # the tracker trails the true motion by a frame or two
        errs = []
        for i in range(4, clip["frames"] - 4):
            dv, dr = directions(rt.clip_pose(clip, i)[0]), directions(clips.sample(ref, (i + lag) / 24.0)[0])
            errs += [math.degrees(math.acos(max(-1.0, min(1.0, k.dot(dv[b], dr[b]))))) for b in LIMBS]
        best = min(best, sum(errs) / len(errs))
    assert best < 22.0, f"mean limb-direction error {best:.1f} deg"
    block = {"action": "custom", "source": "video", "clips": {"v": clip}, "fade": 0.3, "travel": None,
             "arms_busy": 1.0, "segments": [{"clip": "v", "start": 0.0, "end": 10.0, "open_end": True}]}
    q = footqc.analyze(motion.Actor(id="a", duration=FRAMES / 24, motion=block))
    assert q["penetration"] < 0.005  # planted on the floor every frame
