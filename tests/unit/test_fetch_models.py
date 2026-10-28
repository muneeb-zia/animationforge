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


class _Clock:
    """Fake time: sleeping advances it, so patience can be tested without waiting."""

    def __init__(self) -> None:
        self.now = 0.0

    def sleep(self, s: float) -> None:
        self.now += s

    def monotonic(self) -> float:
        return self.now


def _unstable_network(fm, monkeypatch, payload: bytes, failures_between_chunks: int, chunk: int):
    """urlopen that serves *chunk* bytes per connection, with *failures_between_chunks* DNS failures before each."""
    import io
    import urllib.error

    clock = _Clock()
    monkeypatch.setattr(fm.time, "sleep", clock.sleep)
    monkeypatch.setattr(fm.time, "monotonic", clock.monotonic)
    state = {"fails_left": failures_between_chunks, "calls": 0}

    class Resp(io.BytesIO):
        status = 206

        def __init__(self, data: bytes, total: int):
            super().__init__(data)
            self.headers = {"Content-Length": str(total)}

    def fake_urlopen(req, timeout=0):
        state["calls"] += 1
        if state["fails_left"] > 0:
            state["fails_left"] -= 1
            raise urllib.error.URLError(OSError(11001, "getaddrinfo failed"))
        state["fails_left"] = failures_between_chunks
        rng = req.headers.get("Range")
        start = int(rng.split("=")[1].split("-")[0]) if rng else 0
        body = payload[start:]
        resp = Resp(body[:chunk], len(body))  # Content-Length promises more than we send: a dropped line
        resp.status = 206 if rng else 200
        return resp

    monkeypatch.setattr(fm.urllib.request, "urlopen", fake_urlopen)
    return clock, state


def test_a_long_outage_is_survived_as_long_as_the_download_keeps_making_progress(fm, tmp_path, monkeypatch):
    payload = bytes(range(256)) * 400
    clock, state = _unstable_network(fm, monkeypatch, payload, failures_between_chunks=12, chunk=30_000)
    dest = tmp_path / "part"
    fm.download("https://example.invalid/x", dest, len(payload))  # 12 failures per chunk: far more than 8 in a row
    assert dest.read_bytes() == payload
    assert state["calls"] > 8


def test_a_download_that_makes_no_progress_for_a_long_time_gives_up_with_a_plain_message(fm, tmp_path, monkeypatch, capsys):
    clock, state = _unstable_network(fm, monkeypatch, b"x" * 1000, failures_between_chunks=10**9, chunk=0)
    spec = ModelSpec(id="m1", purpose="t", url="https://example.invalid/x", sha256="0" * 64, sha256_source="release-digest",
                     size_bytes=1000, dest="m/file.bin", license=LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="X"))
    assert fm.fetch(spec, commercial_mode=True) is False  # no traceback
    out = capsys.readouterr().out
    assert "internet" in out and "run the same command again" in out
    assert clock.now >= fm.NO_PROGRESS_LIMIT_S  # it really was patient first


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


# ── Phase 3: driver-aware alternatives, tiers, optional/gated entries, 7z ──


def mk(id_: str, **kw) -> ModelSpec:
    base = dict(id=id_, purpose="t", url="file:///x", sha256="0" * 64, sha256_source="release-digest", size_bytes=10,
                dest=f"m/{id_}", license=LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="X"))
    return ModelSpec(**{**base, **kw})


COMFY = [mk("comfy-cu130", group="comfyui", min_nvidia_driver=580.0, min_tier="T1"),
         mk("comfy-cu126", group="comfyui", min_nvidia_driver=560.76, min_tier="T1")]


@pytest.mark.parametrize(("driver", "expected"), [(591.0, "comfy-cu130"), (580.0, "comfy-cu130"), (579.99, "comfy-cu126"),
                                                  (566.07, "comfy-cu126"), (560.76, "comfy-cu126")])
def test_the_newest_build_this_driver_can_run_is_chosen(fm, driver, expected):
    chosen, notes = fm.select_for_install(COMFY, tier=fm.Tier.T1, driver=driver)
    assert [s.id for s in chosen] == [expected] and not notes


def test_a_driver_that_is_too_old_for_every_build_says_what_to_install(fm):
    chosen, notes = fm.select_for_install(COMFY, tier=fm.Tier.T1, driver=531.0)
    assert chosen == [] and "560.76" in notes[0] and "531" in notes[0]


def test_an_unknown_driver_picks_the_most_compatible_build_and_says_so(fm):
    chosen, notes = fm.select_for_install(COMFY, tier=fm.Tier.T1, driver=None)
    assert [s.id for s in chosen] == ["comfy-cu126"] and "driver" in notes[0].lower()


def test_default_installs_skip_optional_gated_and_too_big_for_this_gpu(fm):
    specs = [mk("always"), mk("sd", min_tier="T1"), mk("controlnet", min_tier="T2", optional=True),
             mk("flux", min_tier="T3", optional=True, gated=True), mk("bigcard", min_tier="T2")]
    chosen, _ = fm.select_for_install(specs, tier=fm.Tier.T1, driver=566.07)
    assert [s.id for s in chosen] == ["always", "sd"]
    everything, _ = fm.select_for_install(specs, tier=fm.Tier.T3, driver=566.07, include_optional=True)
    assert {s.id for s in everything} == {"always", "sd", "controlnet", "flux", "bigcard"}


def test_a_cpu_only_worker_installs_no_gpu_weights(fm):
    chosen, _ = fm.select_for_install([mk("sd", min_tier="T1"), mk("tiny")], tier=fm.Tier.T0, driver=None)
    assert [s.id for s in chosen] == ["tiny"]


def test_a_gated_download_is_refused_with_manual_instructions_even_when_named(fm, capsys):
    spec = mk("flux", gated=True, url="https://example.com/flux.safetensors")
    assert not fm.fetch(spec, commercial_mode=False)
    out = capsys.readouterr().out
    assert "GATED" in out and "https://example.com/flux.safetensors" in out and "m/flux" in out


def test_the_shipped_manifest_offers_comfyui_for_both_cuda_generations_and_gates_flux():
    from core.modelstore import load_specs

    specs = {s.id: s for s in load_specs()}
    assert {"comfyui-0.39.0-windows-cu130", "comfyui-0.39.0-windows-cu126", "sd15-emaonly", "flux1-dev"} <= set(specs)
    assert specs["comfyui-0.39.0-windows-cu130"].min_nvidia_driver == 580.0
    assert specs["comfyui-0.39.0-windows-cu126"].min_nvidia_driver == 560.76
    assert specs["flux1-dev"].gated and specs["flux1-dev"].optional and specs["flux1-dev"].license.effective_class.value == "non-commercial"
    assert specs["sd15-emaonly"].license.effective_class.value == "open-rail"


def test_flux_is_refused_by_the_licence_gate_in_commercial_mode_before_gating_is_even_mentioned(fm, capsys, monkeypatch):
    from core import config
    from core.modelstore import load_specs

    monkeypatch.setenv("CONFIG_DIR", str(ROOT / "config"))  # the real manifest, not the fixture's empty folder
    config.get_settings.cache_clear()

    flux = next(s for s in load_specs() if s.id == "flux1-dev")
    assert not fm.fetch(flux, commercial_mode=True)
    assert "REFUSED" in capsys.readouterr().out


def _can_write_7z(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("tar"):
        return False
    probe = tmp_path / "probe"
    probe.mkdir()
    (probe / "a.txt").write_text("x")
    r = subprocess.run(["tar", "--format", "7zip", "-cf", str(tmp_path / "probe.7z"), "-C", str(probe), "."],
                       capture_output=True)
    return r.returncode == 0 and (tmp_path / "probe.7z").exists()


def test_7z_archives_are_extracted_with_the_executable_in_place(fm, tmp_path):
    import subprocess

    if not _can_write_7z(tmp_path):
        pytest.skip("this tar cannot write 7z archives")
    src = tmp_path / "pkg" / "portable" / "python_embeded"
    src.mkdir(parents=True)
    (src / "python.exe").write_bytes(b"MZ fake interpreter")
    (tmp_path / "pkg" / "portable" / "ComfyUI").mkdir()
    (tmp_path / "pkg" / "portable" / "ComfyUI" / "main.py").write_text("print('hi')")
    archive = tmp_path / "comfy.7z"
    subprocess.run(["tar", "--format", "7zip", "-cf", str(archive), "-C", str(tmp_path / "pkg"), "."], check=True)
    spec = ModelSpec(id="comfy", purpose="t", url=archive.as_uri(), sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                     sha256_source="release-digest", size_bytes=archive.stat().st_size, dest="comfyui/", archive="7z",
                     executable="portable/python_embeded/python.exe",
                     license=LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="X"))
    assert fm.fetch(spec, commercial_mode=True)
    assert (tmp_path / "models" / "comfyui" / "portable" / "ComfyUI" / "main.py").read_text() == "print('hi')"
    assert fm.installed(spec)


def test_a_7z_that_expands_beyond_its_limit_is_removed_and_refused(fm, tmp_path):
    import subprocess

    if not _can_write_7z(tmp_path):
        pytest.skip("this tar cannot write 7z archives")
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "big.bin").write_bytes(b"\0" * 200_000)
    archive = tmp_path / "bomb.7z"
    subprocess.run(["tar", "--format", "7zip", "-cf", str(archive), "-C", str(pkg), "."], check=True)
    with pytest.raises(RuntimeError, match="safety limit"):
        fm.safe_extract(archive, tmp_path / "out", "7z", max_bytes=1000)
    assert not (tmp_path / "out" / "big.bin").exists()


def test_7z_member_names_that_escape_the_target_are_refused_before_extracting(fm, tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "_list_7z", lambda archive: ["ok/file.txt", "../../escape.txt"])
    ran = []
    monkeypatch.setattr(fm.subprocess, "run", lambda *a, **k: ran.append(a))
    with pytest.raises(RuntimeError, match="unsafe path"):
        fm.safe_extract(tmp_path / "x.7z", tmp_path / "out", "7z")
    assert ran == []  # nothing was extracted


def test_only_accepts_ids_groups_and_repeats(fm, capsys):
    """Regression: ``--only <id>`` crashed (model specs are not hashable) and never reached the download."""
    import shutil

    from core import config

    shutil.copy(ROOT / "config" / "models.yaml", Path(config.get_settings().config_dir) / "models.yaml")
    assert fm.main(["--only", "sd15-emaonly", "sd15-emaonly", "--list"]) == 0
    assert capsys.readouterr().out.count("sd15-emaonly") == 1
    assert fm.main(["--only", "comfyui", "--list"]) == 0
    assert fm.main(["--only", "no-such-model"]) == 2
