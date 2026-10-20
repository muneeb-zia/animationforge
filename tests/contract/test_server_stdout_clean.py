"""stdout of an MCP stdio server is the protocol channel: before it speaks, it must print nothing at all.

A library that writes a banner or warning to stdout during import would corrupt the JSON-RPC stream. The SDK
protects tool *calls*; start-up is our responsibility, so this guards every shipped server.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("module", ["forge_servers.audio", "forge_servers.assembly"])
def test_server_prints_nothing_to_stdout_before_it_is_spoken_to(module, tmp_path):
    proc = subprocess.run(  # stdin closes immediately, so the server initialises, finds EOF and exits
        [sys.executable, "-m", module], cwd=ROOT, input=b"", capture_output=True, timeout=60,
        env={**__import__("os").environ, "FORGE_ALLOWED_PATHS": str(tmp_path), "PYTHONWARNINGS": "default"})
    assert proc.stdout == b"", f"{module} wrote to stdout at startup: {proc.stdout[:200]!r}"
