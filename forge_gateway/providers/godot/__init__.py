"""AnimationForge MCP — Godot MCP provider adapter.

Lightweight scene simulation: camera blocking, layout validation,
interactive previews, and physics checks.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.config import get_settings
from core.errors import ProviderInvocationError
from core.logging import get_logger
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import LicenseClass, LicenseInfo

logger = get_logger(__name__)

GODOT_CAPABILITIES = [
    "scene.simulate",
    "camera.path_test",
    "physics.validate",
    "interactive.preview",
]


class GodotMCPProvider(MCPProvider):
    """Adapter for an open-source Godot MCP server."""

    name = "godot"
    capabilities = GODOT_CAPABILITIES
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT", engine="Godot MIT (external process); adapter UNVERIFIED stub")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().godot_mcp_url

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self._base_url}/health")
                resp.raise_for_status()
                return {"status": "healthy", **resp.json()}
        except Exception as exc:
            return {"status": "unhealthy", "error": str(exc)}

    async def invoke(
        self, capability: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        if not self.supports(capability):
            raise ProviderInvocationError(
                f"Godot MCP does not support '{capability}'"
            )
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    f"{self._base_url}/invoke",
                    json={"capability": capability, "payload": payload},
                )
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            raise ProviderInvocationError(
                f"Godot MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
