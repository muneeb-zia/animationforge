"""Director's camera (pure Python): set-ups over one action, and moves that make a shot feel shot, not screenshotted.

A storyboard shot may list its own ``setups``, each a camera set-up from a moment on::

    "setups": [{"at": 0.0, "size": "wide", "move": "crane_down"},
               {"at": 1.6, "size": "medium", "subject": "mimi", "move": "follow"},
               {"at": 3.2, "size": "close_up", "subject": "papa", "move": "crash"}]

The action underneath is one continuous performance, so a cut lands in the middle of a run the way an editor would cut
it (a match cut). Moves become one camera key per frame with an explicit look-at point, so the render, the stickers'
head projection and the previs all read the same path, and the follow camera runs the very path the character's legs do.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime import acting, framing, rig
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.motion import smoothstep
from services.ir.shorts import FPS, Segment, _snap

MOVES = ("", "hold", "push", "pull", "crash", "drift", "orbit", "follow", "crane_down", "crane_up", "tilt_up", "whip", "zolly", "free")
SIZES = ("wide", "medium", "close_up", "two_shot", "over_shoulder", "extreme_close_up")
FOLLOW_LAG = 0.28       # share of the gap the camera closes each frame: an operator catching up, not a rigid rod
CRASH_TIME = 0.26       # seconds of a crash zoom
WHIP_TIME = 0.22        # seconds the look-at takes to arrive
PATH_STEP = 0.2         # s between samples of where someone goes during a set-up
DRIFT_MAX = 0.5         # m: the whole slide of a drift; 30% of a 4 m two-shot slid both children off the left edge (E8)


def plan_setups(setups: Sequence[Mapping[str, Any]], duration: float, ids: Sequence[str]) -> list[Segment]:
    """The director's set-ups as cuts. Bad values fall back, never fail: a story file must not lose a film over a typo."""
    rows = sorted((s for s in setups if isinstance(s, Mapping)), key=lambda s: float(s.get("at") or 0.0))
    out: list[Segment] = []
    for i, s in enumerate(rows):
        t0 = _snap(max(0.0, float(s.get("at") or 0.0)))
        t1 = _snap(float(rows[i + 1].get("at") or 0.0)) if i + 1 < len(rows) else _snap(duration)
        if t1 - t0 < 1.0 / FPS:
            continue
        size = str(s.get("size") or "medium")
        size = size if size in SIZES else "medium"
        subject = str(s.get("subject") or "")
        if subject not in ids:
            subject = ""
        if size in ("close_up", "medium", "over_shoulder", "extreme_close_up") and not subject and ids:
            subject = ids[0]
        seg = Segment(t0, t1, size, "" if size in ("wide", "two_shot") else subject,
                      angle=str(s.get("angle") or "") if s.get("angle") in ("low", "high") else "",
                      push=1.0, why=f"director: {s.get('move') or 'set-up'}")
        seg.move = str(s.get("move") or "") if s.get("move") in MOVES else ""  # type: ignore[attr-defined]
        seg.amount = float(s.get("amount") or 1.0)  # type: ignore[attr-defined]
        seg.follow = str(s.get("follow") or subject or (ids[0] if ids else ""))  # type: ignore[attr-defined]
        seg.only = [str(c) for c in s.get("only") or [] if str(c) in ids]  # type: ignore[attr-defined]  # who a wide must fit
        if s.get("pos") and s.get("aim"):  # the director puts the camera exactly here: a hand in close-up, a low look up at the sky
            seg.move = "free"  # type: ignore[attr-defined]
            seg.free = {"pos": s["pos"], "aim": s["aim"], "to_pos": s.get("to_pos") or s["pos"], "to_aim": s.get("to_aim") or s["aim"],  # type: ignore[attr-defined]
                        "lens": float(s.get("lens") or 40.0), "to_lens": float(s.get("to_lens") or s.get("lens") or 40.0),
                        "ease": str(s.get("ease") or "smooth")}
        out.append(seg)
    if out:
        out[0].t0 = 0.0
    return out


def _ease(u: float) -> float:
    return smoothstep(min(1.0, max(0.0, u)))


def _lerp(a: k.Vec, b: k.Vec, u: float) -> k.Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def _rotate_z(v: k.Vec, deg: float) -> k.Vec:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def _at(point: k.Vec) -> str:
    return f"at:{point[0]:.3f},{point[1]:.3f},{point[2]:.3f}"


def path_of(subject: str, marks: Mapping[str, Sequence[float]], beats: Mapping[str, Sequence[Mapping[str, Any]]],
            t: float) -> tuple[float, float, float]:
    """(x, y, how hard the legs are running) of a character at *t*: the same function the body's dash uses."""
    mark = marks.get(subject, (0.0, 0.0))
    x, y, run, _ = acting.dash_state(t, beats.get(subject) or [], mark)
    return x, y, run


def marks_during(seg: Segment, ids: Sequence[str], marks: Mapping[str, Sequence[float]],
                 beats: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, tuple[float, float]]:
    """Where everyone this set-up must show stands during it: at the cut, and where a dash takes them by the next cut. A wide
    of the whole run would shrink everyone to dots, so a set-up answers only for its own stretch of the action."""
    who = [c for c in (getattr(seg, "only", None) or ids) if c in marks] or [c for c in ids if c in marks]
    if seg.subject and seg.subject in marks and seg.subject not in who:
        who.append(seg.subject)
    out: dict[str, tuple[float, float]] = {}
    for c in who:
        x, y, _ = path_of(c, marks, beats, seg.t0)
        out[c] = (x, y)
        x1, y1, _ = path_of(c, marks, beats, seg.t1)
        if abs(x1 - x) + abs(y1 - y) > 0.05:
            out[f"{c}~end"] = (x1, y1)
        # a child who walks out to fetch a toy and comes back is at neither end at the far point: sample the stretch,
        # or the wide frames the start and the end and cuts them in half at the toy (found in E8 shot 5)
        steps = max(2, int((seg.t1 - seg.t0) / PATH_STEP))
        path = [path_of(c, marks, beats, seg.t0 + (seg.t1 - seg.t0) * i / steps)[:2] for i in range(steps + 1)]
        for tag, p in (("~left", min(path, key=lambda q: q[0])), ("~right", max(path, key=lambda q: q[0]))):
            if all(abs(p[0] - q[0]) + abs(p[1] - q[1]) > 0.05 for q in [(x, y), (x1, y1)]):
                out[f"{c}{tag}"] = p
    return out


def _free_keys(seg: Segment) -> list[dict[str, Any]]:
    """One key per frame from where the director said to where the director said."""
    f = seg.free  # type: ignore[attr-defined]
    a, b = tuple(float(v) for v in f["pos"]), tuple(float(v) for v in f["to_pos"])
    aim_a, aim_b = tuple(float(v) for v in f["aim"]), tuple(float(v) for v in f["to_aim"])
    frames = max(2, int(round(seg.duration * FPS)))
    out: list[dict[str, Any]] = []
    for i in range(frames):
        t = seg.t0 + i / FPS
        u = i / max(1, frames - 1)
        w = u if f["ease"] == "linear" else 1 - (1 - u) ** 2.2 if f["ease"] == "out" else u ** 2.2 if f["ease"] == "in" else _ease(u)
        pos, aim = _lerp(a, b, w), _lerp(aim_a, aim_b, w)  # type: ignore[arg-type]
        lens = f["lens"] + (f["to_lens"] - f["lens"]) * w
        out.append({"t": round(t, 4), "pos": [round(pos[0], 3), round(pos[1], 3), round(pos[2], 3)], "look_at": _at(aim),
                    "lens_mm": round(lens, 2), "free": True})
    return out


def apply_move(seg: Segment, base: Sequence[Mapping[str, Any]], marks: Mapping[str, Sequence[float]],
               beats: Mapping[str, Sequence[Mapping[str, Any]]], statures: Mapping[str, float],
               *, size: tuple[int, int] = (720, 1280)) -> list[dict[str, Any]]:
    """The plain set-up's two keys -> one key per frame along the move (unchanged when the set-up has no move)."""
    move = getattr(seg, "move", "")
    if not move:
        return [dict(key) for key in base]
    if move == "free":
        return _free_keys(seg)
    amount = float(getattr(seg, "amount", 1.0))
    full = {c: (float(m[0]), float(m[1]), float(m[2]) if len(m) > 2 else 0.0) for c, m in marks.items()}
    scales = {c: statures[c] / rig.HEIGHT for c in statures}
    lens = float(base[0].get("lens_mm") or 35.0)
    fitted = framing.fit_marks(list(base[:1]), framing.framed(full, base[0].get("frame")), lens, *size)[0]
    start: k.Vec = tuple(fitted["pos"])  # type: ignore[assignment]
    aim: k.Vec = rig.target_point(str(fitted["look_at"]), dict(full), scales)
    view = k.sub(start, aim)
    if move == "follow":  # amount = how far back: 1 frames the runner alone, 1.8 leaves room for a chaser and a balloon
        # a wide shows the whole body: nearer than that, a toon wide's high aim cut the walk off at the knees and put the
        # camera behind the runner (E8 shot 1, E9's fetch). A tighter follow is a medium, said as one.
        view = k.scale(view, max(amount, 1.0) if seg.size == "wide" else amount)
        start = k.add(aim, view)
    dist = k.norm(view) or 1.0
    right = k.unit((-view[1], view[0], 0.0))
    frames = max(2, int(round(seg.duration * FPS)))
    who = str(getattr(seg, "follow", seg.subject))
    keys: list[dict[str, Any]] = []
    x0, y0, _ = path_of(who, full, beats, seg.t0) if who else (aim[0], aim[1], 0.0)
    mark_x, mark_y = (full[who][0], full[who][1]) if who in full else (aim[0], aim[1])
    # the subject's offset at the cut stays framed: a follow picks them up where they are, not where they started
    lag = (x0, y0)
    for i in range(frames):
        t = seg.t0 + i / FPS
        u = i / max(1, frames - 1)
        pos, target, focal = start, aim, lens
        if move == "push":
            pos = k.add(aim, k.scale(view, 1.0 - 0.2 * amount * _ease(u)))
        elif move == "pull":
            pos = k.add(aim, k.scale(view, 1.0 + 0.3 * amount * _ease(u)))
        elif move == "crash":  # far, then suddenly very close: the classic "wait, WHAT?"
            f = 1.0 + 0.95 * amount * (1.0 - _ease((t - seg.t0) / CRASH_TIME))
            pos = k.add(aim, k.scale(view, f - 0.06 * u))
        elif move == "drift":  # a slow slide past the scene: near and far things separate, and the set reads as deep
            side = (u - 0.5) * min(0.3 * dist, DRIFT_MAX) * amount
            pos = k.add(start, k.scale(right, side))
            target = k.add(aim, k.scale(right, side * 0.45))
        elif move == "orbit":
            offset = _rotate_z(view, (_ease(u) - 0.5) * 32.0 * amount)
            pos = k.add(aim, offset)
        elif move == "follow":
            x, y, run = path_of(who, full, beats, t)
            lag = (lag[0] + (x - lag[0]) * FOLLOW_LAG, lag[1] + (y - lag[1]) * FOLLOW_LAG)
            dx, dy = lag[0] - mark_x, lag[1] - mark_y
            bob = 0.012 * run * math.sin(t * 22.0)
            pos = (start[0] + dx, start[1] + dy, start[2] + bob)
            # the camera's position lags like an operator's, but it always aims at the runner: they stay in the frame
            target = (aim[0] + x - mark_x, aim[1] + y - mark_y, aim[2])
        elif move in ("crane_down", "crane_up"):
            v = _ease(u / 0.8) if move == "crane_down" else _ease((u - 0.2) / 0.8)
            high = 1.0 - v if move == "crane_down" else v
            pos = (start[0] + view[0] * 0.25 * high, start[1] + view[1] * 0.25 * high, start[2] + 2.3 * amount * high)
        elif move == "tilt_up":
            target = (aim[0], aim[1], 0.15 + (aim[2] - 0.15) * _ease(u / 0.75))
        elif move == "whip":  # it arrives from the side, fast, with a small overshoot
            w = min(1.0, (t - seg.t0) / WHIP_TIME)
            off = 2.6 * amount * (1.0 - w) ** 2 - 0.07 * amount * math.sin(math.pi * min(1.0, w * 1.0)) * (1.0 - w)
            target = k.add(aim, k.scale(right, off))
        elif move == "zolly":  # the camera rushes in while the lens widens: the world warps round a shocked face
            f = 1.0 + 0.7 * amount * (1.0 - _ease(u))
            pos = k.add(aim, k.scale(view, f))
            focal = lens * f
        if pos[2] < framing.MIN_CAMERA_Z:
            pos = (pos[0], pos[1], framing.MIN_CAMERA_Z)
        key: dict[str, Any] = {"t": round(t, 4), "pos": [round(pos[0], 3), round(pos[1], 3), round(pos[2], 3)],
                               "look_at": _at(target), "lens_mm": round(focal, 2), "free": True}
        keys.append(key)
    return keys


__all__ = ["MOVES", "apply_move", "marks_during", "path_of", "plan_setups"]
