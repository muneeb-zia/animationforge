"""What a toy character is made of (pure Python): identity + optional ``design`` -> every number the builder needs.

A series bible gives each character a ``design`` (head shape, hairstyle, outfit, ...). A character with no design still
gets a sensible one from the story's own words: age, gender, build and colours. Testable without Blender.
"""

from __future__ import annotations

from typing import Any

# head shapes: (half width, half depth, half height, squareness). Smaller squareness = boxier.
HEADS = {"soft_box": (0.295, 0.255, 0.255, 0.60), "round": (0.285, 0.265, 0.27, 0.85), "egg": (0.255, 0.25, 0.29, 0.80),
         "wide": (0.325, 0.255, 0.235, 0.62), "tall": (0.255, 0.24, 0.30, 0.62), "bean": (0.30, 0.27, 0.262, 0.9)}
HAIR_STYLES = ("none", "short", "swoop", "bob", "pigtails", "bun", "puffs", "curly", "spiky", "ponytail", "side_puffs",
               "flat_top", "long")
TOPS = ("tee", "tank", "hoodie", "sweater", "dress", "cardigan", "overalls")
BOTTOMS = ("shorts", "pants", "skirt")
EMBLEMS = ("none", "star", "heart", "circle", "bolt")
SPECIES = ("pup", "kitty", "bunny", "bear", "fox")
# torso half width, half depth, half height, limb thickness
BUILD = {"slim": (0.19, 0.15, 0.215, 0.92), "average": (0.215, 0.165, 0.22, 1.0), "heavy": (0.27, 0.235, 0.24, 1.14)}
FACE_W, FACE_H = 0.888, 0.92  # the painted face covers this share of the head's half width and half height

_DEFAULT_HAIR = {("female", "child"): "pigtails", ("female", "teen"): "ponytail", ("female", "adult"): "bob",
                 ("female", "elder"): "bun", ("male", "child"): "short", ("male", "teen"): "swoop",
                 ("male", "adult"): "flat_top", ("male", "elder"): "side_puffs", ("neutral", "child"): "short",
                 ("neutral", "teen"): "swoop", ("neutral", "adult"): "short", ("neutral", "elder"): "side_puffs"}


def _pick(value: Any, allowed: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def plan_toon(ident: dict[str, Any]) -> dict[str, Any]:
    """Everything ``toon.build`` needs, resolved. Unknown or missing design values fall back, never fail."""
    d = dict(ident.get("design") or {})
    kind = ident.get("kind", "human")
    age = str(ident.get("age", "adult"))
    gender = str(ident.get("gender", "neutral"))
    build = str(ident.get("build", "average"))
    primary, secondary, accent = ident["primary"], ident["secondary"], ident["accent"]
    species = _pick(d.get("species"), SPECIES, "pup") if kind == "creature" else ""
    default_head = "round" if age in ("child", "elder") else "soft_box"
    if species:
        default_head = "bean"
    head_name = _pick(d.get("head"), tuple(HEADS), default_head)
    rx, ry, rz, e = HEADS[head_name]
    skin = str(d.get("skin") or ident.get("skin") or "#F5CBA7")
    hair_color = str(d.get("hair_color") or ident.get("hair") or "#2B1B12")
    default_top = "tee" if age == "child" else "sweater"
    if gender == "female" and age in ("adult", "elder"):
        default_top = "dress" if age == "adult" else "cardigan"
    decal = str(d.get("decal") or ("lashes" if gender == "female" else "none"))
    if species:
        decal = "muzzle"
    if age == "elder" and "wrinkles" not in decal:
        decal = "lashes_wrinkles" if "lashes" in decal else "wrinkles"
    return {
        "kind": kind,
        "species": species,
        "head": {"name": head_name, "rx": rx, "ry": ry, "rz": rz, "e": e, "z": 1.30,
                 "face_w": round(rx * FACE_W, 4), "face_h": round(rz * FACE_H, 4)},
        "skin": skin,
        "hair": {"style": "none" if species else _pick(d.get("hair"), HAIR_STYLES, _DEFAULT_HAIR.get((gender, age),
                                                                                                    "short")),
                 "color": hair_color},
        "brow": str(d.get("brow") or ("#3A2A22" if species else hair_color if age != "elder" else "#8A8078")),
        "top": {"style": _pick(d.get("top"), TOPS, default_top), "color": str(d.get("top_color") or primary),
                "trim": str(d.get("trim") or accent), "stripes": str(d.get("stripes") or ""),
                "emblem": _pick(d.get("emblem"), EMBLEMS, "none"), "emblem_color": str(d.get("emblem_color") or accent)},
        "bottom": {"style": _pick(d.get("bottom"), BOTTOMS, "shorts" if age == "child" else "pants"),
                   "color": str(d.get("bottom_color") or secondary)},
        "shoes": {"color": str(d.get("shoes") or accent), "sole": str(d.get("sole") or "#FFFFFF"),
                  "socks": str(d.get("socks") or "#FFFFFF")},
        "torso": BUILD.get(build, BUILD["average"]),
        "decal": decal,
        "nose": bool(d.get("nose", True)),
        "ears": bool(d.get("ears", not species)),
        "accessories": [str(a).lower() for a in ident.get("accessories", [])],
        "belly": str(d.get("belly") or "#FFF1DC"),
        "accent": accent,
        "face": "rig" if d.get("face") == "rig" else "painted",  # rig: 3D eyes, lids and brows (rigface, faceparts)
    }


__all__ = ["BOTTOMS", "BUILD", "EMBLEMS", "HAIR_STYLES", "HEADS", "SPECIES", "TOPS", "plan_toon"]
