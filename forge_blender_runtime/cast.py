"""Actors of a shot (pure Python): the one place a shot spec becomes ``motion.Actor`` objects.

Used inside Blender (``jobs._cast``) to bake the final render, and outside it (foot QC, previs, collision
analysis) to evaluate the same motion — so a previs is guaranteed to show what the render will do.
"""

from __future__ import annotations

from typing import Any

from forge_blender_runtime import acting, motion, rig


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
    scales = scales_of(spec)
    if gaze == "camera":
        gaze_pt = tuple(spec["camera"]["keys"][0]["pos"])
    elif gaze:
        gaze_pt = rig.target_point(gaze, marks, scales)
    # handing something over needs the two to face each other squarely, not the usual cheat open to the camera
    yaw = (motion.yaw_towards(marks[cid], other) if a.get("face") == "full" and other is not None
           else motion.facing_yaw(marks[cid], other))
    if rig.PROFILE == "toon":
        yaw = max(-motion.TOON_MAX_YAW, min(motion.TOON_MAX_YAW, yaw))
    start = a.get("start")
    if any("look" in b for b in (a.get("acting") or [])):  # the performance says where they look, frame by frame (``touch``)
        gaze_pt = None
    speaking = [(float(ln["start"]), float(ln["end"])) for ln in lines if ln["character"] == cid]
    beats = list(a.get("acting") or [])
    if not beats and rig.PROFILE == "toon":  # any storyboard moves like a cartoon, authored or not
        travels = bool((a.get("motion") or {}).get("travel")) or a.get("start") is not None
        busy = travels or bool(a.get("business")) or bool(a.get("holds"))
        beats = acting.auto_beats(str(a.get("action", "idle")), str(a.get("emotion", "neutral")), duration, speaking,
                                  int(ident.get("seed", 0)), busy=busy)
    return motion.Actor(
        id=cid, action=procedural_action(a), motion=a.get("motion"), mark=marks[cid],
        facing_yaw=yaw, duration=duration,
        acting=beats, speaking=speaking,
        listening=[(ln["start"], ln["end"]) for ln in lines if ln["character"] != cid],
        gaze=gaze_pt, kind=kind or ident.get("kind", "human"), seed=int(ident.get("seed", 0)),  # type: ignore[arg-type]
        scale=scales.get(cid, rig.SCALE), posture=motion.posture_for(ident),
        holds=[(float(h[0]), float(h[1]), str(h[2]), bool(h[3])) for h in a.get("holds", [])],
        start=tuple(start) if start is not None and not a.get("motion") else None)  # type: ignore[arg-type]


def scales_of(spec: dict[str, Any]) -> dict[str, float]:
    """Each character's body scale (``rig.body_scale``)."""
    return {cid: rig.body_scale(ident) for cid, ident in spec.get("characters", {}).items()}


def framing_marks(spec: dict[str, Any]) -> dict[str, tuple[float, float, float]]:
    """Marks plus where actors start a cross (``<id>~start``): the camera keeps the whole move in frame."""
    out = marks_of(spec)
    for a in spec.get("actors", []):
        if a.get("start") is not None:
            out[f"{a['character']}~start"] = tuple(a["start"])  # type: ignore[assignment]
        for i, b in enumerate(a.get("acting") or []):  # the camera keeps a whole dash in frame
            if b.get("to"):
                out[f"{a['character']}~to{i}"] = (float(b["to"][0]), float(b["to"][1]), 0.0)
    return out
