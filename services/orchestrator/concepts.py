"""AI character concepts (Phase 3): turning a storyboard character into a prompt, seeds and a locked colour scheme.

The 3D character is generated from an *identity* (colours, accessories, hair). Stable Diffusion cannot drive a rig,
but it can decide what the character should *look like*: the three colours read from the option the user picks become
the identity's primary / secondary / accent, so the film's character is the one that was approved.
"""

from __future__ import annotations

import colorsys
import hashlib
import re
from typing import Any

from services.render.characters import ensure_readable

MAX_OPTIONS = 4  # the server allows up to 4 seeds; the gate shows 3, so ``concept_seeds`` returns 3
GATE_OPTIONS = 3
MAX_SUBJECT = 600
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

_BODY = {"robot": "a robot", "human": "a human character", "creature": "a cute creature"}


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:. ")


def concept_subject(character: dict[str, Any]) -> str:
    """The subject of the concept prompt: body plan first, then the description and accessories. No names."""
    body = _BODY.get(str(character.get("kind", "")), "a character")
    description = _clip(character.get("description", ""), 380)
    accessories = [str(a).strip() for a in character.get("accessories", []) if str(a).strip()][:6]
    parts = [body]
    if description:
        parts.append(description.rstrip("."))
    if accessories:
        parts.append("with " + ", ".join(accessories))
    return _clip(", ".join(parts), MAX_SUBJECT)


def concept_seeds(project_id: str, character_id: str, version: int) -> list[int]:
    """Three distinct, reproducible seeds. A new ``version`` (the user asked for changes) gives new pictures."""
    digest = hashlib.sha256(f"{project_id}|{character_id}|{version}".encode()).digest()
    base = int.from_bytes(digest[:4], "big")
    return [(base + i * 7919) % 2**32 for i in range(GATE_OPTIONS)]


def _hsv(hex_color: str) -> tuple[float, float, float]:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hsv(r, g, b)


def vivid(hex_color: str) -> bool:
    """A colour that reads as a costume on screen: saturated and not near-black (concept palettes extracted from
    painted images are often brown or grey — the shading, not the design)."""
    _h, sat, val = _hsv(hex_color)
    return sat >= 0.35 and val >= 0.45


def apply_palette(identity: dict[str, Any], palette: dict[str, Any], kind: str) -> dict[str, Any]:
    """The identity recoloured from a concept palette (same keys, same everything else); bad input changes nothing.

    The storyboard's main colour is art direction: a concept palette replaces it only with a vivid colour. Applying
    the same palette twice changes nothing (the approved identity is re-derived and compared in tests)."""
    if not all(isinstance(palette.get(k), str) and _HEX.match(palette[k]) for k in ("primary", "secondary", "accent")):
        return dict(identity)
    main = palette["primary"].upper() if vivid(palette["primary"]) else str(identity["primary"]).upper()
    primary, secondary, accent = ensure_readable(main, palette["secondary"].upper(), palette["accent"].upper(), kind)
    return {**identity, "primary": primary, "secondary": secondary, "accent": accent}


def _rgb_distance(a: str, b: str) -> float:
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return sum((x - y) ** 2 for x, y in zip(pa, pb, strict=True)) ** 0.5


MIN_CAST_DISTANCE = 90.0  # RGB distance below which two costumes read as the same at film size


def _rotate_hue(hex_color: str, turn: float) -> str:
    h, sat, val = _hsv(hex_color)
    r, g, b = colorsys.hsv_to_rgb((h + turn) % 1.0, max(sat, 0.5), max(val, 0.55))
    return "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))


def distinct_cast(primaries: list[str]) -> list[str]:
    """Main colours for a cast in which no two characters look alike: a colour too close to an earlier character's
    is turned around the colour wheel until it stands apart. The first character always keeps its colour."""
    out: list[str] = []
    for colour in primaries:
        c = colour.upper()
        turn = 0.0
        while any(_rgb_distance(c, o) < MIN_CAST_DISTANCE for o in out) and turn < 1.0:
            turn += 0.19
            c = _rotate_hue(colour, turn)
        out.append(c)
    return out
