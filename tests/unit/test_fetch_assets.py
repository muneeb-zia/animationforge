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


def test_the_shipped_asset_manifest_is_valid_and_commercially_licensed():
    from pathlib import Path

    raw = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "assets.yaml").read_text(encoding="utf-8"))
    from scripts.fetch_assets import AssetSpec

    specs = [AssetSpec.model_validate(a) for a in raw["assets"]]
    # CC0 first; Apache-2.0 / OFL fonts; CC-BY only with the credit recorded (it ships in LICENSES.json)
    assert specs and all(s.license.spdx in ("CC0-1.0", "Apache-2.0", "OFL-1.1", "LicenseRef-NASA-media") or (
        s.license.spdx.startswith("CC-BY-") and "-SA" not in s.license.spdx and "-NC" not in s.license.spdx
        and "CREDIT REQUIRED" in s.license.engine) for s in specs)
    assert all((s.md5 or s.sha256) and s.size_bytes for s in specs if s.source == "url")
    motion = [s for s in specs if s.kind == "motion_library"]
    assert len(motion) == 2 and all(s.source == "url" and s.sha256 and s.archive == "zip" for s in motion)


def zip_asset(tmp_path, **kw):
    src = tmp_path / "pack.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Pack/Anim.glb", b"glTF" * 100)
        z.writestr("Pack/License.txt", b"CC0")
    data = src.read_bytes()
    return src, {"id": "pack", "kind": "motion_library", "source": "url", "url": src.as_uri(), "archive": "zip",
                 "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "dest": "packs/pack/",
                 "license": {"class": "permissive", "spdx": "CC0-1.0"}, **kw}


def test_a_url_archive_is_verified_against_its_pinned_sha256_and_unpacked(fa, tmp_path, monkeypatch):
    built = []
    monkeypatch.setattr(fa, "build_motion_library", lambda: built.append(True) or 0)
    _, spec = zip_asset(tmp_path)
    write_config(tmp_path, [spec])
    assert fa.main([]) == 0
    assert (tmp_path / "lib" / "packs" / "pack" / "Pack" / "Anim.glb").exists()
    entry = json.loads((tmp_path / "lib" / "manifest.json").read_text())["assets"][0]
    assert entry["files"] == 2 and entry["sha256"] == spec["sha256"]
    assert built == [True]  # a newly installed motion pack (re)builds the retargeted library


def test_a_url_archive_whose_sha256_differs_from_the_config_is_refused(fa, tmp_path, monkeypatch):
    monkeypatch.setattr(fa, "build_motion_library", lambda: 0)
    _, spec = zip_asset(tmp_path, sha256="0" * 64)
    write_config(tmp_path, [spec])
    assert fa.main([]) == 1
    assert not (tmp_path / "lib" / "packs").exists()
    assert not (tmp_path / "config" / "assets.lock.json").exists()  # a refused file is never pinned
