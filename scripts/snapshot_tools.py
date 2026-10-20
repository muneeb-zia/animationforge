"""Record or verify each MCP server's `tools/list` under docs/provider_snapshots/ (drift detection).

Usage:
    python scripts/snapshot_tools.py --update              # (re)write snapshots for every manifest server
    python scripts/snapshot_tools.py --check               # exit 1 if a live server differs from its snapshot
    python scripts/snapshot_tools.py --only forge-audio    # limit to one server

A tool's name, description or argument schema is a *contract* with every caller. For our own servers a
change should be deliberate (update the snapshot in the same commit); for third-party servers (blender-mcp,
godot-mcp, ... in later phases) it is how an upstream release that renames an argument gets noticed before
it breaks a render. Architecture §16 step 3 / §17 'Contract' tests.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

SNAPSHOT_DIR = _ROOT / "docs" / "provider_snapshots"


def snapshot_path(server: str) -> Path:
    return SNAPSHOT_DIR / f"{server}.json"


async def live_snapshots(only: str | None = None) -> dict[str, dict]:
    from forge_gateway.manifest import load_manifests
    from forge_gateway.mcp_provider import ManifestProvider

    out: dict[str, dict] = {}
    for manifest in load_manifests():
        if only and manifest.name != only:
            continue
        provider = ManifestProvider(manifest)
        try:
            out[manifest.name] = await provider.snapshot()
        finally:
            await provider.aclose()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--update", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args(argv)

    from core.logging import configure_logging

    configure_logging("ERROR", "console")
    snaps = asyncio.run(live_snapshots(args.only))
    if args.update:
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        for name, snap in snaps.items():
            snapshot_path(name).write_text(json.dumps(snap, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"wrote {snapshot_path(name).relative_to(_ROOT)}  ({len(snap['tools'])} tools)")
        return 0
    bad = 0
    for name, snap in snaps.items():
        path = snapshot_path(name)
        if not path.exists():
            print(f"MISSING  {name}: no snapshot (run --update)")
            bad += 1
        elif json.loads(path.read_text(encoding="utf-8")) != json.loads(json.dumps(snap, sort_keys=True)):
            print(f"DRIFT    {name}: tools/list differs from {path.name}")
            bad += 1
        else:
            print(f"ok       {name}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
