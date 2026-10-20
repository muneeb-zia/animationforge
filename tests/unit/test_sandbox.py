"""Path sandbox: a tool call may only touch files inside the directories its manifest allows."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from core.errors import SandboxViolationError
from core.sandbox import PathSandbox, iter_path_args, validate_payload

pytestmark = pytest.mark.unit


@pytest.fixture
def box(tmp_path: Path) -> PathSandbox:
    (tmp_path / "jobs").mkdir()
    (tmp_path / "secret").mkdir()
    return PathSandbox([tmp_path / "jobs"])


def test_paths_inside_the_allowed_roots_pass(box, tmp_path):
    assert box.check(tmp_path / "jobs" / "a.wav") == (tmp_path / "jobs" / "a.wav").resolve()
    assert box.check(str(tmp_path / "jobs" / "deep" / "er" / "b.wav"))  # not-yet-existing outputs are fine


@pytest.mark.parametrize("bad", [
    "..\\secret\\x.txt", "../secret/x.txt",      # relative: ambiguous cwd, refused outright
    "",                                            # empty
    "a\x00b",                                      # NUL byte truncation trick
])
def test_relative_empty_and_nul_paths_are_refused(box, bad):
    with pytest.raises(SandboxViolationError):
        box.check(bad)


def test_dot_dot_that_escapes_is_refused(box, tmp_path):
    with pytest.raises(SandboxViolationError):
        box.check(tmp_path / "jobs" / ".." / "secret" / "x.txt")


def test_sibling_directory_with_a_common_prefix_is_not_inside(tmp_path):
    (tmp_path / "jobs").mkdir()
    (tmp_path / "jobs-evil").mkdir()
    with pytest.raises(SandboxViolationError):
        PathSandbox([tmp_path / "jobs"]).check(tmp_path / "jobs-evil" / "x")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific path forms")
@pytest.mark.parametrize("bad", ["\\\\server\\share\\x.wav", "\\\\?\\C:\\Windows\\win.ini", "\\\\.\\PhysicalDrive0",
                                 "C:\\jobs\\CON", "C:\\jobs\\x.wav:stream"])
def test_windows_unc_device_reserved_and_ads_paths_are_refused(box, bad):
    with pytest.raises(SandboxViolationError):
        box.check(bad)


def test_symlink_escaping_the_root_is_refused(box, tmp_path):
    link = tmp_path / "jobs" / "link"
    try:
        os.symlink(tmp_path / "secret", link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("cannot create symlinks here (needs privilege on Windows)")
    with pytest.raises(SandboxViolationError):
        box.check(link / "x.txt")


def test_empty_allowlist_denies_everything(tmp_path):
    with pytest.raises(SandboxViolationError):
        PathSandbox([]).check(tmp_path / "x")


def test_roundtrip_through_environment_string(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    box = PathSandbox([a, b])
    again = PathSandbox.from_env_string(box.to_env_string())
    assert again.check(a / "x") and again.check(b / "y")
    with pytest.raises(SandboxViolationError):
        again.check(tmp_path / "c" / "z")


# ── payload scanning ────────────────────────────────────


def test_iter_path_args_follows_dotted_patterns_with_wildcards():
    payload = {"out_path": "o", "music_path": None, "voice_clips": [{"path": "a", "start": 1}, {"path": "b"}],
               "other": "untouched"}
    found = dict(iter_path_args(payload, ["out_path", "music_path", "voice_clips.*.path"]))
    assert found == {"out_path": "o", "voice_clips.0.path": "a", "voice_clips.1.path": "b"}


def test_validate_payload_checks_only_declared_path_args(box, tmp_path):
    ok = {"out_path": str(tmp_path / "jobs" / "o.wav"), "text": "../../not a path"}
    validate_payload(ok, ["out_path"], box)  # `text` is free-form and must not be treated as a path
    with pytest.raises(SandboxViolationError) as e:
        validate_payload({"out_path": str(tmp_path / "secret" / "o.wav")}, ["out_path"], box)
    assert "out_path" in str(e.value)
    with pytest.raises(SandboxViolationError):
        validate_payload({"voice_clips": [{"path": str(tmp_path / "secret" / "a.wav")}]},
                         ["voice_clips.*.path"], box)
