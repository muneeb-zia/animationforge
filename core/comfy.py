"""Find the ComfyUI install and describe how to run it (Phase 3, architecture §6.3).

Search order: ``COMFYUI_DIR`` (explicit) -> the pinned portable build in the model store
(``scripts/fetch_models.py`` picks the build that matches the NVIDIA driver) -> none. ComfyUI is GPL-3.0 and is only
ever started as a separate process, exactly like Blender.

``COMFYUI_URL`` is a different mode (an engine somebody else runs, e.g. a GPU box on the LAN); it is handled by the
server, not here.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from core.config import get_settings
from core.modelstore import load_specs, models_root, path_of

FIX = "run: python scripts/fetch_models.py --only comfyui   (or set COMFYUI_DIR / COMFYUI_URL)"
_VERSION = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
# Folder names ComfyUI looks for, mapped to the sub-folders of our model store (``models/comfy-models``).
MODEL_FOLDERS = {"checkpoints": "checkpoints/", "controlnet": "controlnet/", "unet": "unet/", "clip": "clip/",
                 "vae": "vae/", "loras": "loras/", "upscale_models": "upscale_models/"}


@dataclass(frozen=True)
class ComfyInstall:
    root: Path        # the folder holding main.py
    python: Path      # interpreter that has PyTorch (the portable build's python_embeded)
    version: str
    source: str       # "COMFYUI_DIR" or the model id it came from

    @property
    def main(self) -> Path:
        return self.root / "main.py"


def read_version(root: Path) -> str:
    f = root / "comfyui_version.py"
    if f.is_file():
        m = _VERSION.search(f.read_text(encoding="utf-8", errors="replace"))
        if m:
            return m.group(1)
    return "unknown"


def _from_dir(directory: Path, source: str) -> ComfyInstall | None:
    for root in (directory, directory / "ComfyUI"):
        if (root / "main.py").is_file():
            embedded = root.parent / "python_embeded" / ("python.exe" if sys.platform == "win32" else "python")
            python = embedded if embedded.is_file() else Path(sys.executable)
            return ComfyInstall(root=root, python=python, version=read_version(root), source=source)
    return None


def find_comfyui() -> ComfyInstall | None:
    explicit = get_settings().comfyui_dir
    if explicit:
        return _from_dir(Path(explicit), "COMFYUI_DIR")  # an explicit choice is never second-guessed
    for spec in load_specs():
        if spec.group == "comfyui" and (exe := path_of(spec.id)) is not None:
            found = _from_dir(exe.parent.parent, spec.id)  # .../ComfyUI_windows_portable/python_embeded/python.exe
            if found:
                return found
    return None


def write_extra_model_paths(target: Path) -> Path:
    """Tell ComfyUI to look for weights in OUR model store, so upgrading ComfyUI never touches (or loses) them."""
    base = (models_root() / "comfy-models").as_posix()
    doc = {"animationforge": {"base_path": base, **MODEL_FOLDERS}}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(doc, sort_keys=True), encoding="utf-8")
    return target
