"""Read-only view of the local CC0 asset library (installed by ``scripts/fetch_assets.py``).

Renders never download anything: an asset is used only if it is installed, hash-verified and its licence
passed the gate at install time. The library's fingerprint is part of the server version, so installing or
removing an asset invalidates exactly the cached renders that could have used it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

INTERIOR = {"cafe", "office", "home", "kitchen", "lab", "generic"}


def library_root() -> Path:
    from core.config import get_settings

    return Path(os.environ.get("ASSET_LIBRARY") or get_settings().asset_library)


@lru_cache(maxsize=1)
def manifest() -> dict[str, Any]:
    path = library_root() / "manifest.json"
    if not path.is_file():
        return {"assets": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {"assets": []}


def fingerprint() -> str:
    ids = sorted(f"{a['id']}:{a.get('sha256', '')}" for a in manifest().get("assets", []))
    return hashlib.sha256("|".join(ids).encode()).hexdigest()[:10] if ids else "none"


OBJECT_ID = re.compile(r"[A-Za-z0-9_\-]{1,80}")


def objects_index() -> dict[str, Any]:
    """Installed story-object models (``services.assets.objects`` writes it). Read fresh: objects are installed while
    the server runs, and each entry is immutable once written (pinned file hashes)."""
    path = library_root() / "objects" / "index.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        return {}


def model_paths(models: dict[str, str]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """{prop: asset id} -> ({prop: {"gltf": abs path, "dims_m"}}, licence records). Unknown or missing ids are left
    out (the prop falls back to the built-in builders); paths come only from the index, never from the request."""
    index, out, used = objects_index(), {}, []
    base = library_root() / "objects"
    for prop, aid in (models or {}).items():
        entry = index.get(aid) if isinstance(aid, str) and OBJECT_ID.fullmatch(aid) else None
        if not entry:
            continue
        gltf = base / aid / entry["gltf"]
        if not all((base / aid / f).is_file() for f in entry.get("files", {})) or not gltf.is_file():
            continue
        out[prop] = {"gltf": str(gltf), "dims_m": entry.get("dims_m") or [0.3, 0.3, 0.3]}
        used.append({"id": f"polyhaven-model-{aid}", "license": entry["license"]})
    return out, used


def pick_hdri(template: str, time_of_day: str) -> dict[str, Any] | None:
    """Best installed HDRI for a set: interior vs exterior first, then time of day."""
    want = "interior" if template in INTERIOR else "exterior"
    best, best_score = None, -1
    for a in manifest().get("assets", []):
        if a.get("kind") != "hdri":
            continue
        path = library_root() / a["path"]
        if not path.is_file():
            continue
        tags = set(a.get("tags", []))
        score = (2 if want in tags else 0) + (1 if time_of_day in tags else 0)
        if score > best_score:
            best, best_score = {**a, "abs_path": str(path)}, score
    return best if best_score >= 2 else None
