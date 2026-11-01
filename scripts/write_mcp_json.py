"""Write .mcp.json so a Claude Code session can call the forge-* MCP servers directly (director mode, MVP 2).

    python scripts/write_mcp_json.py [--profile kit|toy]

Each server gets exactly the environment the gateway would give it (``mcp_provider.server_environment``: the
allow-listed settings, its path sandbox, the resolved skeleton profile) and nothing else: no API keys. The file holds
absolute paths of this machine, so it is git-ignored; re-run after moving the project. Claude Code asks once before
it starts project MCP servers.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVERS = ("forge-blender", "forge-motion", "forge-previs", "forge-audio", "forge-assembly")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=("kit", "toy"), default="kit")
    a = ap.parse_args()
    os.environ["FORGE_SKELETON"] = a.profile  # before rig is imported: the servers animate this skeleton
    sys.path.insert(0, str(ROOT))
    from core.sandbox import PathSandbox
    from forge_gateway.manifest import default_variables, load_manifests
    from forge_gateway.mcp_provider import server_environment

    manifests = {m.name: m for m in load_manifests(variables=default_variables())}
    servers = {}
    for name in SERVERS:
        m = manifests[name]
        env = server_environment(m, PathSandbox(m.sandbox.allowed_paths))
        servers[name] = {"command": m.command[0], "args": list(m.command[1:]), "env": env, "cwd": str(ROOT)}
    out = ROOT / ".mcp.json"
    out.write_text(json.dumps({"mcpServers": servers}, indent=2), encoding="utf-8")
    print(f"wrote {out} ({len(servers)} servers, skeleton {a.profile})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
