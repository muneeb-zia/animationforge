"""Per-actor motion planning: (action word, shot length) -> a motion block the renderer plays.

The block is self-contained (the clips are inlined), deterministic (phases come from the character's seed) and
small (one cycle of each clip), so it can live inside the shot spec that the render cache hashes: changing a
clip in the library changes exactly the shots that use it.

Returns ``None`` when the action is better performed procedurally (wave, jump, celebrate, think) or the clip
is not installed — the renderer then uses the procedural animator, so a film always renders.
"""

from __future__ import annotations

import math
from typing import Any

from forge_blender_runtime import clips, retarget
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.business import CLIP_FOR, palm_world, reach_of
from forge_blender_runtime.motion import ENTRY_DISTANCE
from forge_blender_runtime.rig import SCALE, body_scale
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


def _good_times(clip: dict[str, Any], target: list[tuple[float, float]], slack: float = 0.06) -> list[float]:
    """Times within *clip* whose hand-over cost (see ``_best_time``) is within *slack* of the best: a slow gait
    (a two-second carry cycle) offers a good stopping step twice a cycle, not once."""
    costs = []
    for i in range(clip["frames"]):
        pose = retarget.clip_pose(clip, i)
        feet = _feet(pose)
        d = sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(feet, target, strict=True))
        costs.append(d + 3.0 * _lift(pose))
    best = min(costs)
    return [i / clip["fps"] for i, c in enumerate(costs) if c <= best + slack]


def _stop_time(gait: dict[str, Any], offset: float, target: list[tuple[float, float]], *,
               not_before: float, fade: float, slack: float = 0.0) -> float:
    """First shot time >= *not_before* at which *gait*, fading out over *fade*, is at a (near-)best match for the
    *target* feet in the middle of that fade."""
    period = clips.duration(gait)
    best = None
    for good in _good_times(gait, target, slack):
        t2 = good - offset + fade / 2
        while t2 < not_before:
            t2 += period
        best = t2 if best is None else min(best, t2)
    return round(best if best is not None else not_before, 4)


def _fade_for(speed: float) -> float:
    """Faster gaits need longer to blend (a walk 0.3 s, a run 0.5 s)."""
    return round(min(0.6, max(FADE, 0.25 + 0.06 * speed)), 4)


def plan_actor(action: str, *, duration: float, library: MotionLibrary, seed: int = 0, stature: float = 1.0,
               approach: dict[str, Any] | None = None, once: str | None = None,
               not_before: float = 0.0) -> dict[str, Any] | None:
    """A motion block for one actor. *stature* scales stride speed (a child's legs are shorter); *approach*
    (``{"distance", "yaw0", "walk"}``) walks the actor onto its mark first; *once* is a one-shot clip the actor's
    business calls for (picking up, handing over, dropping) played after arriving, not before *not_before*."""
    if approach is not None or once is not None:
        block = _plan_business(action, duration=duration, library=library, seed=seed, stature=stature,
                               approach=approach, once=once, not_before=not_before)
        if block is not None:
            return block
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
        planned = _plan_travel(spec.clip, clip, idle, library, duration=duration, seed=seed, stature=stature)
        if planned is None:
            return None  # no measured stride, or nothing to settle into: the procedural walk
        segments, travel = planned
        used = {s["clip"]: library.get(s["clip"]) for s in segments}
    return {"action": action, "source": "library", "clips": used, "segments": segments, "fade": FADE,
            "travel": travel, "arms_busy": spec.arms}


MIN_WALK_OUT = 0.6  # a runner takes at least this long of walking steps before stopping (s)


def _plan_travel(clip_id: str, gait: dict[str, Any], idle: dict[str, Any] | None, library: MotionLibrary, *,
                 duration: float, seed: int, stature: float = 1.0) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Segments + travel for a walk-in (walk -> stand) or a run-in (run -> walk -> stand)."""
    speed = float(gait.get("travel_speed", 0.0)) * SCALE * stature  # armature units/s -> world m/s
    if speed <= 0 or idle is None:
        return None
    walk = library.get("walk")
    idle_offset = _phase(seed + 1, idle)
    idle_feet = _feet(clips.sample(idle, idle_offset))
    budget = max(1.0, 0.55 * duration)  # the character has arrived by then
    if clip_id != "walk" and walk is not None and float(walk.get("travel_speed", 0.0)) > 0:
        v_walk = float(walk["travel_speed"]) * SCALE * stature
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


ONCE_LEAD = 0.12      # after arriving, a beat before the business clip starts (s)
MIN_APPROACH = 0.35   # a start closer than this to the mark is no walk at all (m)
TAIL = 0.25           # a business clip ends at least this long before the cut (s)
# the share of a shot a walk may take, by what the walker does next: a drop must leave time to fall and spill and
# for the reaction; someone being handed something must arrive before the hand-over
WALK_SHARE = {"drop": 0.4, "throw": 0.45, "receive": 0.35, "give": 0.45}
# the loop that follows a business clip when the actor's own action has none: dismay after a drop
AFTERMATH = {"flinch": "shake_head"}


def _plan_business(action: str, *, duration: float, library: MotionLibrary, seed: int, stature: float,
                   approach: dict[str, Any] | None, once: str | None,
                   not_before: float) -> dict[str, Any] | None:
    """Walk onto the mark (optional), then play the business clip once (optional), then the action's own loop or
    the idle. Returns the block with ``business`` = ``{"clip", "start"}`` so the objects can be timed to it."""
    idle = library.get("idle")
    if idle is None:
        return None
    once_clip = library.get(once) if once else None
    if once and once_clip is None:
        once = None
    spec = ACTIONS.get(action)
    loop_id = spec.clip if spec is not None and spec.timing == "loop" and spec.clip else "idle"
    if loop_id == "idle" and once in AFTERMATH:  # after dropping the soup nobody just stands there: they react
        loop_id = AFTERMATH[once]
    loop_clip = library.get(loop_id) or idle
    if library.get(loop_id) is None:
        loop_id = "idle"
    used: dict[str, Any] = {"idle": idle}
    segments: list[dict[str, Any]] = []
    travel = None
    t_arrive = 0.0
    idle_offset = _phase(seed + 1, idle)
    if approach is not None:
        gait_id = approach.get("walk") or "walk"
        gait = library.get(gait_id) or library.get("walk")
        gait_id = gait_id if library.get(gait_id) is not None else "walk"
        if gait is None or float(gait.get("travel_speed", 0.0)) <= 0:
            return None
        speed = float(gait["travel_speed"]) * SCALE * stature
        fade = _fade_for(speed)
        offset = _phase(seed, gait)
        once_len = clips.duration(once_clip) if once_clip else 0.0
        # the walk must leave room for the business (shorten the approach rather than cut the action off) and for
        # what follows it: a drop needs time to fall and spill, a hand-over time for the other to take it
        share = WALK_SHARE.get(str(approach.get("for", "")), 0.5)
        room = max(0.6, min(duration - once_len - ONCE_LEAD - TAIL - fade, share * duration))
        dist = min(float(approach["distance"]), speed * room)
        target = _feet(clips.sample(idle, idle_offset))
        # a business walk may stop on a near-best step (it has a deadline); walk-ins keep the best match only
        t2 = _stop_time(gait, offset, target, not_before=max(0.5, dist / speed), fade=fade, slack=0.06)
        if t2 > room + 0.15:  # the next good step is past the budget: stop on the last good step before it
            earlier = _stop_time(gait, offset, target, not_before=max(0.5, room - clips.duration(gait)), fade=fade,
                                 slack=0.06)
            if earlier <= room + 0.15:
                t2 = earlier
        used[gait_id] = gait
        segments.append({"clip": gait_id, "start": 0.0, "end": t2, "offset": offset, "speed": round(speed, 4),
                         "fade_out": fade})
        travel = {"end": t2, "turn": round(min(TURN_LEAD, t2 / 2), 4), "yaw0": round(float(approach["yaw0"]), 3)}
        t_arrive = t2
        rest_start = round(t2 - fade, 4)
        rest_fade = fade
    else:
        rest_start, rest_fade = 0.0, None
    if once_clip is not None:
        length = clips.duration(once_clip)
        t0 = max(t_arrive + ONCE_LEAD, not_before, MIN_ONE_SHOT_LEAD if approach is None else 0.0,
                 0.2 * duration if approach is None else 0.0)
        t0 = round(min(t0, max(t_arrive + 0.05, duration - length - TAIL)), 4)
        used[once] = once_clip  # type: ignore[index]
        segments.append({"clip": "idle", "start": rest_start, "end": round(t0 + FADE, 4), "offset": idle_offset,
                         **({"fade_in": rest_fade} if rest_fade is not None else {})})
        segments.append({"clip": once, "start": t0, "end": round(t0 + length, 4)})
        back = round(t0 + length - FADE, 4)
        if back < duration + 1.0 - 0.05:
            used[loop_id] = loop_clip
            segments.append({"clip": loop_id, "start": back, "end": duration + 1.0,
                             "offset": round(_phase(seed, loop_clip) + back, 4), "open_end": True})
        business = {"clip": once, "start": t0, "length": round(length, 4)}
    else:
        used[loop_id] = loop_clip
        segments.append({"clip": loop_id, "start": rest_start, "end": duration + 1.0,
                         "offset": idle_offset if loop_id == "idle" else _phase(seed, loop_clip), "open_end": True,
                         **({"fade_in": rest_fade} if rest_fade is not None else {})})
        business = None
    if len(used) > 4:  # the block format allows four clips: the action's own loop gives way to the idle
        for s in segments:
            if s["clip"] == loop_id:
                s["clip"] = "idle"
        used.pop(loop_id, None)
    block = {"action": action, "source": "library", "clips": used, "segments": segments, "fade": FADE,
             "travel": travel, "arms_busy": 1.0 if once_clip else (spec.arms if spec else 0.0)}
    if business:
        block["business"] = business
    return block


def _approach(actor: dict[str, Any], actors: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Walk from ``start`` to ``mark`` (a cross), or in from off screen when a walk-in has business to do."""
    mark = tuple(actor.get("mark", (0.0, 0.0, 0.0)))
    start = actor.get("start")
    if start is None and actor.get("business") and actor.get("action") in ("walk_in", "run_in"):
        side = entry_side_for(actor, actors)
        start = (mark[0] + side * ENTRY_DISTANCE * 0.8, mark[1] + 0.6, 0.0)
    if start is None:
        return None
    d = math.hypot(mark[0] - start[0], mark[1] - start[1])
    if d < MIN_APPROACH:
        return None
    from forge_blender_runtime.motion import yaw_towards
    return {"distance": d, "yaw0": yaw_towards(tuple(start), mark)}


def _once_for(biz: dict[str, Any] | None, objects: dict[str, dict[str, Any]], outdoor: bool) -> str | None:
    """The clip an actor's business calls for (``business.CLIP_FOR``), or None (holding, carrying)."""
    if not biz:
        return None
    do = biz.get("do")
    obj = objects.get(str(biz.get("object")), {})
    if do in ("grab", "place"):
        return CLIP_FOR[f"{do}_{'floor' if biz.get('reach', 'floor' if outdoor else 'waist') == 'floor' else 'waist'}"]
    if do == "give" and obj.get("two_hands"):
        return None  # a bowl is presented in both hands: the arms already hold it out
    return CLIP_FOR.get(str(do))


def plan_shot(shot: dict[str, Any], library: MotionLibrary) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A copy of a 3D shot spec with every actor's motion planned, plus one summary row per actor.

    Each actor gets ``procedural`` (its stand-in without the library) and, when the library performs the action,
    ``motion``. The spec stays self-contained, so the render cache key covers the exact animation.

    Actors with ``start`` walk from there onto their mark; actors with ``business`` (``{"do", "object", "to"}``)
    handle a story object, and the shot's ``objects`` get their timed events (``plan_objects``)."""
    out = {**shot, "actors": []}
    rows = []
    actors = shot.get("actors", [])
    duration = float(shot["duration_s"])
    objects = {o["name"]: o for o in shot.get("objects", [])}
    outdoor = str(shot.get("environment", {}).get("template", "")) in OUTDOOR
    receivers = {str(a["business"].get("to")) for a in actors if (a.get("business") or {}).get("do") == "give"}
    # whoever is handed something walks up first; the giver reaches out once they have arrived
    order = sorted(range(len(actors)), key=lambda i: 1 if (actors[i].get("business") or {}).get("do") == "give" else 0)
    planned_by: dict[int, dict[str, Any]] = {}
    give_time: dict[str, float] = {}
    arrival: dict[str, float] = {}
    for i in order:
        actor = actors[i]
        cid = actor["character"]
        action = actor.get("action", "idle")
        ident = shot.get("characters", {}).get(cid, {})
        seed = int(ident.get("seed", 0))
        stature = body_scale(ident) / SCALE
        biz = actor.get("business") or None
        approach = _approach(actor, actors)
        once = _once_for(biz, objects, outdoor)
        if approach is not None:
            approach["for"] = "receive" if cid in receivers else str((biz or {}).get("do", ""))
        # (a carried object walks with the ordinary walk: the hold pose takes over the arms. The library's
        # carry-walk leans 34 degrees forward and strides at half speed, so a 4 s shot crossed half a metre.)
        not_before = 0.0
        if (biz or {}).get("do") == "give":
            not_before = arrival.get(str(biz.get("to")), 0.0)  # type: ignore[union-attr]
        if action in ("walk_in", "run_in") and (approach is not None or once is not None):
            action = "talk" if any(d["character"] == cid for d in shot.get("dialogue", [])) else "idle"
        block = plan_actor(action, duration=duration, library=library, seed=seed, stature=stature,
                           approach=approach, once=once, not_before=not_before)
        if block is not None and block.get("travel") and block["travel"].get("yaw0") is None:
            block["travel"]["side"] = entry_side_for(actor, actors)
        if block is not None and action == "sit" and any(d["character"] == cid for d in shot.get("dialogue", [])) \
                and library.get("sit_talk") is not None and "sit_idle" in block["clips"]:
            block["clips"]["sit_talk"] = library.get("sit_talk")  # a seated speaker gestures while seated
            del block["clips"]["sit_idle"]
            for s in block["segments"]:
                if s["clip"] == "sit_idle":
                    s["clip"] = "sit_talk"
        planned = {**{k: v for k, v in actor.items() if k != "motion"}, "procedural": procedural_for(action)}
        if action != actor.get("action"):
            planned["action"] = action
        if block is not None:
            planned["motion"] = block
        planned_by[i] = planned
        arrival[cid] = float(((block or {}).get("travel") or {}).get("end", 0.0))
        if biz and biz.get("do") == "give" and block is not None:
            give_time[str(biz.get("to"))] = _contact(block, library)[1] if block.get("business") else \
                (block["travel"]["end"] + 0.35 if block.get("travel") else 0.6)
    out["actors"] = [planned_by[i] for i in range(len(actors))]
    _record_starts(out)
    if objects:
        plan_objects(out, library)
    for planned in out["actors"]:
        block = planned.get("motion")
        rows.append({"character": planned["character"], "action": planned.get("action", "idle"),
                     "source": "library" if block else "procedural",
                     "clips": sorted(block["clips"]) if block else [],
                     "procedural": procedural_for(planned.get("action", "idle"))})
    return out, rows


OUTDOOR = ("park", "street", "city", "space")


def _record_starts(shot: dict[str, Any]) -> None:
    """Where each crossing actor actually starts (the walk ends on its mark exactly; its start follows from the
    stride), so the camera frames the whole move."""
    from forge_blender_runtime.cast import make_actor
    from forge_blender_runtime.motion import travel_path

    for a in shot["actors"]:
        travel = (a.get("motion") or {}).get("travel") or {}
        if travel.get("yaw0") is None:
            continue
        loc, _ = travel_path(make_actor(shot, a, duration=float(shot["duration_s"])), 0.0)
        a["start"] = [round(loc[0], 4), round(loc[1], 4), 0.0]


def _contact(block: dict[str, Any], library: MotionLibrary) -> tuple[str, float]:
    """(hand, shot time) at which the block's business clip touches its object."""
    biz = block["business"]
    clip = library.get(biz["clip"]) or block["clips"][biz["clip"]]
    hand, t = reach_of({**clip, "id": biz["clip"]})
    return hand, round(biz["start"] + t, 4)


def _palm_at(shot: dict[str, Any], planned: dict[str, Any], t: float, hand: str) -> list[float]:
    from forge_blender_runtime.cast import make_actor
    from forge_blender_runtime.motion import pose_at

    actor = make_actor(shot, planned, duration=float(shot["duration_s"]))
    return [round(v, 4) for v in palm_world(pose_at(actor, t), hand, actor.scale)]


def plan_objects(shot: dict[str, Any], library: MotionLibrary) -> None:
    """Time every story object's events to the planned motion (in place): who holds it when, where it rests, when it
    changes hands, falls, is put down or thrown; and give each actor the ``holds`` its arms perform."""
    duration = float(shot["duration_s"])
    end = round(duration + 1.0, 4)
    actors = {a["character"]: a for a in shot["actors"]}
    holds: dict[str, list[list[Any]]] = {cid: [] for cid in actors}
    for obj in shot.get("objects", []):
        name, two = obj["name"], bool(obj.get("two_hands"))
        events: list[dict[str, Any]] = []
        holder = obj.get("holder") if obj.get("holder") in actors else None
        users = [a for a in shot["actors"] if (a.get("business") or {}).get("object") == name]
        hand0 = "R"
        for a in users:
            cid, biz, block = a["character"], a["business"], a.get("motion") or {}
            do = biz.get("do")
            has_clip = bool(block.get("business"))
            hand, tc = _contact(block, library) if has_clip else ("R", 0.0)
            t_once = float(block["business"]["start"]) if has_clip else 0.0
            arrive = float((block.get("travel") or {}).get("end", 0.0))
            if do == "grab":
                if not has_clip:
                    continue
                events.append({"t": tc, "do": "grab", "by": cid, "hand": hand})
                holds[cid].append([tc, end, hand, two])
                if "rest" not in obj:
                    obj["rest"] = None  # filled below, once the arms are known
                obj.setdefault("_grab", (cid, tc, hand))
            elif do == "give":
                to = biz.get("to") if biz.get("to") in actors else None
                if cid == holder:
                    hand0 = hand if has_clip else ("B" if two else "R")
                if has_clip:
                    t_give = tc
                    # the hold lasts until the hand meets the receiver: a give clip starts from a hanging arm, and letting
                    # go of the hold when it starts dropped the held thing 26 cm before the reach brought it back up
                    holds[cid].append([-1.0, round(max(t_once + 0.15, tc), 4), hand, two])
                else:  # presented in both arms after walking up
                    t_give = round(min(duration - 0.6, max(arrive + 0.35, 0.6)), 4)
                    holds[cid].append([-1.0, round(t_give + 0.12, 4), "R", True])
                if to is not None:
                    to_hand = ("R" if hand == "L" else "L") if has_clip else "R"
                    events.append({"t": t_give, "do": "give", "by": cid, "to": to, "hand": hand, "to_hand": to_hand})
                    holds[to].append([round(t_give - 0.45, 4), end, to_hand, two])
            elif do in ("drop", "throw", "place"):
                if cid == holder:
                    hand0 = hand if has_clip else hand0
                if not has_clip:
                    continue
                t_ev = round(t_once + 0.06, 4) if do == "drop" else tc
                holds[cid].append([-1.0 if cid == holder else 0.0, round(t_once + (0.05 if do == "drop" else 0.15), 4),
                                   hand, two])
                ev = {"t": t_ev, "do": do, "by": cid, "hand": hand}
                if do == "drop" and obj.get("liquid"):
                    ev["spill"] = True
                events.append(ev)
                if do == "place":
                    obj.setdefault("_place", []).append((len(events) - 1, cid, tc, hand))
            elif do == "use":
                if cid == holder:
                    hand0 = hand if has_clip else hand0
                if has_clip:
                    length = float(block["business"].get("length", 1.0))
                    holds[cid].append([-1.0, round(t_once + 0.1, 4), hand, False])
                    holds[cid].append([round(t_once + length - 0.1, 4), end, hand, False])
                else:
                    holds[cid].append([-1.0, end, "R", two])
            elif do == "hold":
                holds[cid].append([-1.0, end, "B" if two else "R", two])
        if holder is not None and not any(h[0] < 0 for h in holds[holder]):
            holds[holder].append([-1.0, end, "B" if two else hand0, two])  # carried all shot long
        obj["hand"] = hand0 if hand0 != "B" else "R"
        obj["events"] = sorted(events, key=lambda e: e["t"])
    for cid, hs in holds.items():
        if hs:
            actors[cid]["holds"] = sorted(hs, key=lambda h: h[0])
    for obj in shot.get("objects", []):  # positions from the final arms (holds change where palms are)
        grab = obj.pop("_grab", None)
        if grab is not None:
            cid, tc, hand = grab
            obj["rest"] = _palm_at(shot, actors[cid], tc, hand)
        elif obj.get("rest") is None:
            obj.pop("rest", None)
        for idx, cid, tc, hand in obj.pop("_place", []):
            obj["events"][idx]["at"] = _palm_at(shot, actors[cid], tc, hand)
