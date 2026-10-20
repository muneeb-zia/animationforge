"""Server bootstrap: logging to stderr, sandbox from the environment, the standard result envelope."""

from __future__ import annotations

import logging
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from core.config import get_settings
from core.errors import SandboxViolationError
from core.sandbox import PathSandbox

# The gateway tells each server which directories it may touch (manifest sandbox.allowed_paths).
ENV_ALLOWED = "FORGE_ALLOWED_PATHS"


def make_server(name: str, version: str, instructions: str) -> MCPServer:
    """Create the MCP server. stdout belongs to the protocol, so all logging goes to stderr."""
    logging.basicConfig(stream=sys.stderr, level=os.environ.get("FORGE_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(name)s %(levelname)s %(message)s", force=True)
    return MCPServer(name, version=version, instructions=instructions)


@lru_cache(maxsize=4)
def _sandbox(env_value: str) -> PathSandbox:
    if env_value:
        return PathSandbox.from_env_string(env_value)
    return PathSandbox([get_settings().data_path])  # standalone use: only the project data directory


def sandbox() -> PathSandbox:
    return _sandbox(os.environ.get(ENV_ALLOWED, ""))


def safe_path(value: str, *, must_exist: bool = False, argument: str = "path") -> Path:
    """Validate a path argument against the sandbox (server-side half of the defence in depth)."""
    try:
        p = sandbox().check(value)
    except SandboxViolationError as exc:
        raise SandboxViolationError(f"argument '{argument}': {exc}", details={"argument": argument}) from exc
    if must_exist and not p.is_file():
        raise FileNotFoundError(2, "no such file", str(p))
    return p


def envelope(outputs: dict[str, str], provider_version: str, metrics: dict[str, Any] | None = None,
             **legacy: Any) -> dict[str, Any]:
    """Standard tool result (architecture §10): ``outputs`` (artifacts), ``metrics``, ``provider_version``.

    ``legacy`` keys are repeated at the top level because the MVP in-process providers returned them
    flat (``path``, ``duration``, ``engine``); keeping the same shape is what makes a forge-* server a
    drop-in for its in-process fallback.
    """
    return {**legacy, "outputs": outputs, "metrics": metrics or {}, "provider_version": provider_version}
