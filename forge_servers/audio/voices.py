"""Mapping the story's voice *classes* (male/female/neutral) onto concrete Kokoro voices.

Two properties matter for a film: a character must sound the same in every line and every re-run, and two
characters of the same class should *not* sound the same. ``slot`` (the character's index within its
class, supplied by the pipeline) gives distinct voices deterministically; ``speaker`` is a stable-hash
fallback when only a name is known. ``hash()`` is never used — Python salts it per process, which would
change a character's voice between runs.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from forge_servers.common.errors import invalid

POOLS: dict[str, list[str]] = {
    "male": ["am_michael", "am_adam", "am_eric", "am_liam", "bm_george"],
    "female": ["af_heart", "af_bella", "af_nicole", "af_sarah", "bf_emma"],
    "neutral": ["af_alloy", "am_echo", "af_river", "am_puck"],
}
# British English voices (Kokoro "b" voices), used for "male:british" etc.
BRITISH: dict[str, list[str]] = {
    "male": ["bm_george", "bm_lewis", "bm_daniel", "bm_fable"],
    "female": ["bf_emma", "bf_isabella", "bf_alice", "bf_lily"],
    "neutral": ["bm_fable", "bf_lily"],
}
# First letter of a Kokoro voice id = language/accent.
LANG = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br",
        "z": "cmn"}


@dataclass(frozen=True)
class Voice:
    voice_id: str
    lang: str


def stable_index(key: str, n: int) -> int:
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % n


def lang_of(voice_id: str) -> str:
    return LANG.get(voice_id[:1], "en-us")


def resolve(voice: str, available: set[str], *, speaker: str = "", slot: int | None = None) -> Voice:
    """Pick the concrete voice for a class (``male``), a class with an accent (``female:british``) or an explicit
    id (``af_heart`` / ``kokoro:af_heart``)."""
    name = (voice or "neutral").strip().lower().removeprefix("kokoro:")
    name, _, accent = name.partition(":")
    if accent and accent not in ("american", "british"):
        raise invalid(f"unknown accent '{accent}'. Use american or british")
    if name in POOLS:
        pools = BRITISH if accent == "british" else POOLS
        pool = [v for v in pools[name] if v in available]
        if not pool and accent == "british":  # keep the accent if any British voice is installed
            pool = sorted(v for v in available if v[:1] == "b")
        if not pool:  # the installed voice pack lacks every preferred voice: any English one will do
            pool = sorted(v for v in available if v[:1] in ("a", "b"))
        if not pool:
            raise invalid(f"no usable voices installed for class '{name}'")
        idx = slot if slot is not None else stable_index(speaker, len(pool)) if speaker else 0
        chosen = pool[idx % len(pool)]
        return Voice(chosen, lang_of(chosen))
    if name in available:
        return Voice(name, lang_of(name))
    examples = ", ".join(sorted(available)[:8])
    raise invalid(f"unknown voice '{voice}'. Use male/female/neutral or one of: {examples}, …")


def speed_from_rate(rate: int) -> float:
    """The MVP's SAPI-style ``rate`` (-10..10, 0 = normal) as a Kokoro speed factor in [0.7, 1.3]."""
    return round(min(1.3, max(0.7, 1.0 + 0.05 * rate)), 3)
