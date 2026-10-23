"""Find the Blender executable and check it is the release line the 3D pipeline is validated on.

Search order: ``BLENDER_BINARY`` (explicit) -> the pinned portable build in the model store
(``scripts/fetch_models.py --only blender-5.2.2-<platform>``) -> standard install locations -> ``PATH``.

Determinism (architecture §8) needs a pinned version: the same IR must render the same pixels next month.
A different release *line* is refused with an actionable message instead of silently producing different
output; patch releases inside the line are accepted (LTS patches are bug fixes only).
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

SUPPORTED_SERIES = ("5.2",)
FIX = "run: python scripts/fetch_models.py --only blender-5.2.2-" + current_platform()


@dataclass(frozen=True)
class BlenderInfo:
    path: Path | None
    version: str  # "5.2.2" or "" when not found / not runnable
    supported: bool
    reason: str = ""

    @property
    def series(self) -> str:
        return ".".join(self.version.split(".")[:2])


def _candidates() -> list[Path]:
    out: list[Path] = []
    explicit = get_settings().blender_binary
    if explicit:
        return [Path(explicit)]  # an explicit choice is never second-guessed by a fallback
    for spec in load_specs():
        if spec.id.startswith("blender-") and spec.platform == current_platform():
            p = path_of(spec.id)
            if p:
                out.append(p)
    if current_platform() == "windows":
        root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
        for series in SUPPORTED_SERIES:
            out.append(root / f"Blender {series}" / "blender.exe")
    elif current_platform() == "macos":
        out.append(Path("/Applications/Blender.app/Contents/MacOS/Blender"))
    found = shutil.which("blender")
    if found:
        out.append(Path(found))
    return out


def parse_version(text: str) -> str:
    m = re.search(r"Blender\s+(\d+\.\d+(?:\.\d+)?)", text)
    return m.group(1) if m else ""


@lru_cache(maxsize=8)
def _probe(path: str) -> str:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=60,
                             encoding="utf-8", errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_version(out)


def find_blender() -> BlenderInfo:
    candidates = _candidates()
    for path in candidates:
        if not path.is_file():
            continue
        version = _probe(str(path))
        if not version:
            return BlenderInfo(path, "", False, f"{path} did not report a version (corrupt install?); {FIX}")
        series = ".".join(version.split(".")[:2])
        if series not in SUPPORTED_SERIES and os.environ.get("FORGE_BLENDER_ANY_VERSION") != "1":
            return BlenderInfo(path, version, False,
                               f"Blender {version} found at {path}, but the 3D pipeline is validated on "
                               f"{'/'.join(SUPPORTED_SERIES)} LTS only; {FIX} (or set FORGE_BLENDER_ANY_VERSION=1)")
        return BlenderInfo(path, version, True)
    where = str(candidates[0]) if get_settings().blender_binary else "the model store or standard locations"
    return BlenderInfo(None, "", False, f"Blender not found in {where}; {FIX}")
