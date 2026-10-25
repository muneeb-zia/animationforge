"""Print one row per registered provider: enabled? reachable? licence class? version?

Usage:
    python scripts/verify_providers.py            # human-readable table
    python scripts/verify_providers.py --json     # machine-readable
    python scripts/verify_providers.py --strict   # exit 1 if any *enabled* provider is unreachable

This is the quick answer to "what is actually wired up on this machine, and is it licence-clean?".
It reads the live registry (the same one the API builds) and health-checks every enabled provider; it never
calls a capability, so it is safe to run any time. Once YAML server manifests exist (config/mcp_servers),
they are listed through the same registry.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

COLUMNS = [("name", "PROVIDER"), ("enabled", "ENABLED"), ("status", "HEALTH"), ("min_tier", "TIER"),
           ("license_class", "LICENSE"), ("spdx", "SPDX"), ("version", "VERSION"), ("note", "NOTE")]


def _governing_class(lic: dict[str, Any]) -> str:
    """The licence class that governs the provider: the stricter of its code and its weights (e.g. open-rail)."""
    from forge_gateway.licensing import LicenseInfo

    try:
        return LicenseInfo.model_validate(lic).effective_class.value
    except ValueError:
        return str(lic.get("class", "unknown"))


async def collect() -> list[dict[str, Any]]:
    """Build the registry exactly as the API does and gather one dict per provider."""
    from apps.api.main import build_registry
    from forge_gateway.router import MCPRouter

    registry = build_registry()
    try:
        health = await MCPRouter(registry).health_all()  # starts each enabled MCP server to ask it
    finally:
        await registry.aclose()                          # ...and stops them again: this is a read-only check
    rows: list[dict[str, Any]] = []
    for info in registry.list_providers():
        h = health.get(info["name"], {})
        status = h.get("status", "unknown")
        lic = info["license"]
        note = info.get("disabled_reason") or info.get("unavailable_reason") or h.get("detail") or h.get("error") or ""
        rows.append({
            "name": info["name"], "enabled": info["enabled"], "status": status,
            "reachable": status in ("healthy", "degraded"),
            "min_tier": info["min_tier"], "tier_ok": info["tier_ok"],
            "license_class": _governing_class(lic), "spdx": lic.get("spdx", ""),
            "engine": lic.get("engine", ""), "version": info["version"], "capabilities": len(info["capabilities"]),
            "note": str(note),
        })
    return rows


def render_table(rows: list[dict[str, Any]]) -> str:
    cells = [[str(r[k]) if k != "enabled" else ("yes" if r[k] else "no") for k, _ in COLUMNS] for r in rows]
    widths = [max(len(h), *(len(c[i]) for c in cells)) for i, (_, h) in enumerate(COLUMNS)]
    widths[-1] = min(widths[-1], 70)  # keep long notes from wrapping the whole table

    def line(vals: list[str]) -> str:
        return "  ".join(v[:w].ljust(w) for v, w in zip(vals, widths, strict=True)).rstrip()

    out = [line([h for _, h in COLUMNS]), line(["-" * w for w in widths])]
    out += [line(c) for c in cells]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    ap.add_argument("--strict", action="store_true", help="exit 1 if an enabled provider is unreachable")
    args = ap.parse_args(argv)

    from core.logging import configure_logging

    configure_logging("ERROR", "console")  # keep registry chatter out of the table
    rows = asyncio.run(collect())
    print(json.dumps(rows, indent=2) if args.json else render_table(rows))
    if args.strict and any(r["enabled"] and not r["reachable"] for r in rows):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
