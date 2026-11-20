"""When a 3D film may fall back to the 2D renderer (services/orchestrator/graph.py): only when the engine is not there.

On 2026-11-20 a set file carried a field the render schema forbids; Blender refused every shot, the film fell back to 2D,
and a whole 1080p episode was delivered in the wrong look with QC "pass". A refused shot must stop the step instead.
The first fix read the code from the message, where the router's final error does not carry it: a missing Blender then
stopped the job too (caught by the end-to-end test). The router now hands every provider's code over in ``details``."""

from __future__ import annotations

import pytest

from core.errors import ErrorCode, ProviderInvocationError
from services.orchestrator.graph import engine_missing
from tests.unit.test_router_v2 import Fake, boom, build

pytestmark = pytest.mark.unit
ALL_FAILED = "All providers failed for capability 'render.shot': forge-blender: "


def routed(*codes: str) -> ProviderInvocationError:
    return ProviderInvocationError(ALL_FAILED + "Blender said no", details={"errors": [], "codes": list(codes)})


@pytest.mark.parametrize("exc", [
    RuntimeError("No provider registered for capability 'render.shot'"),
    routed("ENGINE_UNAVAILABLE"),
    routed("CIRCUIT_OPEN", "ENGINE_UNAVAILABLE"),
    RuntimeError(ALL_FAILED + "[ENGINE_UNAVAILABLE] Blender not found"),
], ids=["no-provider", "engine-unavailable", "circuit-open-then-unavailable", "code-in-message"])
def test_a_missing_engine_may_fall_back(exc):
    assert engine_missing(exc)


@pytest.mark.parametrize("exc", [
    routed(""),  # a schema refusal from the MCP SDK: "4 validation errors for render_shotArguments"
    routed("INVALID_INPUT"),
    routed("ENGINE_ERROR"),
    routed("ENGINE_UNAVAILABLE", "ENGINE_ERROR"),
    RuntimeError(ALL_FAILED + "Error executing tool render_shot: 4 validation errors for render_shotArguments"),
], ids=["schema-refusal", "invalid-input", "engine-error", "one-missing-one-broken", "plain-message"])
def test_a_refused_or_broken_shot_does_not(exc):
    assert not engine_missing(exc)


async def test_the_router_hands_every_providers_code_to_the_caller():
    r = build(Fake("a", fail=boom(ErrorCode.ENGINE_UNAVAILABLE)), Fake("b", fail=boom(ErrorCode.INVALID_INPUT)))
    with pytest.raises(ProviderInvocationError) as e:
        await r.invoke("x", {})
    assert e.value.details["codes"] == ["ENGINE_UNAVAILABLE", "INVALID_INPUT"]
    assert not engine_missing(e.value)


async def test_a_missing_engine_through_the_router_falls_back():
    r = build(Fake("blender", fail=boom(ErrorCode.ENGINE_UNAVAILABLE)))
    with pytest.raises(ProviderInvocationError) as e:
        await r.invoke("x", {})
    assert engine_missing(e.value)
