"""AnimationForge gateway — abstract provider interface.

Every adapter MUST subclass ``MCPProvider`` and implement ``health()`` and ``invoke()``.
The ``cost_tier`` field prevents accidental use of paid APIs in the free MVP, and ``license``
feeds the licence gate in the registry (architecture §3).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Literal

from core.hardware import Tier
from forge_gateway.licensing import UNDECLARED, LicenseInfo

if TYPE_CHECKING:
    from forge_gateway.cache import CacheSpec


class MCPProvider(ABC):
    """Abstract base class for every capability provider.

    Attributes:
        name:         Human-readable provider identifier.
        capabilities: List of capability strings this provider supports
                      (e.g. ``["scene.create", "render.frame"]``).
        cost_tier:    Must be one of ``"free_local"``, ``"free_remote"``,
                      or ``"paid"``.
        license:      Licence of the code *and* of any weights/engine it drives. Left undeclared it is
                      ``unknown`` and the registry will not enable the provider.
        version:      Pinned version of the provider / engine it fronts (``"unversioned"`` if unpinned).
    """

    name: str
    capabilities: list[str]
    cost_tier: Literal["free_local", "free_remote", "paid"]
    license: LicenseInfo = UNDECLARED
    version: str = "unversioned"
    min_tier: Tier = Tier.T0

    # ── optional hooks (defaults keep every MVP provider unchanged) ──

    def cache_spec(self, capability: str) -> CacheSpec | None:
        """Caching rules for *capability*, or ``None`` if its results must not be cached."""
        return None

    async def version_tag(self) -> str:
        """Identity of everything that shapes this provider's output (model ids, engine version)."""
        return self.version

    async def aclose(self) -> None:
        """Release processes/connections. Called at application shutdown."""
        return None

    @abstractmethod
    async def health(self) -> dict[str, Any]:
        """Return provider health status.

        Must return ``{"status": "healthy", ...}`` on success.
        """
        ...

    @abstractmethod
    async def invoke(
        self, capability: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Execute *capability* with *payload* and return the result dict.

        Raises ``ProviderInvocationError`` on failure.
        """
        ...

    def supports(self, capability: str) -> bool:
        """Return ``True`` if this provider declares *capability*."""
        return capability in self.capabilities

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name!r} caps={len(self.capabilities)}>"
