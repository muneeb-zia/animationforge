"""Model store — where downloaded weights and engine binaries live, and what we expect them to be.

``config/models.yaml`` lists every artifact with a pinned sha256 and a licence; ``scripts/fetch_models.py``
downloads them into ``MODELS_DIR`` and ``path_of`` lets servers find them. Servers never download
anything themselves: a missing artifact is an ``ENGINE_UNAVAILABLE`` error with the fix in the message,
not a surprise network call from inside a render job.
"""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from core.config import get_settings
from forge_gateway.licensing import LicenseInfo

PENDING = "PENDING-FIRST-FETCH"


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    purpose: str
    url: str
    sha256: str
    sha256_source: Literal["release-digest", "first-fetch"]
    size_bytes: int
    dest: str
    license: LicenseInfo
    platform: Literal["windows", "linux", "macos"] | None = None
    archive: Literal["zip", "tar.xz"] | None = None
    executable: str | None = None  # path inside the extracted archive
    max_extracted_bytes: int | None = None  # zip-bomb guard override for big engines (Blender)


def current_platform() -> str:
    return {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "linux")


def models_root() -> Path:
    return Path(get_settings().models_dir)


def _manifest_path() -> Path:
    return Path(get_settings().config_dir) / "models.yaml"


def lock_path() -> Path:
    return Path(get_settings().config_dir) / "models.lock.json"


def load_specs() -> list[ModelSpec]:
    raw = yaml.safe_load(_manifest_path().read_text(encoding="utf-8")) or {}
    specs = [ModelSpec.model_validate(m) for m in raw.get("models", [])]
    lock = json.loads(lock_path().read_text(encoding="utf-8")) if lock_path().exists() else {}
    for s in specs:  # first-fetch hashes live in the lock file, not in the hand-edited YAML
        if s.sha256 == PENDING and s.id in lock:
            s.sha256 = lock[s.id]
    return specs


def get_spec(model_id: str) -> ModelSpec:
    for s in load_specs():
        if s.id == model_id:
            return s
    raise KeyError(f"unknown model id '{model_id}' (see config/models.yaml)")


def path_of(model_id: str) -> Path | None:
    """Filesystem path of an installed artifact (the executable for archives), or ``None`` if absent."""
    spec = get_spec(model_id)
    target = models_root() / spec.dest
    if spec.archive:
        target = target / (spec.executable or "")
    return target if target.exists() else None


def find_rhubarb() -> Path | None:
    """Explicit RHUBARB_BINARY wins, else the build for this platform from the model store."""
    explicit = get_settings().rhubarb_binary
    if explicit and Path(explicit).exists():
        return Path(explicit)
    for s in load_specs():
        if s.id.startswith("rhubarb-") and s.platform == current_platform():
            return path_of(s.id)
    return None
