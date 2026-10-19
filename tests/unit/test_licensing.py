"""Licence gate (architecture §3): classes, registry enforcement, model-licence classification."""

from __future__ import annotations

import pytest

from core.errors import LicenseViolationError
from forge_gateway.client import MCPProvider
from forge_gateway.licensing import (
    LicenseClass,
    LicenseInfo,
    choose_model,
    classify_license_text,
    evaluate_license,
    licenses_report,
    model_license,
)
from forge_gateway.registry import MCPRegistry, ProviderScore

pytestmark = pytest.mark.unit

C = LicenseClass


def info(cls: LicenseClass, **kw) -> LicenseInfo:
    return LicenseInfo(license_class=cls, spdx=kw.pop("spdx", "X"), **kw)


class Fake(MCPProvider):
    cost_tier = "free_local"

    def __init__(self, name: str, lic: LicenseInfo, caps=("x",)) -> None:
        self.name, self.capabilities, self.license = name, list(caps), lic

    async def health(self):
        return {"status": "healthy"}

    async def invoke(self, capability, payload):
        return {"by": self.name}


# ── gate decisions ──────────────────────────────────────

ALLOWED_ALWAYS = [C.PERMISSIVE, C.COPYLEFT, C.OPEN_RAIL, C.COMMUNITY]


@pytest.mark.parametrize("cls", ALLOWED_ALWAYS)
@pytest.mark.parametrize("commercial", [True, False])
def test_open_classes_are_allowed_in_both_modes(cls, commercial):
    assert evaluate_license(info(cls), commercial_mode=commercial).allowed


def test_community_licence_is_allowed_with_a_notice():
    d = evaluate_license(info(C.COMMUNITY, engine="Llama 3.1 Community"), commercial_mode=True)
    assert d.allowed and d.notice


@pytest.mark.parametrize("cls", [C.NON_COMMERCIAL, C.PROPRIETARY])
def test_non_commercial_only_allowed_when_commercial_mode_is_off(cls):
    assert not evaluate_license(info(cls), commercial_mode=True).allowed
    assert evaluate_license(info(cls), commercial_mode=False).allowed


@pytest.mark.parametrize("commercial", [True, False])
def test_freemium_saas_and_unknown_are_never_allowed(commercial):
    # Freemium SaaS violates the zero-cost rule (C1) regardless of COMMERCIAL_MODE.
    assert not evaluate_license(info(C.FREEMIUM_SAAS), commercial_mode=commercial).allowed
    assert not evaluate_license(info(C.UNKNOWN), commercial_mode=commercial).allowed


def test_effective_class_is_the_most_restrictive_of_code_and_weights():
    lic = info(C.PERMISSIVE, spdx="MIT", weights_class=C.NON_COMMERCIAL, weights_spdx="CC-BY-NC-4.0")
    assert lic.effective_class is C.NON_COMMERCIAL
    assert not evaluate_license(lic, commercial_mode=True).allowed
    assert "weights" in evaluate_license(lic, commercial_mode=True).reason


def test_manifest_shaped_dict_validates_with_class_alias():
    lic = LicenseInfo.model_validate({"class": "copyleft", "spdx": "GPL-2.0-or-later",
                                      "engine": "Blender (external process)"})
    assert lic.license_class is C.COPYLEFT


# ── registry enforcement ────────────────────────────────


def test_registry_blocks_a_fake_non_commercial_provider_even_if_enabled():
    reg = MCPRegistry(commercial_mode=True)
    reg.register(Fake("nc", info(C.NON_COMMERCIAL, spdx="CC-BY-NC-4.0")), score=ProviderScore(quality=1),
                 enabled=True)
    reg.register(Fake("ok", info(C.PERMISSIVE, spdx="MIT")), score=ProviderScore(quality=0.1))

    assert [p.name for p in reg.resolve_all("x")] == ["ok"]  # never routable
    entry = next(p for p in reg.list_providers() if p["name"] == "nc")
    assert entry["enabled"] is False
    assert "non-commercial" in entry["disabled_reason"]
    assert entry["license"]["class"] == "non-commercial"
    with pytest.raises(LicenseViolationError):
        reg.set_enabled("nc", True)


def test_registry_allows_non_commercial_when_commercial_mode_is_off():
    reg = MCPRegistry(commercial_mode=False)
    reg.register(Fake("nc", info(C.NON_COMMERCIAL)))
    assert [p.name for p in reg.resolve_all("x")] == ["nc"]


def test_registry_blocks_freemium_saas_in_every_mode():
    for mode in (True, False):
        reg = MCPRegistry(commercial_mode=mode)
        reg.register(Fake("saas", info(C.FREEMIUM_SAAS)))
        assert reg.resolve_all("x") == []


def test_provider_without_a_declared_licence_is_blocked():
    class Undeclared(Fake):
        def __init__(self) -> None:
            self.name, self.capabilities = "undeclared", ["x"]

    reg = MCPRegistry(commercial_mode=True)
    reg.register(Undeclared())
    assert reg.resolve_all("x") == []
    assert "unknown" in reg.list_providers()[0]["disabled_reason"]


def test_explicit_disable_is_kept_and_not_reported_as_a_licence_problem():
    reg = MCPRegistry(commercial_mode=True)
    reg.register(Fake("p", info(C.PERMISSIVE)), enabled=False)
    assert reg.list_providers()[0]["disabled_reason"] in (None, "")
    reg.set_enabled("p", True)  # allowed by the gate -> can be switched on
    assert [p.name for p in reg.resolve_all("x")] == ["p"]


# ── model-licence knowledge ─────────────────────────────


@pytest.mark.parametrize("model,cls", [
    ("qwen3:4b", C.PERMISSIVE),
    ("qwen3:8b", C.PERMISSIVE),
    ("mistral:7b", C.PERMISSIVE),
    ("phi4-mini", C.PERMISSIVE),
    ("phi4-mini:latest", C.PERMISSIVE),
    ("llama3.1:8b", C.COMMUNITY),
    ("qwen2.5:3b", C.NON_COMMERCIAL),  # Qwen Research Licence
    ("qwen2.5:3b-instruct-q4_K_M", C.NON_COMMERCIAL),
    ("some-random-model:7b", C.UNKNOWN),
    ("qwen2.5:7b", C.UNKNOWN),  # not verified -> not trusted
])
def test_model_license_table(model, cls):
    assert model_license(model).effective_class is cls


QWEN_RESEARCH = "Qwen RESEARCH LICENSE AGREEMENT\n\nQwen RESEARCH LICENSE AGREEMENT Release Date: September 19, 2024"
APACHE = "                                 Apache License\n                           Version 2.0, January 2004"
MIT = "Microsoft.\nCopyright (c) Microsoft Corporation.\n\nMIT License\n\nPermission is hereby granted"
LLAMA = "LLAMA 3.1 COMMUNITY LICENSE AGREEMENT\nLlama 3.1 Version Release Date: July 23, 2024"


@pytest.mark.parametrize("text,cls", [
    (QWEN_RESEARCH, C.NON_COMMERCIAL),
    (APACHE, C.PERMISSIVE),
    (MIT, C.PERMISSIVE),
    (LLAMA, C.COMMUNITY),
    ("CreativeML Open RAIL-M License", C.OPEN_RAIL),
    ("Creative Commons Attribution-NonCommercial 4.0 (CC-BY-NC-4.0)", C.NON_COMMERCIAL),
    ("", C.UNKNOWN),
    ("Totally custom terms, ask our lawyers", C.UNKNOWN),
])
def test_classify_license_text(text, cls):
    assert classify_license_text(text).effective_class is cls


def test_a_restrictive_marker_beats_a_permissive_looking_header():
    sneaky = "MIT License\n\nThe Software may only be used for non-commercial research purposes."
    assert classify_license_text(sneaky).effective_class is C.NON_COMMERCIAL


# ── LLM model chain ─────────────────────────────────────


def test_choose_model_takes_first_pulled_and_allowed():
    pick = choose_model(["qwen3:4b", "phi4-mini", "mistral:7b"], pulled=["mistral:7b", "phi4-mini:latest"],
                        license_texts={"phi4-mini": MIT, "mistral:7b": APACHE}, commercial_mode=True)
    assert pick is not None and pick.model == "phi4-mini"
    assert pick.skipped[0][0] == "qwen3:4b" and "not pulled" in pick.skipped[0][1]


def test_choose_model_skips_non_commercial_weights_in_commercial_mode():
    pick = choose_model(["qwen2.5:3b", "mistral:7b"], pulled=["qwen2.5:3b", "mistral:7b"],
                        license_texts={"qwen2.5:3b": QWEN_RESEARCH, "mistral:7b": APACHE}, commercial_mode=True)
    assert pick is not None and pick.model == "mistral:7b"
    assert any(m == "qwen2.5:3b" and "non-commercial" in why for m, why in pick.skipped)


def test_choose_model_allows_research_model_when_commercial_mode_off():
    pick = choose_model(["qwen2.5:3b"], pulled=["qwen2.5:3b"],
                        license_texts={"qwen2.5:3b": QWEN_RESEARCH}, commercial_mode=False)
    assert pick is not None and pick.model == "qwen2.5:3b"


def test_choose_model_trusts_the_installed_weights_text_over_the_name():
    # A tag that *looks* permissive but whose real licence text is restrictive must be refused.
    pick = choose_model(["qwen3:4b"], pulled=["qwen3:4b"], license_texts={"qwen3:4b": QWEN_RESEARCH},
                        commercial_mode=True)
    assert pick is None


def test_choose_model_returns_none_when_nothing_usable():
    assert choose_model(["qwen3:4b"], pulled=[], license_texts={}, commercial_mode=True) is None


def test_choose_model_does_not_confuse_tags():
    # "qwen3:4b" must not be satisfied by a pulled "qwen3:8b".
    assert choose_model(["qwen3:4b"], pulled=["qwen3:8b"], license_texts={"qwen3:8b": APACHE},
                        commercial_mode=True) is None


# ── LICENSES.json report ────────────────────────────────


def test_licenses_report_lists_components_and_flags_violations():
    rep = licenses_report(
        [("procedural2d", "provider", info(C.PERMISSIVE, spdx="MIT")),
         ("qwen2.5:3b", "model", model_license("qwen2.5:3b"))],
        commercial_mode=True)
    names = {c["name"]: c for c in rep["components"]}
    assert names["procedural2d"]["license_class"] == "permissive"
    assert rep["commercial_mode"] is True
    assert [v["name"] for v in rep["violations"]] == ["qwen2.5:3b"]
    assert licenses_report([("a", "provider", info(C.PERMISSIVE))], commercial_mode=True)["violations"] == []
