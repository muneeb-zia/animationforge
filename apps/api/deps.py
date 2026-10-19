"""AnimationForge API — shared dependencies for FastAPI routers."""

from __future__ import annotations

from forge_gateway.registry import MCPRegistry
from forge_gateway.router import MCPRouter

# ── Singleton instances (initialized once at app startup) ──

_registry: MCPRegistry | None = None
_router: MCPRouter | None = None


def init_mcp(registry: MCPRegistry) -> None:
    """Wire the MCP registry and router singletons (called from main.py)."""
    global _registry, _router
    _registry = registry
    _router = MCPRouter(registry)


def get_registry() -> MCPRegistry:
    """FastAPI dependency — return the MCP registry."""
    assert _registry is not None, "MCPRegistry not initialized — call init_mcp()"
    return _registry


def get_router() -> MCPRouter:
    """FastAPI dependency — return the MCP router."""
    assert _router is not None, "MCPRouter not initialized — call init_mcp()"
    return _router
