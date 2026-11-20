"""AnimationForge gateway — capability router.

Resolves the ranked providers for a capability and walks down the list until one succeeds, with the
production-grade behaviour a pipeline needs when its engines are separate processes that can hang or die:

* a per-provider **circuit breaker** — a provider that keeps failing is skipped instantly instead of
  costing a timeout per call, then probed again after a cooldown (``forge_gateway.circuit``);
* a **result cache** — identical, deterministic work (the same sentence in the same voice) is not repeated
  (``forge_gateway.cache``);
* **pinning** (``only`` / ``exclude``) — a whole batch can be forced onto one provider, which is how the
  pipeline keeps one narrator voice for a whole film even when a fallback kicked in mid-run;
* an **audit record** per attempt and live ``provider.fallback`` events for the UI;
* the **error code** (``details["code"]``) decides what a failure means: a caller mistake
  (INVALID_INPUT) is not the provider's fault and never trips its breaker.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import defaultdict
from collections.abc import Collection
from typing import Any

from core.config import get_settings
from core.errors import ErrorCode, ProviderInvocationError
from core.events import DomainEvent, publish
from core.logging import get_logger
from forge_gateway import context
from forge_gateway.cache import ResultCache
from forge_gateway.circuit import BreakerBoard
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


def _code_of(exc: BaseException) -> str | None:
    details = getattr(exc, "details", None)
    return details.get("code") if isinstance(details, dict) else None


class MCPRouter:
    """Route capability invocations through the registry with fallback, breakers and caching."""

    def __init__(self, registry: MCPRegistry, *, breakers: BreakerBoard | None = None,
                 cache: ResultCache | None = None) -> None:
        s = get_settings()
        self._registry = registry
        self.breakers = breakers or BreakerBoard(s.breaker_failures, s.breaker_cooldown_seconds)
        self._cache = cache
        self._stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"calls": 0, "failures": 0, "fallbacks": 0, "cache_hits": 0, "skipped": 0})

    @property
    def registry(self) -> MCPRegistry:
        return self._registry

    def _result_cache(self) -> ResultCache:
        if self._cache is None:
            s = get_settings()
            self._cache = ResultCache(s.data_path / "cache", enabled=s.result_cache_enabled)
        return self._cache

    def stats(self) -> dict[str, dict[str, int]]:
        """Per-provider counters since start-up (the data source for the Phase-6 Prometheus metrics)."""
        return {name: dict(v) for name, v in self._stats.items()}

    async def invoke(
        self, capability: str, payload: dict[str, Any], *, project_id: str | None = None,
        only: Collection[str] | None = None, exclude: Collection[str] | None = None, use_cache: bool = True,
    ) -> dict[str, Any]:
        """Invoke *capability* on the best provider; on failure try the next-ranked one.

        ``only``/``exclude`` restrict which providers may serve the call. The result always carries
        ``_provider`` naming the provider that served it (and ``_cache: "hit"`` when it came from the cache).
        """
        providers = self._registry.resolve_all(capability)
        if only is not None:
            providers = [p for p in providers if p.name in set(only)]
        if exclude:
            providers = [p for p in providers if p.name not in set(exclude)]
        errors: list[str] = []
        codes: list[str] = []  # one per failed or skipped provider, "" when the error carried no code
        in_hash = _hash(payload)

        for i, provider in enumerate(providers):
            stats = self._stats[provider.name]
            breaker = self.breakers.get(provider.name)
            # An open circuit means "stop wasting time on this one, use the next". It must never apply to the
            # last candidate: with nothing to fall back to, skipping only turns a slow failure into an instant
            # one and blocks recovery (a user who fixes the engine and presses Resume must not wait out a cooldown).
            last_resort = i == len(providers) - 1
            if not breaker.allow() and not last_resort:
                stats["skipped"] += 1
                errors.append(f"{provider.name}: circuit open (retry in {breaker.retry_after():.0f}s)")
                codes.append("CIRCUIT_OPEN")
                continue

            spec = provider.cache_spec(capability) if use_cache else None
            cache_key = None
            if spec is not None:
                try:
                    cache = self._result_cache()
                    cache_key = cache.key(capability, await provider.version_tag(), payload, spec)
                    hit = cache.get(cache_key, payload, spec)
                except Exception as exc:  # a cache problem is never a reason to fail the call
                    logger.debug("router.cache_lookup_failed", provider=provider.name, error=str(exc))
                    hit = None
                if hit is not None:
                    breaker.record_success()  # version_tag() needed a live server, so it did answer
                    stats["cache_hits"] += 1
                    logger.info("router.cache_hit", capability=capability, provider=provider.name)
                    return {**hit, "_provider": provider.name, "_cache": "hit"}

            token = context.job_context.set(
                {"project_id": project_id, "capability": capability, "provider": provider.name})
            start = time.perf_counter()
            try:
                logger.info("router.invoking", capability=capability, provider=provider.name)
                stats["calls"] += 1
                result = await provider.invoke(capability, payload)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                ms = int((time.perf_counter() - start) * 1000)
                code = _code_of(exc)
                if code == ErrorCode.INVALID_INPUT.value:
                    breaker.record_success()  # the engine answered and judged the input: it is alive
                else:
                    breaker.record_failure()
                stats["failures"] += 1
                errors.append(f"{provider.name}: {exc}")
                codes.append(code or "")
                await _record(project_id, provider.name, capability, ms, False, in_hash, None, str(exc))
                nxt = providers[i + 1].name if i + 1 < len(providers) else None
                if nxt:
                    stats["fallbacks"] += 1
                    publish(DomainEvent(event_type="provider.fallback", payload={
                        "project_id": project_id, "capability": capability, "failed": provider.name,
                        "next": nxt, "code": code, "error": str(exc)[:200]}))
                logger.warning("router.provider_failed", capability=capability, provider=provider.name,
                               code=code, error=str(exc))
            else:
                ms = int((time.perf_counter() - start) * 1000)
                breaker.record_success()
                await _record(project_id, provider.name, capability, ms, True, in_hash, _hash(result), None)
                if cache_key is not None and spec is not None:
                    self._result_cache().put(cache_key, result, payload, spec)
                return {**result, "_provider": provider.name}
            finally:
                context.job_context.reset(token)

        raise ProviderInvocationError(
            f"All providers failed for capability '{capability}': {'; '.join(errors)}"[:600] if providers
            else f"No provider registered for capability '{capability}'",
            details={"errors": errors, "codes": codes},  # callers decide by code, never by parsing the message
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
                return name, await asyncio.wait_for(provider.health(), timeout=25)
            except Exception as exc:
                return name, {"status": "unhealthy", "error": str(exc) or type(exc).__name__}

        return dict(await asyncio.gather(*(one(n) for n in names)))
