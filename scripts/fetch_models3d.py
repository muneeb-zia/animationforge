"""Install the real 3D vehicles listed in config/models3d.json into ``assets_library/models3d``, each checked by sha256.

Usage: python scripts/fetch_models3d.py [slug ...] [--list]

The Creative Commons models come from the Allen Institute's Objaverse set (no account needed); NASA's come from its own
repository. Every folder gets ``model.glb``, ``model.json`` (scale, wheels, materials) and ``license.txt`` with the credit
that a film showing it must carry.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "config" / "models3d.json"
FREE = ("CC0", "CC-BY-4.0", "NASA")


def load(path: Path = MANIFEST) -> list[dict[str, Any]]:
    models = json.loads(path.read_text(encoding="utf-8"))["models"]
    for m in models:
        if not str(m["license"]).startswith(FREE):
            raise ValueError(f"{m['slug']}: {m['license']} is not a licence this project may use")
        if not m.get("credit"):
            raise ValueError(f"{m['slug']}: no credit line")
    return models


def install(entry: dict[str, Any], library: Path, http: httpx.Client | None = None) -> bool:
    """True when something was downloaded. The settings and the credit are always written again from the manifest."""
    folder = library / "models3d" / entry["slug"]
    glb = folder / "model.glb"
    fresh = False
    if not (glb.is_file() and hashlib.sha256(glb.read_bytes()).hexdigest() == entry["sha256"]):
        client = http or httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": "AnimationForge/1.0"})
        reply = client.get(entry["url"])
        reply.raise_for_status()
        found = hashlib.sha256(reply.content).hexdigest()
        if found != entry["sha256"]:
            raise ValueError(f"{entry['slug']}: the file at the source is not the one that was checked ({found[:12]})")
        folder.mkdir(parents=True, exist_ok=True)
        glb.write_bytes(reply.content)
        fresh = True
    (folder / "model.json").write_text(json.dumps(entry["model"], indent=1), encoding="utf-8")
    (folder / "license.txt").write_text(f"{entry['title']}\n{entry['license']}\n{entry['credit']}\n", encoding="utf-8")
    return fresh


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slugs", nargs="*")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    models = load()
    for m in models:
        if a.list:
            print(f"{m['slug']:20s} {m['size'] / 1e6:6.1f} MB  {m['license']}  {m['author']}")
        elif not a.slugs or m["slug"] in a.slugs:
            print(f"{m['slug']:20s} {'installed' if install(m, ROOT / 'assets_library') else 'already there'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
