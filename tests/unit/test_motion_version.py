"""A planner fix must reach a film made again: the motion server's version, part of every cache key, covers the
planner's code and the runtime it plans with (on 4 Dec The Last Cookie was served plans cached before the give fix)."""
from __future__ import annotations

from forge_blender_runtime import RUNTIME_VERSION
from services.motion import version as mv


def test_the_plan_version_names_the_planner_code_and_the_runtime():
    fp = mv.source_fingerprint()
    assert len(fp) == 10 and int(fp, 16) >= 0
    assert mv.plan_version() == f"plan-{fp}+rt-{RUNTIME_VERSION}"


def test_the_planner_itself_is_in_the_fingerprint():
    assert (mv.HERE / "planner.py").is_file()
    assert mv.source_fingerprint() != mv.source_fingerprint(mv.HERE / "missing")


def test_an_edit_changes_the_fingerprint_and_line_endings_do_not(tmp_path):
    (tmp_path / "planner.py").write_bytes(b"GIVE_HOLD = 0.15\n")
    before = mv.source_fingerprint(tmp_path)
    (tmp_path / "planner.py").write_bytes(b"GIVE_HOLD = 0.15\r\n")
    assert mv.source_fingerprint(tmp_path) == before  # a CRLF checkout keeps its cache
    (tmp_path / "planner.py").write_bytes(b"GIVE_HOLD = 0.30\n")
    edited = mv.source_fingerprint(tmp_path)
    assert edited != before
    (tmp_path / "new_module.py").write_bytes(b"")
    assert mv.source_fingerprint(tmp_path) not in (before, edited)  # a new module counts too
