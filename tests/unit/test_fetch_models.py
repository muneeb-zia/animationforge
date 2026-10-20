"""scripts/fetch_models.py: the guarantees that make downloading weights safe (licence, integrity, archives)."""

from __future__ import annotations

import hashlib
import importlib.util
import zipfile
from pathlib import Path

import pytest

from core.modelstore import ModelSpec
from forge_gateway.licensing import LicenseClass, LicenseInfo

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def fm(tmp_path, monkeypatch):
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path / "config"))
    (tmp_path / "config").mkdir()
    from core import config

    config.get_settings.cache_clear()
    spec = importlib.util.spec_from_file_location("fetch_models", ROOT / "scripts" / "fetch_models.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    yield mod
    config.get_settings.cache_clear()


def spec_for(path: Path, *, sha: str | None = None, cls=LicenseClass.PERMISSIVE, **kw) -> ModelSpec:
    data = path.read_bytes()
    return ModelSpec(id="m1", purpose="test", url=path.as_uri(), sha256=sha or hashlib.sha256(data).hexdigest(),
                     sha256_source="release-digest", size_bytes=len(data), dest="m/file.bin",
                     license=LicenseInfo(license_class=cls, spdx="X"), **kw)


def test_good_download_is_installed_and_verified(fm, tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"weights" * 1000)
    assert fm.fetch(spec_for(src), commercial_mode=True)
    assert (tmp_path / "models" / "m" / "file.bin").read_bytes() == src.read_bytes()
    assert fm.fetch(spec_for(src), commercial_mode=True)  # idempotent


def test_a_wrong_hash_is_refused_and_nothing_is_installed(fm, tmp_path, capsys):
    src = tmp_path / "src.bin"
    src.write_bytes(b"tampered" * 1000)
    assert not fm.fetch(spec_for(src, sha="0" * 64), commercial_mode=True)
    assert not (tmp_path / "models" / "m" / "file.bin").exists()
    assert "sha256" in capsys.readouterr().out


def test_a_wrong_size_is_refused(fm, tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"x" * 500)
    spec = spec_for(src)
    spec.size_bytes = 499
    assert not fm.fetch(spec, commercial_mode=True)
    assert not (tmp_path / "models" / "m" / "file.bin").exists()


def test_a_non_commercial_model_is_refused_in_commercial_mode_but_allowed_otherwise(fm, tmp_path, capsys):
    src = tmp_path / "src.bin"
    src.write_bytes(b"research-only" * 100)
    spec = spec_for(src, cls=LicenseClass.NON_COMMERCIAL)
    assert not fm.fetch(spec, commercial_mode=True)
    assert "REFUSED" in capsys.readouterr().out and not (tmp_path / "models").exists()
    assert fm.fetch(spec, commercial_mode=False)


def test_zip_slip_is_rejected(fm, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../escaped.txt", "pwned")
    with pytest.raises(RuntimeError, match="unsafe path"):
        fm.safe_extract(evil, tmp_path / "out")
    assert not (tmp_path / "escaped.txt").exists()


def test_zip_bomb_is_rejected(fm, tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "MAX_EXTRACTED_BYTES", 1000)
    bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("zeros.bin", b"\0" * 100_000)
    with pytest.raises(RuntimeError, match="safety limit"):
        fm.safe_extract(bomb, tmp_path / "out")


def test_archive_install_finds_the_executable(fm, tmp_path):
    z = tmp_path / "tool.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Tool-1.0/tool.exe", "binary")
    spec = spec_for(z, archive="zip", executable="Tool-1.0/tool.exe")
    spec.dest = "tool/"
    assert fm.fetch(spec, commercial_mode=True)
    assert (tmp_path / "models" / "tool" / "Tool-1.0" / "tool.exe").exists()


def test_the_shipped_manifest_is_valid_and_every_entry_is_pinned():
    from core import config
    from core.modelstore import PENDING, load_specs

    config.get_settings.cache_clear()
    specs = load_specs()
    assert {s.id for s in specs} >= {"kokoro-v1.0-fp32", "kokoro-voices-v1.0"}
    for s in specs:
        assert len(s.sha256) == 64 or s.sha256 == PENDING, s.id
        assert s.license.effective_class is not LicenseClass.UNKNOWN, s.id
        assert s.url.startswith("https://"), s.id
