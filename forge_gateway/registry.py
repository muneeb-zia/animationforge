"""AnimationForge MCP — provider registry with scored capability routing.

Implements the provider selection policy from section 5 of the build spec:

    score = quality_weight * quality_score
          + speed_weight   * speed_score
          + cost_weight    * cost_score
          + reliability_weight * reliability_score
          + license_weight * license_score
          + consistency_weight * consistency_score

Providers are never hard-coded as "best"; routing is dynamic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.errors import ProviderNotFoundError
from core.logging import get_logger
from forge_gateway.client import MCPProvider

logger = get_logger(__name__)


@dataclass
class ProviderScore:
    """Scoring weights and raw scores used to rank a provider."""

    quality: float = 0.5
    speed: float = 0.5
    cost: float = 1.0       # higher is better (free = 1.0)
    reliability: float = 0.5
    license: float = 1.0    # open-source = 1.0
    consistency: float = 0.5

    # Weights (defaults favour free, reliable providers)
    quality_weight: float = 0.20
    speed_weight: float = 0.15
    cost_weight: float = 0.25
    reliability_weight: float = 0.20
    license_weight: float = 0.10
    consistency_weight: float = 0.10

    @property
    def total(self) -> float:
        return (
            self.quality_weight * self.quality
            + self.speed_weight * self.speed
            + self.cost_weight * self.cost
            + self.reliability_weight * self.reliability
            + self.license_weight * self.license
            + self.consistency_weight * self.consistency
        )


@dataclass
class RegisteredProvider:
    """A provider entry in the registry."""

    provider: MCPProvider
    score: ProviderScore = field(default_factory=ProviderScore)
    enabled: bool = True


class MCPRegistry:
    """Central registry of MCP providers with capability-based routing.

    Usage::

        registry = MCPRegistry()
        registry.register(blender_provider, score=ProviderScore(quality=0.9))
        best = registry.resolve("scene.create")
    """

    def __init__(self) -> None:
        self._providers: dict[str, RegisteredProvider] = {}

    # ── Registration ──────────────────────────────────

    def register(
        self,
        provider: MCPProvider,
        *,
        score: ProviderScore | None = None,
        enabled: bool = True,
    ) -> None:
        """Add *provider* to the registry."""
        entry = RegisteredProvider(
            provider=provider,
            score=score or ProviderScore(),
            enabled=enabled,
        )
        self._providers[provider.name] = entry
        logger.info(
            "registry.provider_registered",
            provider=provider.name,
            capabilities=provider.capabilities,
            cost_tier=provider.cost_tier,
            score=entry.score.total,
        )

    def unregister(self, name: str) -> None:
        """Remove provider *name* from the registry."""
        self._providers.pop(name, None)
        logger.info("registry.provider_unregistered", provider=name)

    # ── Resolution ────────────────────────────────────

    def resolve(self, capability: str) -> MCPProvider:
        """Return the highest-scored *enabled* provider for *capability*.

        Raises ``ProviderNotFoundError`` if no provider supports it.
        """
        candidates = self._candidates(capability)
        if not candidates:
            raise ProviderNotFoundError(
                f"No provider registered for capability '{capability}'"
            )
        best = max(candidates, key=lambda e: e.score.total)
        logger.debug(
            "registry.resolved",
            capability=capability,
            provider=best.provider.name,
            score=best.score.total,
        )
        return best.provider

    def resolve_all(self, capability: str) -> list[MCPProvider]:
        """Return **all** enabled providers for *capability*, ranked by score."""
        candidates = self._candidates(capability)
        candidates.sort(key=lambda e: e.score.total, reverse=True)
        return [e.provider for e in candidates]

    # ── Introspection ─────────────────────────────────

    def list_providers(self) -> list[dict[str, Any]]:
        """Return a summary list of all registered providers."""
        return [
            {
                "name": e.provider.name,
                "capabilities": e.provider.capabilities,
                "cost_tier": e.provider.cost_tier,
                "score": e.score.total,
                "enabled": e.enabled,
            }
            for e in self._providers.values()
        ]

    def list_capabilities(self) -> list[str]:
        """Return the union of all capabilities across enabled providers."""
        caps: set[str] = set()
        for entry in self._providers.values():
            if entry.enabled:
                caps.update(entry.provider.capabilities)
        return sorted(caps)

    def get(self, name: str) -> MCPProvider | None:
        """Look up a specific provider by name."""
        entry = self._providers.get(name)
        return entry.provider if entry else None

    # ── Internal ──────────────────────────────────────

    def _candidates(self, capability: str) -> list[RegisteredProvider]:
        return [
            e
            for e in self._providers.values()
            if e.enabled and e.provider.supports(capability)
        ]
