"""Contract tests every MCP provider must satisfy: health, declared capabilities, structured errors."""

from pathlib import Path

import pytest

from apps.api.main import build_registry
from core.errors import ProviderInvocationError
from services.render.characters import make_identity

pytestmark = pytest.mark.contract
REG = build_registry()
ALL = [REG.get(p["name"]) for p in REG.list_providers()]


@pytest.mark.parametrize("provider", ALL, ids=lambda p: p.name)
async def test_provider_contract(provider):
    assert provider.name and provider.capabilities
    assert provider.cost_tier in ("free_local", "free_remote", "paid")
    h = await provider.health()  # health never raises
    assert h["status"] in ("healthy", "degraded", "unhealthy")  # (router reports "disabled" itself)
    assert all(provider.supports(c) for c in provider.capabilities)
    assert not provider.supports("definitely.not.a.capability")
    with pytest.raises(ProviderInvocationError):  # unknown capability -> structured error
        await provider.invoke("definitely.not.a.capability", {})


def test_free_mvp_has_no_paid_providers():
    """A paid provider (Claude) may be registered, but only switched on when the owner opted in (CLAUDE_ENABLED)."""
    on = {p["name"] for p in REG.list_providers() if p["enabled"]}
    assert all(p.cost_tier != "paid" or p.name not in on for p in ALL)
    assert {p.name for p in ALL if p.cost_tier == "paid"} <= {"claude"}


@pytest.mark.parametrize("name", ["procedural2d", "local_audio", "ffmpeg", "template_story"])
async def test_builtin_providers_healthy(name):
    assert (await REG.get(name).health())["status"] in ("healthy", "degraded")


async def test_builtin_artifacts_are_reachable(tmp_path):
    """Output artifact paths are reachable: the files the providers return really exist."""
    r = REG.get("procedural2d")
    ident = make_identity({"id": "a", "kind": "robot"}).to_dict()
    out = await r.invoke("character.concept_sheet",
                         {"variants": [ident], "out_path": str(tmp_path / "c.png"), "label": "A"})
    assert Path(out["path"]).stat().st_size > 1000
    out = await r.invoke("scene.concept", {"scene": {"environment": "park", "time_of_day": "day", "name": "P"},
                                           "accent": "#FFD166", "out_path": str(tmp_path / "s.png")})
    assert Path(out["path"]).stat().st_size > 1000
    out = await REG.get("local_audio").invoke("music.generate",
                                              {"duration": 2, "out_path": str(tmp_path / "m.wav")})
    assert Path(out["path"]).stat().st_size > 1000
