"""Motion-library ingest (bpy): import an animation pack, sample each requested action and retarget it.

Blender does what only it does reliably — import glTF/FBX and evaluate every action frame by frame — and the
retargeting itself is the pure-Python ``retarget`` module, so the maths is unit-tested outside Blender and the
same numbers come out of the video tracker, which never touches Blender.

Job::

    {"kind": "ingest_motion", "source": ".../pack.glb", "rig": "quaternius-ual1", "out_dir": "...",
     "clips": [{"id": "walk", "action": "Walk_Loop", "loop": true, "travel": true}, ...]}

Writes ``<out_dir>/<id>.json`` per clip and returns a summary (frames, travel speed) per clip.
"""

from __future__ import annotations

import json
import os

import bpy

from forge_blender_runtime import retarget


def _bone_data(head, tail, matrix) -> dict:
    return {"head": [float(v) for v in head], "tail": [float(v) for v in tail],
            "R": [[float(matrix[r][c]) for c in range(3)] for r in range(3)]}


def _rest(arm: bpy.types.Object, names: list[str]) -> dict:
    mw = arm.matrix_world
    out = {}
    for n in names:
        b = arm.data.bones[n]
        out[n] = _bone_data(mw @ b.head_local, mw @ b.tail_local, (mw @ b.matrix_local).to_3x3().normalized())
    return out


def _pose(arm: bpy.types.Object, names: list[str]) -> dict:
    mw = arm.matrix_world
    out = {}
    for n in names:
        pb = arm.pose.bones[n]
        out[n] = _bone_data(mw @ pb.head, mw @ pb.tail, (mw @ pb.matrix).to_3x3().normalized())
    return out


def job_ingest_motion(job: dict) -> dict:
    rig = retarget.RIGS.get(job.get("rig", ""))
    if rig is None:
        raise ValueError(f"unknown source rig {job.get('rig')!r}; known: {sorted(retarget.RIGS)}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=job["source"])
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise ValueError(f"expected one armature in {os.path.basename(job['source'])}, found {len(arms)}")
    arm = arms[0]
    names = retarget.source_bones(rig)
    missing = [n for n in names if n not in arm.data.bones]
    if missing:
        raise ValueError(f"the pack's skeleton lacks {missing}: is rig {job['rig']!r} the right mapping?")
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    if arm.animation_data is None:
        arm.animation_data_create()
    rest = _rest(arm, names)
    os.makedirs(job["out_dir"], exist_ok=True)
    summary = []
    for i, c in enumerate(job["clips"]):
        act = bpy.data.actions.get(c["action"])
        if act is None:
            raise ValueError(f"action {c['action']!r} is not in {os.path.basename(job['source'])}")
        arm.animation_data.action = act
        if act.slots and arm.animation_data.action_slot is None:  # Blender 5: an action plays through a slot
            arm.animation_data.action_slot = act.slots[0]
        frames, clip_fps = [], fps
        for f in retarget.sample_frames(act.frame_range[0], act.frame_range[1], loop=bool(c.get("loop"))):
            scene.frame_set(int(f), subframe=f - int(f))
            frames.append(_pose(arm, names))
        span = act.frame_range[1] - act.frame_range[0]
        if span > 0:  # n samples evenly spread over the clip's true length (which need not be whole frames)
            clip_fps = fps * (len(frames) if c.get("loop") else len(frames) - 1) / span
        clip = retarget.retarget_clip(rest, frames, rig, fps=round(clip_fps, 6), loop=bool(c.get("loop")),
                                      travel=bool(c.get("travel")))
        clip["id"] = c["id"]
        with open(os.path.join(job["out_dir"], f"{c['id']}.json"), "w", encoding="utf-8") as fh:
            json.dump(clip, fh, separators=(",", ":"))
        summary.append({"id": c["id"], "action": c["action"], "frames": clip["frames"],
                        "travel_speed": clip["travel_speed"]})
        print(f"FORGE_PROGRESS {i + 1} {len(job['clips'])}", flush=True)
    return {"clips": summary, "fps": fps}
