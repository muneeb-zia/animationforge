"""Actors of a shot (pure Python): the one place a shot spec becomes ``motion.Actor`` objects.

Used inside Blender (``jobs._cast``) to bake the final render, and outside it (foot QC, previs, collision
analysis) to evaluate the same motion — so a previs is guaranteed to show what the render will do.
"""

from __future__ import annotations

from typing import Any

from forge_blender_runtime import motion, rig


def procedural_action(actor: dict[str, Any]) -> str:
    """The procedural action for an actor: the Director's word if the procedural animator knows it, else the
    stand-in the compiler chose (``procedural``), else idle. Used whenever no library clip is attached."""
    for name in (actor.get("action"), actor.get("procedural")):
        if name in motion.ACTIONS:
            return name
    return "idle"


def marks_of(spec: dict[str, Any]) -> dict[str, tuple[float, float, float]]:
    return {a["character"]: tuple(a.get("mark", (0, 0, 0))) for a in spec.get("actors", [])}  # type: ignore[misc]


def make_actor(spec: dict[str, Any], a: dict[str, Any], *, duration: float, kind: str | None = None) -> motion.Actor:
    """The animator's actor for entry *a* of ``spec["actors"]``. *duration* is the animated length (the Blender
    job passes frames / fps, i.e. the shot rounded to whole frames)."""
    cid = a["character"]
    marks = marks_of(spec)
    ident = spec["characters"][cid]
    lines = spec.get("dialogue", [])
    facing = a.get("facing", "camera")
    other = marks.get(facing) if facing != "camera" else None
    gaze = a.get("gaze")
    gaze_pt = None
    if gaze == "camera":
        gaze_pt = tuple(spec["camera"]["keys"][0]["pos"])
    elif gaze:
        gaze_pt = rig.target_point(gaze, marks)
    return motion.Actor(
        id=cid, action=procedural_action(a), motion=a.get("motion"), mark=marks[cid],
        facing_yaw=motion.facing_yaw(marks[cid], other), duration=duration,
        speaking=[(ln["start"], ln["end"]) for ln in lines if ln["character"] == cid],
        listening=[(ln["start"], ln["end"]) for ln in lines if ln["character"] != cid],
        gaze=gaze_pt, kind=kind or ident.get("kind", "human"), seed=int(ident.get("seed", 0)))  # type: ignore[arg-type]
