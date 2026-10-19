"""AnimationForge MCP — Blender MCP provider adapter.

Primary 3D engine: characters, props, environments, lighting,
cameras, keyframes, rigging, rendering, and export.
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

BLENDER_CAPABILITIES = [
    "scene.create",
    "scene.inspect",
    "object.create",
    "mesh.edit",
    "material.apply",
    "light.configure",
    "camera.configure",
    "rig.create",
    "animation.keyframe",
    "render.frame",
    "render.sequence",
    "asset.export",
]


class BlenderMCPProvider(MCPProvider):
    """Adapter for an actively maintained Blender MCP server."""

    name = "blender"
    capabilities = BLENDER_CAPABILITIES
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT", engine="Blender GPL-2.0-or-later (external process); adapter UNVERIFIED stub")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().blender_mcp_url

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
                f"Blender MCP does not support '{capability}'"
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
                f"Blender MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
