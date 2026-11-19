"""MVP ``Storyboard`` -> ``AnimationIR`` (architecture §7, 'Migration').

The story stage keeps producing a ``Storyboard``; this module is the bridge that lets every later stage
(and the Blender/Godot compilers) work from the IR instead. It is deterministic — same inputs, same IR,
same hashes — and invents nothing the storyboard did not say: where the IR needs a value the storyboard
has no opinion on (camera distances, marks, lighting presets) the choice is a named constant below.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from forge_blender_runtime.rig import EYE_HEIGHT, HEIGHT, PROFILE, body_scale
from services.ir.models import AnimationIR
from services.motion.vocabulary import ACTION_CLIPS
from services.shot import LINE_GAP, LINE_LEAD_IN, resolution_for
from services.story.people import body_plan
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
    if re.search(r"vinyl|toy|shorts?\b|kids?\b", s):
        return "vinyl_toy"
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


# Shot grammar: size -> (lens mm, camera distance in eye-heights of the subject, what the camera looks at).
# Distance = visible height / (2 tan(vfov / 2)), sized for OUR characters: cartoon heads are big (0.56 m with the rig's
# 0.25 head radius at scale 1.12, more under a chef's hat), so a head-and-shoulders close-up must show ~1.1 m, a
# waist-up medium ~1.6 m. Measured on rendered frames: real-human distances (1.15 / 1.65) cropped the head.
FRAMING = {
    "wide": (30.0, None, "set.center"),        # establishing: further back than the classic shot, the whole set reads
    "two_shot": (35.0, 2.9, "set.center"),     # both characters, closer than the classic shot
    "medium": (40.0, 2.2, "body"),             # waist-up, head in the upper third
    "close_up": (50.0, 1.85, "head"),          # head and shoulders: reactions, decisions, emotion
    "over_shoulder": (40.0, None, "head"),     # past the listener's shoulder onto the subject's face
    "extreme_close_up": (60.0, 1.2, "head"),   # just the eyes and the mouth: the big reaction
}
if PROFILE == "kit":  # MVP 2's kit characters have human proportions (head ~0.25 m): human framing distances
    WIDE_DIST = 5.0  # 6 m left the kit's human-sized characters small in the first MVP 2 film
    FRAMING = {**FRAMING, "two_shot": (35.0, 2.4, "set.center"), "medium": (40.0, 1.3, "body"),
               "close_up": (50.0, 0.96, "head")}
WIDE_DIST, WIDE_Z = 7.2, 1.85
OTS_BACK, OTS_SIDE = 0.75, 0.45  # behind the listener's head and towards the camera side (the 180-degree line holds)
ANGLE_LOW = 0.55   # a low angle puts the lens at 55 % of the subject's eye height: the subject looms
ANGLE_HIGH = 0.45  # a high angle raises it this far (m) above the eyes, x4 on a wide: the subject looks small
#                   (0.85 looked straight down onto a chef's hat)


def _eye(heights: Mapping[str, float], cid: str) -> float:
    return heights.get(cid, _CAM_Z - 0.14)


def _framed_camera(sb_shot: Shot, marks: Mapping[str, tuple[float, float]],
                   heights: Mapping[str, float]) -> dict[str, Any]:
    """Camera for a storyboard shot that names its framing (``shot`` / ``subject`` / ``angle``).

    The move (push, pull, pan) is applied on top of the framing and scaled to the camera distance, so a push-in on a
    close-up is a slow creep and a pan on a wide a real truck. ``frame`` lists who must stay in the picture: a close-up
    fits its subject only, so the other character may leave the frame (``framing.fit_marks``)."""
    size, subject, d = sb_shot.shot or "two_shot", sb_shot.subject, sb_shot.duration
    lens, rel, aim = FRAMING[size]
    ids = list(marks)
    frame: list[str] | None = None
    if size in ("wide", "two_shot") or subject not in marks:
        cx = sum(m[0] for m in marks.values()) / len(marks)
        cy = sum(m[1] for m in marks.values()) / len(marks)
        eye = sum(_eye(heights, c) for c in ids) / len(ids)
        dist = WIDE_DIST if size == "wide" else (rel or 2.9) * eye
        pos = (cx, cy - dist, WIDE_Z if size == "wide" else eye + 0.05)
        look, target = "set.center", (cx, cy, eye * 0.8)
    else:
        sx, sy = marks[subject]
        eye = _eye(heights, subject)
        look, frame = f"{subject}.{aim}", [subject]
        target = (sx, sy, eye if aim == "head" else eye * 0.68)
        others = [c for c in ids if c != subject]
        if size == "over_shoulder" and others:
            o = min(others, key=lambda c: math.hypot(marks[c][0] - sx, marks[c][1] - sy))
            ux, uy = sx - marks[o][0], sy - marks[o][1]
            n = math.hypot(ux, uy) or 1.0
            ux, uy = ux / n, uy / n
            px, py = (uy, -ux) if -ux <= 0 else (-uy, ux)  # the perpendicular on the camera's side (-y)
            pos = (marks[o][0] - ux * OTS_BACK + px * OTS_SIDE, marks[o][1] - uy * OTS_BACK + py * OTS_SIDE,
                   _eye(heights, o) + 0.08)
        else:
            dist = (rel or 1.0) * eye
            pos = (sx, sy - dist, eye + (0.0 if size == "close_up" else 0.05))
    if sb_shot.angle == "low":
        pos = (pos[0], pos[1], max(0.35, 0.75 if size == "wide" else target[2] * ANGLE_LOW))
    elif sb_shot.angle == "high":
        pos = (pos[0], pos[1], target[2] + ANGLE_HIGH * (4.0 if size == "wide" else 1.0))
    dist = math.dist(pos, target)

    def key(t: float, q: tuple[float, float, float]) -> dict[str, Any]:
        return {"t": t, "pos": [round(q[0], 3), round(q[1], 3), round(q[2], 3)], "look_at": look}

    def along(f: float) -> tuple[float, float, float]:
        return tuple(t + (p - t) * f for p, t in zip(pos, target, strict=True))  # type: ignore[return-value]

    move = sb_shot.camera
    if move == "push_in":
        rig, keys = "dolly", [key(0, along(1.22)), key(d, along(0.88))]
    elif move == "pull_out":
        rig, keys = "dolly", [key(0, along(0.88)), key(d, along(1.22))]
    elif move in ("pan_left", "pan_right"):
        w = (1.0 if move == "pan_right" else -1.0) * max(0.25, 0.18 * dist)
        rig, keys = "dolly", [key(0, (pos[0] - w, pos[1], pos[2])), key(d, (pos[0] + w, pos[1], pos[2]))]
    else:
        rig, keys = "static", [key(0, pos), key(d, pos)]
    cam: dict[str, Any] = {"lens_mm": lens, "rig": rig, "keys": keys}
    if frame is not None:
        cam["frame"] = frame
    return cam


GIVE_GAP = 0.8 if PROFILE == "toon" else 0.95  # m between a giver and the one receiving: both arms meet halfway
GRAB_PULL = 0.45    # a character fetching something walks this share of the way towards the centre ...
GRAB_DEPTH = 0.35   # ... and a little upstage, so we see them reach for it
CROSS_FROM, CROSS_TO = 1.4, 0.4  # a carrier crosses from beyond its slot to near the centre before a drop/throw
MIN_MOVE = 0.6      # a character whose new mark is closer than this to where they stood just stays


SLOTS_X = (-1.5, 1.5, 0.0, -2.6, 2.6)  # where a newcomer may stand, nearest its stated slot first
MIN_GAP = 1.0                          # a newcomer never stands closer than this to someone already there


def _block(sb_shot: Shot, xs: list[float], last: dict[str, tuple[float, float]],
           ys: list[float] | None = None) -> dict[str, dict[str, Any]]:
    """Blocking: where each actor ends (``mark``) and where they come from (``start``).

    Characters keep their place from the previous shot of the same scene and walk to the new one; the business
    moves them: a giver walks up to the receiver, a character fetching something walks towards the middle where
    it waits, a carrier crosses the set before dropping or throwing. A first entrance keeps its walk-in."""
    ids = [p.character_id for p in sb_shot.characters]
    marks = {cid: (x, y) for cid, x, y in zip(ids, xs, ys or [0.0] * len(xs), strict=True)}
    out: dict[str, dict[str, Any]] = {cid: {"mark": marks[cid], "start": last.get(cid)} for cid in ids}
    for p in sb_shot.characters:
        cid, x = p.character_id, marks[p.character_id][0]
        if p.business == "give" and p.to in marks:
            rx, ry = marks[p.to]
            side = 1.0 if x >= rx else -1.0
            out[cid]["mark"] = (rx + side * GIVE_GAP, ry)
            out[cid]["face"] = "full"
            out[cid]["facing"] = p.to
            out[p.to]["face"] = "full"
            out[p.to]["facing"] = cid
            if out[cid]["start"] is None and not p.mark:  # a mark says where they stand: no invented walk-in
                out[cid]["start"] = (rx + side * (GIVE_GAP + 1.3), ry + 0.2)
        elif p.business == "grab":
            out[cid]["mark"] = (x * (1 - GRAB_PULL), GRAB_DEPTH)
            if out[cid]["start"] is None:
                out[cid]["start"] = (x, 0.0)
        elif p.business in ("drop", "throw"):  # carried across towards the middle, where the camera looks
            out[cid]["mark"] = (x * CROSS_TO, 0.1)
            if out[cid]["start"] is None:
                out[cid]["start"] = (x * CROSS_FROM, 0.15)
    for _cid, b in out.items():
        s, m = b.get("start"), b["mark"]
        if s is not None and math.hypot(s[0] - m[0], s[1] - m[1]) < MIN_MOVE:
            b["start"] = None
    return out


def _enters(sb_shot: Shot, cid: str) -> bool:
    return any(p.character_id == cid and p.action in ("walk_in", "run_in") for p in sb_shot.characters)


# 9:16 is narrow: stand closer together (the toy characters most of all: a child's arm span is under a metre)
SHORTS_MARK_X = ({"left": -0.56, "center": 0.0, "right": 0.56} if PROFILE == "toon"
                 else {"left": -0.75, "center": 0.0, "right": 0.75})


def _shorts_camera(sb_shot: Shot, marks: Mapping[str, tuple[float, float]], heights: Mapping[str, float],
                   statures: Mapping[str, float], lines: list[dict[str, Any]], *, first: bool,
                   counter: list[int], pace: str = "") -> dict[str, Any]:
    from services.ir.camera_moves import apply_move, marks_during, plan_setups
    from services.ir.shorts import plan_cuts, segment_keys

    ends = {i: ln["t"] + estimate_speech_seconds(ln["text"]) for i, ln in enumerate(lines)}
    ids = [p.character_id for p in sb_shot.characters]
    segs = plan_setups(sb_shot.setups, sb_shot.duration, ids) if sb_shot.setups else []
    if not segs:
        segs = plan_cuts(sb_shot, first=first, lines=lines, line_end=ends, counter=counter, pace=pace)
    beats = {p.character_id: p.acting for p in sb_shot.characters}
    keys: list[dict[str, Any]] = []
    runs = any(b.get("to") for acting in beats.values() for b in acting)
    for seg in segs:
        follow = getattr(seg, "follow", "") if getattr(seg, "move", "") == "follow" else ""
        # a following camera frames its runner, not the whole of the run: that is what makes the world rush past
        local = {follow: marks[follow]} if follow in marks else marks
        if sb_shot.setups and not follow:  # a set-up frames people where they are during it, not where the shot began
            local = marks_during(seg, ids, marks, beats)
            if runs and not getattr(seg, "move", ""):  # "papa.head" would aim at his starting mark: use the explicit point
                seg.move = "hold"  # type: ignore[attr-defined]
        plain = segment_keys(seg, local, heights, statures, kit=PROFILE == "kit", size=(720, 1280))
        keys += apply_move(seg, plain, local, beats, statures)
    return {"lens_mm": keys[0]["lens_mm"], "rig": "dolly", "keys": keys,
            "cuts": [{"t0": s.t0, "t1": s.t1, "size": s.size, "subject": s.subject, "angle": s.angle, "why": s.why}
                     for s in segs]}


def _shot(sb_shot: Shot, index: int, start: float,
          last: dict[str, tuple[float, float]] | None = None,
          heights: Mapping[str, float] | None = None, *, shorts: bool = False,
          statures: Mapping[str, float] | None = None, counter: list[int] | None = None,
          pace: str = "") -> dict[str, Any]:
    actors = sb_shot.characters
    ids = [p.character_id for p in actors]
    look_at = f"{ids[0]}.head" if len(ids) == 1 else "set.center"

    t, lines = LINE_LEAD_IN, []
    for d in sb_shot.dialogue:
        lines.append({"character": d.character_id, "text": d.text, "t": round(t, 3)})
        t += estimate_speech_seconds(d.text) + LINE_GAP

    xs = [(SHORTS_MARK_X if shorts else MARK_X)[p.position] for p in actors]
    if len(set(xs)) < len(xs):  # never two actors on one spot: fan out in the stated order, MARK_SPACING apart
        order = sorted(range(len(xs)), key=lambda i: (xs[i], i))
        for rank, i in enumerate(order):
            xs[i] = (rank - (len(xs) - 1) / 2) * MARK_SPACING
    known = {} if last is None else {c: v for c, v in last.items() if c in ids and not _enters(sb_shot, c)
                                     and not next(p for p in actors if p.character_id == c).mark}
    ys = [0.0] * len(xs)
    if known:  # screen direction: whoever is already in the scene stays where they were (no swapping sides)
        for i, p in enumerate(actors):
            if p.character_id in known:
                xs[i], ys[i] = known[p.character_id]
        taken = [known[p.character_id][0] for p in actors if p.character_id in known]
        for i, p in enumerate(actors):
            if p.character_id in known:
                continue
            free = sorted(SLOTS_X, key=lambda x: (min((abs(x - t) for t in taken), default=9.0) < MIN_GAP,
                                                   abs(x - xs[i])))
            xs[i] = free[0]
            taken.append(xs[i])
    for i, p in enumerate(actors):  # the director's own blocking wins over every rule above
        if len(p.mark) == 2:
            xs[i], ys[i] = p.mark[0], p.mark[1]
    blocking = _block(sb_shot, xs, known, ys)
    if shorts:
        framed = {c: b["mark"] for c, b in blocking.items()}
        for p in actors:  # the same points the renderer fits (cast.framing_marks), or the camera aims at the start
            for i, beat in enumerate(p.acting):
                if beat.get("to"):
                    framed[f"{p.character_id}~to{i}"] = (float(beat["to"][0]), float(beat["to"][1]))
        camera = _shorts_camera(sb_shot, framed, heights or {},
                                statures or {}, lines, first=index == 0,
                                counter=counter if counter is not None else [0], pace=pace)
    elif sb_shot.shot or sb_shot.angle:
        camera = _framed_camera(sb_shot, {c: b["mark"] for c, b in blocking.items()}, heights or {})
    else:  # the classic framing, unchanged since the MVP (goldens; storyboards that name no framing)
        rig, keys = _camera(sb_shot.camera, look_at, sb_shot.duration)
        camera = {"lens_mm": 35, "rig": rig, "keys": keys}

    ir_actors = []
    for p in actors:
        others = [i for i in ids if i != p.character_id]
        b = blocking[p.character_id]
        tracks: list[dict[str, Any]] = [
            {"type": "clip", "clip": ACTION_CLIPS[p.action], "t": 0, "blend": 0.3},
            {"type": "emotion", "value": p.emotion, "t": 0, "intensity": 0.8},
        ]
        if others and p.look != "camera":  # two-shots: characters look at each other, which reads as a conversation
            target = b.get("facing") if b.get("facing") in others else others[0]
            tracks.append({"type": "gaze", "target": f"{target}.head", "t": 0})
        held = {o for o, who in sb_shot.holding.items() if who == p.character_id}
        if p.business and p.object:
            tracks.append({"type": "prop", "object": p.object, "do": p.business, "t": 0,
                           "holding": p.object in held, **({"to": p.to} if p.business == "give" and p.to else {})})
        for o in sorted(held - {p.object}):  # carried along from an earlier shot
            tracks.append({"type": "prop", "object": o, "do": "hold", "t": 0, "holding": True})
        if p.acting:
            tracks.append({"type": "acting", "beats": p.acting})
        actor: dict[str, Any] = {"character": p.character_id, "mark": [round(b["mark"][0], 3), round(b["mark"][1], 3), 0],
                                 "facing": "camera" if p.look == "camera" else b.get("facing") or (others[0] if others else "camera"),
                                 "tracks": tracks}
        if b.get("start") is not None:
            actor["start"] = [round(b["start"][0], 3), round(b["start"][1], 3), 0]
        ir_actors.append(actor)

    return {
        "id": f"s{index + 1:02d}", "environment": sb_shot.scene_id, "start_s": round(start, 3),
        "duration_s": sb_shot.duration, "beat": sb_shot.beat, "caption": sb_shot.caption,
        "camera": camera, "actors": ir_actors, "dialogue": lines,
        "transitions": {"in": "cut", "out": "cut"},
        **({"gags": sb_shot.gags} if sb_shot.gags else {}),
        **({"weather": sb_shot.weather} if sb_shot.weather else {}),
    }


def _statures(sb: Storyboard) -> dict[str, float]:
    """Standing height of every character in metres (``rig.HEIGHT`` x body scale)."""
    out = {}
    for c in sb.characters:
        plan = body_plan(c.model_dump())
        out[c.id] = round(body_scale({"kind": c.kind, "age": plan["age"], "gender": plan["gender"]}) * HEIGHT, 3)
    return out


def eye_heights(sb: Storyboard) -> dict[str, float]:
    """World eye height of every character (``rig.target_point``'s head point): a child's close-up is shot from a
    child's eye level, not from an adult's looking down."""
    out = {}
    for c in sb.characters:
        plan = body_plan(c.model_dump())
        s = body_scale({"kind": c.kind, "age": plan["age"], "gender": plan["gender"]})
        out[c.id] = round(s * (EYE_HEIGHT - 0.03), 3)
    return out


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
        **({"set": s.set} if s.set else {}),
    } for s in sb.scenes]

    heights = eye_heights(sb)
    shorts = fmt == "9:16"
    statures = _statures(sb)
    counter = [0]
    shots, t = [], 0.0
    where: dict[str, dict[str, tuple[float, float]]] = {}  # scene -> character -> where they last stood
    for i, sh in enumerate(sb.shots):
        doc = _shot(sh, i, t, where.get(sh.scene_id, {}), heights, shorts=shorts, statures=statures,
                    counter=counter, pace=sb.style_guide.pace)
        for a in doc["actors"]:
            where.setdefault(sh.scene_id, {})[a["character"]] = (a["mark"][0], a["mark"][1])
        for p in sh.characters:
            dashes = [b["to"] for b in p.acting if b.get("to")]
            if dashes:
                where.setdefault(sh.scene_id, {})[p.character_id] = (float(dashes[-1][0]), float(dashes[-1][1]))
        shots.append(doc)
        t += sh.duration
    # A dissolve marks a change of location; cuts everywhere else.
    for prev, nxt in zip(shots, shots[1:], strict=False):
        if prev["environment"] != nxt["environment"] and not shorts:  # Shorts whip between places (services.render.overlays)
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
