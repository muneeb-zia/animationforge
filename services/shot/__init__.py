"""AnimationForge shot service — storyboard + voice timings -> render timeline."""

from __future__ import annotations

from typing import Any

from services.story.schemas import Storyboard, estimate_speech_seconds

LINE_LEAD_IN = 0.35
LINE_GAP = 0.25
SHOT_TAIL = 0.5


def resolution_for(fmt: str, height: int) -> tuple[int, int]:
    """Return (width, height) for an aspect ratio string and nominal height."""
    height = max(144, int(height))
    if fmt == "9:16":
        w, h = height, int(round(height * 16 / 9))
    elif fmt == "1:1":
        w, h = height, height
    else:  # 16:9
        w, h = int(round(height * 16 / 9)), height
    return w // 2 * 2, h // 2 * 2


def plan_lines(shot: dict[str, Any], names: dict[str, str], durations: dict[str, float]) -> tuple[list[dict], float]:
    """Lay dialogue sequentially inside a shot.  Returns (lines, min_shot_duration)."""
    t = LINE_LEAD_IN
    lines: list[dict[str, Any]] = []
    for i, d in enumerate(shot["dialogue"]):
        key = f"{shot['id']}_{i}"
        dur = durations.get(key) or estimate_speech_seconds(d["text"])
        if d.get("at") is not None:  # the director timed it to the action
            t = float(d["at"])
        lines.append({
            "key": key, "character_id": d["character_id"], "name": names.get(d["character_id"], ""),
            "text": d["text"], "start": round(t, 3), "end": round(t + dur, 3), "emotion": d.get("emotion") or "",
        })
        t += dur + LINE_GAP
    return lines, (t - LINE_GAP + SHOT_TAIL) if lines else 0.0


def build_timeline(
    story: Storyboard | dict[str, Any],
    identities: dict[str, dict[str, Any]],
    *,
    width: int,
    height: int,
    fps: int,
    line_durations: dict[str, float] | None = None,
    brand_color: str = "#FFD166",
) -> dict[str, Any]:
    """Compute final shot timing (stretching shots to fit their speech) and the timeline."""
    sb = story if isinstance(story, Storyboard) else Storyboard.model_validate(story)
    names = {c.id: c.name for c in sb.characters}
    durations = line_durations or {}
    scenes = {
        s.id: {
            "environment": s.environment, "time_of_day": s.time_of_day, "props": s.props,
            "accent": identities[next(iter(identities))]["accent"] if identities else "#FFD166",
        }
        for s in sb.scenes
    }
    shots: list[dict[str, Any]] = []
    cursor = 0.0
    for sh in sb.shots:
        raw = sh.model_dump()
        lines, needed = plan_lines(raw, names, durations)
        dur = round(max(sh.duration, needed), 2)
        shots.append({
            "id": sh.id, "scene_id": sh.scene_id, "start": round(cursor, 3), "duration": dur,
            "camera": sh.camera, "beat": sh.beat, "placements": raw["characters"],
            "lines": lines, "caption": sh.caption, "caption_at": getattr(sh, "caption_at", 0.0), "caption_dur": getattr(sh, "caption_dur", 0.0), "sfx": list(getattr(sh, "sfx", []) or []),
            **({"fx": list(sh.fx)} if getattr(sh, "fx", None) else {}),
            **({"ambience": list(sh.ambience)} if getattr(sh, "ambience", None) else {}),
            **({"gags": list(sh.gags)} if getattr(sh, "gags", None) else {}),
            **({"music": dict(sh.music)} if getattr(sh, "music", None) else {}),
            **({"sing": list(sh.sing)} if getattr(sh, "sing", None) else {}),
        })
        cursor += dur
    return {
        "fps": fps, "width": width, "height": height, "duration": round(cursor, 3),
        "title": sb.title, "brand_color": brand_color,
        "characters": identities, "scenes": scenes, "shots": shots,
        "music": sb.music.model_dump(),
    }
