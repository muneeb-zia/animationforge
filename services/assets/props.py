"""The toy prop library: every installed KayKit model by name, with its real size.

An episode's set names props ("bed_double_A", "couch"); forge-blender maps the names to files through this index, so a
request can never point at an arbitrary path. The sizes come from each glTF's own accessor bounds, read with no Blender.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

PACKS = ("furniture", "restaurant", "city")  # an unprefixed name resolves in this order (several packs have "chair_A")
INDEX = "props/index.json"


def _bounds(gltf: Path) -> tuple[list[float], list[float]] | None:
    doc = json.loads(gltf.read_text(encoding="utf-8"))
    accessors = doc.get("accessors", [])
    lo, hi = [1e9, 1e9, 1e9], [-1e9, -1e9, -1e9]
    found = False

    def visit(i: int, offset: tuple[float, float, float], scale: tuple[float, float, float]) -> None:
        nonlocal found
        node = doc["nodes"][i]
        t, s = node.get("translation", [0, 0, 0]), node.get("scale", [1, 1, 1])
        off = tuple(o + a * b for o, a, b in zip(offset, t, scale, strict=True))
        sc = tuple(a * b for a, b in zip(scale, s, strict=True))
        if "mesh" in node:
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                acc = accessors[prim["attributes"]["POSITION"]]
                if "min" in acc and "max" in acc:
                    found = True
                    for k in range(3):
                        lo[k] = min(lo[k], off[k] + acc["min"][k] * sc[k])
                        hi[k] = max(hi[k], off[k] + acc["max"][k] * sc[k])
        for child in node.get("children", []):
            visit(child, off, sc)

    scenes = doc.get("scenes") or [{"nodes": list(range(len(doc.get("nodes", []))))}]
    for root in scenes[doc.get("scene", 0)].get("nodes", []):
        visit(root, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    return (lo, hi) if found else None


def _short_copy(library: Path, pack: str) -> Path:
    """The pack's glTF folder at a short path. An archive unpacks several folders deep, and with a project path of any
    length the longest model names pass Windows' 260-character limit, where Blender says only "Please select a file"."""
    short = Path(library) / "props" / pack
    if not short.is_dir():
        short.mkdir(parents=True)
        for source in (Path(library) / "props" / f"kaykit-{pack}").rglob("Assets/gltf/*"):
            if source.is_file():
                shutil.copyfile(source, short / source.name)
    return short


def build_index(library: Path) -> dict[str, Any]:
    """Scan the installed packs and write ``props/index.json``. Sizes are (width, depth, height) in metres, Z up."""
    out: dict[str, Any] = {}
    for pack in PACKS:
        if not (Path(library) / "props" / f"kaykit-{pack}").is_dir():
            continue
        root = _short_copy(library, pack)
        for gltf in sorted(root.glob("*.gltf")):
            b = _bounds(gltf)
            if b is None:
                continue
            lo, hi = b
            # glTF is Y up, Blender Z up: width X, depth Z, height Y
            size = [round(hi[0] - lo[0], 3), round(hi[2] - lo[2], 3), round(hi[1] - lo[1], 3)]
            doc = {"gltf": gltf.relative_to(library).as_posix(), "size": size, "pack": pack,
                   "asset": f"kaykit-{pack}-bits"}
            out[f"{pack}/{gltf.stem}"] = doc
            out.setdefault(gltf.stem, doc)
    path = Path(library) / INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    return out


def load_index(library: Path) -> dict[str, Any]:
    path = Path(library) / INDEX
    if not path.is_file():
        return build_index(library) if (Path(library) / "props").is_dir() else {}
    return json.loads(path.read_text(encoding="utf-8"))


__all__ = ["build_index", "load_index"]
