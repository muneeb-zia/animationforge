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

from core import hardware
from core.config import get_settings
from core.errors import LicenseViolationError, ProviderNotFoundError
from core.hardware import Tier
from core.logging import get_logger
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import evaluate_license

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
    """A provider entry in the registry.

    ``enabled`` is the *effective* state: it is False whenever the licence gate blocks the provider,
    whatever the caller asked for. ``disabled_reason`` is set only for licence blocks.
    """

    provider: MCPProvider
    score: ProviderScore = field(default_factory=ProviderScore)
    enabled: bool = True
    disabled_reason: str | None = None


class MCPRegistry:
    """Central registry of MCP providers with capability-based routing.

    Usage::

        registry = MCPRegistry()
        registry.register(blender_provider, score=ProviderScore(quality=0.9))
        best = registry.resolve("scene.create")

    The licence gate (architecture §3) is enforced here, in one place: a provider whose licence is not
    allowed for ``commercial_mode`` is registered *disabled* and cannot be switched on.
    """

    def __init__(self, commercial_mode: bool | None = None, worker_tier: Tier | None = None) -> None:
        self._providers: dict[str, RegisteredProvider] = {}
        # Safe default: read the deployment setting, which itself defaults to the strict mode.
        self.commercial_mode = get_settings().commercial_mode if commercial_mode is None else commercial_mode
        self._tier = worker_tier  # None -> probed lazily (nvidia-smi) the first time it matters

    @property
    def worker_tier(self) -> Tier:
        if self._tier is None:
            self._tier = hardware.worker_tier()
        return self._tier

    # ── Registration ──────────────────────────────────

    def register(
        self,
        provider: MCPProvider,
        *,
        score: ProviderScore | None = None,
        enabled: bool = True,
    ) -> None:
        """Add *provider* to the registry; a licence-blocked provider is added but forced off."""
        decision = evaluate_license(provider.license, commercial_mode=self.commercial_mode)
        entry = RegisteredProvider(
            provider=provider,
            score=score or ProviderScore(),
            enabled=enabled and decision.allowed,
            disabled_reason=None if decision.allowed else decision.reason,
        )
        self._providers[provider.name] = entry
        if not decision.allowed:
            # Loud only when someone asked for it to be on; a stub registered disabled is just a fact.
            log = logger.warning if enabled else logger.info
            log("registry.license_blocked", provider=provider.name,
                license=provider.license.effective_class.value, reason=decision.reason)
        elif decision.notice:
            logger.info("registry.license_notice", provider=provider.name, notice=decision.notice)
        logger.info(
            "registry.provider_registered",
            provider=provider.name,
            capabilities=provider.capabilities,
            cost_tier=provider.cost_tier,
            score=entry.score.total,
            enabled=entry.enabled,
        )

    def set_enabled(self, name: str, enabled: bool) -> None:
        """Switch a provider on/off. Enabling a licence-blocked provider raises."""
        entry = self._providers[name]
        if enabled:
            decision = evaluate_license(entry.provider.license, commercial_mode=self.commercial_mode)
            if not decision.allowed:
                raise LicenseViolationError(
                    f"Cannot enable '{name}': {decision.reason}",
                    details={"provider": name, "license": entry.provider.license.as_dict()})
        entry.enabled = enabled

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
                "license": e.provider.license.as_dict(),
                "version": e.provider.version,
                "disabled_reason": e.disabled_reason,
                "min_tier": e.provider.min_tier.name,
                "tier_ok": e.provider.min_tier <= self.worker_tier,
                "unavailable_reason": None if e.provider.min_tier <= self.worker_tier else
                f"needs tier {e.provider.min_tier.name}, this worker is {self.worker_tier.name}",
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
            if e.enabled and e.provider.supports(capability) and e.provider.min_tier <= self.worker_tier
        ]

    async def aclose(self) -> None:
        """Shut down every provider that holds a process or connection (application shutdown)."""
        for entry in self._providers.values():
            try:
                await entry.provider.aclose()
            except Exception as exc:  # shutdown must visit every provider even if one misbehaves
                logger.warning("registry.close_failed", provider=entry.provider.name, error=str(exc))
