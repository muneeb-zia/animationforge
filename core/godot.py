"""Find the Godot executable and check it is the release line the previs is validated on.

Search order: ``GODOT_BINARY`` (explicit) -> the pinned portable build in the model store
(``scripts/fetch_models.py --only godot-4.7.2-<platform>``) -> ``PATH``.

Same rule as Blender (``core.blender``): a different release *line* is refused with an actionable message instead of
silently producing a different animatic; patch releases inside the line are accepted.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from core.config import get_settings
from core.modelstore import current_platform, load_specs, path_of

SUPPORTED_SERIES = ("4.7",)
FIX = "run: python scripts/fetch_models.py --only godot-4.7.2-" + current_platform()


@dataclass(frozen=True)
class GodotInfo:
    path: Path | None
    version: str  # "4.7.2" or "" when not found / not runnable
    supported: bool
    reason: str = ""

    @property
    def series(self) -> str:
        return ".".join(self.version.split(".")[:2])


def _candidates() -> list[Path]:
    explicit = get_settings().godot_binary
    if explicit:
        return [Path(explicit)]  # an explicit choice is never second-guessed by a fallback
    out: list[Path] = []
    for spec in load_specs():
        if spec.id.startswith("godot-") and spec.platform == current_platform():
            p = path_of(spec.id)
            if p:
                out.append(p)
    for name in ("godot", "godot4"):
        found = shutil.which(name)
        if found:
            out.append(Path(found))
    return out


def parse_version(text: str) -> str:
    """``4.7.2.stable.official.ed1daf0bf`` -> ``4.7.2``; ``4.7.stable`` -> ``4.7``."""
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)\.(?:stable|rc\d*|beta\d*|dev\d*)", text)
    return m.group(1) if m else ""


@lru_cache(maxsize=8)
def _probe(path: str) -> str:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=60,
                             encoding="utf-8", errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_version(out)


def find_godot() -> GodotInfo:
    candidates = _candidates()
    for path in candidates:
        if not path.is_file():
            continue
        version = _probe(str(path))
        if not version:
            return GodotInfo(path, "", False, f"{path} did not report a version (corrupt install?); {FIX}")
        series = ".".join(version.split(".")[:2])
        if series not in SUPPORTED_SERIES and os.environ.get("FORGE_GODOT_ANY_VERSION") != "1":
            return GodotInfo(path, version, False,
                             f"Godot {version} found at {path}, but the previs is validated on "
                             f"{'/'.join(SUPPORTED_SERIES)} only; {FIX} (or set FORGE_GODOT_ANY_VERSION=1)")
        return GodotInfo(path, version, True)
    where = str(candidates[0]) if get_settings().godot_binary else "the model store or PATH"
    return GodotInfo(None, "", False, f"Godot not found in {where}; {FIX}")
