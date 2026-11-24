"""Forge Monitor's readers: a job's progress and time left from what it prints, its log found through shell variables, and
the task list rebuilt from Claude's own updates."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_PATH = Path(__file__).resolve().parents[2] / "tools" / "monitor" / "monitor.py"
_spec = importlib.util.spec_from_file_location("forge_monitor", _PATH)
assert _spec and _spec.loader
mon = importlib.util.module_from_spec(_spec)
sys.modules["forge_monitor"] = mon
_spec.loader.exec_module(mon)


def test_a_reel_counts_finished_films_and_predicts_the_rest_from_the_pace_so_far():
    text = '  0s  Final render  [running]\n "film": "a.mp4",\n "film": "b.mp4",\n    12s  Building scenes  [running]\n'
    p = mon.progress("python scripts/make_reel.py --render --only r1,r2,r3,r4", text, elapsed=600.0)
    assert (p["done"], p["total"]) == (2, 4) and p["fraction"] == 0.5
    assert p["eta"] == pytest.approx(600.0) and p["stage"] == "Building scenes"


def test_tests_tqdm_bars_and_exact_progress_lines_are_read():
    p = mon.progress("python -m pytest -q", "......  [ 40%]\n", elapsed=100.0)
    assert p["fraction"] == 0.4 and p["eta"] == pytest.approx(150.0)
    bar = mon.progress("snapshot_download", "Fetching 13 files:  69%|######9   | 9/13 [00:02<01:30,  4.35it/s]", elapsed=2.0)
    assert bar["fraction"] == 0.69 and bar["eta"] == 90.0
    exact = mon.progress("python my_job.py", "PROGRESS 3/12\n", elapsed=30.0)
    assert (exact["done"], exact["total"], exact["eta"]) == (3, 12, 90.0)
    assert mon.progress("python other.py", "hello", elapsed=5.0) == {}


def test_voice_design_counts_the_takes_on_disk_and_times_the_rest_by_the_mean_take(tmp_path, monkeypatch):
    monkeypatch.setattr(mon, "ROOT", tmp_path)
    out = tmp_path / "data" / "vd"
    out.mkdir(parents=True)
    for name in ("mimi_1.wav", "tobi_1.wav"):
        (out / name).write_bytes(b"x")
    cmd = "tools/voicedesign/.venv/Scripts/python.exe -I tools/voicedesign/design.py --out data/vd --only mimi,tobi --takes 2"
    p = mon.progress(cmd, '{"take": 1, "took": 600.0}\n{"take": 1, "took": 700.0}\n', elapsed=1300.0)
    assert (p["done"], p["total"]) == (2, 4) and p["eta"] == pytest.approx(1300.0)


def test_a_log_named_through_a_shell_variable_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(mon, "ROOT", tmp_path)
    log = tmp_path / "data" / "reel.log"
    log.parent.mkdir()
    log.write_text("x")
    cmd = f'M="{tmp_path.as_posix()}"; python run.py > "$M/data/reel.log" 2>&1; echo done > /dev/null'
    assert mon.logs_of(cmd) == [log]
    assert mon.expand('R="/c/Users/me"; ls "$R/x"').endswith('"C:/Users/me/x"')


def test_the_task_list_follows_claudes_updates_and_finished_jobs_are_noticed(tmp_path):
    log = tmp_path / "s.jsonl"
    rows = [
        {"type": "assistant", "timestamp": "2026-11-24T10:00:00Z", "sessionId": "s1", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "mcp__ccd_turn__update_plan",
             "input": {"items": [{"content": "one", "status": "in_progress"}, {"content": "two", "status": "pending"}]}},
            {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "sleep 9", "description": "Wait a bit",
                                                                       "run_in_background": True}}]}},
        {"type": "user", "timestamp": "2026-11-24T10:00:01Z", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b", "content": "Command running in background with ID: bx1. Output is"}]}},
        {"type": "assistant", "timestamp": "2026-11-24T10:00:05Z", "message": {"content": [
            {"type": "tool_use", "id": "c", "name": "mcp__ccd_turn__update_plan", "input": {"advance": True}}]}},
        {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-11-24T10:00:10Z",
         "content": "<task-notification>\n<task-id>bx1</task-id>\n<status>completed</status>\n</task-notification>"},
        {"type": "user", "timestamp": "2026-11-24T10:01:00Z", "message": {"content": "Make the cat bigger please"}},
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    s = mon.Session(log)
    s.poll()
    assert [p["status"] for p in s.plan] == ["completed", "in_progress"]
    assert s.tasks["bx1"]["status"] == "done" and s.tasks["bx1"]["what"] == "Wait a bit"
    assert s.calls["b"]["end"] is not None and s.calls["b"]["tool"] == "Bash"
    assert s.brief == "Make the cat bigger please"
    assert s.session_id == "s1"
