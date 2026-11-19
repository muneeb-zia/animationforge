"""Previs compiler (architecture §6.4, §15 Phase 5): timeline of 3D shot specs -> what Godot plays.

Output is two files that together are the whole animatic:

* ``previs.json`` (``animationforge.previs/1``): the mannequin parts, and per shot its set (floor/sky colours, prop
  boxes), cast, dialogue captions and the overlap flags to show; all in Godot axes;
* ``tracks.bin``: little-endian float32 (``array('f')`` on every platform we run on; big-endian hosts are swapped), frame after frame. Per frame: the camera (position, look-at, horizontal
  field of view in degrees) and, per character, one transform (position + quaternion) for every mannequin part.

Everything that moves comes from the *same* code the final render uses — ``cast.make_actor`` →
``footlock.track`` for bodies, ``framing`` for the camera — so the animatic shows what will render, including
walk-ins at the clips' stride speed and planted feet. Godot only draws.

The collision report is computed here, in plain Python, at 24 fps (a runner moves 0.2 m between 24 fps samples; 12 fps
could step over a body), from the actors' floor positions and the boxes of the set.
"""

from __future__ import annotations

import math
import sys
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from forge_blender_runtime import footlock, framing, motion, rig
from forge_blender_runtime import kinematics as k
from services.motion.actors import shot_actors
from services.previs import rigparts
from services.previs.collisions import Overlap, analyze_shot, body_size

SCHEMA = "animationforge.previs/1"
PREVIS_FPS = 12
COLLISION_FPS = 24
MAX_FRAMES = 60 * 60 * PREVIS_FPS  # an hour: a guard against a runaway document, not a product limit

SKY = {"morning": "#F2C98F", "day": "#9CC8F0", "evening": "#E8946A", "night": "#1A2340"}
LIGHT = {"morning": 0.85, "day": 1.0, "evening": 0.75, "night": 0.45}
FLOOR = {"cafe": "#8B5A3C", "office": "#6E7F99", "home": "#A58463", "kitchen": "#E2D6C2", "street": "#555B66", "city": "#555B66",
         "park": "#5E9B52", "space": "#2B2F45", "lab": "#9AA4B2", "generic": "#9A9A9A"}
PROP = "#B7A58C"


@dataclass
class ShotInput:
    spec: dict[str, Any]              # a 3D shot spec (``services.ir.compile3d.shot_spec``), motion planned
    start: float                      # seconds from the film's start
    layout: list[dict[str, Any]] | None = None   # the set's world-space boxes (Blender), or None if unavailable


@dataclass
class Compiled:
    document: dict[str, Any]
    tracks: bytes
    overlaps: list[Overlap] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _hex(v: Any, default: str) -> str:
    return v if isinstance(v, str) and len(v) == 7 and v.startswith("#") else default


def _colors(ident: Mapping[str, Any]) -> dict[str, str]:
    robot = ident.get("kind") == "robot"
    return {"primary": _hex(ident.get("primary"), "#FF7A00"), "secondary": _hex(ident.get("secondary"), "#2B2D42"),
            "accent": _hex(ident.get("accent"), "#FFD166"),
            "skin": _hex(ident.get("secondary") if robot else ident.get("skin"), "#F5CBA7")}


def _godot_box(box: Mapping[str, Any]) -> dict[str, Any]:
    lo, hi = box["min"], box["max"]
    c = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    return {"name": box["name"], "center": [round(v, 4) for v in k.to_godot(c)],
            "size": [round(abs(hi[0] - lo[0]), 4), round(abs(hi[2] - lo[2]), 4), round(abs(hi[1] - lo[1]), 4)]}


def part_transforms(pose: motion.Pose) -> list[float]:
    """Position (Godot space, metres) and rotation (quaternion x, y, z, w) of every mannequin part for one pose."""
    posed = k.Posed(pose.joints, pose.hips_offset)
    yaw = k.axis_angle((0.0, 0.0, 1.0), math.radians(pose.yaw))
    out: list[float] = []
    for part in rigparts.PARTS:
        centre = k.add(posed.head[part.bone], k.apply(posed.w[part.bone], k.sub(part.center, k.REST_HEAD[part.bone])))
        world = k.to_world(centre, pose.location, pose.yaw, rig.SCALE)
        out += (*k.to_godot(world), *k.to_godot_quaternion(k.mul(yaw, posed.w[part.bone])))
    return out


def _frames_of(inputs: Sequence[ShotInput], fps: int) -> list[tuple[int, int]]:
    """(first frame, frame count) of every shot, aligned to the audio timeline (no cumulative drift)."""
    starts = [round(s.start * fps) for s in inputs]
    out = []
    for i, s in enumerate(inputs):
        end = starts[i + 1] if i + 1 < len(inputs) else starts[i] + max(1, round(float(s.spec["duration_s"]) * fps))
        out.append((starts[i], max(1, end - starts[i])))
    return out


def _camera_frames(spec: Mapping[str, Any], frames: int, fps: int, size: tuple[int, int]) -> list[float]:
    marks = {a["character"]: tuple(a.get("mark", (0.0, 0.0, 0.0))) for a in spec.get("actors", [])}
    cam = spec["camera"]
    lens = float(cam.get("lens_mm", 35.0))
    keys = framing.fit_marks(sorted(cam["keys"], key=lambda key: key["t"]), framing.framed(marks, cam.get("frame")),
                             lens, size[0], size[1])
    seed = len(str(spec.get("id", "")))
    out: list[float] = []
    for i in range(frames):
        t = i / fps
        hfov = math.degrees(framing.horizontal_fov(framing.lens_at(keys, t, lens), size[0], size[1]))
        pos, target = framing.camera_at(keys, marks, t)
        target = k.add(target, framing.life(cam.get("rig", "static"), t, seed))
        out += (*k.to_godot(pos), *k.to_godot(target), hfov)
    return out


def _floor_track(actor: motion.Actor, frames: int, fps: float) -> list[tuple[float, float]]:
    return [motion.pose_at(actor, i / fps).location[:2] for i in range(frames)]  # type: ignore[misc]


def compile_previs(shots: Sequence[ShotInput], *, fps: int = PREVIS_FPS, size: tuple[int, int] = (854, 480),
                   title: str = "") -> Compiled:
    if not shots:
        raise ValueError("a previs needs at least one shot")
    layout = _frames_of(shots, fps)
    total = layout[-1][0] + layout[-1][1]
    if total > MAX_FRAMES:
        raise ValueError(f"previs of {total} frames exceeds the {MAX_FRAMES}-frame limit")
    floats = array("f")
    shot_docs: list[dict[str, Any]] = []
    overlaps: list[Overlap] = []
    warnings: list[str] = []
    for index, (inp, (f0, frames)) in enumerate(zip(shots, layout, strict=True)):
        spec = inp.spec
        env = spec["environment"]
        cast = shot_actors(spec, duration=frames / fps)
        poses = [footlock.track(a, fps=fps, frames=frames) for a in cast]
        cam = _camera_frames(spec, frames, fps, size)
        offset = len(floats)
        for i in range(frames):
            floats.extend(cam[i * 7:(i + 1) * 7])
            for p in poses:
                floats.extend(part_transforms(p[i]))
        # overlaps are judged on a finer clock than the animatic's
        n = max(2, round(frames / fps * COLLISION_FPS))
        tracks = {a.id: _floor_track(a, n, COLLISION_FPS) for a in cast}
        found = analyze_shot(tracks, 1 / COLLISION_FPS, inp.layout or [], shot=spec["id"], start=inp.start,
                             sizes={a.id: body_size(a.scale) for a in cast})
        overlaps += found
        if inp.layout is None:
            warnings.append(f"shot {spec['id']}: no set layout available, so character-prop overlaps were not "
                            "checked (character-character overlaps were)")
        flagged = {o.b for o in found if o.kind == "character-prop"}
        props = [{**_godot_box(b), "flagged": b["name"] in flagged} for b in inp.layout or []
                 if b["max"][2] > 0.05 and max(b["max"][0] - b["min"][0], b["max"][1] - b["min"][1]) < 30]
        dialogue = [{"f0": round(ln["start"] * fps), "f1": max(round(ln["end"] * fps), round(ln["start"] * fps) + 1),
                     "speaker": spec["characters"].get(ln["character"], {}).get("name") or ln["character"],
                     "text": ln.get("text", "")[:160]} for ln in spec.get("dialogue", [])]
        flags = [{"f0": max(0, round((o.t0 - inp.start) * fps)),
                  "f1": min(frames, round((o.t1 - inp.start) * fps) + 1), "text": o.as_dict()["text"]} for o in found]
        shot_docs.append({
            "id": spec["id"], "index": index, "frame0": f0, "frames": frames, "float0": offset,
            "template": env.get("template", "generic"), "time_of_day": env.get("time_of_day", "day"),
            "sky": SKY.get(env.get("time_of_day", "day"), SKY["day"]), "light": LIGHT.get(env.get("time_of_day", "day"), 1.0),
            "floor": FLOOR.get(env.get("template", "generic"), FLOOR["generic"]), "prop_color": PROP,
            "chars": [{"id": a.id, "name": spec["characters"][a.id].get("name") or a.id,
                       "colors": _colors(spec["characters"][a.id])} for a in cast],
            "props": props, "dialogue": dialogue, "flags": flags})
    if sys.byteorder == "big":
        floats.byteswap()
    document = {
        "schema": SCHEMA, "title": title, "fps": fps, "width": size[0], "height": size[1], "frames": total,
        "duration": round(total / fps, 3), "floats_per_camera": 7, "floats_per_char": 7 * len(rigparts.PARTS),
        "parts": rigparts.descriptor(rig.SCALE), "shots": shot_docs,
        "overlaps": [o.as_dict() for o in overlaps]}
    return Compiled(document, floats.tobytes(), overlaps, warnings)


def read_tracks(data: bytes) -> array:
    """The float array a ``tracks.bin`` holds (tests and tools; Godot reads it natively)."""
    out = array("f")
    out.frombytes(data)
    if sys.byteorder == "big":
        out.byteswap()
    return out


def pack_header_check(document: Mapping[str, Any]) -> int:
    """Float count the binary must have, from the document alone (a cheap integrity check before rendering)."""
    per_cam, per_char = document["floats_per_camera"], document["floats_per_char"]
    return sum(s["frames"] * (per_cam + per_char * len(s["chars"])) for s in document["shots"])
