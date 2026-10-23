"""forge-blender pieces that need no Blender: the stdout protocol, input schemas, Blender discovery, assets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from forge_servers.blender import runner
from forge_servers.blender.schemas import EnvironmentSpec, ShotSpec
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit


# ── protocol ────────────────────────────────────────────


def test_protocol_lines_are_parsed_and_noise_is_ignored():
    assert runner.parse_line("FORGE_PROGRESS 3 96") == ("FORGE_PROGRESS", (3, 96))
    assert runner.parse_line('FORGE_RESULT {"frames": 2}') == ("FORGE_RESULT", {"frames": 2})
    assert runner.parse_line('FORGE_ERROR {"code": "ENGINE_ERROR", "message": "x"}')[1]["code"] == "ENGINE_ERROR"
    for noise in ("Fra:1 Mem:12M | Rendering", "FORGE_RESULT {not json", "FORGE_PROGRESS x", "Blender 5.2.2"):
        assert runner.parse_line(noise) is None


def test_blender_runs_headless_with_factory_settings():
    cmd = runner.blender_command(Path("blender"), Path("job.json"))
    assert "--background" in cmd and "--factory-startup" in cmd and cmd[-2:] == ["--", "job.json"]
    assert cmd[cmd.index("--python") + 1].endswith("run.py")


# ── schemas ─────────────────────────────────────────────


def _spec() -> dict:
    return specs(demo_storyboard())[0]


def test_shot_spec_rejects_dangling_references_and_unbounded_input():
    bad = _spec()
    bad["actors"][0]["character"] = "ghost"
    with pytest.raises(ValidationError, match="unknown character"):
        ShotSpec.model_validate(bad)
    too_long = _spec()
    too_long["duration_s"] = 500
    with pytest.raises(ValidationError):
        ShotSpec.model_validate(too_long)
    colour = _spec()
    next(iter(colour["characters"].values()))["primary"] = "red"
    with pytest.raises(ValidationError):
        ShotSpec.model_validate(colour)
    extra = _spec()
    extra["shell"] = "rm -rf /"
    with pytest.raises(ValidationError):
        ShotSpec.model_validate(extra)


def test_environment_spec_accepts_the_storyboard_scene_shape():
    env = EnvironmentSpec.model_validate({"id": "s1", "name": "Workshop", "environment": "lab",
                                          "time_of_day": "night", "props": ["flask"], "concept_image": "x.png"})
    assert env.runtime() == {"id": "s1", "template": "lab", "time_of_day": "night", "props": ["flask"],
                             "accent": "#FFD166"}


# ── Blender discovery ───────────────────────────────────


@pytest.fixture
def settings_env(monkeypatch, tmp_path):
    from core import blender, config

    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    config.get_settings.cache_clear()
    blender._probe.cache_clear()
    yield monkeypatch
    config.get_settings.cache_clear()
    blender._probe.cache_clear()


def _fake_blender(tmp_path: Path, version: str) -> Path:
    if sys.platform == "win32":
        exe = tmp_path / "blender.cmd"
        exe.write_text(f"@echo Blender {version}\r\n", encoding="ascii")
    else:
        exe = tmp_path / "blender"
        exe.write_text(f"#!/bin/sh\necho 'Blender {version}'\n")
        exe.chmod(0o755)
    return exe


def test_version_is_parsed_from_blender_output():
    from core.blender import parse_version

    assert parse_version("Blender 5.2.2 LTS\n\tbuild date: 2026-09-15") == "5.2.2"
    assert parse_version("nothing here") == ""


def test_an_explicit_missing_binary_is_reported_with_the_fix(settings_env, tmp_path):
    from core.blender import find_blender

    settings_env.setenv("BLENDER_BINARY", str(tmp_path / "nope.exe"))
    from core import config

    config.get_settings.cache_clear()
    info = find_blender()
    assert not info.supported and "fetch_models.py" in info.reason


def test_an_unvalidated_release_line_is_refused_unless_overridden(settings_env, tmp_path):
    from core import config
    from core.blender import find_blender

    settings_env.setenv("BLENDER_BINARY", str(_fake_blender(tmp_path, "4.1.0")))
    config.get_settings.cache_clear()
    info = find_blender()
    assert not info.supported and info.version == "4.1.0" and "5.2" in info.reason
    settings_env.setenv("FORGE_BLENDER_ANY_VERSION", "1")
    assert find_blender().supported


def test_a_patch_release_of_the_pinned_line_is_accepted(settings_env, tmp_path):
    from core import config
    from core.blender import find_blender

    settings_env.setenv("BLENDER_BINARY", str(_fake_blender(tmp_path, "5.2.9")))
    config.get_settings.cache_clear()
    assert find_blender().supported


# ── asset library ───────────────────────────────────────


def test_hdri_selection_prefers_interior_or_exterior_then_time_of_day(monkeypatch, tmp_path):
    from forge_servers.blender import assets

    (tmp_path / "hdri").mkdir()
    entries = []
    for name, tags in (("studio", ["interior", "day"]), ("dusk", ["exterior", "evening"]),
                       ("noon", ["exterior", "day"])):
        (tmp_path / "hdri" / f"{name}.hdr").write_bytes(b"x")
        entries.append({"id": name, "kind": "hdri", "path": f"hdri/{name}.hdr", "sha256": name, "tags": tags,
                        "license": {"class": "permissive", "spdx": "CC0-1.0"}})
    (tmp_path / "manifest.json").write_text(json.dumps({"assets": entries}))
    monkeypatch.setenv("ASSET_LIBRARY", str(tmp_path))
    assets.manifest.cache_clear()
    try:
        assert assets.pick_hdri("cafe", "night")["id"] == "studio"
        assert assets.pick_hdri("park", "evening")["id"] == "dusk"
        assert assets.pick_hdri("street", "day")["id"] == "noon"
        before = assets.fingerprint()
        (tmp_path / "manifest.json").write_text(json.dumps({"assets": entries[:1]}))
        assets.manifest.cache_clear()
        assert assets.fingerprint() != before  # installing/removing assets changes the server version
        assert assets.pick_hdri("park", "day") is None  # no exterior HDRI left: render without one
    finally:
        assets.manifest.cache_clear()
