"""Per-actor motion planning: (action word, shot length) -> a motion block the renderer plays.

The block is self-contained (the clips are inlined), deterministic (phases come from the character's seed) and
small (one cycle of each clip), so it can live inside the shot spec that the render cache hashes: changing a
clip in the library changes exactly the shots that use it.

Returns ``None`` when the action is better performed procedurally (wave, jump, celebrate, think) or the clip
is not installed — the renderer then uses the procedural animator, so a film always renders.
"""

from __future__ import annotations

from typing import Any

from forge_blender_runtime import clips, retarget
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.motion import ENTRY_DISTANCE
from forge_blender_runtime.rig import SCALE
from services.motion.library import MotionLibrary
from services.motion.vocabulary import ACTIONS, procedural_for

FADE = 0.3            # cross-fade between clips (s)
TURN_LEAD = 0.8       # a walk-in turns to its final facing over its last steps (s), not on the spot
MIN_ONE_SHOT_LEAD = 0.25  # a one-shot never starts on the first frame: the audience must see the character first


def _phase(seed: int, clip: dict[str, Any]) -> float:
    """Where in its cycle a loop starts, so two characters playing the same loop are never in lockstep."""
    return round((seed * 0.6180339887 % 1.0) * clips.duration(clip), 4)


def _feet(pose: tuple[dict, tuple]) -> list[tuple[float, float]]:
    c = k.Posed(*pose).contacts()
    return [((p["heel"][0] + p["toe"][0]) / 2, (p["heel"][1] + p["toe"][1]) / 2) for p in c.values()]


def _lift(pose: tuple[dict, tuple]) -> float:
    """How far the feet are off the floor (sum of each foot's lowest sole point): 0 in double support."""
    c = k.Posed(*pose).contacts()
    return sum(max(0.0, min(p["heel"][2], p["toe"][2])) for p in c.values())


def _best_time(clip: dict[str, Any], target: list[tuple[float, float]]) -> float:
    """Time within *clip* of the frame best suited to hand over to a pose with *target* feet: feet close to
    the target *and* both on the floor (a foot blended out of mid-swing is pulled to the floor while it still
    moves fast — measured as 3 m/s toe slides). Lift is weighted 3x: a 10 cm-high swing foot costs like 30 cm
    of distance."""
    best_i, best_d = 0, float("inf")
    for i in range(clip["frames"]):
        pose = retarget.clip_pose(clip, i)
        feet = _feet(pose)
        d = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(feet, target, strict=True))
        d += 3.0 * _lift(pose)
        if d < best_d:
            best_i, best_d = i, d
    return best_i / clip["fps"]


def match_offset(clip: dict[str, Any], target: list[tuple[float, float]], at: float) -> float:
    """Offset that plays *clip* at its best match for the *target* feet exactly at shot time *at*.

    Hand-overs between clips happen in the middle of their cross-fade; blending from a wide stride into a
    stance drags the feet, from a matching phase it reads as a natural step."""
    return round((_best_time(clip, target) - at) % clips.duration(clip), 4)


def _stop_time(gait: dict[str, Any], offset: float, target: list[tuple[float, float]], *,
               not_before: float, fade: float) -> float:
    """First shot time >= *not_before* at which *gait*, fading out over *fade*, is at its best match for the
    *target* feet in the middle of that fade."""
    best = _best_time(gait, target)
    period = clips.duration(gait)
    t2 = best - offset + fade / 2
    while t2 < not_before:
        t2 += period
    return round(t2, 4)


def _fade_for(speed: float) -> float:
    """Faster gaits need longer to blend (a walk 0.3 s, a run 0.5 s)."""
    return round(min(0.6, max(FADE, 0.25 + 0.06 * speed)), 4)


def plan_actor(action: str, *, duration: float, library: MotionLibrary, seed: int = 0) -> dict[str, Any] | None:
    spec = ACTIONS.get(action)
    if spec is None or spec.clip is None:
        return None
    clip = library.get(spec.clip)
    if clip is None:
        return None
    idle = library.get("idle")
    used = {spec.clip: clip}
    travel = None
    if spec.timing == "loop":
        segments = [{"clip": spec.clip, "start": 0.0, "end": duration + 1.0, "offset": _phase(seed, clip),
                     "open_end": True}]
    elif spec.timing == "once":
        length = clips.duration(clip)
        t0 = round(min(max(MIN_ONE_SHOT_LEAD, 0.2 * duration), max(MIN_ONE_SHOT_LEAD, duration - length - 0.3)), 4)
        if idle is None:  # hold the clip's first pose, play it once, hold its last
            segments = [{"clip": spec.clip, "start": 0.0, "end": duration + 1.0, "offset": -t0, "open_end": True}]
        else:
            used["idle"] = idle
            off = _phase(seed, idle)
            segments = [
                {"clip": "idle", "start": 0.0, "end": t0 + FADE, "offset": off},
                {"clip": spec.clip, "start": t0, "end": round(t0 + length, 4)},
            ]
            back = round(t0 + length - FADE, 4)
            if back < duration + 1.0 - 0.05:  # a clip longer than the shot never hands back to idle: the shot ends first
                segments.append({"clip": "idle", "start": back, "end": duration + 1.0,
                                 "offset": round(off + back, 4), "open_end": True})
    else:  # travel: walk/run onto the mark at the clips' own stride speeds
        planned = _plan_travel(spec.clip, clip, idle, library, duration=duration, seed=seed)
        if planned is None:
            return None  # no measured stride, or nothing to settle into: the procedural walk
        segments, travel = planned
        used = {s["clip"]: library.get(s["clip"]) for s in segments}
    return {"action": action, "source": "library", "clips": used, "segments": segments, "fade": FADE,
            "travel": travel, "arms_busy": spec.arms}


MIN_WALK_OUT = 0.6  # a runner takes at least this long of walking steps before stopping (s)


def _plan_travel(clip_id: str, gait: dict[str, Any], idle: dict[str, Any] | None, library: MotionLibrary, *,
                 duration: float, seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Segments + travel for a walk-in (walk -> stand) or a run-in (run -> walk -> stand)."""
    speed = float(gait.get("travel_speed", 0.0)) * SCALE  # armature units/s -> world m/s
    if speed <= 0 or idle is None:
        return None
    walk = library.get("walk")
    idle_offset = _phase(seed + 1, idle)
    idle_feet = _feet(clips.sample(idle, idle_offset))
    budget = max(1.0, 0.55 * duration)  # the character has arrived by then
    if clip_id != "walk" and walk is not None and float(walk.get("travel_speed", 0.0)) > 0:
        v_walk = float(walk["travel_speed"]) * SCALE
        f_run, f_walk = _fade_for(speed), _fade_for(v_walk)
        t1 = round(min(max(0.4, (ENTRY_DISTANCE - v_walk * MIN_WALK_OUT) / speed),
                       budget - MIN_WALK_OUT - f_walk), 4)
        if t1 >= 0.4:
            run_offset = _phase(seed, gait)
            hand_over = t1 - f_run / 2
            walk_offset = match_offset(walk, _feet(clips.sample(gait, hand_over + run_offset)), hand_over)
            t2 = _stop_time(walk, walk_offset, idle_feet, not_before=t1 + MIN_WALK_OUT, fade=f_walk)
            segments = [
                {"clip": clip_id, "start": 0.0, "end": t1, "offset": run_offset, "speed": round(speed, 4),
                 "fade_out": f_run},
                {"clip": "walk", "start": round(t1 - f_run, 4), "end": t2, "offset": walk_offset,
                 "speed": round(v_walk, 4), "fade_in": f_run, "fade_out": f_walk},
                {"clip": "idle", "start": round(t2 - f_walk, 4), "end": duration + 1.0, "offset": idle_offset,
                 "fade_in": f_walk, "open_end": True},
            ]
            return segments, {"end": t2, "turn": round(min(TURN_LEAD, t2 / 2), 4)}
        clip_id, gait, speed = "walk", walk, v_walk  # too short a shot to run: walk in instead
    fade = _fade_for(speed)
    offset = _phase(seed, gait)
    t2 = _stop_time(gait, offset, idle_feet, not_before=min(ENTRY_DISTANCE / speed, budget - fade), fade=fade)
    segments = [
        {"clip": clip_id, "start": 0.0, "end": t2, "offset": offset, "speed": round(speed, 4), "fade_out": fade},
        {"clip": "idle", "start": round(t2 - fade, 4), "end": duration + 1.0, "offset": idle_offset,
         "fade_in": fade, "open_end": True},
    ]
    return segments, {"end": t2, "turn": round(min(TURN_LEAD, t2 / 2), 4)}


def entry_side_for(actor: dict[str, Any], actors: list[dict[str, Any]]) -> int:
    """Which side a walk-in comes from: one with nobody standing between the frame edge and the mark (a walk-in
    from the nearer edge once walked straight through a co-star), else the side away from the character it
    faces — so it walks *towards* them —, else the nearer frame edge."""
    x = float(actor.get("mark", (0.0, 0.0, 0.0))[0])
    others = {a["character"]: float(a.get("mark", (0.0, 0.0, 0.0))[0]) for a in actors
              if a["character"] != actor["character"]}
    blocked = {1: any(ox > x + 0.05 for ox in others.values()), -1: any(ox < x - 0.05 for ox in others.values())}
    if blocked[1] != blocked[-1]:
        return -1 if blocked[1] else 1
    target = others.get(actor.get("facing", "camera"))
    if target is not None and abs(target - x) > 0.05:
        return -1 if target > x else 1
    return -1 if x < -0.01 else 1


def plan_shot(shot: dict[str, Any], library: MotionLibrary) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A copy of a 3D shot spec with every actor's motion planned, plus one summary row per actor.

    Each actor gets ``procedural`` (its stand-in without the library) and, when the library performs the action,
    ``motion``. The spec stays self-contained, so the render cache key covers the exact animation."""
    out = {**shot, "actors": []}
    rows = []
    for actor in shot.get("actors", []):
        action = actor.get("action", "idle")
        seed = int(shot.get("characters", {}).get(actor["character"], {}).get("seed", 0))
        block = plan_actor(action, duration=float(shot["duration_s"]), library=library, seed=seed)
        if block is not None and block.get("travel"):
            block["travel"]["side"] = entry_side_for(actor, shot.get("actors", []))
        planned = {**{k: v for k, v in actor.items() if k != "motion"}, "procedural": procedural_for(action)}
        if block is not None:
            planned["motion"] = block
        out["actors"].append(planned)
        rows.append({"character": actor["character"], "action": action,
                     "source": "library" if block else "procedural",
                     "clips": sorted(block["clips"]) if block else [],
                     "procedural": procedural_for(action)})
    return out, rows
