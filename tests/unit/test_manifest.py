"""Server manifests (architecture §9.2): YAML in, validated model out; adding a server needs no code."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.hardware import Tier
from forge_gateway.manifest import ManifestError, ServerManifest, expand, load_manifests

pytestmark = pytest.mark.unit

GOOD = """
name: forge-test
version: 0.1.0
transport: stdio
command: ["${PYTHON}", "-m", "forge_servers.test"]
license: {class: permissive, spdx: MIT, engine: "Test engine (external process)"}
min_tier: T1
scores: {quality: 0.9, speed: 0.5, reliability: 0.85, consistency: 1.0}
max_concurrency: 2
capabilities:
  voice.synthesize:
    tool: synthesize
    timeout_s: 90
    progress: true
    cacheable: true
    path_args: [out_path]
    output_args: [out_path]
sandbox: {allowed_paths: ["${DATA_DIR}/projects"]}
"""


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_valid_manifest_loads_with_defaults_and_expansion(tmp_path):
    write(tmp_path, "a.yaml", GOOD)
    (m,) = load_manifests(tmp_path, {"PYTHON": sys.executable, "DATA_DIR": str(tmp_path / "data")})
    assert m.name == "forge-test" and m.transport == "stdio"
    assert m.command == [sys.executable, "-m", "forge_servers.test"]
    assert m.min_tier is Tier.T1 and m.max_concurrency == 2 and m.enabled is True
    cap = m.capabilities["voice.synthesize"]
    assert (cap.tool, cap.timeout_s, cap.cacheable, cap.progress) == ("synthesize", 90, True, True)
    assert cap.result_path_keys == ["path"]
    assert m.sandbox.allowed_paths == [str(tmp_path / "data") + "/projects"]
    assert m.license.license_class.value == "permissive" and m.healthcheck.tool == "health"


def test_unknown_variable_is_an_error_not_a_silent_empty_string():
    with pytest.raises(ManifestError):
        expand("${NOPE}/x", {"A": "1"})
    assert expand("${A}/x", {"A": "1"}) == "1/x"


@pytest.mark.parametrize("mutate,why", [
    (lambda t: t.replace("license: {class: permissive, spdx: MIT, engine: \"Test engine (external process)\"}", ""), "licence is mandatory"),
    (lambda t: t.replace("transport: stdio", "transport: carrier-pigeon"), "unknown transport"),
    (lambda t: t.replace('command: ["${PYTHON}", "-m", "forge_servers.test"]', ""), "stdio needs a command"),
    (lambda t: t.replace("min_tier: T1", "min_tier: T9"), "bad tier"),
    (lambda t: t.replace("tool: synthesize", "tool: synthesize\n    surprise: 1"), "unknown capability field"),
    (lambda t: t.replace("capabilities:", "capabilities: {}\nx:"), "no capabilities"),
    (lambda t: t.replace("max_concurrency: 2", "max_concurrency: 0"), "concurrency must be positive"),
])
def test_invalid_manifests_are_rejected_with_the_file_name(tmp_path, mutate, why):
    write(tmp_path, "bad.yaml", mutate(GOOD))
    with pytest.raises(ManifestError) as e:
        load_manifests(tmp_path, {"PYTHON": "py", "DATA_DIR": "/d"})
    assert "bad.yaml" in str(e.value), why


def test_http_transport_requires_a_url(tmp_path):
    text = GOOD.replace("transport: stdio", "transport: streamable_http").replace(
        'command: ["${PYTHON}", "-m", "forge_servers.test"]', "")
    write(tmp_path, "h.yaml", text)
    with pytest.raises(ManifestError):
        load_manifests(tmp_path, {"PYTHON": "py", "DATA_DIR": "/d"})
    write(tmp_path, "h.yaml", text + "\nurl: http://127.0.0.1:9000/mcp\n")
    (m,) = load_manifests(tmp_path, {"PYTHON": "py", "DATA_DIR": "/d"})
    assert m.url == "http://127.0.0.1:9000/mcp"


def test_duplicate_server_names_are_rejected(tmp_path):
    write(tmp_path, "a.yaml", GOOD)
    write(tmp_path, "b.yaml", GOOD)
    with pytest.raises(ManifestError):
        load_manifests(tmp_path, {"PYTHON": "py", "DATA_DIR": "/d"})


def test_the_shipped_manifests_validate():
    """config/mcp_servers/*.yaml are real files the product loads: they must always parse."""
    names = {m.name for m in load_manifests()}
    assert {"forge-audio", "forge-assembly"} <= names
    for m in load_manifests():
        assert m.license.effective_class.value != "unknown", m.name
        assert all(c.tool for c in m.capabilities.values())


def test_scores_map_onto_registry_scores():
    from forge_gateway.registry import ProviderScore

    m = ServerManifest.model_validate({
        "name": "x", "version": "1", "transport": "stdio", "command": ["p"],
        "license": {"class": "permissive", "spdx": "MIT"},
        "scores": {"quality": 0.9, "reliability": 0.7}, "capabilities": {"a.b": {"tool": "t"}}})
    s = m.scores.to_provider_score()
    assert isinstance(s, ProviderScore) and s.quality == 0.9 and s.reliability == 0.7 and s.cost == 1.0


def test_extra_top_level_fields_are_rejected():
    with pytest.raises(ValidationError):
        ServerManifest.model_validate({
            "name": "x", "version": "1", "transport": "stdio", "command": ["p"], "colour": "red",
            "license": {"class": "permissive", "spdx": "MIT"}, "capabilities": {"a.b": {"tool": "t"}}})
