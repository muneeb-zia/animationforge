"""AI character concepts (Phase 3): turning a storyboard character into a prompt, seeds and a locked colour scheme.

The 3D character is generated from an *identity* (colours, accessories, hair). Stable Diffusion cannot drive a rig,
but it can decide what the character should *look like*: the three colours read from the option the user picks become
the identity's primary / secondary / accent, so the film's character is the one that was approved.
"""

from __future__ import annotations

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


def apply_palette(identity: dict[str, Any], palette: dict[str, Any], kind: str) -> dict[str, Any]:
    """The identity recoloured from a concept palette (same keys, same everything else); bad input changes nothing."""
    if not all(isinstance(palette.get(k), str) and _HEX.match(palette[k]) for k in ("primary", "secondary", "accent")):
        return dict(identity)
    primary, secondary, accent = ensure_readable(palette["primary"].upper(), palette["secondary"].upper(),
                                                 palette["accent"].upper(), kind)
    return {**identity, "primary": primary, "secondary": secondary, "accent": accent}
