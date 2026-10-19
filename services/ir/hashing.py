"""Canonical JSON and content hashes for AnimationIR (architecture §7, constraint C6).

``shot_hash`` is the render-cache key. It must change when — and only when — something that affects the
pixels of *that* shot changes, otherwise editing one line of dialogue re-renders the whole film (or,
worse, serves a stale frame).

A shot's render depends on: the shot itself, the characters that appear in it, its environment, the
project-wide render settings, the content of every asset it references, and the provider versions that
will render it. It does **not** depend on ``start_s`` (timeline position), the project title, music, or
other shots.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from typing import Any

from services.ir.models import AnimationIR

_URI = re.compile(r"^(asset|motion|s3)://\S+$")
_SCHEMA = "animationforge.shot-hash/1"  # bump to deliberately invalidate every cached render


def _normalise(value: Any) -> Any:
    """Make equal data serialise identically: integral floats become ints, -0.0 becomes 0."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("NaN/Infinity cannot be hashed")
        return int(value) if value.is_integer() else value
    if isinstance(value, int):
        return value
    if isinstance(value, Mapping):
        return {str(k): _normalise(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalise(v) for v in value]
    raise TypeError(f"cannot canonicalise {type(value).__name__}")


def canonical_json(obj: Any) -> str:
    """Deterministic JSON: sorted keys, no whitespace, normalised numbers."""
    return json.dumps(_normalise(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def _hash_view(model: Any) -> dict[str, Any]:
    """Hash form of a sub-model: aliased, and ``None`` dropped so adding an optional field later is free."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def ir_hash(ir: AnimationIR) -> str:
    """Hash of the whole document."""
    return _sha(_hash_view(ir))


def _uris(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value} if _URI.match(value) else set()
    if isinstance(value, Mapping):
        return set().union(*(_uris(v) for v in value.values())) if value else set()
    if isinstance(value, (list, tuple)):
        return set().union(*(_uris(v) for v in value)) if value else set()
    return set()


def shot_hash(
    ir: AnimationIR,
    shot_id: str,
    *,
    asset_hashes: Mapping[str, str] | None = None,
    provider_versions: Mapping[str, str] | None = None,
) -> str:
    """Cache key for rendering one shot. Raises ``KeyError`` for an unknown shot id."""
    shot = ir.shot(shot_id)
    used = {a.character for a in shot.actors} | {d.character for d in shot.dialogue}
    env = next(e for e in ir.environments if e.id == shot.environment)

    shot_view = _hash_view(shot)
    shot_view.pop("start_s")  # timeline position is not render content
    closure = {
        "project": {
            "fps": ir.project.fps, "resolution": list(ir.project.resolution),
            "style_preset": ir.project.style_preset, "format": ir.project.format,
        },
        "shot": shot_view,
        "environment": _hash_view(env),
        "characters": [_hash_view(c) for c in sorted(ir.characters, key=lambda c: c.id) if c.id in used],
    }
    known = dict(asset_hashes or {})
    # An asset we cannot resolve is hashed as its bare URI: stable, but it will not notice content changes.
    closure["assets"] = {u: known.get(u, f"unresolved:{u}") for u in sorted(_uris(closure))}
    closure["providers"] = dict(sorted((provider_versions or {}).items()))
    return _sha({"schema": _SCHEMA, **closure})


def shot_hashes(
    ir: AnimationIR,
    *,
    asset_hashes: Mapping[str, str] | None = None,
    provider_versions: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """``{shot_id: hash}`` in timeline order."""
    return {s.id: shot_hash(ir, s.id, asset_hashes=asset_hashes, provider_versions=provider_versions)
            for s in ir.shots}
