"""forge-previs without the engine: protocol parsing, the generated Godot project, and document validation."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core.godot import parse_version
from forge_servers.previs import runner
from forge_servers.previs.schemas import PrevisDoc, check_tracks
from services.previs import compile as pc
from tests.fixtures.story3d import demo_storyboard, specs

pytestmark = pytest.mark.unit


def compiled():
    spec = specs(demo_storyboard())[0]
    spec["duration_s"] = 1.0
    spec["camera"]["keys"] = spec["camera"]["keys"][:1]
    return pc.compile_previs([pc.ShotInput(spec, 0.0)], fps=12, size=(320, 180))


def test_godot_versions_parse_from_the_engines_own_output():
    assert parse_version("4.7.2.stable.official.ed1daf0bf") == "4.7.2"
    assert parse_version("4.8.beta1.official.abc") == "4.8"
    assert parse_version("4.7.2.rc2.official") == "4.7.2"
    assert parse_version("Godot Engine v3.6") == ""


def test_the_engines_stdout_protocol_is_parsed_and_everything_else_is_ignored():
    assert runner.parse_line("PREVIS_PROGRESS 24 192") == ("PREVIS_PROGRESS", (24, 192))
    assert runner.parse_line("PREVIS_DONE 192") == ("PREVIS_DONE", 192)
    assert runner.parse_line("PREVIS_READY 192") == ("PREVIS_READY", 192)
    assert runner.parse_line("PREVIS_ERROR cannot open previs.json") == ("PREVIS_ERROR", "cannot open previs.json")
    assert runner.parse_line("PREVIS_PROGRESS 24") is None and runner.parse_line("PREVIS_DONE x") is None
    assert runner.parse_line("Godot Engine v4.7.2 - https://godotengine.org") is None


def test_the_generated_project_has_the_animatics_size_and_the_cheap_renderer():
    text = runner.project_settings(854, 480)
    assert "viewport_width=854" in text and "viewport_height=480" in text
    assert 'renderer/rendering_method="gl_compatibility"' in text
    assert "{" not in text  # every placeholder was filled


def test_the_engine_command_renders_fixed_rate_frames_off_screen_with_a_watchdog(tmp_path):
    cmd = runner.godot_command(Path("godot"), tmp_path / "p", tmp_path / "f", fps=12, frames=192)
    assert ["--fixed-fps", "12"] == cmd[cmd.index("--fixed-fps"):cmd.index("--fixed-fps") + 2]
    assert "--write-movie" in cmd and cmd[cmd.index("--quit-after") + 1] == "252"
    assert cmd[cmd.index("--rendering-method") + 1] == "gl_compatibility"
    assert cmd[cmd.index("--position") + 1].startswith("-")  # the window opens off-screen


def test_the_player_script_speaks_the_protocol_the_runner_listens_for():
    gd = (runner.RUNTIME_DIR / "main.gd").read_text(encoding="utf-8")
    for tag in ("PREVIS_READY", "PREVIS_PROGRESS", "PREVIS_DONE", "PREVIS_ERROR"):
        assert tag in gd
    assert "res://previs.json" in gd and "res://tracks.bin" in gd


def test_a_compiled_previs_validates_and_its_binary_matches():
    c = compiled()
    doc = PrevisDoc.model_validate(c.document)
    assert check_tracks(doc, c.document, len(c.tracks)) is None


@pytest.mark.parametrize("break_it", [
    lambda d: d.update(schema="something/else"),
    lambda d: d.update(fps=0),
    lambda d: d.update(width=100000),
    lambda d: d["shots"].clear(),
    lambda d: d["shots"][0].update(sky="blue"),
    lambda d: d["shots"][0].update(frames=0),
    lambda d: d["parts"][0].update(shape="torus"),
    lambda d: d["parts"][0].update(size=[1e9]),
    lambda d: d["shots"][0]["chars"][0]["colors"].update(primary="#12"),
])
def test_malformed_documents_are_rejected_before_the_engine_starts(break_it):
    doc = copy.deepcopy(compiled().document)
    break_it(doc)
    with pytest.raises(ValueError):
        PrevisDoc.model_validate(doc)


def test_a_binary_that_does_not_match_the_document_is_named_as_such():
    c = compiled()
    doc = PrevisDoc.model_validate(c.document)
    assert "floats" in check_tracks(doc, c.document, len(c.tracks) - 4)
    bad = json.loads(json.dumps(c.document))
    bad["frames"] += 1
    assert "frame counts" in check_tracks(PrevisDoc.model_validate(bad), bad, len(c.tracks))
    bad2 = json.loads(json.dumps(c.document))
    bad2["floats_per_char"] = 7
    assert "parts" in check_tracks(PrevisDoc.model_validate(bad2), bad2, len(c.tracks))
