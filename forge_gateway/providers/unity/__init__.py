"""AnimationForge MCP — Unity MCP provider adapter (optional).

High-fidelity interactive scenes, cinematic tooling,
C# behaviors, and screenshots.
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

UNITY_CAPABILITIES = [
    "scene.build",
    "prefab.create",
    "material.edit",
    "runtime.test",
    "screenshot.capture",
]


class UnityMCPProvider(MCPProvider):
    """Adapter for an open-source Unity MCP server/CLI/plugin.

    Optional in the MVP — Unity is heavier and less fully free
    for commercial deployment than Godot/Blender.
    """

    name = "unity"
    capabilities = UNITY_CAPABILITIES
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PROPRIETARY, spdx="LicenseRef-Unity-Terms", engine="Unity is proprietary with revenue thresholds; kept as a disabled stub")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().unity_mcp_url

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
                f"Unity MCP does not support '{capability}'"
            )
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                resp = await client.post(
                    f"{self._base_url}/invoke",
                    json={"capability": capability, "payload": payload},
                )
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            raise ProviderInvocationError(
                f"Unity MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
