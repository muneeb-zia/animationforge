"""Shorts shot grammar (pure Python): vertical 9:16 films that cut every 1.5-3 s, with the subject filling the frame.

A storyboard shot is one piece of continuous action (the motion is planned once, so a walk never restarts). In a
Short it is *covered* by several camera set-ups — cuts — the way a TV crew covers a scene: an establishing wide on
the first shot, mediums on whoever acts or speaks, close-ups on reactions, a reaction close-up after every gag (a
drop, a hand-over, a throw), a low angle for hero moments (a cheer, a jump). The cuts are camera keys two frames
apart inside the one shot, so the cut is instant and the body animation runs on underneath.

Framing is computed from how much of the subject must be visible (in body heights) and the vertical field of view of
the 9:16 frame, so a close-up in a tall frame is a close-up — not a 16:9 distance that leaves a tiny figure.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

FPS = 24
CUT_TARGET = 2.2            # seconds per cut (the reference Shorts cut every 1.5-3 s)
CUT_MIN, CUT_MAX = 1.5, 3.0
MAX_SEGMENT = 4.0           # QC: longer than this without one_take is flagged
KEY_EPS = 1e-3              # QC: camera key times are rounded to 4 decimals (a frame is 0.042 s)
MIN_FILL = 0.30             # QC: the subject's height / frame height in every non-establishing cut
CAPTION_BOTTOM = 0.22       # QC: captions reach this far down the frame (two lines); the eyes stay below it
SENSOR_MM = 36.0
GAGS = ("drop", "give", "throw", "grab")
HERO_ACTIONS = ("celebrate", "jump", "dance", "wave")

# size -> (lens mm, visible height in subject body-heights, what the camera aims at)
SIZES_TOY = {   # the toy humanoid: a big head (31 % of its height), short legs
    "close_up": (50.0, 0.50, "head"), "medium": (40.0, 0.78, "body"), "over_shoulder": (40.0, 0.80, "head"),
    "two_shot": (32.0, 1.30, "body"), "wide": (24.0, 2.5, "body"), "extreme_close_up": (60.0, 0.34, "head")}
# the caption sits on top, so faces sit in the middle of the frame
SIZES_TOON = {**SIZES_TOY, "medium": (40.0, 0.98, "head"), "close_up": (50.0, 0.56, "head"),
              "extreme_close_up": (60.0, 0.34, "head")}
SIZES_KIT = {   # human proportions (a head is ~14 % of the height)
    "close_up": (50.0, 0.32, "head"), "medium": (40.0, 0.58, "body"), "over_shoulder": (40.0, 0.62, "head"),
    "two_shot": (32.0, 1.20, "body"), "wide": (24.0, 2.8, "body"), "extreme_close_up": (60.0, 0.2, "head")}
PATTERN = ("medium", "close_up", "medium", "two_shot", "close_up", "medium", "wide")  # ~50/30/20 over a film


@dataclass
class Segment:
    t0: float
    t1: float
    size: str
    subject: str           # "" = everyone (wide / two-shot)
    angle: str = ""        # "", "low", "high"
    push: float = 1.0      # end distance / start distance (< 1 = push in)
    why: str = ""

    @property
    def duration(self) -> float:
        return self.t1 - self.t0


def _snap(t: float) -> float:
    return round(t * FPS) / FPS


GENTLE_TARGET, GENTLE_MIN = 3.4, 2.6  # ages 3-7: long enough to follow who is who and what just happened
GENTLE_MAX_SEGMENT = 7.0


def plan_cuts(shot: Any, *, first: bool, lines: Sequence[Mapping[str, Any]], line_end: Mapping[int, float],
              counter: list[int], pace: str = "") -> list[Segment]:
    """Cover one storyboard shot with cuts. *lines*: the shot's dialogue with ``t`` (start) and ``character``;
    *line_end*: index -> end time; *counter*: running pattern index across the film (keeps the size mix even)."""
    d = float(shot.duration)
    ids = [p.character_id for p in shot.characters]
    cut_min, cut_target = (GENTLE_MIN, GENTLE_TARGET) if pace == "gentle" else (CUT_MIN, CUT_TARGET)
    if getattr(shot, "one_take", False) or d < 2 * cut_min or not ids:
        n = 1
    else:
        n = max(1, min(int(d / cut_min), round(d / cut_target)))
    bounds = [_snap(d * i / n) for i in range(n + 1)]
    gag = next((p for p in shot.characters if p.business in GAGS and p.object), None)
    hero = next((p for p in shot.characters if p.action in HERO_ACTIONS), None)
    witnesses = [c for c in ids if gag is None or c != gag.character_id] or ids

    def speaker_at(t: float) -> str:
        for i, ln in enumerate(lines):
            if float(ln["t"]) - 0.1 <= t <= line_end.get(i, float(ln["t"]) + 1.5) + 0.1:
                return str(ln["character"])
        return ""

    segs: list[Segment] = []
    for i in range(n):
        t0, t1 = bounds[i], bounds[i + 1]
        mid = (t0 + t1) / 2
        last = i == n - 1
        if first and i == 0:  # establish the place in the opening second
            seg = Segment(t0, t1, "wide", "", push=0.82, why="establishing")
        elif gag is not None and last and n > 1:  # the reaction close-up after the gag
            seg = Segment(t0, t1, "close_up", witnesses[0], push=0.94, why=f"reaction to the {gag.business}")
        elif gag is not None and i == n - 2:  # show the gag itself, then the reaction
            seg = Segment(t0, t1, "medium", gag.character_id, why=f"the {gag.business}")
        elif hero is not None and (i == n - 1 or n == 1):
            seg = Segment(t0, t1, "medium", hero.character_id, angle="low", push=0.9, why="hero moment")
        else:
            size = PATTERN[counter[0] % len(PATTERN)]
            counter[0] += 1
            who = speaker_at(mid) or (gag.character_id if gag else ids[(counter[0]) % len(ids)])
            if size in ("two_shot", "wide"):
                who = ""
            if size == "over_shoulder" and len(ids) < 2:
                size = "close_up"
            seg = Segment(t0, t1, size, who, push=0.95 if size == "close_up" else 1.0,
                          why="speaker" if speaker_at(mid) else "coverage")
        if n == 1 and getattr(shot, "shot", "") in SIZES_TOY:  # the storyboard named the framing
            seg.size, seg.subject = shot.shot, (shot.subject or seg.subject)
            if seg.size in ("two_shot", "wide"):
                seg.subject = ""
        if getattr(shot, "angle", "") in ("low", "high") and i == 0 and not first:
            seg.angle = shot.angle
        if segs and segs[-1].size == seg.size and segs[-1].subject == seg.subject:  # no jump cuts
            seg.size = "close_up" if seg.size != "close_up" else "medium"
        if seg.subject and seg.subject not in ids:
            seg.subject = ids[0]
        if seg.size in ("close_up", "medium", "over_shoulder") and not seg.subject:
            seg.subject = ids[0]
        segs.append(seg)
    return segs


def vertical_fov(lens_mm: float, width: int, height: int) -> float:
    """Radians. Blender's AUTO sensor fit puts the sensor on the larger dimension (the height of a 9:16 frame)."""
    if height >= width:
        return 2 * math.atan(SENSOR_MM / 2 / lens_mm)
    return 2 * math.atan(SENSOR_MM * height / width / 2 / lens_mm)


def segment_keys(seg: Segment, marks: Mapping[str, tuple[float, float]], heights: Mapping[str, float],
                 statures: Mapping[str, float], *, kit: bool, size: tuple[int, int]) -> list[dict[str, Any]]:
    """Two camera keys (start, end) for one cut, each carrying its lens, aim and who must be in frame."""
    from forge_blender_runtime.rig import PROFILE

    lens, rel, aim = (SIZES_KIT if kit else SIZES_TOON if PROFILE == "toon" else SIZES_TOY)[seg.size]
    vfov = vertical_fov(lens, *size)
    ids = [c for c in marks if "~" not in c]
    if seg.subject and seg.subject in marks:
        sx, sy = marks[seg.subject]
        tall = statures.get(seg.subject, 1.75)
        eye = heights.get(seg.subject, tall * 0.85)
        look = f"{seg.subject}.{aim}"
        target = (sx, sy, eye if aim == "head" else tall * 0.55)
        frame = [seg.subject]
    else:
        sx = sum(m[0] for m in marks.values()) / len(marks)
        sy = sum(m[1] for m in marks.values()) / len(marks)
        tall = max(statures.get(c, 1.75) for c in ids)
        look, target, frame = "set.center", (sx, sy, tall * 0.5), None
    visible = rel * tall
    dist = visible / 2 / math.tan(vfov / 2)
    z = target[2] + (0.05 if seg.size != "wide" else 0.25)
    if PROFILE == "toon" and seg.size in ("wide", "two_shot") and not seg.angle:
        z = tall * 0.42  # a child's-eye view: the floor shrinks and the empty lower half of the tall frame goes away
        look = "set.high"
    if seg.angle == "low":
        z = max(0.45, target[2] * 0.5)
    elif seg.angle == "high":
        z = target[2] + 0.55
    others = [c for c in ids if c != seg.subject]
    if seg.size == "over_shoulder" and seg.subject and others:
        o = min(others, key=lambda c: math.hypot(marks[c][0] - sx, marks[c][1] - sy))
        ux, uy = sx - marks[o][0], sy - marks[o][1]
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        px, py = (uy, -ux) if -ux <= 0 else (-uy, ux)
        start = (marks[o][0] - ux * 0.7 + px * 0.35, marks[o][1] - uy * 0.7 + py * 0.35, heights.get(o, eye) + 0.05)
    else:  # in front of the FACE: characters turn to whoever they talk to, so aim 3/4 between them and us
        fx, fy = 0.0, -1.0
        if seg.subject and others:
            o = min(others, key=lambda c: math.hypot(marks[c][0] - sx, marks[c][1] - sy))
            ox, oy = marks[o][0] - sx, marks[o][1] - sy
            n = math.hypot(ox, oy) or 1.0
            fx, fy = ox / n, oy / n - 1.4  # towards the other character, cheated towards the audience
            n = math.hypot(fx, fy)
            fx, fy = fx / n, fy / n
        start = (target[0] + fx * dist, target[1] + fy * dist, z)

    def at(f: float) -> tuple[float, float, float]:
        return tuple(round(t + (p - t) * f, 3) for p, t in zip(start, target, strict=True))  # type: ignore[return-value]

    if PROFILE == "toon" and seg.size == "wide":
        seg.push = max(seg.push, 0.94)
    end_t = max(seg.t0, seg.t1 - 1.0 / FPS)
    keys = []
    for t, f in ((seg.t0, 1.0), (end_t, seg.push)):
        k: dict[str, Any] = {"t": round(t, 4), "pos": list(at(f)), "look_at": look, "lens_mm": lens}
        if frame is not None:
            k["frame"] = frame
        keys.append(k)
    return keys


@dataclass
class ShortsReport:
    findings: list[str] = field(default_factory=list)
    cuts: int = 0
    mean_cut: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.findings


def qc_shorts(ir: Any, storyboard_shots: Sequence[Any], statures: Mapping[str, float], *,
              size: tuple[int, int] = (720, 1280), pace: str = "") -> ShortsReport:
    """The Shorts QC, measured on the IR the renderer will get: a hook caption in the first second, no cut over 4 s
    (unless one_take), and the subject filling at least 30 % of the frame height outside establishing wides — the
    camera is fitted exactly as the renderer fits it (``framing.fit_marks``) before the fill is measured."""
    from forge_blender_runtime import framing, rig

    rep = ShortsReport()
    lengths = []
    longest = GENTLE_MAX_SEGMENT if pace == "gentle" else MAX_SEGMENT
    if not storyboard_shots or not str(getattr(storyboard_shots[0], "caption", "") or "").strip():
        rep.findings.append("No hook caption: the first shot needs a caption on screen within the first second.")
    for i, shot in enumerate(ir.shots):
        cam = shot.camera.model_dump(mode="json")
        sb = storyboard_shots[i] if i < len(storyboard_shots) else None
        marks = {a.character: tuple(a.mark) for a in shot.actors}
        keys = [{k: v for k, v in key.items() if v is not None} for key in cam["keys"]]
        fitted = framing.fit_marks(keys, marks, float(cam.get("lens_mm") or 35.0), *size)
        if any(k["pos"][2] < 0.2 for k in fitted):
            rep.findings.append(f"Shot {i + 1}: the camera is at or below the floor (blank frames).")
        for c in cam.get("cuts") or []:
            dur = c["t1"] - c["t0"]
            lengths.append(dur)
            if dur > longest + 1e-6 and not getattr(sb, "one_take", False):
                rep.findings.append(f"Shot {i + 1}: a {dur:.1f} s cut (over {longest:.0f} s; mark it one_take if "
                                    "the hold is the joke).")
            if c["why"] == "establishing" or c["size"] == "wide":
                continue
            # key times are rounded to 0.1 ms: a cut at 1.58333 s starts the next set-up at 1.5833, inside this cut
            inside = [k for k in fitted if c["t0"] - KEY_EPS <= k["t"] < c["t1"] - KEY_EPS]
            if not inside:
                continue
            key = inside[-1] if inside[-1].get("free") else inside[0]  # a move is judged where it arrives
            who = c["subject"] or max(marks, key=lambda m: statures.get(m, 0.0))
            target = rig.target_point(key["look_at"], dict(marks))
            caption = str(getattr(sb, "caption", "") or "")
            if caption and who in marks:  # the caption fills the top of the frame: the eyes must be below it
                eye = (marks[who][0], marks[who][1], statures.get(who, 1.75) * rig.EYE_HEIGHT / rig.HEIGHT)
                from services.render.overlays import project

                _, y, front = project(eye, tuple(key["pos"]), target, float(key.get("lens_mm") or 35.0), *size)
                if front and y < CAPTION_BOTTOM:
                    rep.findings.append(f"Shot {i + 1}: the caption covers {who}'s eyes in the {c['size']}.")
            dist = math.dist(key["pos"], target)
            visible = 2 * dist * math.tan(vertical_fov(float(key.get("lens_mm") or 35.0), *size) / 2)
            fill = statures.get(who, 1.75) / max(1e-6, visible)
            if fill < MIN_FILL:
                rep.findings.append(f"Shot {i + 1}: {who} fills {fill:.0%} of the frame in the {c['size']} "
                                    f"(under {MIN_FILL:.0%}).")
    rep.cuts = len(lengths)
    rep.mean_cut = round(sum(lengths) / max(1, len(lengths)), 2)
    return rep


__all__ = ["Segment", "ShortsReport", "plan_cuts", "qc_shorts", "segment_keys", "vertical_fov"]
