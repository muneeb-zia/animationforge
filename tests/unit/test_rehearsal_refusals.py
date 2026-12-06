"""The dress rehearsal refuses what the renderer would refuse (scripts/rehearse.py ``refused``)."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def rehearse(monkeypatch):
    for name in ("FORGE_SKELETON", "PYTHONUTF8"):  # the script sets both when imported: restore them afterwards
        if name in os.environ:
            monkeypatch.setenv(name, os.environ[name])
        else:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module("rehearse")


def test_a_shot_the_renderer_would_refuse_is_a_rehearsal_fault(rehearse):
    """Regression (Ready or Not!, 6 Dec): "gait": "run" passed the rehearsal as a printed note and failed the render."""
    shot = specs(demo_storyboard())[0]
    assert rehearse.refused(shot) is None
    shot["actors"][0]["acting"] = [{"t": 0.5, "to": [0.2, 0.0], "dur": 0.4, "gait": "run"}]
    why = rehearse.refused(shot)
    assert why and why.startswith(f"{shot['id']}: the renderer refuses this shot") and "gait" in why, why
