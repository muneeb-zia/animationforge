"""scripts/verify_providers.py: the 'is every provider reachable / what licence / which version' table."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "verify_providers.py"


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")  # nothing listens -> fast refusal
    from core import config

    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def load_script():
    spec = importlib.util.spec_from_file_location("verify_providers", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_collect_reports_licence_version_and_reachability_for_every_provider(offline):
    mod = load_script()
    rows = await mod.collect()
    by_name = {r["name"]: r for r in rows}
    assert {"ollama", "template_story", "procedural2d", "local_audio", "ffmpeg", "blender", "pinoc",
            "forge-audio", "forge-assembly"} <= set(by_name)
    for r in rows:
        assert {"name", "enabled", "license_class", "spdx", "version", "status", "reachable"} <= set(r)
        assert r["license_class"] != "unknown", f"{r['name']} has no declared licence"
    assert by_name["procedural2d"]["reachable"] is True
    for server in ("forge-audio", "forge-assembly"):  # real MCP servers: started for the check, stopped after
        assert by_name[server]["reachable"] is True and by_name[server]["min_tier"] == "T0", server
    assert by_name["forge-audio"]["license_class"] == "copyleft"
    assert by_name["ollama"]["reachable"] is False  # dead port in this fixture
    # freemium SaaS stubs are present in the table but can never be switched on
    assert by_name["pinoc"]["enabled"] is False and by_name["pinoc"]["license_class"] == "freemium-saas"
    assert by_name["unity"]["enabled"] is False


def test_cli_json_output_and_exit_code(offline, tmp_path):
    env = {**__import__("os").environ, "OLLAMA_BASE_URL": "http://127.0.0.1:9", "DATA_DIR": str(tmp_path / "d")}
    out = subprocess.run([sys.executable, str(SCRIPT), "--json"], capture_output=True, text=True, env=env,
                         timeout=120, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    rows = json.loads(out.stdout)
    assert any(r["name"] == "ffmpeg" for r in rows)


def test_cli_table_output_is_readable(offline, tmp_path):
    env = {**__import__("os").environ, "OLLAMA_BASE_URL": "http://127.0.0.1:9", "DATA_DIR": str(tmp_path / "d")}
    out = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env, timeout=120,
                         cwd=ROOT)
    assert out.returncode == 0, out.stderr
    assert "PROVIDER" in out.stdout and "LICENSE" in out.stdout and "procedural2d" in out.stdout
