"""AnimationForge MCP — capability router.

Resolves the best provider for a capability, invokes it, falls back down the
ranked list on failure, and writes an audit record (input hash, output hash,
latency, cost, status) for every provider call.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any

from core.errors import ProviderInvocationError
from core.logging import get_logger
from forge_gateway.registry import MCPRegistry

logger = get_logger(__name__)


def _hash(obj: Any) -> str:
    try:
        raw = json.dumps(obj, sort_keys=True, default=str)
    except (TypeError, ValueError):
        raw = repr(obj)
    return hashlib.sha256(raw.encode()).hexdigest()


async def _record(project_id: str | None, provider: str, capability: str, latency_ms: int,
                  ok: bool, in_hash: str, out_hash: str | None, error: str | None) -> None:
    """Best-effort audit write — never allowed to break a pipeline run."""
    try:
        from core.database import get_session_factory
        from core.models import ProviderMetric

        async with get_session_factory()() as session:
            session.add(ProviderMetric(
                project_id=project_id, provider=provider, capability=capability,
                latency_ms=latency_ms, success=ok, input_hash=in_hash, output_hash=out_hash,
                error=(error or "")[:500] or None, cost_cents=0.0,
            ))
            await session.commit()
    except Exception as exc:
        logger.debug("router.audit_failed", error=str(exc))


class MCPRouter:
    """Route capability invocations through the registry with fallback."""

    def __init__(self, registry: MCPRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> MCPRegistry:
        return self._registry

    async def invoke(
        self, capability: str, payload: dict[str, Any], *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Invoke *capability* on the best provider; on failure try the next-ranked one.

        The result always carries ``_provider`` naming the provider that served it.
        """
        providers = self._registry.resolve_all(capability)
        errors: list[str] = []
        in_hash = _hash(payload)

        for provider in providers:
            start = time.perf_counter()
            try:
                logger.info("router.invoking", capability=capability, provider=provider.name)
                result = await provider.invoke(capability, payload)
                ms = int((time.perf_counter() - start) * 1000)
                await _record(project_id, provider.name, capability, ms, True, in_hash,
                              _hash(result), None)
                return {**result, "_provider": provider.name}
            except Exception as exc:
                ms = int((time.perf_counter() - start) * 1000)
                errors.append(f"{provider.name}: {exc}")
                await _record(project_id, provider.name, capability, ms, False, in_hash, None, str(exc))
                logger.warning("router.provider_failed", capability=capability,
                               provider=provider.name, error=str(exc))

        raise ProviderInvocationError(
            f"All providers failed for capability '{capability}': {'; '.join(errors)}"[:600] if providers
            else f"No provider registered for capability '{capability}'",
            details={"errors": errors},
        )

    async def health_all(self) -> dict[str, Any]:
        """Health of every registered provider, checked concurrently."""
        infos = self._registry.list_providers()
        names = [info["name"] for info in infos]
        disabled = {info["name"] for info in infos if not info["enabled"]}

        async def one(name: str) -> tuple[str, dict[str, Any]]:
            if name in disabled:
                return name, {"status": "disabled"}
            provider = self._registry.get(name)
            if provider is None:
                return name, {"status": "unknown"}
            try:
                return name, await asyncio.wait_for(provider.health(), timeout=6)
            except Exception as exc:
                return name, {"status": "unhealthy", "error": str(exc) or type(exc).__name__}

        return dict(await asyncio.gather(*(one(n) for n in names)))
