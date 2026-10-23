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


def _flaky_http_server(payload: bytes, drop_after: int):
    """HTTP server honouring Range that kills the first connection after *drop_after* bytes."""
    import http.server
    import threading

    state = {"requests": [], "dropped": False}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep test output quiet
            pass

        def do_GET(self):
            rng = self.headers.get("Range")
            state["requests"].append(rng)
            start = int(rng.split("=")[1].split("-")[0]) if rng else 0
            body = payload[start:]
            self.send_response(206 if rng else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not state["dropped"]:
                state["dropped"] = True
                self.wfile.write(body[:drop_after])
                self.wfile.flush()
                self.connection.shutdown(2)  # simulate the line dropping mid-transfer
                return
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def test_a_dropped_download_resumes_from_where_it_stopped(fm, tmp_path, monkeypatch):
    payload = bytes(range(256)) * 4000  # ~1 MB
    srv, state = _flaky_http_server(payload, drop_after=300_000)
    monkeypatch.setattr(fm.time, "sleep", lambda s: None)
    try:
        spec = ModelSpec(id="m1", purpose="t", url=f"http://127.0.0.1:{srv.server_port}/m.bin",
                         sha256=hashlib.sha256(payload).hexdigest(), sha256_source="release-digest",
                         size_bytes=len(payload), dest="m/file.bin",
                         license=LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="X"))
        assert fm.fetch(spec, commercial_mode=True)
    finally:
        srv.shutdown()
    assert (tmp_path / "models" / "m" / "file.bin").read_bytes() == payload
    assert state["requests"][0] is None and state["requests"][-1].startswith("bytes=")  # second asked for the rest
    assert not list((tmp_path / "models" / ".downloads").iterdir())  # staging cleaned up


def test_tar_xz_archives_are_extracted_safely(fm, tmp_path):
    import io
    import tarfile

    good = tmp_path / "good.tar.xz"
    with tarfile.open(good, "w:xz") as t:
        data = b"#!/bin/sh\n"
        info = tarfile.TarInfo("pkg/bin/tool")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    fm.safe_extract(good, tmp_path / "out", "tar.xz")
    assert (tmp_path / "out" / "pkg" / "bin" / "tool").read_bytes() == b"#!/bin/sh\n"

    evil = tmp_path / "evil.tar.xz"
    with tarfile.open(evil, "w:xz") as t:
        info = tarfile.TarInfo("../../escape.txt")
        info.size = 1
        t.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(RuntimeError, match="unsafe path"):
        fm.safe_extract(evil, tmp_path / "out2", "tar.xz")
