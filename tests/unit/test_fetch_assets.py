"""scripts/fetch_assets.py: verified, licence-gated installation of the CC0 asset library."""

from __future__ import annotations

import hashlib
import json
import zipfile

import pytest
import yaml

pytestmark = pytest.mark.unit


@pytest.fixture
def fa(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("ASSET_LIBRARY", str(tmp_path / "lib"))
    (tmp_path / "config").mkdir()
    from core import config

    config.get_settings.cache_clear()
    from scripts import fetch_assets

    yield fetch_assets
    config.get_settings.cache_clear()


def write_config(tmp_path, assets):
    (tmp_path / "config" / "assets.yaml").write_text(yaml.safe_dump({"assets": assets}))


def url_asset(src, **kw):
    data = src.read_bytes()
    return {"id": "hdri-a", "kind": "hdri", "source": "url", "url": src.as_uri(), "size_bytes": len(data),
            "md5": hashlib.md5(data).hexdigest(), "dest": "hdri/a.hdr", "tags": ["interior"],  # noqa: S324
            "license": {"class": "permissive", "spdx": "CC0-1.0"}, **kw}


def test_url_asset_is_verified_pinned_and_recorded(fa, tmp_path):
    src = tmp_path / "a.hdr"
    src.write_bytes(b"radiance" * 500)
    write_config(tmp_path, [url_asset(src)])
    assert fa.main([]) == 0
    assert (tmp_path / "lib" / "hdri" / "a.hdr").read_bytes() == src.read_bytes()
    man = json.loads((tmp_path / "lib" / "manifest.json").read_text())
    (entry,) = man["assets"]
    assert entry["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest() and entry["license"]["spdx"] == "CC0-1.0"
    lock = json.loads((tmp_path / "config" / "assets.lock.json").read_text())
    assert lock["hdri-a"] == entry["sha256"]
    assert fa.main([]) == 0  # idempotent


def test_a_publisher_md5_mismatch_is_refused(fa, tmp_path):
    src = tmp_path / "a.hdr"
    src.write_bytes(b"tampered" * 500)
    write_config(tmp_path, [url_asset(src, md5="0" * 32)])
    assert fa.main([]) == 1
    assert not (tmp_path / "lib" / "hdri" / "a.hdr").exists()


def test_a_file_that_changed_since_it_was_pinned_is_refused(fa, tmp_path):
    src = tmp_path / "a.hdr"
    src.write_bytes(b"original" * 500)
    write_config(tmp_path, [url_asset(src)])
    assert fa.main([]) == 0
    (tmp_path / "lib" / "manifest.json").unlink()  # force a re-install of a changed upstream file
    src.write_bytes(b"swapped!" * 500)
    write_config(tmp_path, [url_asset(src)])
    assert fa.main([]) == 1


def test_non_commercial_assets_are_refused_in_commercial_mode(fa, tmp_path):
    src = tmp_path / "a.hdr"
    src.write_bytes(b"x" * 100)
    write_config(tmp_path, [url_asset(src, license={"class": "non-commercial", "spdx": "CC-BY-NC-4.0"})])
    assert fa.main([]) == 1
    assert not (tmp_path / "lib" / "hdri" / "a.hdr").exists()


def test_manual_assets_are_ingested_from_the_inbox_and_source_tiers_are_ignored(fa, tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    with zipfile.ZipFile(inbox / "Kit[Source].zip", "w") as z:
        z.writestr("paid.blend", b"no")
    spec = fa.AssetSpec.model_validate({
        "id": "kit", "kind": "character_kit", "source": "manual", "inbox_glob": ["Kit*.zip"],
        "dest": "kits/kit/", "archive": "zip", "license": {"class": "permissive", "spdx": "CC0-1.0"}})
    assert fa.ingest_manual(spec, inbox) is None  # only the paid tier present: still waiting
    with zipfile.ZipFile(inbox / "Kit[Standard].zip", "w") as z:
        z.writestr("glTF/Character.glb", b"glTF....")
        z.writestr("License.txt", b"CC0")
    assert fa.ingest_manual(spec, inbox) is True
    assert (tmp_path / "lib" / "kits" / "kit" / "glTF" / "Character.glb").exists()
    entry = json.loads((tmp_path / "lib" / "manifest.json").read_text())["assets"][0]
    assert entry["files"] == 2 and ".glb" in entry["formats"] and entry["archive"] == "Kit[Standard].zip"


def test_the_shipped_asset_manifest_is_valid_and_all_cc0():
    from pathlib import Path

    raw = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "assets.yaml").read_text(encoding="utf-8"))
    from scripts.fetch_assets import AssetSpec

    specs = [AssetSpec.model_validate(a) for a in raw["assets"]]
    assert specs and all(s.license.spdx == "CC0-1.0" for s in specs)
    assert all(s.md5 and s.size_bytes for s in specs if s.source == "url")
