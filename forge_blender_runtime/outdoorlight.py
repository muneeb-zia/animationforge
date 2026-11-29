"""How an outdoor set is lit by day (no bpy here, so it is testable without Blender).

Outdoors by day the sun is the key, as in a real park: the area key, the rims and the sky drop and the sun is 3.4x, so
the cast casts a shadow (ground in shadow 36-44% darker, measured on the park and the street) and stands on the grass
instead of floating on it. The faces keep the fill. A set's own mood multiplies on top. The day sun sits lower (38 deg,
mid-afternoon): long enough shadows to read from the low camera, and no cap brim shading the eyes.

Before this (reel r3, 30 Nov) the rims behind the cast flooded the grass exactly where the sun's shadows fall: the
grass was near white with or without the sun, nobody had a shadow and the cast looked pasted on.
"""

from __future__ import annotations

from typing import Any

SUN_LED = {"key": 0.18, "fill": 0.6, "rim": 0.55, "sun": 3.4, "sky": 0.5}
SUN_LED_ELEVATION = {"day": 38.0}
GROUND_TOP = 0.2  # m: the ground and what lies flat in it (daisies, tufts, paving) are below this; the rims skip it


def sun_led(time_of_day: str, interior: bool, style: str) -> bool:
    """Whether the sun is the key: the toy style's exteriors in daylight (night keeps its storybook balance)."""
    return style == "vinyl_toy" and not interior and time_of_day != "night"


def balance(time_of_day: str, interior: bool, style: str, mood: dict[str, Any] | None) -> dict[str, Any]:
    """The light balance a set really gets: its own mood on top of the style's balance for this kind of place."""
    out = dict(mood or {})
    if sun_led(time_of_day, interior, style):
        for key, gain in SUN_LED.items():
            out[key] = float(out.get(key, 1.0)) * gain
        if time_of_day in SUN_LED_ELEVATION:
            out.setdefault("sun_elevation", SUN_LED_ELEVATION[time_of_day])
    return out
