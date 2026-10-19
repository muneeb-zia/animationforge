"""AnimationForge MCP — ComfyUI MCP provider adapter.

Visual generation and enhancement: concept art, textures,
backgrounds, inpainting, upscaling, and short video clips.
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

COMFYUI_CAPABILITIES = [
    "image.generate",
    "image.edit",
    "image.upscale",
    "image.background_remove",
    "texture.generate",
    "concept.generate",
    "video.short_clip",
]


class ComfyUIMCPProvider(MCPProvider):
    """Adapter for a local ComfyUI MCP server.

    MVP rule: only local workflows — no Comfy Cloud or paid partner models.
    """

    name = "comfyui"
    capabilities = COMFYUI_CAPABILITIES
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT", engine="ComfyUI GPL-3.0 (external process); model weights are licensed separately; adapter UNVERIFIED stub")

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or get_settings().comfyui_mcp_url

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
                f"ComfyUI MCP does not support '{capability}'"
            )
        try:
            async with httpx.AsyncClient(timeout=300) as client:
                resp = await client.post(
                    f"{self._base_url}/invoke",
                    json={"capability": capability, "payload": payload},
                )
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            raise ProviderInvocationError(
                f"ComfyUI MCP invocation failed: {exc}",
                details={"capability": capability},
            ) from exc
