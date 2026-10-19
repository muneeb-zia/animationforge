"""AnimationForge MCP — PINOC MCP provider adapter (optional).

Motion and character acceleration: text-to-motion, video-to-mocap,
preset motions, and rigged character generation.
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

PINOC_CAPABILITIES = [
    "motion.text_to_motion",
    "motion.video_to_mocap",
    "character.rigged_generate",
    "motion.preset_search",
]


class PINOCMCPProvider(MCPProvider):
    """Adapter for PINOC MCP.

    Optional provider — availability, quotas, and free-tier limits
    may change.
    """

    name = "pinoc"
    capabilities = PINOC_CAPABILITIES
    cost_tier = "free_remote"
    license = LicenseInfo(license_class=LicenseClass.FREEMIUM_SAAS, spdx="LicenseRef-PINOC-SaaS", engine="hosted freemium service; never enabled")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().pinoc_mcp_url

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
                f"PINOC MCP does not support '{capability}'"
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
                f"PINOC MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
