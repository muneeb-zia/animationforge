"""The painted toy face (pure Python): which atlas cell every face layer shows on every frame.

A toy character's face is not geometry. It is five image layers on the front of the head, each an atlas of cells drawn
by ``services.render.face_atlas``. Swapping a cell is the classic "replacement" animation of stop-motion and cut-out
cartoons: a change of expression is instant, and that snap is what makes it read at a glance.

* ``eyes``, ``brows``, ``mouth``, ``extras`` (blush, sweat, tears ...) change during a shot;
* ``decal`` (lashes, freckles, wrinkles, a pup's muzzle) belongs to the character and never changes.

Everything here is plain data and arithmetic, shared by the atlas painter, the Blender bake and the tests.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from forge_blender_runtime.face import LEAD_S, cue_at

ATLAS_VERSION = 5       # part of the atlas file names: bump when the painted faces change
CELL_PX = 384           # one cell of an atlas
ATLAS_DIR = "toon_face"  # under the asset library

EYES = ("open", "look_left", "look_right", "look_up", "look_down", "big", "wide", "happy", "closed", "content",
        "half", "squint", "wink", "sad", "teary", "angry", "determined", "sneaky", "heart", "star", "dizzy", "cross",
        "blink")
BROWS = ("none", "neutral", "up", "high", "sad", "angry", "worried", "skeptical", "flat", "soft")
MOUTHS = ("v_a", "v_b", "v_c", "v_d", "v_e", "v_f", "v_g", "v_h", "v_x",
          "smile", "smile_soft", "big_smile", "grin", "laugh", "smirk", "o_small", "o_big", "frown", "pout", "wobble",
          "open_sad", "wail", "gritted", "tongue_out", "flat", "chew", "yum")
EXTRAS = ("none", "blush", "blush_big", "sweat", "sweat_big", "tears", "streams", "anger", "sparkle", "gloom", "shine")
DECALS = ("none", "lashes", "freckles", "lashes_freckles", "wrinkles", "lashes_wrinkles", "muzzle", "stubble")

LAYERS: dict[str, tuple[str, ...]] = {"eyes": EYES, "brows": BROWS, "mouth": MOUTHS, "extras": EXTRAS, "decal": DECALS}
GRID: dict[str, tuple[int, int]] = {"eyes": (5, 5), "brows": (4, 3), "mouth": (6, 5), "extras": (4, 3), "decal": (4, 2)}

# name -> (eyes, brows, mouth, extras). More than the 25 the series needs: an expression is one table row.
EXPRESSIONS: dict[str, tuple[str, str, str, str]] = {
    "neutral": ("open", "neutral", "smile_soft", "none"),
    "happy": ("open", "soft", "smile", "blush"),
    "smile": ("content", "soft", "smile", "blush"),
    "laugh": ("happy", "up", "laugh", "blush_big"),
    "grin": ("big", "up", "grin", "shine"),
    "excited": ("big", "high", "big_smile", "blush"),
    "proud": ("content", "up", "grin", "blush"),
    "smug": ("half", "skeptical", "smirk", "none"),
    "shocked": ("wide", "high", "o_big", "none"),
    "surprised": ("big", "high", "o_small", "none"),
    "scared": ("wide", "worried", "wobble", "sweat_big"),
    "worried": ("open", "worried", "wobble", "sweat"),
    "sad": ("sad", "sad", "frown", "none"),
    "crying": ("teary", "sad", "open_sad", "streams"),
    "wail": ("squint", "sad", "wail", "streams"),
    "angry": ("angry", "angry", "gritted", "anger"),
    "cross": ("angry", "angry", "pout", "none"),
    "determined": ("determined", "angry", "flat", "none"),
    "sleepy": ("half", "flat", "flat", "none"),
    "asleep": ("closed", "flat", "smile_soft", "none"),
    "dizzy": ("dizzy", "worried", "wobble", "sweat"),
    "love": ("heart", "soft", "big_smile", "blush_big"),
    "starstruck": ("star", "high", "big_smile", "sparkle"),
    "thinking": ("look_up", "skeptical", "pout", "none"),
    "confused": ("open", "skeptical", "wobble", "none"),
    "embarrassed": ("look_down", "worried", "wobble", "blush_big"),
    "disgusted": ("squint", "angry", "tongue_out", "gloom"),
    "sneaky": ("sneaky", "skeptical", "smirk", "none"),
    "yum": ("content", "soft", "yum", "blush"),
    "chewing": ("content", "soft", "chew", "blush"),
    "wink": ("wink", "up", "big_smile", "blush"),
    "pout": ("look_down", "sad", "pout", "none"),
    "relieved": ("content", "soft", "smile_soft", "sweat"),
    "gloomy": ("half", "sad", "frown", "gloom"),
    "knocked_out": ("cross", "flat", "o_small", "none"),
}

# the storyboard's eight emotions
EMOTION_FACE = {"neutral": "neutral", "happy": "happy", "sad": "sad", "surprised": "shocked", "excited": "excited",
                "angry": "angry", "afraid": "scared", "thinking": "thinking"}
VISEME_MOUTH = {"A": "v_a", "B": "v_b", "C": "v_c", "D": "v_d", "E": "v_e", "F": "v_f", "G": "v_g", "H": "v_h"}
OPEN_EYES = ("open", "look_left", "look_right", "look_up", "look_down", "big", "wide")
LOOK_THRESHOLD = 5.0  # degrees of eye rotation before the eyes snap to a side
MIN_MOUTH_FRAMES = 2  # a mouth shape stays at least this long, or fast speech flickers


def expression(name: str) -> tuple[str, str, str, str]:
    return EXPRESSIONS.get(name) or EXPRESSIONS[EMOTION_FACE.get(name, "neutral")]


def cell_offset(layer: str, cell: str) -> tuple[float, float]:
    """UV location of a cell: (column / columns, row from the bottom / rows). Row 0 of the atlas image is on top."""
    cols, rows = GRID[layer]
    i = LAYERS[layer].index(cell)
    return (i % cols) / cols, (rows - 1 - i // cols) / rows


def cell_scale(layer: str) -> tuple[float, float]:
    cols, rows = GRID[layer]
    return 1.0 / cols, 1.0 / rows


def _face_at(beats: Sequence[Mapping[str, Any]], t: float, default: str) -> str:
    """The expression a beat track holds at *t*. A face changes a frame before the body starts its move: the eyes and
    face lead, the body follows, which is how an animator shows a thought arriving."""
    name = default
    for b in beats:
        if float(b["t"]) - 1.0 / 24.0 <= t and b.get("face"):
            name = str(b["face"])
    return name


def _speech_cell(t: float, lines: Sequence[Mapping[str, Any]], seed: int) -> str | None:
    """The mouth cell for whichever line is being spoken at *t*, or None when silent."""
    for ln in lines:
        start, end = float(ln["start"]), float(ln["end"])
        if start - LEAD_S <= t <= end + 0.03:
            cues = ln.get("mouth")
            if cues:
                shape = cue_at(cues, t - start + LEAD_S)
                return VISEME_MOUTH.get(shape, "v_x")
            flap = int((t - start) * 7.0 + seed) % 4  # no lip-sync data: a talking rhythm still beats a frozen mouth
            return ("v_c", "v_b", "v_d", "v_b")[flap]
    return None


def _gaze_cell(eyes: str, yaw: float, pitch: float) -> str:
    """Snap an open pair of eyes towards where they look (yaw + = the character's left = the right of the picture)."""
    if eyes != "open":
        return eyes
    if abs(yaw) >= max(LOOK_THRESHOLD, abs(pitch)):
        return "look_right" if yaw > 0 else "look_left"
    if abs(pitch) >= LOOK_THRESHOLD:
        return "look_down" if pitch > 0 else "look_up"
    return eyes


def frames_track(frames: int, fps: float, *, emotion: str, beats: Sequence[Mapping[str, Any]],
                 lines: Sequence[Mapping[str, Any]], blinks: Sequence[float], eye_angles: Sequence[tuple[float, float]],
                 seed: int = 0, glances: Sequence[tuple[float, float, str]] = ()) -> list[dict[str, str]]:
    """The cell of every changing layer on every frame. *eye_angles* is (yaw, pitch) per frame from the body's gaze.
    *glances* (``motion.glance_times``): the eyes dart away for a moment, only when they are open and looking ahead, and
    never across a change of expression."""
    default = EMOTION_FACE.get(emotion, "neutral")
    out: list[dict[str, str]] = []
    mouth_now, mouth_since = "", -99
    faces = [_face_at(beats, i / fps, default) for i in range(frames)]
    darts = [(a, b, cell) for a, b, cell in glances
             if int(b * fps) < frames and faces[int(a * fps)] == faces[int(b * fps)]]
    # a change of expression happens behind a blink, as an animator hides a swap: the thought lands with the eyes shut
    blinks = list(blinks) + [i / fps - 0.06 for i in range(1, frames) if faces[i] != faces[i - 1]
                             and expression(faces[i])[0] in OPEN_EYES and expression(faces[i - 1])[0] in OPEN_EYES]
    for i in range(frames):
        t = i / fps
        eyes, brows, mouth, extras = expression(faces[i])
        said = _speech_cell(t, lines, seed)
        if said is not None and eyes == "content":  # nobody talks for seconds with their eyes shut
            eyes = "open"
        yaw, pitch = eye_angles[i] if i < len(eye_angles) else (0.0, 0.0)
        eyes = _gaze_cell(eyes, yaw, pitch)
        if eyes == "open":  # looking ahead (a look the story asks for is already a side cell, and is left alone)
            eyes = next((cell for a, b, cell in darts if a <= t < b), eyes)
        if eyes in OPEN_EYES:
            for b in blinks:
                u = t - b
                if 0 <= u < 0.05 or 0.13 <= u < 0.18:
                    eyes = "blink"
                elif 0.05 <= u < 0.13:
                    eyes = "closed"
        want = said if said is not None else mouth
        if want != mouth_now and i - mouth_since >= MIN_MOUTH_FRAMES:
            mouth_now, mouth_since = want, i
        out.append({"eyes": eyes, "brows": brows, "mouth": mouth_now or want, "extras": extras, "lift": brow_lift(t, lines, faces[i])})
    return out


BROW_SHIFT = 0.035  # of a brows cell's height: how far the brows rise at full lift
LIFTING_FACES = ("surprised", "shocked", "excited", "starstruck", "scared")


def brow_lift(t: float, lines: Sequence[Mapping[str, Any]], face: str) -> float:
    """How far the brows are raised (0..1, in thirds so it keys cleanly): up as a line starts, as people's are when they
    begin to speak, and up for a surprise."""
    lift = 0.67 if face in LIFTING_FACES else 0.0
    for ln in lines:
        u = t - float(ln["start"]) + 0.08
        if 0.0 <= u < 0.62:
            lift = max(lift, 1.0 if u < 0.42 else 1.0 - (u - 0.42) / 0.2)
    return round(lift * 3) / 3


def face_point(u: float, v: float, half_w: float, half_h: float, center_z: float) -> tuple[float, float]:
    """Face-cell coordinates (u right, v down, 0..1) -> armature (x, z), so 3D glasses sit on the painted eyes."""
    return (u - 0.5) * 2 * half_w, center_z + (0.5 - v) * 2 * half_h


def superellipse_y(x: float, z: float, rx: float, ry: float, rz: float, e: float) -> float:
    """Distance in front of the head's centre of its surface at (x, z), for a superellipsoid of squareness *e*."""
    p = 2.0 / e
    rest = 1.0 - abs(x / rx) ** p - abs(z / rz) ** p
    return ry * max(0.0, rest) ** (e / 2.0) if rest > 0 else 0.0


__all__ = ["ATLAS_DIR", "ATLAS_VERSION", "CELL_PX", "DECALS", "EMOTION_FACE", "EXPRESSIONS", "GRID", "LAYERS",
           "cell_offset", "cell_scale", "expression", "face_point", "frames_track", "math", "superellipse_y"]
