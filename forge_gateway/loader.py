"""Build the provider registry: in-process fallbacks + MCP servers from ``config/mcp_servers``."""

from __future__ import annotations

from core.config import get_settings
from core.logging import get_logger
from forge_gateway.manifest import load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_gateway.providers.legacy_inprocess import register_external_stubs, register_legacy
from forge_gateway.registry import MCPRegistry

logger = get_logger(__name__)


def register_mcp_servers(registry: MCPRegistry) -> list[ManifestProvider]:
    """Register one ``ManifestProvider`` per enabled manifest. Servers are *not* started here: they spawn
    lazily on first use, so building the registry (tests, CLI tools, ``verify_providers``) stays instant."""
    if not get_settings().forge_servers_enabled:
        logger.info("loader.servers_disabled", reason="FORGE_SERVERS_ENABLED=false; MVP providers only")
        return []
    providers = []
    for manifest in load_manifests():  # a malformed manifest raises here: fail at startup, not mid-render
        if not manifest.enabled:
            continue
        provider = ManifestProvider(manifest)
        registry.register(provider, score=manifest.scores.to_provider_score())
        providers.append(provider)
    return providers


def build_registry() -> MCPRegistry:
    registry = MCPRegistry()
    register_legacy(registry)
    register_mcp_servers(registry)
    register_external_stubs(registry)
    return registry
