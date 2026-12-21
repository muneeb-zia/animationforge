"""3D eyes and brows for the toy characters (pure Python): what every lid, pupil and brow does on every frame.

The painted face swaps whole drawings (``toonface``): an expression changes in one frame and a blink is two cells. A face
in Stand By Me Doraemon moves instead: lids close over round eyes, a pupil slides to where it looks, brows rise and knit.
This module keeps everything ``toonface`` decides (the expression of each beat, blinks, glances, looks, lip-sync) and turns
its eye and brow cells into numbers a 3D face can follow, eased from frame to frame so nothing snaps:

* an eye: upper and lower lid closure (0 open .. 1 shut to the middle line), the upper lid's tilt (degrees, + lifts the
  inner corner: sad; - drops it: angry), where the pupil looks (x, y in eye radii, + is the picture's right and up),
  the pupil's size and the whole eye's size;
* a brow: how far it rises (in eye heights) and its tilt (+ lifts the inner end).

Hearts, stars, spirals, crosses and eye-smiles (^ ^) are drawings, not eyes: on those frames the 3D eyes hide and the
painted cell shows.
The mouth stays painted, moved by the jaw under it (``facemass``).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

PAINTED_EYES = ("heart", "star", "dizzy", "cross", "happy", "content")  # eye-smiles: ^ ^ arcs read best drawn
SIDES = ("L", "R")  # L: the character's left, the right of the picture (+x)

# cell -> (upper lid, lower lid, inner-corner tilt, look x, look y, pupil size, eye size)
EYES: dict[str, tuple[float, float, float, float, float, float, float]] = {
    "open": (0.08, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0),
    "look_left": (0.08, 0.0, 0.0, -0.42, 0.0, 1.0, 1.0),
    "look_right": (0.08, 0.0, 0.0, 0.42, 0.0, 1.0, 1.0),
    "look_up": (0.0, 0.0, 0.0, 0.0, 0.38, 1.0, 1.0),
    "look_down": (0.32, 0.0, 0.0, 0.0, -0.32, 1.0, 1.0),
    "big": (0.0, 0.0, 0.0, 0.0, 0.0, 1.2, 1.06),
    "wide": (0.0, 0.0, 0.0, 0.0, 0.0, 0.66, 1.14),
    "closed": (1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0),
    "blink": (0.7, 0.35, 0.0, 0.0, 0.0, 1.0, 1.0),
    "half": (0.52, 0.0, 0.0, 0.0, -0.05, 1.0, 1.0),
    "squint": (0.56, 0.46, -8.0, 0.0, 0.0, 0.9, 1.0),
    "wink": (0.08, 0.0, 0.0, 0.0, 0.0, 1.05, 1.0),
    "sad": (0.3, 0.06, 16.0, 0.0, -0.08, 1.12, 1.0),
    "teary": (0.24, 0.1, 18.0, 0.0, 0.0, 1.18, 1.02),
    "angry": (0.36, 0.12, -20.0, 0.0, 0.0, 0.86, 1.0),
    "determined": (0.3, 0.16, -12.0, 0.0, 0.0, 0.92, 1.0),
    "sneaky": (0.5, 0.22, -6.0, 0.32, 0.0, 0.95, 1.0),
}
WINK_SHUT = (1.0, 0.78, 0.0, 0.0, 0.0, 1.0, 1.0)  # the winking eye (L): shut, pushed up by the cheek

# cell -> {side: (raise in eye heights, inner-end tilt in degrees)}; "none" hides the brows
BROWS: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
    "neutral": ((0.0, 0.0), (0.0, 0.0)),
    "soft": ((0.06, 6.0), (0.06, 6.0)),
    "up": ((0.2, 0.0), (0.2, 0.0)),
    "high": ((0.42, 2.0), (0.42, 2.0)),
    "sad": ((0.06, 20.0), (0.06, 20.0)),
    "angry": ((-0.14, -24.0), (-0.14, -24.0)),
    "worried": ((0.2, 22.0), (0.2, 22.0)),
    "skeptical": ((0.34, -6.0), (-0.06, 4.0)),
    "flat": ((-0.04, 0.0), (-0.04, 0.0)),
}
LIFT = 0.16  # eye heights the brows rise at full speech lift (``toonface.brow_lift``)

# seconds for a value to close most of the way to its target: lids are quick, so a blink stays a blink; brows glide
TAU = {"lid": 0.025, "look": 0.04, "pupil": 0.06, "size": 0.05, "brow": 0.07}
FIELDS = ("up", "lo", "tilt", "x", "y", "pupil", "size")
KIND = {"up": "lid", "lo": "lid", "tilt": "brow", "x": "look", "y": "look", "pupil": "pupil", "size": "size"}


def eye_targets(cell: str) -> dict[str, dict[str, float]] | None:
    """Both eyes' targets for an eyes cell, or None when the cell is a drawing (hearts, stars ...)."""
    if cell in PAINTED_EYES:
        return None
    pose = EYES.get(cell, EYES["open"])
    out = {}
    for side in SIDES:
        values = WINK_SHUT if cell == "wink" and side == "L" else pose
        out[side] = dict(zip(FIELDS, values, strict=True))
    return out


def brow_targets(cell: str, lift: float = 0.0) -> dict[str, dict[str, float]] | None:
    """Both brows' targets for a brows cell (``None``: no brows)."""
    if cell == "none":
        return None
    pair = BROWS.get(cell, BROWS["neutral"])
    return {side: {"raise": r + LIFT * lift, "tilt": t} for side, (r, t) in zip(SIDES, pair, strict=True)}


def _ease(prev: float, target: float, dt: float, tau: float) -> float:
    return target + (prev - target) * math.exp(-dt / tau)


def track(face: Sequence[Mapping[str, Any]], fps: float) -> list[dict[str, Any]]:
    """Per frame: ``painted`` (the eyes are a drawing this frame), ``eyes`` {side: fields}, ``brows`` {side: raise, tilt}
    or None. Values ease towards each cell's targets; a switch between drawn and 3D eyes is a cut, so it snaps."""
    dt = 1.0 / fps
    out: list[dict[str, Any]] = []
    eyes_now: dict[str, dict[str, float]] | None = None
    brows_now: dict[str, dict[str, float]] | None = None
    for cells in face:
        target = eye_targets(str(cells.get("eyes", "open")))
        if target is None:
            eyes_now = None
        elif eyes_now is None:
            eyes_now = {s: dict(v) for s, v in target.items()}
        else:
            eyes_now = {s: {f: _ease(eyes_now[s][f], target[s][f], dt, TAU[KIND[f]]) for f in FIELDS} for s in SIDES}
        bt = brow_targets(str(cells.get("brows", "neutral")), float(cells.get("lift", 0.0)))
        if bt is None:
            brows_now = None
        elif brows_now is None:
            brows_now = {s: dict(v) for s, v in bt.items()}
        else:
            brows_now = {s: {k: _ease(brows_now[s][k], bt[s][k], dt, TAU["brow"]) for k in ("raise", "tilt")} for s in SIDES}
        out.append({"painted": eyes_now is None, "eyes": eyes_now and {s: dict(v) for s, v in eyes_now.items()},
                    "brows": brows_now and {s: dict(v) for s, v in brows_now.items()}})
    return out


# ── geometry, shared by the Blender build and the tests ───────────────


EYE_U, EYE_V, EYE_RU, EYE_RV = 0.69, 0.44, 0.135, 0.165  # the painted eye (face_atlas): centre and radii, face units
BROW_V, BROW_HALF = 0.235, 0.095
IRIS = 0.82          # the iris's share of the eye, as painted
DEPTH = 0.5          # the eyeball's depth as a share of its width: a dome, not a ball
LID_GROW = 1.07      # lids a little larger than the eye, so a shut lid covers it
OPEN_EXTRA = 14.0    # degrees past the top a fully open lid turns, so it tucks out of sight


def lid_angle(closure: float, upper: bool) -> float:
    """Rotation of a lid about the eye's horizontal axis (degrees), in the round "unit eye" the parts are built in: 0 = shut
    over its half. The angle is chosen so the lid's edge stands at height ``1 - closure`` of the eye's half: half shut
    covers half. Opening turns the upper lid's top back for negative angles and the lower lid's bottom for positive."""
    c = min(1.0, max(0.0, closure))
    angle = math.degrees(math.asin(1.0 - c)) + OPEN_EXTRA * max(0.0, 1.0 - c / 0.12) ** 2  # tuck only when wide open
    return -angle if upper else angle


LOOK_REACH = 0.62    # a look of 1 eye radius moves the iris's centre this far across the eye
PUPIL_SMALL, PUPIL_BIG = 0.66, 1.2  # the iris sizes its two shape keys hold


def look_angles(x: float, y: float) -> tuple[float, float]:
    """(turn about X, turn about Z) in degrees that roll the iris over the round unit eye so its centre moves (x, y)
    eye radii across the picture: + x to the picture's right, + y up. The iris rolls on the ball, so it never leaves it."""
    def clamp(v: float) -> float:
        return max(-0.95, min(0.95, v * LOOK_REACH))

    return -math.degrees(math.asin(clamp(y))), math.degrees(math.asin(clamp(x)))


def resize_on_ball(co: tuple[float, float, float], scale: float) -> tuple[float, float, float]:
    """A point of the iris (on a sphere round the eye's centre, the iris facing -y) moved so the iris is *scale* times as
    wide: it slides along the sphere, so a bigger or smaller iris still lies on the ball, under the lids."""
    x, y, z = co
    radius = math.sqrt(x * x + y * y + z * z)
    rho = math.hypot(x, z)
    if rho < 1e-9:
        return co
    new = min(rho * scale, radius * 0.995)
    return x * new / rho, -math.sqrt(max(0.0, radius * radius - new * new)), z * new / rho


def pupil_keys(size: float) -> tuple[float, float]:
    """The (small, big) shape-key values for an iris *size* times its painted width."""
    if size < 1.0:
        return min(1.0, (1.0 - size) / (1.0 - PUPIL_SMALL)), 0.0
    return 0.0, min(1.0, (size - 1.0) / (PUPIL_BIG - 1.0))


__all__ = ["BROWS", "EYES", "FIELDS", "PAINTED_EYES", "SIDES", "TAU", "brow_targets", "eye_targets", "lid_angle",
           "look_angles", "pupil_keys", "resize_on_ball", "track"]
