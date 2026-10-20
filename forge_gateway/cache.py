"""Result cache (architecture §9.3, constraint C6: same inputs + same provider version => same output).

Synthesising the same sentence twice is pure waste; re-running a film after editing one line should
re-synthesise one line. The wrinkle is that every payload names an *output file* (``out_path``) that
differs per project, so the key must ignore those arguments and a hit must *copy the stored file to the
caller's path* rather than hand back someone else's.

Entries are directories ``<root>/<k[:2]>/<k>/`` holding ``result.json`` plus one file per output
argument. Every stored file's sha256 is checked on read: a corrupted or tampered entry is a miss and is
deleted, never served. Entries are written to a temp dir and renamed, so a crash cannot leave a
half-written entry that looks valid.

Phase-6 note: ``namespace`` exists so a multi-tenant deployment can partition the cache per organisation.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.logging import get_logger
from services.ir.hashing import canonical_json

logger = get_logger(__name__)


@dataclass(frozen=True)
class CacheSpec:
    """Per-capability caching rules, taken from the server manifest."""

    output_args: list[str] = field(default_factory=list)       # payload keys that name output files
    result_path_keys: list[str] = field(default_factory=lambda: ["path"])  # result keys echoing them
    content_args: list[str] = field(default_factory=list)      # input files keyed by their bytes, not their path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ResultCache:
    def __init__(self, root: Path, *, max_bytes: int = 2 * 1024**3, enabled: bool = True) -> None:
        self._root = Path(root)
        self._max = max_bytes
        self._enabled = enabled

    # ── keys ──────────────────────────────────────────

    def key(self, capability: str, provider_version: str, payload: dict[str, Any], spec: CacheSpec,
            namespace: str = "") -> str:
        """Hash of everything that determines the output, and nothing that merely names where it goes."""
        inputs = {k: v for k, v in payload.items() if k not in spec.output_args}
        for arg in spec.content_args:  # the same audio in two project folders is the same input
            p = inputs.get(arg)
            if isinstance(p, str) and Path(p).is_file():
                inputs[arg] = {"sha256": _sha256(Path(p))}
        blob = canonical_json({"ns": namespace, "cap": capability, "ver": provider_version, "in": inputs})
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _dir(self, key: str) -> Path:
        return self._root / key[:2] / key

    # ── read ──────────────────────────────────────────

    def get(self, key: str, payload: dict[str, Any], spec: CacheSpec) -> dict[str, Any] | None:
        if not self._enabled:
            return None
        entry = self._dir(key)
        meta_file = entry / "result.json"
        if not meta_file.exists():
            return None
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            for arg, info in meta["files"].items():
                stored = entry / info["name"]
                if arg not in payload or not stored.exists() or _sha256(stored) != info["sha256"]:
                    raise ValueError(f"entry invalid for '{arg}'")
            for arg, info in meta["files"].items():
                dest = Path(payload[arg])
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(entry / info["name"], dest)
            result = json.loads(json.dumps(meta["result"]))
            for rkey, arg in meta["result_args"].items():
                result[rkey] = payload[arg]  # point at the caller's file, not the original producer's
            os.utime(entry)  # recency for LRU pruning
            return result
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("cache.entry_discarded", key=key[:12], error=str(exc))
            shutil.rmtree(entry, ignore_errors=True)
            return None

    # ── write ─────────────────────────────────────────

    def put(self, key: str, result: dict[str, Any], payload: dict[str, Any], spec: CacheSpec) -> None:
        if not self._enabled:
            return
        files: dict[str, dict[str, str]] = {}
        result_args: dict[str, str] = {}
        for arg in spec.output_args:
            target = payload.get(arg)
            if not target or not Path(target).is_file():
                return  # the provider claimed success without producing the file: nothing safe to cache
            files[arg] = {"name": arg + Path(target).suffix, "sha256": _sha256(Path(target))}
            for rkey in spec.result_path_keys:
                if result.get(rkey) == target:
                    result_args[rkey] = arg
        clean = {k: v for k, v in result.items() if not k.startswith("_")}  # drop router annotations
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(dir=self._root, prefix=".tmp-"))
            for arg, info in files.items():
                shutil.copyfile(payload[arg], tmp / info["name"])
            (tmp / "result.json").write_text(
                json.dumps({"result": clean, "files": files, "result_args": result_args}), encoding="utf-8")
            final = self._dir(key)
            final.parent.mkdir(parents=True, exist_ok=True)
            if final.exists():
                shutil.rmtree(final, ignore_errors=True)
            os.replace(tmp, final)
        except OSError as exc:  # a cache must never break a run
            logger.warning("cache.put_failed", error=str(exc))
            return
        self.prune(keep=final)  # never evict what we just stored (file times can tie on Windows)

    # ── housekeeping ──────────────────────────────────

    def _entries(self) -> list[tuple[float, int, Path]]:
        out: list[tuple[float, int, Path]] = []
        if not self._root.exists():
            return out
        for shard in self._root.iterdir():
            if shard.name.startswith(".") or not shard.is_dir():
                continue
            for entry in shard.iterdir():
                size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
                out.append((entry.stat().st_mtime, size, entry))
        return out

    def prune(self, keep: Path | None = None) -> None:
        """Evict least-recently-used entries until the store fits its byte budget."""
        entries = sorted(self._entries())
        total = sum(size for _, size, _ in entries)
        for _, size, entry in entries:
            if total <= self._max:
                break
            if keep is not None and entry == keep:
                continue
            shutil.rmtree(entry, ignore_errors=True)
            total -= size
