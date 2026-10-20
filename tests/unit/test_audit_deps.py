"""scripts/audit_deps.py flagging rules (the network/pip parts are exercised manually; the rules are pure)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def audit():
    spec = importlib.util.spec_from_file_location("audit_deps", ROOT / "scripts" / "audit_deps.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def row(license_text="MIT", age=400):
    return {"name": "x", "version": "1", "released": "2025-01-01", "age_days": age, "license": license_text, "flags": []}


@pytest.mark.parametrize("lic,age,expected", [
    ("MIT", 400, []),
    ("MIT", 3, ["YOUNG"]),
    ("GNU General Public License v3 (GPLv3)", 400, ["COPYLEFT"]),
    ("LGPL-2.1-or-later", 400, ["COPYLEFT"]),
    ("AGPL-3.0", 400, ["COPYLEFT"]),
    ("CC-BY-NC-4.0", 400, ["NC"]),
    ("", 400, ["UNKNOWN"]),
    ("GPL-3.0", 2, ["YOUNG", "COPYLEFT"]),
])
def test_flags(audit, lic, age, expected):
    r = row(lic, age)
    audit.flag(r, min_age_days=21)
    assert r["flags"] == expected


def test_unknown_age_is_not_flagged_young(audit):
    r = row("MIT", age=None)
    audit.flag(r, min_age_days=21)
    assert r["flags"] == []
