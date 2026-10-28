"""Build the motion library: retarget the clips listed in config/motion_library.yaml onto our skeleton.

Usage:
    python scripts/build_motion_library.py            # build what is missing or out of date
    python scripts/build_motion_library.py --force    # rebuild everything
    python scripts/build_motion_library.py --list     # what the library contains

Runs Blender (headless, one process per pack) to import each installed CC0 pack and sample its actions; the
retargeting itself is the pure-Python ``forge_blender_runtime.retarget``. The index records a fingerprint of the
config, the packs (sha256) and the retargeting code, so changing any of them rebuilds the library instead of
leaving stale clips behind.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import anyio  # noqa: E402
import yaml  # noqa: E402

from core.config import get_settings  # noqa: E402
from services.motion.library import INDEX_SCHEMA, library_dir  # noqa: E402

BUILDER_SOURCES = ["forge_blender_runtime/retarget.py", "forge_blender_runtime/kinematics.py",
                   "forge_blender_runtime/ingest.py", "forge_blender_runtime/rig.py"]


def config_path() -> Path:
    return Path(get_settings().config_dir) / "motion_library.yaml"


def load_config() -> dict[str, Any]:
    """The library config, validated: YAML 1.1 reads an unquoted ``no`` / ``yes`` / ``on`` as a boolean, which
    once turned the tag "no" into False and crashed clip search; every id, action and tag must be text."""
    config = yaml.safe_load(config_path().read_text(encoding="utf-8"))
    for c in config["clips"]:
        bad = [v for v in (c["id"], c["action"], *c.get("tags", [])) if not isinstance(v, str)]
        if bad:
            raise ValueError(f"motion_library.yaml clip {c.get('id')!r}: {bad} must be quoted strings")
    return config


def builder_fingerprint() -> str:
    h = hashlib.sha256()
    for rel in BUILDER_SOURCES:
        h.update((_ROOT / rel).read_bytes())
    return h.hexdigest()[:16]


def installed_assets() -> dict[str, dict[str, Any]]:
    man = Path(get_settings().asset_library) / "manifest.json"
    if not man.is_file():
        return {}
    return {a["id"]: a for a in json.loads(man.read_text(encoding="utf-8")).get("assets", [])}


def plan(config: dict[str, Any], assets: dict[str, dict[str, Any]]) -> tuple[dict[str, dict], list[str]]:
    """Packs that can be built now (with their source file) and notes about those that cannot."""
    ready, notes = {}, []
    for name, pack in config["packs"].items():
        asset = assets.get(pack["asset"])
        if asset is None:
            notes.append(f"pack '{name}': asset {pack['asset']} is not installed (python scripts/fetch_assets.py)")
            continue
        src = Path(get_settings().asset_library) / asset["path"] / pack["file"]
        if not src.is_file():
            notes.append(f"pack '{name}': {src} is missing from the installed asset")
            continue
        ready[name] = {**pack, "source": str(src), "sha256": asset["sha256"], "license": asset["license"]}
    return ready, notes


def fingerprint(config: dict[str, Any], ready: dict[str, dict]) -> str:
    doc = {"config": config, "packs": {n: p["sha256"] for n, p in sorted(ready.items())},
           "builder": builder_fingerprint()}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:16]


def build(*, force: bool = False, out: Path | None = None) -> dict[str, Any]:
    from forge_servers.blender.runner import run_job

    config = load_config()
    ready, notes = plan(config, installed_assets())
    for n in notes:
        print(f"  skip    {n}")
    out = out or library_dir()
    index_path = out / "library.json"
    fp = fingerprint(config, ready)
    if not force and index_path.is_file():
        old = json.loads(index_path.read_text(encoding="utf-8"))
        if old.get("fingerprint") == fp:
            print(f"  ok      motion library up to date ({len(old['clips'])} clips)")
            return old
    clip_dir = out / "clips"
    clip_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, pack in ready.items():
        wanted = [c for c in config["clips"] if c["pack"] == name]
        job = {"kind": "ingest_motion", "rig": pack["rig"], "source": pack["source"], "out_dir": str(clip_dir),
               "clips": [{"id": c["id"], "action": c["action"], "loop": bool(c.get("loop")),
                          "travel": bool(c.get("travel"))} for c in wanted]}
        print(f"  build   {name}: {len(wanted)} clips from {Path(pack['source']).name}")
        result = anyio.run(run_job, job)
        by_id = {c["id"]: c for c in wanted}
        for s in result["clips"]:
            c = by_id[s["id"]]
            raw = (clip_dir / f"{s['id']}.json").read_bytes()
            clip = json.loads(raw)
            rows.append({"id": s["id"], "pack": name, "action": c["action"], "loop": bool(c.get("loop")),
                         "travel": bool(c.get("travel")), "tags": c.get("tags", []), "frames": clip["frames"],
                         "fps": clip["fps"], "duration": round(clip["frames"] / clip["fps"], 3),
                         "travel_speed": clip["travel_speed"], "sha256": hashlib.sha256(raw).hexdigest(),
                         "license": pack["license"], "source": {"asset": pack["asset"], "sha256": pack["sha256"]}})
    rows.sort(key=lambda r: r["id"])
    keep = {r["id"] for r in rows}
    for stale in clip_dir.glob("*.json"):
        if stale.stem not in keep:
            stale.unlink()
    index = {"schema": INDEX_SCHEMA, "fingerprint": fp, "builder": builder_fingerprint(), "clips": rows}
    index_path.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"  done    motion library: {len(rows)} clips -> {out}")
    return index


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        index_path = library_dir() / "library.json"
        if not index_path.is_file():
            print("motion library not built yet (python scripts/build_motion_library.py)")
            return 1
        for r in json.loads(index_path.read_text(encoding="utf-8"))["clips"]:
            kind = "travel" if r["travel"] else ("loop" if r["loop"] else "once")
            print(f"{r['id']:14} {kind:6} {r['duration']:6.2f}s  speed {r['travel_speed']:.2f}  {r['pack']}:{r['action']}")
        return 0
    from core.blender import find_blender

    if not find_blender().supported:
        print("  skip    motion library: Blender 5.2 is not installed (python scripts/fetch_models.py)")
        return 1
    build(force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
