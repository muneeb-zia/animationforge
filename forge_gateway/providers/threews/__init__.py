"""AnimationForge MCP — three.ws 3D Studio MCP provider adapter (optional).

Rapid text/image-to-GLB generation, auto-rigging, and avatar creation.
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

THREEWS_CAPABILITIES = [
    "asset.text_to_3d",
    "asset.image_to_3d",
    "character.auto_rig",
]


class ThreeWSMCPProvider(MCPProvider):
    """Adapter for three.ws 3D Studio MCP.

    Free tier supports text/image-to-3D and rigged avatar generation.
    Output quality and licensing must be validated before production use.
    """

    name = "threews"
    capabilities = THREEWS_CAPABILITIES
    cost_tier = "free_remote"
    license = LicenseInfo(license_class=LicenseClass.FREEMIUM_SAAS, spdx="LicenseRef-three.ws-SaaS", engine="hosted freemium service; never enabled")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().threews_mcp_url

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
                f"three.ws MCP does not support '{capability}'"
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
                f"three.ws MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
