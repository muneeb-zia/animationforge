"""Faces with mass under the painted face (pure Python): a jaw that drops when the mouth opens, cheeks that rise into a smile,
and a head that squashes into a take and stretches on its accent.

Our toon faces are painted cells (``toonface``) on a rigid head, so an open mouth never moved the face and a smile never
lifted a cheek (frame audit, 2026-11-24). Feature films keep graphic faces and add sculpted mass underneath: Shirogumi
drove Stand By Me Doraemon's faces with sculpted "facial targets", and Blender Studio's stylised faces use shape keys for
cheeks and lips (research notes, "faces.md"). The paint is projected onto the head, so moving the head's surface moves the
painted mouth and cheeks with it.

Positions are in the head's own frame: ``plan["head"]`` (rx, ry, rz half-sizes, z its centre), the face looking down -Y.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

Vec = tuple[float, float, float]

KEYS = ("jaw", "cheeks")
MOUTH_LINE = -0.3   # where the mouth sits, as a fraction of the head's half-height below its centre
JAW_DROP = 0.12     # of the head's half-height: how far the chin drops at a wide-open mouth
CHEEK_OUT = 0.05    # of the head's half-width: how far a full smile pushes the cheeks out (and up by the same share)

# How open each painted mouth is (0 shut, 1 as wide as it goes): Preston Blair's A-H for speech, then the expressions.
MOUTH_OPEN: dict[str, float] = {
    "v_a": 0.0, "v_b": 0.2, "v_c": 0.45, "v_d": 0.9, "v_e": 0.55, "v_f": 0.3, "v_g": 0.12, "v_h": 0.4, "v_x": 0.0,
    "smile": 0.05, "smile_soft": 0.0, "big_smile": 0.35, "grin": 0.15, "laugh": 0.85, "smirk": 0.0, "o_small": 0.3,
    "o_big": 0.75, "frown": 0.0, "pout": 0.0, "wobble": 0.1, "open_sad": 0.45, "wail": 0.95, "gritted": 0.05,
    "tongue_out": 0.4, "flat": 0.0, "chew": 0.3, "yum": 0.2,
}
# How far each mouth lifts the cheeks; happy eyes add to it.
MOUTH_CHEEKS: dict[str, float] = {"smile": 0.6, "smile_soft": 0.35, "big_smile": 1.0, "grin": 0.9, "laugh": 1.0, "smirk": 0.4,
                                  "yum": 0.6, "tongue_out": 0.3}
EYE_CHEEKS: dict[str, float] = {"happy": 0.3, "content": 0.25, "squint": 0.2, "wink": 0.3, "heart": 0.2}


def _smooth(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def offsets(p: Vec, head: Mapping[str, float]) -> dict[str, Vec]:
    """How far a point of the head's surface moves in each shape (armature space), from its rest position *p*."""
    rx, ry, rz, hz = float(head["rx"]), float(head["ry"]), float(head["rz"]), float(head["z"])
    nx, ny, nz = p[0] / rx, p[1] / ry, (p[2] - hz) / rz
    front = max(0.0, -ny) ** 0.7  # the face side only; the back of the head and the neck stay where they are
    out: dict[str, Vec] = {}
    w = front * _smooth((MOUTH_LINE + 0.15 - nz) / 0.6)  # below the mouth line
    out["jaw"] = (-0.04 * p[0] * w, -0.015 * ry * w, -JAW_DROP * rz * w)
    side = abs(nx)
    c = front * math.exp(-((side - 0.55) ** 2 / 0.06 + (nz + 0.12) ** 2 / 0.05))
    sign = max(-1.0, min(1.0, nx / 0.2))  # outwards, and smooth across the middle of the face
    out["cheeks"] = (sign * CHEEK_OUT * rx * c, -0.8 * CHEEK_OUT * ry * c, CHEEK_OUT * rz * c)
    return out


def targets(cells: Mapping[str, str]) -> tuple[float, float]:
    """(jaw, cheeks) a frame of the painted face asks for."""
    mouth, eyes = str(cells.get("mouth", "")), str(cells.get("eyes", ""))
    jaw = MOUTH_OPEN.get(mouth, 0.0)
    cheeks = min(1.0, MOUTH_CHEEKS.get(mouth, 0.0) + EYE_CHEEKS.get(eyes, 0.0))
    return jaw, cheeks


def track(cells: Sequence[Mapping[str, str]], fps: float, *, jaw_time: float = 0.06, cheek_time: float = 0.16,
          lead: int = 1) -> list[tuple[float, float]]:
    """(jaw, cheeks) on each frame. The painted mouth swaps on a frame; the jaw under it eases there in a frame or two and
    starts a frame early (a mouth leads its sound), and the cheeks ease more slowly, as flesh does."""
    goals = [targets(c) for c in cells]
    n = len(goals)
    out: list[tuple[float, float]] = []
    jaw = cheeks = 0.0
    if goals:
        jaw, cheeks = goals[0]
    kj = 1.0 - math.exp(-1.0 / (max(jaw_time, 1e-3) * fps))
    kc = 1.0 - math.exp(-1.0 / (max(cheek_time, 1e-3) * fps))
    for f in range(n):
        gj = goals[min(n - 1, f + lead)][0]
        gc = goals[f][1]
        jaw += (gj - jaw) * kj
        cheeks += (gc - cheeks) * kc
        out.append((round(jaw, 4), round(cheeks, 4)))
    return out


HEAD_SQUASH, HEAD_STRETCH = 0.9, 1.14  # a take's head: squashed into the wind-up, stretched on the accent (on top of the body)


def head_take(t: float, beats: Sequence[Mapping[str, Any]]) -> float:
    """The head's own vertical squash or stretch at *t* (1 = none) from the beats' takes: the Tom and Jerry eye-pop."""
    from forge_blender_runtime import acting

    ant, move, settle = acting.SPEEDS["take"]
    s = 1.0
    for b in acting.takes([dict(x) for x in beats]):
        if b.get("speed") != "take":
            continue
        u = t - float(b.get("t") or 0.0)
        if -ant <= u < 0:
            s *= 1.0 - (1.0 - HEAD_SQUASH) * _smooth((u + ant) / ant)
        elif 0 <= u < move:
            s *= HEAD_SQUASH + (HEAD_STRETCH - HEAD_SQUASH) * _smooth(u / move)
        elif move <= u < move + settle:
            x = (u - move) / settle
            s *= 1.0 + (HEAD_STRETCH - 1.0) * math.cos(x * 2.5 * math.pi) * (1 - x) ** 2
    return s


__all__ = ["KEYS", "MOUTH_OPEN", "head_take", "offsets", "targets", "track"]
