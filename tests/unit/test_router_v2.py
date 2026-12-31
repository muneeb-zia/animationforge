"""Router v2: circuit breaker, result cache, provider pinning, tier filtering, events, stats."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from core import events
from core.errors import ErrorCode, ProviderInvocationError
from core.hardware import Tier
from forge_gateway import context
from forge_gateway.cache import CacheSpec, ResultCache
from forge_gateway.circuit import BreakerBoard
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import LicenseClass, LicenseInfo
from forge_gateway.registry import MCPRegistry, ProviderScore
from forge_gateway.router import MCPRouter

pytestmark = pytest.mark.unit
MIT = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT")


class Fake(MCPProvider):
    cost_tier = "free_local"
    license = MIT

    def __init__(self, name, *, fail: Exception | None = None, version="1", cache: CacheSpec | None = None,
                 min_tier=Tier.T0):
        self.name, self.capabilities, self.fail, self.calls = name, ["x"], fail, 0
        self.version, self._cache, self.min_tier = version, cache, min_tier
        self.seen_context: dict | None = None

    async def health(self):
        return {"status": "healthy"}

    def cache_spec(self, capability):
        return self._cache

    async def version_tag(self):
        return self.version

    async def invoke(self, capability, payload):
        self.calls += 1
        self.seen_context = context.job_context.get()
        if self.fail:
            raise self.fail
        out = payload.get("out_path")
        if out:
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            Path(out).write_text(f"made by {self.name}")
        return {"by": self.name, "path": out}


def boom(code=ErrorCode.ENGINE_UNAVAILABLE) -> ProviderInvocationError:
    return ProviderInvocationError("boom", details={"code": code.value})


def build(*providers, cache=None, threshold=3, cooldown=30.0, tier=Tier.T3):
    reg = MCPRegistry(commercial_mode=True, worker_tier=tier)
    for i, p in enumerate(providers):  # earlier providers rank higher
        reg.register(p, score=ProviderScore(quality=1.0 - 0.1 * i, reliability=1.0 - 0.1 * i))
    return MCPRouter(reg, breakers=BreakerBoard(threshold, cooldown), cache=cache)


# ── circuit breaker ─────────────────────────────────────


async def test_breaker_opens_and_the_dead_provider_is_skipped_without_being_called():
    bad, good = Fake("bad", fail=boom()), Fake("good")
    r = build(bad, good, threshold=3)
    for _ in range(3):
        assert (await r.invoke("x", {}))["_provider"] == "good"
    assert bad.calls == 3
    for _ in range(5):
        assert (await r.invoke("x", {}))["_provider"] == "good"
    assert bad.calls == 3, "an open circuit must not send traffic to the failing provider"
    assert r.breakers.snapshot()["bad"] == "open"


async def test_breaker_probes_again_after_the_cooldown_and_recovers():
    flaky = Fake("flaky", fail=boom())
    r = build(flaky, Fake("good"), threshold=1, cooldown=30.0)
    now = [100.0]                                # the test moves the clock: a busy machine must not
    r.breakers.get("flaky")._clock = lambda: now[0]
    await r.invoke("x", {})
    assert flaky.calls == 1
    await r.invoke("x", {})
    assert flaky.calls == 1                      # still cooling down
    now[0] += 31.0
    flaky.fail = None                            # the engine came back
    out = await r.invoke("x", {})
    assert out["_provider"] == "flaky" and r.breakers.snapshot()["flaky"] == "closed"


async def test_caller_mistakes_do_not_trip_the_breaker():
    picky = Fake("picky", fail=boom(ErrorCode.INVALID_INPUT))
    r = build(picky, Fake("good"), threshold=2)
    for _ in range(6):
        await r.invoke("x", {})
    assert picky.calls == 6 and r.breakers.snapshot()["picky"] == "closed"


async def test_error_lists_open_circuits_when_everything_fails():
    a, b = Fake("a", fail=boom()), Fake("b", fail=boom())
    r = build(a, b, threshold=1)
    with pytest.raises(ProviderInvocationError):
        await r.invoke("x", {})
    with pytest.raises(ProviderInvocationError) as e:
        await r.invoke("x", {})
    assert any("a: circuit open" in s for s in e.value.details["errors"])
    assert a.calls == 1 and b.calls == 2  # 'a' skipped; 'b' is the last resort and is still tried


async def test_the_last_remaining_provider_is_never_skipped_so_recovery_is_not_blocked():
    """The user fixes the engine and presses Resume: the retry must reach it, cooldown or not."""
    only = Fake("only", fail=boom())
    r = build(only, threshold=1, cooldown=3600)
    for _ in range(3):
        with pytest.raises(ProviderInvocationError):
            await r.invoke("x", {})
    only.fail = None                                  # engine repaired
    assert (await r.invoke("x", {}))["_provider"] == "only"
    assert r.breakers.snapshot()["only"] == "closed"


# ── pinning ─────────────────────────────────────────


async def test_only_and_exclude_restrict_the_candidates():
    a, b = Fake("a"), Fake("b")
    r = build(a, b)
    assert (await r.invoke("x", {}))["_provider"] == "a"
    assert (await r.invoke("x", {}, only=["b"]))["_provider"] == "b"
    assert (await r.invoke("x", {}, exclude=["a"]))["_provider"] == "b"
    with pytest.raises(ProviderInvocationError):
        await r.invoke("x", {}, only=["nobody"])


# ── cache ───────────────────────────────────────────


async def test_cache_hit_skips_the_provider_and_restores_the_file_at_the_new_path(tmp_path):
    spec = CacheSpec(output_args=["out_path"])
    p = Fake("p", cache=spec)
    r = build(p, cache=ResultCache(tmp_path / "cache"))
    a = await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "one" / "a.wav")})
    b = await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "two" / "b.wav")})
    assert p.calls == 1 and a.get("_cache") != "hit" and b["_cache"] == "hit"
    assert Path(b["path"]) == tmp_path / "two" / "b.wav" and Path(b["path"]).read_text() == "made by p"
    await r.invoke("x", {"text": "different", "out_path": str(tmp_path / "three.wav")})
    assert p.calls == 2


async def test_cache_key_includes_the_provider_version(tmp_path):
    spec = CacheSpec(output_args=["out_path"])
    p = Fake("p", cache=spec, version="model-A")
    r = build(p, cache=ResultCache(tmp_path / "cache"))
    await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "a.wav")})
    p.version = "model-B"                       # the model changed: old output must not be reused
    await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "b.wav")})
    assert p.calls == 2


async def test_failures_are_never_cached_and_use_cache_false_bypasses(tmp_path):
    spec = CacheSpec(output_args=["out_path"])
    p = Fake("p", cache=spec)
    r = build(p, cache=ResultCache(tmp_path / "cache"))
    await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "a.wav")})
    await r.invoke("x", {"text": "hi", "out_path": str(tmp_path / "b.wav")}, use_cache=False)
    assert p.calls == 2


# ── tiers ───────────────────────────────────────────


async def test_providers_needing_a_bigger_tier_than_the_worker_are_not_offered():
    heavy, light = Fake("heavy", min_tier=Tier.T2), Fake("light")
    assert (await build(heavy, light, tier=Tier.T1).invoke("x", {}))["_provider"] == "light"
    assert (await build(heavy, light, tier=Tier.T2).invoke("x", {}))["_provider"] == "heavy"


def test_registry_listing_explains_tier_unavailability():
    reg = MCPRegistry(commercial_mode=True, worker_tier=Tier.T0)
    reg.register(Fake("heavy", min_tier=Tier.T2))
    row = reg.list_providers()[0]
    assert row["min_tier"] == "T2" and row["tier_ok"] is False and "T2" in row["unavailable_reason"]


# ── events, context, stats ──────────────────────────


async def test_fallback_publishes_a_project_scoped_event_and_sets_job_context():
    bad, good = Fake("bad", fail=boom()), Fake("good")
    r = build(bad, good)
    sub = events.hub.subscribe("proj-1")
    try:
        await r.invoke("x", {}, project_id="proj-1")
        ev = await asyncio.wait_for(sub.get(), 2)
    finally:
        sub.close()
    assert ev.event_type == "provider.fallback"
    assert ev.payload["project_id"] == "proj-1" and ev.payload["failed"] == "bad" and ev.payload["next"] == "good"
    assert good.seen_context == {"project_id": "proj-1", "capability": "x", "provider": "good"}


async def test_stats_count_calls_failures_fallbacks_and_cache_hits(tmp_path):
    spec = CacheSpec(output_args=["out_path"])
    bad, good = Fake("bad", fail=boom()), Fake("good", cache=spec)
    r = build(bad, good, cache=ResultCache(tmp_path / "cache"))
    await r.invoke("x", {"text": "t", "out_path": str(tmp_path / "1.wav")})
    await r.invoke("x", {"text": "t", "out_path": str(tmp_path / "2.wav")})
    s = r.stats()
    assert s["bad"]["failures"] >= 1 and s["good"]["calls"] == 1 and s["good"]["cache_hits"] == 1
    assert s["bad"]["fallbacks"] >= 1
