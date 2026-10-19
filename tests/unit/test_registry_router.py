import pytest

from core.errors import ProviderInvocationError
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import LicenseClass, LicenseInfo
from forge_gateway.registry import MCPRegistry, ProviderScore
from forge_gateway.router import MCPRouter

pytestmark = pytest.mark.unit


class Fake(MCPProvider):
    cost_tier = "free_local"
    license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT")  # undeclared would be blocked

    def __init__(self, name, caps, fail=False):
        self.name, self.capabilities, self.fail, self.calls = name, caps, fail, 0

    async def health(self):
        return {"status": "healthy"}

    async def invoke(self, capability, payload):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return {"by": self.name}


def test_scoring_prefers_higher_total_and_respects_enabled():
    reg = MCPRegistry()
    reg.register(Fake("a", ["x"]), score=ProviderScore(quality=0.9, reliability=0.9))
    reg.register(Fake("b", ["x"]), score=ProviderScore(quality=0.1, reliability=0.1))
    reg.register(Fake("c", ["x"]), score=ProviderScore(quality=1, reliability=1), enabled=False)
    assert [p.name for p in reg.resolve_all("x")] == ["a", "b"]
    assert reg.resolve("x").name == "a"


def test_builtin_registry_ranks_ollama_above_template():
    from apps.api.main import build_registry

    names = [p.name for p in build_registry().resolve_all("story.generate")]
    assert names == ["ollama", "template_story"]


async def test_router_falls_back_and_labels_provider():
    reg = MCPRegistry()
    bad, good = Fake("bad", ["x"], fail=True), Fake("good", ["x"])
    reg.register(bad, score=ProviderScore(quality=1, reliability=1))
    reg.register(good, score=ProviderScore(quality=0.1, reliability=0.1))
    out = await MCPRouter(reg).invoke("x", {})
    assert out["_provider"] == "good" and bad.calls == 1 and good.calls == 1


async def test_router_structured_error_when_all_fail_or_missing():
    reg = MCPRegistry()
    reg.register(Fake("bad", ["x"], fail=True))
    with pytest.raises(ProviderInvocationError) as e:
        await MCPRouter(reg).invoke("x", {})
    assert "bad: boom" in e.value.details["errors"][0]
    with pytest.raises(ProviderInvocationError, match="No provider"):
        await MCPRouter(reg).invoke("nope", {})
