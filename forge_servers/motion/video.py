"""Video-to-motion: MediaPipe Pose (BlazePose GHUM 3D, Apache-2.0) -> a retargeted clip.

Pipeline: read frames (OpenCV, bundled with MediaPipe) -> 33 world landmarks per frame (metres, origin between
the hips) -> fill frames the tracker missed by interpolation -> smooth (centred moving average; tracker jitter
reads as a shiver at 24 fps) -> the same ``retarget`` code as the library, torso and head oriented from
three-point frames (shoulders, hips, ears), limbs following landmark directions.

Honest limits (and why):
* **In place, no jumps.** World landmarks are relative to the hips, so absolute height and travel are lost; the
  clip is grounded with its lowest foot on the floor every frame (``ground="plant"``).
* **One person, near the camera.** The model card puts several people in a frame, and people farther than ~4 m,
  out of scope; we take the most prominent pose and fail clearly when too few frames contain one.
* **No hand or face detail.** 33 body landmarks: hands follow the index finger, the head its ears.

Optional: needs the ``.[motion]`` extra and ``python scripts/fetch_models.py --only mediapipe-pose-landmarker-full``.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from core.modelstore import models_root
from forge_blender_runtime import kinematics as k
from forge_blender_runtime import retarget
from forge_servers.common.errors import invalid, unavailable

MODEL = "mediapipe/pose_landmarker_full.task"
MIN_DETECTED = 0.6   # share of frames that must contain a person
SMOOTH = 2           # moving-average half window (frames)
MAX_FPS = 30.0

# MediaPipe landmark indices (person's own left/right)
NAMES = {0: "nose", 7: "ear.L", 8: "ear.R", 11: "shoulder.L", 12: "shoulder.R", 13: "elbow.L", 14: "elbow.R",
         15: "wrist.L", 16: "wrist.R", 19: "index.L", 20: "index.R", 23: "hip.L", 24: "hip.R", 25: "knee.L",
         26: "knee.R", 27: "ankle.L", 28: "ankle.R", 29: "heel.L", 30: "heel.R", 31: "toe.L", 32: "toe.R"}


def _rig() -> dict[str, Any]:
    bones: dict[str, tuple] = {
        "hips": ("frame", {"x": ("hip.R", "hip.L"), "up": ("mid_hip", "mid_shoulder")}),
        "spine": ("frame", {"x": ("shoulder.R", "shoulder.L"), "up": ("mid_hip", "mid_shoulder")}),
        "neck": ("frame", {"x": ("shoulder.R", "shoulder.L"), "up": ("mid_shoulder", "mid_ear")}),
        "head": ("frame", {"x": ("ear.R", "ear.L"), "up": ("mid_shoulder", "mid_ear")}),
    }
    for s in "LR":
        bones.update({
            f"upper_arm.{s}": ("dir", f"shoulder.{s}", f"elbow.{s}"),
            f"forearm.{s}": ("dir", f"elbow.{s}", f"wrist.{s}"),
            f"hand.{s}": ("dir", f"wrist.{s}", f"index.{s}"),
            f"thigh.{s}": ("dir", f"hip.{s}", f"knee.{s}"),
            f"shin.{s}": ("dir", f"knee.{s}", f"ankle.{s}"),
            f"foot.{s}": ("dir", f"ankle.{s}", f"toe.{s}"),
        })
    return {"bones": bones, "pelvis": "mid_hip", "feet": {s: (f"ankle.{s}", f"toe.{s}") for s in "LR"}}


MEDIAPIPE = _rig()


def _point_frame(points: dict[str, k.Vec]) -> dict[str, dict[str, Any]]:
    """Landmarks as zero-length pseudo-bones (the shape ``retarget`` reads), plus the derived midpoints."""
    pts = dict(points)
    mid = lambda a, b: k.scale(k.add(pts[a], pts[b]), 0.5)  # noqa: E731
    pts["mid_hip"] = mid("hip.L", "hip.R")
    pts["mid_shoulder"] = mid("shoulder.L", "shoulder.R")
    pts["mid_ear"] = mid("ear.L", "ear.R")
    return {n: {"head": p, "tail": p, "R": k.IDENTITY} for n, p in pts.items()}


def rest_frame() -> dict[str, dict[str, Any]]:
    """The tracker's 'rest pose': our own skeleton standing, expressed as the same landmarks, so torso frames are
    measured relative to an upright body facing the camera."""
    p = k.Posed({})
    hd, tl = p.head, lambda b: p.point(b, k.REST_TAIL[b])
    pts = {"nose": (0.0, -0.25, 1.30), "ear.L": (0.24, 0.0, 1.30), "ear.R": (-0.24, 0.0, 1.30)}
    for s in "LR":
        pts.update({f"shoulder.{s}": hd[f"upper_arm.{s}"], f"elbow.{s}": hd[f"forearm.{s}"],
                    f"wrist.{s}": hd[f"hand.{s}"], f"index.{s}": tl(f"hand.{s}"), f"hip.{s}": hd[f"thigh.{s}"],
                    f"knee.{s}": hd[f"shin.{s}"], f"ankle.{s}": hd[f"foot.{s}"], f"toe.{s}": tl(f"foot.{s}"),
                    f"heel.{s}": k.add(hd[f"foot.{s}"], (0.0, 0.07, -0.07))})
    return _point_frame(pts)


def to_ours(x: float, y: float, z: float) -> k.Vec:
    """MediaPipe world axes (x right in the image, y down, z towards the camera negative) -> ours (Z up, the
    person facing the camera faces -Y; their left is +X)."""
    return (x, z, -y)


def _fill_and_smooth(track: list[dict[str, k.Vec] | None]) -> list[dict[str, k.Vec]]:
    n = len(track)
    known = [i for i, f in enumerate(track) if f is not None]
    filled: list[dict[str, k.Vec]] = []
    for i in range(n):
        if track[i] is not None:
            filled.append(track[i])  # type: ignore[arg-type]
            continue
        before = max((j for j in known if j < i), default=None)
        after = min((j for j in known if j > i), default=None)
        if before is None or after is None:
            filled.append(track[before if after is None else after])  # type: ignore[index,arg-type]
            continue
        u = (i - before) / (after - before)
        a, b = track[before], track[after]
        filled.append({n_: k.add(k.scale(a[n_], 1 - u), k.scale(b[n_], u)) for n_ in a})  # type: ignore[index]
    out = []
    for i in range(n):
        win = filled[max(0, i - SMOOTH): i + SMOOTH + 1]
        out.append({n_: k.scale(tuple(map(sum, zip(*(f[n_] for f in win), strict=True))), 1 / len(win))
                    for n_ in filled[i]})
    return out


def track_video(src: Path, *, max_seconds: float) -> tuple[list[dict[str, k.Vec] | None], float]:
    """World landmarks per frame (None where no person was found) and the sampling rate."""
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
    except ImportError as exc:
        raise unavailable("video-to-motion needs the optional extra: pip install -e \".[motion]\"") from exc
    model = models_root() / MODEL
    if not model.is_file():
        raise unavailable("pose model missing: python scripts/fetch_models.py --only mediapipe-pose-landmarker-full")
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise invalid(f"cannot read a video from {src.name}")
    fps_in = cap.get(cv2.CAP_PROP_FPS) or 24.0
    step = max(1, round(fps_in / MAX_FPS))
    fps = fps_in / step
    options = vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(model)),
                                           running_mode=vision.RunningMode.VIDEO, num_poses=1,
                                           min_pose_detection_confidence=0.5, min_tracking_confidence=0.5)
    track: list[dict[str, k.Vec] | None] = []
    with vision.PoseLandmarker.create_from_options(options) as landmarker:
        i = 0
        while len(track) < max_seconds * fps:
            ok, bgr = cap.read()
            if not ok:
                break
            if i % step == 0:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                res = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                                                  int(i * 1000 / fps_in))
                if res.pose_world_landmarks:
                    lm = res.pose_world_landmarks[0]
                    track.append({name: to_ours(lm[j].x, lm[j].y, lm[j].z) for j, name in NAMES.items()})
                else:
                    track.append(None)
            i += 1
    cap.release()
    return track, fps


def video_to_clip(src: Path, out: Path, *, max_seconds: float = 20.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    track, fps = track_video(src, max_seconds=max_seconds)
    detected = sum(f is not None for f in track)
    if len(track) < 2:
        raise invalid("the video has fewer than 2 frames")
    if detected < MIN_DETECTED * len(track):
        raise invalid(f"a person was found in only {detected} of {len(track)} frames; use a video of one person, "
                      "whole body in view, within ~4 m of the camera")
    frames = [_point_frame(p) for p in _fill_and_smooth(track)]
    clip = retarget.retarget_clip(rest_frame(), frames, MEDIAPIPE, fps=round(fps, 6), loop=False, ground="plant")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    clip.update(id=f"video_{digest}", source={"kind": "video", "file": src.name, "sha256_12": digest})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(clip, separators=(",", ":")), encoding="utf-8")
    return {"id": clip["id"], "metrics": {"frames": clip["frames"], "fps": round(fps, 3), "detected": detected,
                                          "detected_share": round(detected / len(track), 3),
                                          "seconds": round(time.perf_counter() - t0, 3)}}
