"""Turn real scanned trees into light images for a forest (Poly Haven, CC0).

    python scripts/bake_foliage.py

A scanned tree is hundreds of megabytes: a forest of them cannot fit on a 4 GB card, but a photograph of one can. This downloads each
model once, checks it against the publisher's checksum, and photographs it on a transparent background. Each scan file holds a row of variations of the plant, so the photograph is cut into
one image per plant, ``assets_library/foliage/<name>_v<k>.png``, with its real size in ``<name>.json``. The forest then uses those
images on crossed planes, a few triangles a tree. The models are only needed for this step and can be deleted afterwards.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets_library" / "foliage_src"
OUT = ROOT / "assets_library" / "foliage"
MODELS = ("fir_tree_01", "tree_small_02", "shrub_03", "fern_02")
AGENT = "AnimationForge/1.0"


def _get(url: str) -> bytes:
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=300).read()


def _fetch(url: str, dest: Path, md5: str) -> None:
    if dest.is_file() and hashlib.md5(dest.read_bytes()).hexdigest() == md5:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = _get(url)
    if hashlib.md5(data).hexdigest() != md5:
        raise SystemExit(f"checksum mismatch: {url}")
    dest.write_bytes(data)


def download(name: str) -> Path:
    info = json.loads(_get(f"https://api.polyhaven.com/files/{name}"))["gltf"]["1k"]["gltf"]
    folder = SRC / name
    main = folder / f"{name}.gltf"
    _fetch(info["url"], main, info["md5"])
    for rel, item in info["include"].items():
        target = (folder / rel).resolve()
        if not str(target).startswith(str(folder.resolve())):
            raise SystemExit(f"unsafe path in the file list: {rel}")
        _fetch(item["url"], target, item["md5"])
    print(f"have {name}", flush=True)
    return main


def cut_sheet(name: str) -> int:
    """One image per plant from the photograph of the row, each standing on the point its stem meets the ground."""
    import numpy as np
    from PIL import Image

    sheet_path = OUT / f"{name}_sheet.png"
    sheet = Image.open(sheet_path).convert("RGBA")
    meta = json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
    alpha = np.asarray(sheet.getchannel("A")) > 50
    metres = meta["span"] / sheet.width
    used = alpha.sum(axis=0) > 0
    groups, start = [], None
    for x, on in enumerate(list(used) + [False]):
        if on and start is None:
            start = x
        elif not on and start is not None:
            if groups and start - groups[-1][1] < 14:  # a stray twig is part of the plant next to it
                groups[-1] = (groups[-1][0], x)
            else:
                groups.append((start, x))
            start = None
    plants = []
    for k, (x0, x1) in enumerate(g for g in groups if g[1] - g[0] > 30):
        rows = np.where(alpha[:, x0:x1].sum(axis=1) > 0)[0]
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        foot = alpha[y1 - max(4, (y1 - y0) // 40):y1, x0:x1].sum(axis=0)
        pivot = float((foot * np.arange(x1 - x0)).sum() / max(1, foot.sum())) / (x1 - x0)
        sheet.crop((x0, y0, x1, y1)).save(OUT / f"{name}_v{k}.png", optimize=True)
        plants.append({"file": f"{name}_v{k}.png", "wide": round((x1 - x0) * metres, 3), "tall": round((y1 - y0) * metres, 3), "pivot": round(pivot, 4)})
    meta["plants"] = plants
    (OUT / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
    sheet_path.unlink()
    print(f"{name}: {[(q['wide'], q['tall']) for q in plants]}", flush=True)
    return len(plants)


def main() -> None:
    from core.blender import find_blender

    blender = find_blender()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in MODELS:
        model = download(name)
        result = subprocess.run([str(blender.path), "--background", "--factory-startup", "--python", str(ROOT / "forge_blender_runtime" / "foliage_bake.py"), "--",
                                 str(model), str(OUT), name], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        lines = [ln for ln in result.stdout.splitlines() if ln.startswith("[bake]") or "Error" in ln or "Traceback" in ln]
        print("\n".join(lines[-6:]), flush=True)
        if result.returncode:
            raise SystemExit(f"baking {name} failed")
        cut_sheet(name)


if __name__ == "__main__":
    main()
