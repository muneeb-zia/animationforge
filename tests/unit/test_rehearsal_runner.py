"""The rehearsal's own process: when it dies before saying anything, the error still says how it died."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from services.review import rehearsal

pytestmark = pytest.mark.unit


def _fake(returncode: int, stdout: str = "", stderr: str = ""):
    def run(args, **_kw):
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=stderr)
    return run


def test_a_rehearsal_that_dies_silently_reports_its_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rehearsal.subprocess, "run", _fake(-1073741502))  # STATUS_DLL_INIT_FAILED
    with pytest.raises(rehearsal.RehearsalError, match=r"exited with code -1073741502 \(0xc0000142\)"):
        rehearsal._run(Path("episode_v1.json"))


def test_a_rehearsal_that_crashes_reports_what_it_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rehearsal.subprocess, "run", _fake(1, stderr="Traceback ...\nValueError: no shots\n"))
    with pytest.raises(rehearsal.RehearsalError, match="ValueError: no shots"):
        rehearsal._run(Path("episode_v1.json"))


def test_a_finished_rehearsal_returns_its_faults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rehearsal.subprocess, "run", _fake(0, stdout='FAULTS []\nWALKTHROUGHS {"ok": true}\n'))
    assert rehearsal._run(Path("episode_v1.json")) == {"FAULTS": [], "WALKTHROUGHS": {"ok": True}}
