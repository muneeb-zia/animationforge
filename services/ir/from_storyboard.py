"""MVP ``Storyboard`` -> ``AnimationIR`` (architecture §7, 'Migration').

The story stage keeps producing a ``Storyboard``; this module is the bridge that lets every later stage
(and the Blender/Godot compilers) work from the IR instead. It is deterministic — same inputs, same IR,
same hashes — and invents nothing the storyboard did not say: where the IR needs a value the storyboard
has no opinion on (camera distances, marks, lighting presets) the choice is a named constant below.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from services.ir.models import AnimationIR
from services.motion.vocabulary import ACTION_CLIPS
from services.shot import LINE_GAP, LINE_LEAD_IN, resolution_for
from services.story.schemas import Shot, Storyboard, estimate_speech_seconds

FPS = 24
RENDER_HEIGHT = 720

# Every Director action word resolves to a clip URI (services.motion.vocabulary; Phase 4 acceptance).

MARK_X = {"left": -1.5, "center": 0.0, "right": 1.5}
MARK_SPACING = 1.5  # metres between fanned-out actors (two body radii plus gesture room)
LIGHTING = {"morning": "soft_morning", "day": "neutral_day", "evening": "warm_key_cool_rim", "night": "moonlit_rim"}
ARCHETYPE = {"robot": "robot", "human": "human", "creature": "creature"}

# Camera in metres: eye height 1.6, subject at the origin. Push/pull move along the view axis (y);
# pans are modelled as a lateral truck because the IR has no separate pan rig.
_CAM_Z = 1.6
_CAM_FAR, _CAM_NEAR = -6.5, -4.0
_CAM_MID = -5.5
_TRUCK = 1.5


def _style_preset(style: str) -> str:
    s = style.lower()
    if re.search(r"storybook|\b2d\b|flat|paper|watercolou?r", s):
        return "storybook2d"
    if re.search(r"\bclay\b|claymation|plasticine", s):
        return "clay"
    if re.search(r"\btoon\b|\bcel\b|cel[- ]?shad|anime", s):  # not "cartoon": that is the default 3D look
        return "toon"
    return "pixar_like"


style_preset_for = _style_preset  # public name: the orchestrator picks the renderer from the look


def _camera(move: str, look_at: str, duration: float) -> tuple[str, list[dict[str, Any]]]:
    """(rig, keys) for a storyboard camera move."""
    def key(t: float, x: float, y: float) -> dict[str, Any]:
        return {"t": t, "pos": [x, y, _CAM_Z], "look_at": look_at}

    d = duration
    return {
        "static": ("static", [key(0, 0, _CAM_MID), key(d, 0, _CAM_MID)]),
        "push_in": ("dolly", [key(0, 0, _CAM_FAR), key(d, 0, _CAM_NEAR)]),
        "pull_out": ("dolly", [key(0, 0, _CAM_NEAR), key(d, 0, _CAM_FAR)]),
        "pan_right": ("dolly", [key(0, -_TRUCK, _CAM_MID), key(d, _TRUCK, _CAM_MID)]),
        "pan_left": ("dolly", [key(0, _TRUCK, _CAM_MID), key(d, -_TRUCK, _CAM_MID)]),
    }[move]


def _shot(sb_shot: Shot, index: int, start: float) -> dict[str, Any]:
    actors = sb_shot.characters
    ids = [p.character_id for p in actors]
    look_at = f"{ids[0]}.head" if len(ids) == 1 else "set.center"
    rig, keys = _camera(sb_shot.camera, look_at, sb_shot.duration)

    t, lines = LINE_LEAD_IN, []
    for d in sb_shot.dialogue:
        lines.append({"character": d.character_id, "text": d.text, "t": round(t, 3)})
        t += estimate_speech_seconds(d.text) + LINE_GAP

    xs = [MARK_X[p.position] for p in actors]
    if len(set(xs)) < len(xs):  # never two actors on one spot: fan out in the stated order, MARK_SPACING apart
        order = sorted(range(len(xs)), key=lambda i: (xs[i], i))
        for rank, i in enumerate(order):
            xs[i] = (rank - (len(xs) - 1) / 2) * MARK_SPACING

    ir_actors = []
    for p, x in zip(actors, xs, strict=True):
        others = [i for i in ids if i != p.character_id]
        tracks: list[dict[str, Any]] = [
            {"type": "clip", "clip": ACTION_CLIPS[p.action], "t": 0, "blend": 0.3},
            {"type": "emotion", "value": p.emotion, "t": 0, "intensity": 0.8},
        ]
        if others:  # two-shots: characters look at each other, which reads as a conversation
            tracks.append({"type": "gaze", "target": f"{others[0]}.head", "t": 0})
        ir_actors.append({"character": p.character_id, "mark": [x, 0, 0],
                          "facing": others[0] if others else "camera", "tracks": tracks})

    return {
        "id": f"s{index + 1:02d}", "environment": sb_shot.scene_id, "start_s": round(start, 3),
        "duration_s": sb_shot.duration, "beat": sb_shot.beat, "caption": sb_shot.caption,
        "camera": {"lens_mm": 35, "rig": rig, "keys": keys}, "actors": ir_actors, "dialogue": lines,
        "transitions": {"in": "cut", "out": "cut"},
    }


def storyboard_to_ir(
    sb: Storyboard,
    *,
    project_id: str,
    brief: Mapping[str, Any] | None = None,
    style_preset: str | None = None,
    fps: int = FPS,
) -> AnimationIR:
    """Convert *sb* into a validated IR.

    ``project_id`` is explicit (not generated) so the same storyboard always yields the same document.
    """
    brief = dict(brief or {})
    fmt: str = brief["format"] if brief.get("format") in ("16:9", "9:16", "1:1") else "16:9"
    style = str(brief.get("style") or sb.style_guide.style or "")
    brand = [c for c in ((brief.get("brand") or {}).get("colors") or []) if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c))]

    characters = [{
        "id": c.id, "name": c.name, "role": c.role, "archetype": ARCHETYPE.get(c.kind, "custom"),
        "customisation": {
            "materials": {slot: {"base_color": getattr(c.colors, slot), "roughness": 0.5}
                          for slot in ("primary", "secondary", "accent")},
            "accessory_tags": list(c.accessories),
        },
        # Placeholder until forge-audio maps legacy voice classes to real voices (Kokoro).
        "voice": {"provider_voice": f"legacy:{c.voice}", "pitch": 0, "speed": 1.0},
    } for c in sb.characters]

    environments = [{
        "id": s.id, "template": s.environment, "time_of_day": s.time_of_day,
        "lighting_preset": LIGHTING[s.time_of_day], "props": [{"tag": p} for p in s.props],
    } for s in sb.scenes]

    shots, t = [], 0.0
    for i, sh in enumerate(sb.shots):
        shots.append(_shot(sh, i, t))
        t += sh.duration
    # A dissolve marks a change of location; cuts everywhere else.
    for prev, nxt in zip(shots, shots[1:], strict=False):
        if prev["environment"] != nxt["environment"]:
            prev["transitions"]["out"] = "dissolve:0.4"
            nxt["transitions"]["in"] = "dissolve:0.4"

    ir = {
        "ir_version": "2.0",
        "project": {
            "id": project_id, "title": sb.title, "format": fmt, "fps": fps,
            "resolution": list(resolution_for(fmt, RENDER_HEIGHT)),
            "style_preset": style_preset or _style_preset(style),
            "duration_target_s": round(t, 3), "brand": {"colors": brand},
        },
        "characters": characters,
        "environments": environments,
        "audio": {"music_cues": [{"start_s": 0, "mood": sb.music.mood, "tempo": sb.music.tempo}], "sfx": []},
        "shots": shots,
    }
    return AnimationIR.model_validate(ir)
