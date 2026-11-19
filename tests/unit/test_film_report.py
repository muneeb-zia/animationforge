"""The per-film quality report (services/review/film_report.py): what each line's checks say, the verdict, the page."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.orchestrator.states import PipelineState
from services.review import film_report

pytestmark = pytest.mark.unit


def licences(tmp_path: Path, classes: list[str], notice: str | None = None) -> str:
    path = tmp_path / "final" / "LICENSES.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"components": [{"name": f"c{i}", "license_class": c, "notice": notice if i == 0 else None} for i, c in enumerate(classes)],
                                "violations": []}), encoding="utf-8")
    return "final/LICENSES.json"


def by_name(checks):
    return {c["check"]: c for c in checks}


def test_a_clean_short_passes_every_check(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "documentary"})
    s.scenes = [{"id": "island", "notes": []}]
    s.shots = [{"id": "s00", "image": "island", "takes": [{"clip": "a"}], "chosen": 0, "clean": True, "doubts": []}]
    s.story = {"title": "Roanoke", "lines": [{"index": 0, "text": "A whole colony vanished.", "heard": 0.95}]}
    s.audio = {"voice_gap_db": 20.2}
    s.final_output = {"qc": {"status": "pass", "summary": []}, "licenses": licences(tmp_path, ["permissive"])}
    checks = by_name(film_report.checks_of(s, tmp_path))
    assert set(checks) == {"story review", "pictures", "takes", "narration", "sound", "video", "licences"}
    assert {c["status"] for c in checks.values()} == {"pass"} and film_report.verdict(list(checks.values())) == "pass"


def test_a_doubted_take_and_a_fluffed_line_make_it_a_warn(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "documentary"})
    s.shots = [{"id": "s00", "image": "island", "takes": [{"clip": "a"}], "chosen": 0, "clean": True, "doubts": ["stripes: its rows ripple 3.2 times"]},
               {"id": "s02", "image": "ships", "takes": [{"clip": "b"}, {"clip": "c"}, {"clip": "d"}], "chosen": 2, "clean": False, "doubts": []}]
    s.story = {"lines": [{"index": 1, "text": "Roanoke, fifteen eighty-seven.", "heard": 0.33}]}
    s.final_output = {"qc": {"status": "pass"}}
    checks = by_name(film_report.checks_of(s, tmp_path))
    assert checks["takes"]["status"] == "warn" and any("s00 (island): stripes" in i for i in checks["takes"]["items"])
    assert any("take 3 of 3 was used" in i for i in checks["takes"]["items"])
    assert checks["narration"]["status"] == "warn" and film_report.verdict(list(checks.values())) == "warn"


def test_a_forced_episode_fails_and_says_why(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "episode", "force": True})
    s.motion = {"rehearsal": {"faults": 2, "report": "qc/contact_v1.json"}}
    s.previs = {"walkthroughs": {"found": 1, "refused": 1, "report": "qc/walkthroughs_v1.json"}}
    s.warnings = ["Dress rehearsal: biscuit's R arm is inside mimi's head (rendered anyway: force)"]
    s.final_output = {"qc": {"status": "pass"}, "licenses": licences(tmp_path, ["permissive", "non-commercial"])}
    checks = by_name(film_report.checks_of(s, tmp_path))
    assert checks["dress rehearsal"]["status"] == "fail" and checks["dress rehearsal"]["report"] == "qc/contact_v1.json"
    assert checks["walk-throughs"]["status"] == "fail" and checks["licences"]["status"] == "fail" and checks["forced"]["status"] == "fail"
    assert film_report.verdict(list(checks.values())) == "fail"


def test_allowed_walkthroughs_and_licence_terms_are_warnings(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "episode"})
    s.motion = {"rehearsal": {"faults": 0}}
    s.previs = {"walkthroughs": {"found": 3, "refused": 0}}
    s.final_output = {"qc": {"status": "pass"}, "licenses": licences(tmp_path, ["permissive", "open-rail"], notice="pass the use restrictions on")}
    checks = by_name(film_report.checks_of(s, tmp_path))
    assert checks["walk-throughs"]["status"] == "warn" and "allowed by the episode" in checks["walk-throughs"]["summary"]
    assert checks["licences"]["status"] == "warn" and checks["dress rehearsal"]["status"] == "pass"


def test_a_check_that_could_not_run_is_said_not_hidden(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "episode"})
    s.warnings = ["Walk-throughs not checked: the animatic could not be made here (Godot is not installed)."]
    checks = by_name(film_report.checks_of(s, tmp_path))
    assert checks["dress rehearsal"]["status"] == "skipped" and checks["walk-throughs"]["status"] == "skipped"
    assert "Godot" in checks["walk-throughs"]["summary"] and checks["video"]["status"] == "skipped"


def test_the_page_escapes_everything_and_lists_the_reviews():
    s = PipelineState(project_id="p", brief={"kind": "documentary"})
    s.approvals = {"scenes": True, "preview": True}
    s.feedback = {"scenes": "<b>repaint</b> the ships"}
    s.final_output = {"qc": {"status": "pass"}}
    report = film_report.build(s, Path("."), project_id="p", title="<script>alert(1)</script>")
    text = film_report.page(report)
    assert "<script>alert" not in text and "&lt;script&gt;" in text and "&lt;b&gt;repaint" in text
    assert "scenes: approved by a person" in text and report["reviews"][0]["by"] == "a person"


def test_auto_approve_is_never_reported_as_a_person_looking(tmp_path):
    s = PipelineState(project_id="p", brief={"kind": "documentary"}, auto_approve=True)
    s.scenes = [{"id": "village", "notes": ["glitter"]}]
    s.approvals = {"scenes": True}
    s.final_output = {"qc": {"status": "pass"}}
    report = film_report.build(s, tmp_path, project_id="p", title="t")
    pictures = next(c for c in report["checks"] if c["check"] == "pictures")
    assert "auto-approve, nobody looked" in pictures["summary"] and "person" not in pictures["summary"]
    assert report["reviews"] == [{"gate": "scenes", "decision": "approved", "by": "auto-approve"}]


def test_planning_the_motion_keeps_the_dress_rehearsals_record(tmp_path):
    import asyncio

    from services.orchestrator import graph as g

    s = PipelineState(project_id="p", brief={"kind": "episode"})
    s.motion = {"rehearsal": {"faults": 0, "report": "qc/contact_v1.json"}}
    ctx = g.StageContext(project_id="p", router=None, state=s)  # type: ignore[arg-type]

    async def plan(capability, payload, **kw):
        return {"shot3d": payload["shot3d"], "actors": [{"source": "library"}], "_provider": "forge-motion",
                "qc": [{"character": "mimi", "action": "walk", "source": "library", "pass": True, "slide_p95": 0.0, "pivot_slip_p95": 0.0,
                        "penetration": 0.0, "lock_unreached_frames": 0}]}
    ctx.invoke = plan  # type: ignore[method-assign]
    asyncio.run(g._plan_motion(ctx, {"shots": [{"id": "s01", "shot3d": {}}]}))
    assert s.motion["rehearsal"]["report"] == "qc/contact_v1.json" and s.motion["shots"][0]["shot"] == "s01"
