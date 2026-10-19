"""The licence table and text classifier, checked against the weights actually installed in Ollama."""

from __future__ import annotations

import httpx
import pytest

from forge_gateway.licensing import (
    LicenseClass,
    classify_license_text,
    evaluate_license,
    model_license,
    normalize_model,
)

pytestmark = pytest.mark.integration

BASE = "http://localhost:11434"


def installed_licenses() -> dict[str, str]:
    """{model tag: licence text} for every pulled model; skips the test when Ollama is not running."""
    try:
        with httpx.Client(base_url=BASE, timeout=5) as c:
            names = [m["name"] for m in c.get("/api/tags").raise_for_status().json()["models"]]
            return {n: str(c.post("/api/show", json={"model": n}).json().get("license") or "") for n in names}
    except httpx.HTTPError:
        pytest.skip("Ollama is not running")


def test_static_table_agrees_with_the_licence_text_shipped_with_every_known_model():
    mismatches = []
    for tag, text in installed_licenses().items():
        static = model_license(tag).effective_class
        if static is LicenseClass.UNKNOWN:
            continue  # not in the table; covered by the provider test below
        dynamic = classify_license_text(text).effective_class
        if dynamic is not LicenseClass.UNKNOWN and dynamic is not static:
            mismatches.append((tag, static.value, dynamic.value))
    assert not mismatches, f"table disagrees with installed weights: {mismatches}"


def test_no_installed_non_commercial_model_is_ever_chosen_in_commercial_mode():
    from forge_gateway.licensing import choose_model

    lic = installed_licenses()
    nc = [t for t, text in lic.items() if classify_license_text(text).effective_class is LicenseClass.NON_COMMERCIAL
          or model_license(t).effective_class is LicenseClass.NON_COMMERCIAL]
    if not nc:
        pytest.skip("no non-commercial model installed")
    pick = choose_model(nc, pulled=list(lic), license_texts=lic, commercial_mode=True)
    assert pick is None, f"chose {pick.model if pick else None}"
    # …but it is selectable once the deployment explicitly opts out of commercial mode
    assert choose_model(nc, pulled=list(lic), license_texts=lic, commercial_mode=False) is not None


async def test_provider_serves_story_from_a_licence_clean_model_even_if_the_preferred_one_is_restricted():
    from forge_gateway.providers.builtin import OllamaStoryProvider

    lic = installed_licenses()
    clean = [t for t, text in lic.items()
             if evaluate_license(classify_license_text(text), commercial_mode=True).allowed
             and normalize_model(t).split(":")[0] in ("phi4-mini", "mistral", "qwen3")]
    if not clean:
        pytest.skip("no known licence-clean model installed")
    # Put a restricted model first in the chain: it must be skipped, not used.
    p = OllamaStoryProvider(model="qwen2.5:3b", fallback_models=clean, commercial_mode=True, base_url=BASE)
    h = await p.health()
    assert h["status"] == "healthy" and h["model"] in clean
    assert h["model"] != "qwen2.5:3b"
    skipped = {s["model"]: s["reason"] for s in h["skipped"]}
    assert "non-commercial" in skipped["qwen2.5:3b"]  # the reason is surfaced, not swallowed
