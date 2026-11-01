"""The installed motion library: an index of retargeted clips plus the clips themselves (read-only).

Layout (built by ``scripts/build_motion_library.py``)::

    ASSET_LIBRARY/motion/library.json        index: one row per clip (tags, timing, travel speed, sha256, licence)
    ASSET_LIBRARY/motion/clips/<id>.json     the clip (animationforge.clip/1)

Each clip file is verified against the sha256 in the index when it is loaded, so a clip edited or truncated on
disk is reported as missing rather than animated.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import get_settings
from services.motion.vocabulary import ACTIONS, match_action

INDEX_SCHEMA = "animationforge.motion_index/1"


def library_dir() -> Path:
    """Clips are retargeted onto one skeleton, so each skeleton profile has its own library (``rig.PROFILE``)."""
    from forge_blender_runtime.rig import PROFILE

    return Path(get_settings().asset_library) / ("motion_kit" if PROFILE == "kit" else "motion")


class MotionLibrary:
    def __init__(self, root: Path) -> None:
        self.root = root
        index_path = root / "library.json"
        self.index: dict[str, Any] = (json.loads(index_path.read_text(encoding="utf-8"))
                                      if index_path.is_file() else {"schema": INDEX_SCHEMA, "clips": []})
        self.rows: dict[str, dict[str, Any]] = {r["id"]: r for r in self.index.get("clips", [])}
        self._cache: dict[str, dict[str, Any]] = {}

    @property
    def available(self) -> bool:
        return bool(self.rows)

    def has(self, clip_id: str) -> bool:
        return clip_id in self.rows and (self.root / "clips" / f"{clip_id}.json").is_file()

    def get(self, clip_id: str) -> dict[str, Any] | None:
        """The clip, or None if it is not installed or its file does not match the index."""
        if clip_id in self._cache:
            return self._cache[clip_id]
        row = self.rows.get(clip_id)
        path = self.root / "clips" / f"{clip_id}.json"
        if row is None or not path.is_file():
            return None
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            return None
        clip = json.loads(raw)
        self._cache[clip_id] = clip
        return clip

    def search(self, query: str = "", tags: Iterable[str] = (), limit: int = 10) -> list[dict[str, Any]]:
        """Clips ranked for a free-text *query* and/or *tags* (deterministic, explainable scoring).

        A query naming one of the Director's actions puts that action's clip first; then every tag phrase found
        in the query scores by its length; then shared words between query and clip id."""
        q = " " + re.sub(r"[^a-z0-9]+", " ", query.lower()).strip() + " "
        words = {w for w in q.split() if len(w) > 2}
        want = {t.lower() for t in tags}
        action = match_action(query) if query.strip() else None
        preferred = ACTIONS[action].clip if action else None
        scored = []
        for cid, row in self.rows.items():
            if want and not want & {t.lower() for t in row.get("tags", [])}:
                continue
            score = 0.0
            if cid == preferred:
                score += 100.0
            for tag in row.get("tags", []):
                if f" {tag.lower()} " in q:
                    score += 10.0 + len(tag)
            score += 2.0 * len(words & set(cid.split("_")))
            if score > 0 or (not query.strip() and want):
                scored.append((score, cid))
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [{**self.rows[cid], "score": score} for score, cid in scored[:limit]]


@lru_cache(maxsize=4)
def _load(root: str, stamp: float) -> MotionLibrary:
    return MotionLibrary(Path(root))


def get_library(root: Path | None = None) -> MotionLibrary:
    """The library at *root* (default: the configured asset library), re-read when its index changes."""
    root = root or library_dir()
    index = root / "library.json"
    return _load(str(root), index.stat().st_mtime if index.is_file() else 0.0)
