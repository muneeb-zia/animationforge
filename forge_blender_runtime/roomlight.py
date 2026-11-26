"""Warm room light, toward the Stand By Me Doraemon look: daylight from the windows, lamps that glow, light that bounces.

Shirogumi lit their rooms like miniature sets photographed in soft, warm light (research notes, sets_look_mcp.md 4-5).
Our rooms were lit only by a studio three-point rig: the windows were painted panels that gave no light, a standing lamp
was dark, and nothing bounced, so every room looked evenly beige. Three layers, each one switchable for A/B tests
(``FORGE_ROOMLIGHT`` = comma list of ``window``, ``practical``, ``bounce``; ``none`` for the old look; unset = ``DEFAULT``):

    window     a soft area light just inside each window, the size of the glass, shining into the room
    practical  a warm point light inside each lamp prop, where its bulb would be
    bounce     a Light Probe Volume over the room, baked before the render, so walls and floor light each other (off by
               default: see DEFAULT)
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Iterable, Mapping
from typing import Any

try:
    import bpy
    from mathutils import Vector
except ImportError:  # outside Blender (the unit tests): only the plain helpers, layers() and window_tilt(), are usable
    bpy = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment,misc]

from forge_blender_runtime.colors import hex_to_linear

LAYERS = ("window", "practical", "bounce")
# daylight through a window, by time of day: (colour, watts per square metre of glass)
WINDOW = {"morning": ("#FFE0B0", 110.0), "day": ("#FFF0D8", 130.0), "evening": ("#FFB878", 100.0), "night": ("#9FB4E8", 10.0)}
WINDOW_IN = 0.45   # m: the window light sits this far inside the glass (the wall itself is shaded from it: wall_shade)
WINDOW_AIM_Y = 0.3  # m: each window's light is aimed at the floor here, mid-stage where the actors stand. A fixed 35 degree
                    # tilt sent a 3.7 m high window's light 5 m out, onto the floor in front of the camera, which washed out
WINDOW_TILT = (20.0, 65.0)  # degrees down from level, at least and at most
WINDOW_SPREAD = 55  # degrees: a beam, as sunlight through glass is, not a glow lighting its own wall
WINDOW_SHINE = 0.25  # its share of glossy reflection: at full, the toy kitchen's glossy tiles mirrored it into a white glare
LAMP = ("#FFC27A", 160.0, 0.12)  # a lamp's bulb: colour, watts, radius (90 W did not show in daylight)
LAMP_HEIGHT = {"lamp_standing": 1.55, "lamp_table": 0.55, "lamp_wall": 1.6}  # m above the floor, before the prop's scale
PROBE_RES = (12, 12, 6)  # the light probe grid (research notes: start at 12x12x6; surfel resolution about twice the max)


def layers() -> set[str]:
    raw = os.environ.get("FORGE_ROOMLIGHT")
    if raw is None:
        return set(DEFAULT)
    return {x.strip() for x in raw.split(",") if x.strip() in LAYERS}


# What an unset FORGE_ROOMLIGHT means, from A/B stills of the three rooms with windows (2026-11-26). With window and lamp,
# and set colours capped at paint, the frames changed by 7.6-11.8/255 on average: daylight on the floor where the actors
# stand (the living room's lower quarter 121 -> 140), no more of the frame blown out than before (kitchen 0.75 -> 0.74%,
# bedroom 0.73 -> 0.38%, living room 0 -> 0.14%). The baked bounce changed the living room by under 1/255 at bake time
# and by nothing in the finished still, at 32 s per shot: the sky light and four studio lights already fill these rooms.
# A darker set (night, one window) may want it: FORGE_ROOMLIGHT=window,practical,bounce.
DEFAULT: tuple[str, ...] = ("window", "practical")


def _area(name: str, loc: Iterable[float], rotation: tuple[float, float, float], color: str, power: float,
          size: tuple[float, float], collection: bpy.types.Collection) -> bpy.types.Object:
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy = power
    data.color = hex_to_linear(color)[:3]
    obj = bpy.data.objects.new(name, data)
    obj.location = tuple(loc)
    obj.rotation_euler = rotation
    collection.objects.link(obj)
    return obj


def window_tilt(y: float, z: float) -> float:
    """Degrees below level for a window light at depth *y* and height *z* to land mid-stage (``WINDOW_AIM_Y``)."""
    return min(WINDOW_TILT[1], max(WINDOW_TILT[0], math.degrees(math.atan2(z, max(0.1, y - WINDOW_AIM_Y)))))


WALL_ZONE = 0.9  # m: what is mounted on the window wall (cabinets, shelves, frames) and within this of it is in its shadow


def wall_shade(scene: bpy.types.Scene, wall_y: float) -> bpy.types.Collection | None:
    """The set's objects on the window wall, which real daylight cannot reach: it comes in through the glass at an angle,
    so the wall shades what hangs on it below the window. Our window light hangs inside the room, so without this it lit
    the toy kitchen's white wall cabinets from 0.5 m and blew them out. Returned as a light-linking collection to exclude,
    or None when this Blender has no light linking."""
    if "light_linking" not in bpy.types.Object.bl_rna.properties:  # RNA properties are not attributes of the class
        return None
    shade = bpy.data.collections.new("window_wall_shade")
    for o in scene.objects:
        if o.type != "MESH":
            continue
        ys = [(o.matrix_world @ Vector(c)).y for c in o.bound_box]
        if min(ys) >= wall_y - WALL_ZONE:
            shade.objects.link(o)
    return shade


def window_lights(items: Iterable[Mapping[str, Any]], tod: str, collection: bpy.types.Collection,
                  shade: bpy.types.Collection | None = None) -> int:
    """One area light per window of a set's back wall, just inside the glass, tilted down into the room; with *shade*,
    the objects on the window wall are left in its shadow."""
    color, per_m2 = WINDOW.get(tod, WINDOW["day"])
    n = 0
    for item in items:
        if item.get("kit") != "window":
            continue
        x, y = float(item["at"][0]), float(item["at"][1])
        w, h = (float(v) for v in (item.get("size") or (1.2, 1.2)))
        z = float(item.get("z", 1.5))
        tilt = window_tilt(y - WINDOW_IN, z)
        # an area light shines along its own -Z; turned by -(90 - tilt) about X, -Z becomes (0, -cos tilt, -sin tilt):
        # into the room (-Y) and down. (+(90 - tilt) aimed it at its own wall, which blew out round every window.)
        rot = (-math.radians(90 - tilt), 0.0, 0.0)
        obj = _area(f"window_light_{n}", (x, y - WINDOW_IN, z), rot, color, per_m2 * w * h, (w, h), collection)
        if hasattr(obj.data, "spread"):
            obj.data.spread = math.radians(WINDOW_SPREAD)
        if hasattr(obj.data, "specular_factor"):
            obj.data.specular_factor = WINDOW_SHINE
        if shade is not None and len(shade.objects):
            obj.light_linking.receiver_collection = shade
            for link in shade.collection_objects:
                link.light_linking.link_state = "EXCLUDE"
        n += 1
    return n


def practicals(items: Iterable[Mapping[str, Any]], collection: bpy.types.Collection) -> int:
    """A warm bulb in each lamp prop."""
    color, watts, radius = LAMP
    n = 0
    for item in items:
        prop = str(item.get("prop") or "")
        height = next((h for k, h in LAMP_HEIGHT.items() if prop.startswith(k)), None)
        if height is None:
            continue
        scale = float(item.get("scale", 1.0))
        data = bpy.data.lights.new(f"lamp_bulb_{n}", "POINT")
        data.energy = watts * scale
        data.color = hex_to_linear(color)[:3]
        data.shadow_soft_size = radius * scale
        obj = bpy.data.objects.new(f"lamp_bulb_{n}", data)
        obj.location = (float(item["at"][0]), float(item["at"][1]), float(item.get("z", 0.0)) + height * scale)
        collection.objects.link(obj)
        n += 1
    return n


def bounce(scene: bpy.types.Scene, bounds: tuple[Vector, Vector], collection: bpy.types.Collection) -> float | None:
    """A Light Probe Volume filling the room, baked now. Returns the bake's seconds, or None if it could not bake (the
    render then goes on without bounce, as before)."""
    lo, hi = bounds
    data = bpy.data.lightprobes.new("room_bounce", "VOLUME")
    for attr, v in zip(("resolution_x", "resolution_y", "resolution_z"), PROBE_RES, strict=True):
        if hasattr(data, attr):
            setattr(data, attr, v)
    if hasattr(data, "surfel_resolution"):
        data.surfel_resolution = 2 * max(PROBE_RES)
    obj = bpy.data.objects.new("room_bounce", data)
    obj.location = (lo + hi) / 2
    obj.scale = (hi - lo) / 2  # a probe volume is a 2 m cube at scale 1
    collection.objects.link(obj)
    t0 = time.time()
    try:
        bpy.context.view_layer.update()
        with bpy.context.temp_override(scene=scene, active_object=obj, selected_objects=[obj], object=obj):
            bpy.ops.object.lightprobe_cache_bake(subset="ALL")
    except (RuntimeError, TypeError, AttributeError) as exc:
        print(f"[forge] room bounce not baked ({exc}): rendering without it")
        bpy.data.objects.remove(obj)
        return None
    return time.time() - t0


def room_bounds(composed: Mapping[str, Any]) -> tuple[Vector, Vector]:
    """The room a set's camera sees: from the front of the stage to the back wall, side to side, floor to ceiling."""
    walls = composed.get("walls") or {}
    back = float(walls.get("y", 2.5))
    return Vector((-4.0, -4.0, 0.0)), Vector((4.0, back, float(walls.get("height", 3.6))))


def apply(scene: bpy.types.Scene, composed: Mapping[str, Any], tod: str, collection: bpy.types.Collection) -> dict[str, Any]:
    """Every layer that is switched on, for a composed interior set. Returns what was added, for the job's log."""
    on = layers()
    items = list(composed.get("items") or [])
    out: dict[str, Any] = {"layers": sorted(on)}
    if "window" in on:
        shade = wall_shade(scene, float((composed.get("walls") or {}).get("y", 2.5)))
        out["window_lights"] = window_lights(items, tod, collection, shade)
        out["shaded_on_wall"] = len(shade.objects) if shade is not None else None
    if "practical" in on:
        out["lamps"] = practicals(items, collection)
    if "bounce" in on:
        seconds = bounce(scene, room_bounds(composed), collection)
        out["bounce_bake_s"] = None if seconds is None else round(seconds, 1)
    print(f"[forge] room light: {out}")
    return out


__all__ = ["DEFAULT", "LAYERS", "WINDOW", "apply", "bounce", "layers", "practicals", "room_bounds", "window_lights", "window_tilt"]
