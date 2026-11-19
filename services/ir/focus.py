"""Where a free camera's focus falls. It follows the aim, so a close-up aimed at the middle of a body has soft eyes:
at under a metre with toy-sized people, 18 cm of miss is 10 pixels of blur. A check on the storyboard, before any render."""

from __future__ import annotations

import math
from typing import Any

SENSOR_MM, LONG_SIDE_PX = 36.0, 1280
FACE_AHEAD = 0.19   # the front of a head stands this far ahead of the mark, along the way they face
SOFT_PX = 3.0       # more blur than this on a face shows, even on a phone
SEEN_DEG = 16.0     # how far off the line of sight a face still counts as being in the picture
SCENERY_M = 8.0     # an aim further off than this is at the sky or the view, and a soft shoulder in front is the point


def f_number(lens_mm: float) -> float:
    """The aperture ``forge_blender_runtime.camera`` gives each lens in the toy style."""
    return 1.8 if lens_mm >= 50 else 2.8 if lens_mm >= 40 else 5.6


def blur_px(lens_mm: float, focus_m: float, subject_m: float) -> float:
    """The blur circle of something ``subject_m`` away, with the lens focused at ``focus_m``, in pixels of the long side."""
    f = lens_mm / 1000.0
    circle = f * f / (f_number(lens_mm) * max(focus_m - f, 0.01)) * abs(subject_m - focus_m) / max(subject_m, 0.01)
    return circle * 1000.0 / SENSOR_MM * LONG_SIDE_PX


def _face_at(character: dict[str, Any], t: float) -> tuple[float, float]:
    x, y = character["mark"]
    yaw = 0.0
    for beat in character.get("acting") or []:
        if float(beat.get("t", 0.0)) > t:
            continue
        if "to" in beat:
            x, y = beat["to"]
        if "yaw" in beat:
            yaw = float(beat["yaw"])
    return x + math.sin(math.radians(yaw)) * FACE_AHEAD, y - math.cos(math.radians(yaw)) * FACE_AHEAD


def focus_notes(shots: list[dict[str, Any]]) -> list[str]:
    """One line for each free camera whose focus misses the nearest face it can see."""
    notes = []
    for no, shot in enumerate(shots, 1):
        for setup in shot.get("setups") or []:
            if "pos" not in setup:
                continue
            ends = ((setup["pos"], setup["aim"], setup["lens"]),
                    (setup.get("to_pos", setup["pos"]), setup.get("to_aim", setup["aim"]), setup.get("to_lens", setup["lens"])))
            worst = 0.0
            for pos, aim, lens in ends:
                ray = [a - p for a, p in zip(aim, pos, strict=True)]
                focus = math.hypot(*ray)
                flat = math.hypot(ray[0], ray[1])
                if flat < 1e-6 or focus > SCENERY_M:
                    continue
                nearest = None
                for character in shot.get("characters") or []:
                    fx, fy = _face_at(character, float(setup.get("at", 0.0)))
                    dx, dy = fx - pos[0], fy - pos[1]
                    along = (dx * ray[0] + dy * ray[1]) / flat
                    if along > 0 and math.degrees(math.atan2(abs(dx * ray[1] - dy * ray[0]) / flat, along)) < SEEN_DEG:
                        depth = along * focus / flat  # the camera looks up or down: its focus plane is measured along the ray
                        nearest = depth if nearest is None else min(nearest, depth)
                if nearest is not None:
                    worst = max(worst, blur_px(float(lens), focus, nearest))
            if worst > SOFT_PX:
                notes.append(f"shot {no} at {setup.get('at', 0.0)} s: the nearest face is {worst:.1f} px out of focus. "
                             "Slide the aim along the line of sight to the depth of the eyes (fine if a hand or a prop is the subject)")
    return notes


__all__ = ["blur_px", "f_number", "focus_notes"]
