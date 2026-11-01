"""AnimationForge gateway — licence policy (architecture §3).

Every provider, model and asset carries a ``LicenseInfo``. The registry refuses to enable anything the
policy forbids, so a "better but non-commercial" model can never slip into a default install.

Two ideas keep this honest:

* *Most restrictive wins.* A permissively-licensed adapter that loads non-commercial weights is
  non-commercial. ``unknown`` ranks above everything: we never guess in the user's favour.
* *Trust the text, not the name.* Model tags are only a first guess; when we can read the licence
  that actually ships with the weights we classify that text, and the stricter answer wins.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LicenseClass(StrEnum):
    PERMISSIVE = "permissive"          # MIT, Apache-2.0, BSD, CC0, Zlib
    COPYLEFT = "copyleft"              # GPL/LGPL/AGPL — only as a separate process, never vendored
    OPEN_RAIL = "open-rail"            # CreativeML OpenRAIL-M / OpenRAIL++-M
    COMMUNITY = "community"            # Llama / Stability community licences (allowed with notice)
    PAID_API = "paid-api"              # a hosted model the owner pays for per use (Claude): nothing is redistributed,
    #                                    outputs belong to the customer; opt-in only, never part of the free default
    NON_COMMERCIAL = "non-commercial"  # CC-BY-NC, CPML, Qwen Research, FLUX.1-dev …
    PROPRIETARY = "proprietary"        # closed engines with revenue thresholds (Unity)
    FREEMIUM_SAAS = "freemium-saas"    # hosted freemium services — violates the zero-cost rule
    UNKNOWN = "unknown"                # undeclared / unrecognised


# Least -> most restrictive. Used to combine a code licence with a weights licence.
_RANK = {c: i for i, c in enumerate([
    LicenseClass.PERMISSIVE, LicenseClass.COPYLEFT, LicenseClass.OPEN_RAIL, LicenseClass.COMMUNITY,
    LicenseClass.PAID_API, LicenseClass.NON_COMMERCIAL, LicenseClass.PROPRIETARY, LicenseClass.FREEMIUM_SAAS, LicenseClass.UNKNOWN])}


def _most_restrictive(*classes: LicenseClass) -> LicenseClass:
    return max(classes, key=_RANK.__getitem__)


class LicenseInfo(BaseModel):
    """Licence declaration. ``class`` is the YAML-manifest spelling (§9.2); both spellings validate."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    license_class: LicenseClass = Field(alias="class")
    spdx: str = ""
    engine: str = ""                       # external engine / note, e.g. "Blender GPL-2.0-or-later (external process)"
    weights_class: LicenseClass | None = None
    weights_spdx: str = ""

    @property
    def effective_class(self) -> LicenseClass:
        if self.weights_class is None:
            return self.license_class
        return _most_restrictive(self.license_class, self.weights_class)

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True, mode="json", exclude_none=True)


UNDECLARED = LicenseInfo(license_class=LicenseClass.UNKNOWN)


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reason: str = ""
    notice: str | None = None


def evaluate_license(info: LicenseInfo, *, commercial_mode: bool) -> GateDecision:
    """Apply the §3 table. ``commercial_mode=True`` is the safe default."""
    cls = info.effective_class
    # Say which half is the problem: an MIT adapter around non-commercial weights is a *weights* issue.
    from_weights = info.weights_class is not None and _RANK[info.weights_class] > _RANK[info.license_class]
    source = "weights" if from_weights else "code"
    spdx = (info.weights_spdx if from_weights else info.spdx) or "unspecified"

    if cls is LicenseClass.UNKNOWN:
        return GateDecision(False, "no recognised licence declared (class 'unknown') — declare one before enabling")
    if cls is LicenseClass.FREEMIUM_SAAS:
        return GateDecision(False, "freemium/SaaS services are never enabled (zero-cost rule C1)")
    if cls in (LicenseClass.NON_COMMERCIAL, LicenseClass.PROPRIETARY):
        if commercial_mode:
            return GateDecision(
                False, f"{source} licence is {cls.value} ({spdx}); blocked while COMMERCIAL_MODE=true")
        return GateDecision(True, notice=f"{source} licence is {cls.value} ({spdx}): not for commercial use")
    if cls is LicenseClass.PAID_API:
        return GateDecision(True, notice=f"a paid hosted API ({spdx}): billed per use, nothing redistributed; "
                                         "outputs are the customer's under the provider's commercial terms")
    if cls is LicenseClass.COMMUNITY:
        return GateDecision(True, notice=f"the {source} licence is a community licence ({spdx}): "
                                         "keep the notice and check the usage thresholds")
    if cls is LicenseClass.OPEN_RAIL:
        return GateDecision(True, notice=f"the {source} licence is OpenRAIL ({spdx}): commercial use is allowed, "
                                         "but its use-based restrictions must be passed on to users (Attachment A)")
    return GateDecision(True)


# ── Classifying licence text (what Ollama's /api/show returns) ──────────

_RESTRICTIVE = re.compile(
    r"non[- ]?commercial|qwen research|research (?:purposes )?only|cc-by-nc|\bcpml\b|not for commercial", re.I)


def classify_license_text(text: str) -> LicenseInfo:
    """Classify a licence text conservatively: anything we can't positively identify is ``unknown``.

    Restrictive markers are checked over the whole text first, so a permissive-looking header cannot hide
    a "non-commercial research only" clause further down.
    """
    body = (text or "").strip()
    if not body:
        return UNDECLARED
    if _RESTRICTIVE.search(body):
        spdx = "LicenseRef-Qwen-Research" if re.search("qwen research", body, re.I) else "LicenseRef-NonCommercial"
        return LicenseInfo(license_class=LicenseClass.NON_COMMERCIAL, spdx=spdx)
    head = body[:800].lower()
    if "community license agreement" in head:
        return LicenseInfo(license_class=LicenseClass.COMMUNITY, spdx="LicenseRef-Community")
    if "openrail" in head.replace(" ", "").replace("-", ""):
        return LicenseInfo(license_class=LicenseClass.OPEN_RAIL, spdx="OpenRAIL-M")
    if "apache license" in head and "2.0" in head:
        return LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="Apache-2.0")
    if "mit license" in head:
        return LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT")
    if "redistribution and use in source and binary forms" in head:
        return LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="BSD-3-Clause")
    return UNDECLARED


# ── LLM weights: what we have verified (docs/PROVIDER_VERIFICATION.md) ──────────


def normalize_model(model: str) -> str:
    """'phi4-mini' and 'phi4-mini:latest' are the same Ollama model; 'qwen3:4b' != 'qwen3:8b'."""
    name = model.strip().lower()
    return name if ":" in name else f"{name}:latest"


def _weights(cls: LicenseClass, spdx: str, note: str = "") -> LicenseInfo:
    return LicenseInfo(license_class=cls, spdx=spdx, engine=note or "model weights")


def model_license(model: str) -> LicenseInfo:
    """Weights licence for an Ollama model tag. Only verified families are listed; the rest are ``unknown``."""
    family, _, tag = normalize_model(model).partition(":")
    if family == "qwen3":
        return _weights(LicenseClass.PERMISSIVE, "Apache-2.0")
    if family == "mistral" and (tag in ("latest", "7b") or tag.startswith("7b-instruct")):
        return _weights(LicenseClass.PERMISSIVE, "Apache-2.0")
    if family == "phi4-mini":
        return _weights(LicenseClass.PERMISSIVE, "MIT")
    if family in ("llama3", "llama3.1", "llama3.2"):
        return _weights(LicenseClass.COMMUNITY, "LicenseRef-Llama-Community")
    if family == "qwen2.5" and tag.startswith("3b"):
        return _weights(LicenseClass.NON_COMMERCIAL, "LicenseRef-Qwen-Research")
    return UNDECLARED


def _combine(static: LicenseInfo, dynamic: LicenseInfo) -> LicenseInfo:
    """Merge the name-based guess with the licence text actually shipped with the weights."""
    s, d = static.effective_class, dynamic.effective_class
    if d is LicenseClass.UNKNOWN:
        return static
    if s is LicenseClass.UNKNOWN:
        return dynamic
    return dynamic if _RANK[d] >= _RANK[s] else static


@dataclass
class ModelChoice:
    model: str
    license: LicenseInfo
    skipped: list[tuple[str, str]] = field(default_factory=list)


def choose_model(
    candidates: Sequence[str], pulled: Iterable[str], license_texts: Mapping[str, str], *, commercial_mode: bool
) -> ModelChoice | None:
    """First candidate that is installed *and* licence-compatible; ``None`` if there isn't one."""
    have = {normalize_model(p) for p in pulled}
    texts = {normalize_model(k): v for k, v in license_texts.items()}
    skipped: list[tuple[str, str]] = []
    for cand in candidates:
        key = normalize_model(cand)
        if key not in have:
            skipped.append((cand, "not pulled"))
            continue
        lic = _combine(model_license(cand), classify_license_text(texts.get(key, "")))
        decision = evaluate_license(lic, commercial_mode=commercial_mode)
        if not decision.allowed:
            skipped.append((cand, decision.reason))
            continue
        return ModelChoice(model=cand, license=lic, skipped=skipped)
    return None


# ── LICENSES.json ───────────────────────────────────────


def licenses_report(
    entries: Iterable[tuple[str, str, LicenseInfo]], *, commercial_mode: bool
) -> dict[str, Any]:
    """Machine-readable bill of materials shipped next to every export."""
    components: list[dict[str, Any]] = []
    violations: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for name, kind, info in entries:
        if (name, kind) in seen:
            continue
        seen.add((name, kind))
        decision = evaluate_license(info, commercial_mode=commercial_mode)
        components.append({
            "name": name, "kind": kind, "license_class": info.effective_class.value, "spdx": info.spdx,
            "engine": info.engine, "weights_spdx": info.weights_spdx, "notice": decision.notice})
        if not decision.allowed:
            violations.append({"name": name, "reason": decision.reason})
    return {"schema": "animationforge.licenses/1", "commercial_mode": commercial_mode,
            "components": components, "violations": violations}
