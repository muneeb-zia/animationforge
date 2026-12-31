"""The production lines as API jobs (services/orchestrator/lines.py, documentary_steps.py, episode_steps.py): which steps
each kind walks, its gates and rewinds, and a whole documentary Short walked through a fake forge that writes real files."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from core.errors import ValidationError
from services.orchestrator import documentary_steps as ds
from services.orchestrator import episode_steps as es
from services.orchestrator import graph as g
from services.orchestrator import lines
from services.orchestrator.states import PipelineStage, PipelineState
from tests.fixtures.fake_forge import FakeForge, FakeRouter

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]
ROANOKE = json.loads((ROOT / "config" / "faceless" / "roanoke.json").read_text(encoding="utf-8"))
E08 = json.loads((ROOT / "config" / "series" / "episodes" / "e08_tidy_up_time.json").read_text(encoding="utf-8"))


def ctx_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, brief: dict[str, Any], forge: FakeForge | None = None) -> g.StageContext:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from core.config import get_settings

    get_settings.cache_clear()
    state = PipelineState(project_id="p1", brief=brief)
    return g.StageContext(project_id="p1", router=FakeRouter(forge or FakeForge()), state=state)  # type: ignore[arg-type]


def walk(ctx: g.StageContext, steps: list[g.Step] | None = None) -> str | None:
    """The runner's walk without its database: run steps until a gate that is not approved (returned) or the end."""
    steps = steps or ds.DOC_STEPS
    order = {s.stage: i for i, s in enumerate(steps)}
    for step in steps:
        if ctx.state.stage != PipelineStage.CREATED and order[step.stage] <= order.get(ctx.state.stage, -1):
            continue
        if step.gate and not ctx.state.approvals.get(step.gate):
            return step.gate
        asyncio.run(step.handler(ctx))
        ctx.state.stage = step.stage
    return None


def doc_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, forge: FakeForge | None = None, doc: dict[str, Any] | None = None) -> g.StageContext:
    return ctx_for(tmp_path, monkeypatch, {"kind": "documentary", "documentary": doc or ROANOKE, "format": "9:16"}, forge)


# ── which line, which gates ──────────────────────────────


def test_each_kind_walks_its_own_line_and_anything_else_the_story_line():
    from services.orchestrator.vehicle_steps import VEHICLE_STEPS

    assert lines.steps_for({"kind": "documentary"})[0] is ds.DOC_STEPS
    assert lines.steps_for({"kind": "episode"})[0] is es.EPISODE_STEPS
    assert lines.steps_for({"kind": "vehicle"})[0] is VEHICLE_STEPS
    assert lines.steps_for({"kind": "nonsense"})[0] is g.STEPS and lines.steps_for(None)[0] is g.STEPS


def test_the_gates_come_in_each_lines_order_and_rewind_to_what_they_review():
    doc = {"kind": "documentary"}
    assert lines.gate_order(doc) == ["scenes", "takes", "preview"]
    assert [lines.rewind_for(doc, x) for x in ("scenes", "takes", "preview")] == ["STORY_DRAFTED", "SCENES_APPROVED", "SCENES_APPROVED"]
    assert lines.gate_order({"kind": "episode"}) == ["story", "characters", "scenes", "preview"]
    assert lines.rewind_for({"kind": "episode"}, "story") == "BRIEF_VALIDATED"
    assert lines.rewind_for({"kind": "story"}, "scenes") == "CHARACTERS_APPROVED"


@pytest.mark.parametrize("steps", [ds.DOC_STEPS, es.EPISODE_STEPS], ids=["documentary", "episode"])
def test_a_line_never_walks_backwards_and_ends_complete(steps):
    order = {s: i for i, s in enumerate(PipelineStage)}
    stages = [s.stage for s in steps]
    assert [order[s] for s in stages] == sorted(order[s] for s in stages) and len(set(stages)) == len(stages)
    assert stages[-1] == PipelineStage.COMPLETED and stages[0] == PipelineStage.BRIEF_VALIDATED


def test_an_episode_is_the_story_line_with_the_directors_storyboard_and_its_own_export():
    assert [s.handler for s in es.EPISODE_STEPS[:2]] == [es.validate_episode, es.write_episode]
    tail = es.EPISODE_STEPS[2:]
    assert [s.stage for s in tail] == [s.stage for s in g.STEPS[2:]]
    assert next(s for s in tail if s.stage == PipelineStage.EXPORTED).handler is es.export_episode


# ── a documentary Short, start to finish ─────────────────


def test_a_short_walks_to_its_picture_review_then_delivers_everything(tmp_path, monkeypatch):
    forge = FakeForge()
    ctx = doc_ctx(tmp_path, monkeypatch, forge)
    assert walk(ctx) == "scenes"                                         # the reviewer sees the pictures first
    assert len(ctx.state.scenes) == len(ROANOKE["plates"]) and all(Path(ctx.dir / p["concept_image"]).is_file() for p in ctx.state.scenes)
    assert ctx.state.story["seconds"] > 0 and len(ctx.state.story["lines"]) == len(ROANOKE["lines"])
    assert ctx.state.brief["format"] == "9:16" and ctx.state.brief["brief"]
    ctx.state.approvals["scenes"] = True
    assert walk(ctx) == "preview"                                        # every take passed: the takes review passes by itself
    assert ctx.state.approvals["takes"] is True and all(r["clean"] for r in ctx.state.shots)
    assert (ctx.dir / ctx.state.artifacts["preview"]).read_bytes() == b"the finished short"
    ctx.state.approvals["preview"] = True
    assert walk(ctx) is None
    out = ctx.state.final_output
    for key in ("video", "thumbnail", "contact_sheet", "upload_text", "manifest", "licenses"):
        assert (ctx.dir / out[key]).is_file(), key
    assert out["qc"]["status"] == "pass" and out["duration"] == ctx.state.story["seconds"]
    assert "Kevin MacLeod" in (ctx.dir / out["upload_text"]).read_text(encoding="utf-8")   # the music's credit goes out with it
    licences = json.loads((ctx.dir / out["licenses"]).read_text(encoding="utf-8"))
    assert "long_note_four" in json.dumps(licences) and "Z-Image Turbo" in json.dumps(licences)
    assert {a["asset_type"] for a in ctx.new_assets} >= {"story", "voice", "plate", "plate_sheet", "preview_video", "final_video", "licenses", "upload_text"}


@pytest.mark.parametrize("name, first_gate", [("moon_cars", "scenes"), ("line_911", "preview"), ("snowflake_who_stayed", "preview")])
def test_a_short_filmed_in_3d_with_real_footage_or_its_own_score_is_a_job_like_any_other(tmp_path, monkeypatch, name, first_gate):
    """The new kinds of shot worked from the script and not from the API: their tools were in no manifest, and a cartoon with nothing to paint stopped at the paint step."""
    doc = json.loads((ROOT / "config" / "faceless" / f"{name}.json").read_text(encoding="utf-8"))
    forge = FakeForge()
    ctx = doc_ctx(tmp_path, monkeypatch, forge, doc)
    assert walk(ctx) == first_gate                                       # real photographs are looked at; with no pictures there is nothing to review
    ctx.state.approvals.update(scenes=True, preview=True)
    assert walk(ctx) is None
    assert forge.count["paint_plates"] == 0 and forge.count["render_doc_shot"] == sum("world" in s for s in doc["shots"])
    assert forge.count["film_clip"] == sum("film" in s for s in doc["shots"]) and forge.count["photo_plate"] == len(doc.get("plates", {}))
    assert forge.count["write_score"] == int("score" in doc)
    licences = json.dumps(json.loads((ctx.dir / ctx.state.final_output["licenses"]).read_text(encoding="utf-8")))
    assert "unknown" not in licences


def test_a_shot_with_no_clean_take_waits_for_the_reviewer_who_picks_one(tmp_path, monkeypatch):
    forge = FakeForge(refuse={"island"})
    ctx = doc_ctx(tmp_path, monkeypatch, forge)
    walk(ctx)
    ctx.state.approvals["scenes"] = True
    assert walk(ctx) == "takes"
    row = next(r for r in ctx.state.shots if r["image"] == "island")
    assert not row["clean"] and len(row["takes"]) == 3
    assert row["chosen"] == min(range(3), key=lambda i: row["takes"][i]["badness"])  # the least bad, until someone chooses
    assert any(w.startswith("No clean take: s00") for w in ctx.state.warnings)
    other = next(i for i in range(3) if i != row["chosen"])
    row["chosen"] = other                                                # POST .../takes/s00/select
    ctx.state.approvals["takes"] = True
    assert walk(ctx) == "preview"
    finished = [a for a in forge.called("finish_clip") if Path(a["clip"]).name == Path(row["takes"][other]["clip"]).name]
    assert finished, "the shot is finished from the take the reviewer chose"


def test_a_kept_take_the_checks_doubt_still_waits_for_a_person(tmp_path, monkeypatch):
    forge = FakeForge(doubt={"ships"})
    ctx = doc_ctx(tmp_path, monkeypatch, forge)
    walk(ctx)
    ctx.state.approvals["scenes"] = True
    assert walk(ctx) == "takes"                                          # every take passed, but one is doubted
    row = next(r for r in ctx.state.shots if r["image"] == "ships")
    assert row["clean"] and len(row["takes"]) == 1 and row["doubts"] and "stripes" in row["doubts"][0]
    assert any(w.startswith("Look at the take of s02 (ships)") for w in ctx.state.warnings)
    assert forge.count["animate_plate"] == sum(1 for s in ctx.state.shots if s["takes"])   # no retake: a doubt is not a refusal
    ctx.state.approvals["takes"] = True
    assert walk(ctx) == "preview"


def test_asking_for_more_takes_films_three_more_of_each_doubtful_shot(tmp_path, monkeypatch):
    forge = FakeForge(refuse={"island"})
    ctx = doc_ctx(tmp_path, monkeypatch, forge)
    walk(ctx)
    ctx.state.approvals["scenes"] = True
    walk(ctx)
    made = forge.count["animate_plate"]
    ctx.state.feedback["takes"] = ""                                     # rejected with no note: every doubtful shot
    ctx.state.stage = PipelineStage(lines.rewind_for(ctx.state.brief, "takes"))
    assert walk(ctx) == "takes"
    row = next(r for r in ctx.state.shots if r["image"] == "island")
    assert len(row["takes"]) == 6 and forge.count["animate_plate"] == made + 3 and "takes" not in ctx.state.feedback


def test_sending_the_cut_back_naming_a_shot_refuses_its_take_and_films_another(tmp_path, monkeypatch):
    ctx = doc_ctx(tmp_path, monkeypatch)
    walk(ctx)
    ctx.state.approvals["scenes"] = True
    walk(ctx)
    before = next(r for r in ctx.state.shots if r["id"] == "s02")
    old = before["takes"][before["chosen"]]["clip"]
    ctx.state.feedback["preview"] = "the ships in s02 jump; and s01 is fine"   # s01 is a still picture: nothing to refilm
    ctx.state.approvals.pop("preview", None)
    ctx.state.stage = PipelineStage(lines.rewind_for(ctx.state.brief, "preview"))
    assert walk(ctx) == "preview"
    after = next(r for r in ctx.state.shots if r["id"] == "s02")
    assert after["takes"][0]["notes"] == ["a reviewer refused this take"] and after["takes"][after["chosen"]]["clip"] != old
    assert after["clean"] and any("s01 is a camera move on a still picture" in w for w in ctx.state.warnings)


def test_the_picture_review_repaints_what_it_names_or_else_what_the_check_flagged(tmp_path, monkeypatch):
    forge = FakeForge(flag={"village"})
    ctx = doc_ctx(tmp_path, monkeypatch, forge)
    walk(ctx)
    seed = {p["id"]: p["seed"] for p in ctx.state.scenes}
    ctx.state.feedback["scenes"] = "the ships are wrong"
    ctx.state.stage = PipelineStage(lines.rewind_for(ctx.state.brief, "scenes"))
    walk(ctx)
    now = {p["id"]: p["seed"] for p in ctx.state.scenes}
    assert [n for n in now if now[n] != seed[n]] == ["ships"]
    ctx.state.feedback["scenes"] = ""                                    # no name: the flagged plate
    ctx.state.stage = PipelineStage.STORY_DRAFTED
    walk(ctx)
    again = {p["id"]: p["seed"] for p in ctx.state.scenes}
    assert [n for n in again if again[n] != now[n]] == ["village"]
    assert any("'village': too dark" in w for w in ctx.state.warnings)


def test_a_short_the_story_review_refuses_never_records_a_voice(tmp_path, monkeypatch):
    bad = json.loads(json.dumps(ROANOKE))
    bad["lines"] = bad["lines"] * 4                                      # far over a minute
    forge = FakeForge()
    ctx = doc_ctx(tmp_path, monkeypatch, forge, bad)
    with pytest.raises(ValidationError, match="story review"):
        walk(ctx)
    assert not forge.calls


def test_a_cut_on_a_word_its_line_does_not_have_fails_for_good(tmp_path, monkeypatch):
    bad = json.loads(json.dumps(ROANOKE))
    bad["shots"][0]["until"] = [0, "zebra"]
    ctx = doc_ctx(tmp_path, monkeypatch, doc=bad)
    with pytest.raises(ValidationError, match="zebra"):
        walk(ctx)


def test_router_tools_find_each_tool_by_its_servers_manifest(tmp_path, monkeypatch):
    ctx = doc_ctx(tmp_path, monkeypatch)
    tools = ds.RouterTools(ctx)
    assert tools.capability("forge-plates", "check_take") == "plate.check_take"
    assert tools.capability("forge-comfy", "paint_plates") == "image.plates"
    assert tools.capability("forge-audio", "voice_over_music") == "audio.measure_voice"
    with pytest.raises(Exception, match="no capability"):
        tools.capability("forge-plates", "no_such_tool")


def test_notes_name_shots_and_plates_the_way_people_write_them():
    rows = [{"id": "s00", "index": 0, "image": "island"}, {"id": "s03", "index": 3, "image": "word_post"}, {"id": "s12", "index": 12, "image": "ships"}]
    assert ds.named_shots("s3 and shot 12 look off", rows) == ["s03", "s12"]
    assert ds.named_shots("the word post is blurry", rows) == ["s03"]
    assert ds.named_shots("looks great", rows) == []
    assert ds.named_plates("repaint word_post and Island", ["island", "word_post", "ships"]) == ["island", "word_post"]


# ── an episode ───────────────────────────────────────────


def ep_ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **brief: Any) -> g.StageContext:
    return ctx_for(tmp_path, monkeypatch, {"kind": "episode", "episode": E08, "format": "9:16", **brief})


def test_an_episode_needs_the_toon_cast(tmp_path, monkeypatch):
    from forge_blender_runtime import rig

    monkeypatch.setattr(rig, "PROFILE", "toy")
    with pytest.raises(ValidationError, match="FORGE_SKELETON=toon"):
        asyncio.run(es.validate_episode(ep_ctx(tmp_path, monkeypatch)))


def test_an_episode_takes_its_length_title_and_look_from_its_document(tmp_path, monkeypatch):
    from forge_blender_runtime import rig

    monkeypatch.setattr(rig, "PROFILE", "toon")
    ctx = ep_ctx(tmp_path, monkeypatch)
    asyncio.run(es.validate_episode(ctx))
    b = ctx.state.brief
    assert b["duration_seconds"] == pytest.approx(sum(float(s.get("duration") or 3) for s in E08["shots"]))
    assert (b["format"], b["style"]) == ("9:16", "vinyl_toy") and b["brief"]


@pytest.mark.parametrize(("look", "style"), [("toon", "toon"), ("a warm storybook feel", "vinyl_toy")])
def test_a_series_or_episode_can_choose_a_real_look_and_free_words_fall_back_to_the_toy_look(tmp_path, monkeypatch, look, style):
    from forge_blender_runtime import rig

    monkeypatch.setattr(rig, "PROFILE", "toon")
    ctx = ctx_for(tmp_path, monkeypatch, {"kind": "episode", "episode": {**E08, "style_guide": {"style": look}}, "format": "9:16"})
    asyncio.run(es.validate_episode(ctx))
    assert ctx.state.brief["style"] == style


def test_the_dress_rehearsal_refuses_an_episode_with_a_body_through_a_body(tmp_path, monkeypatch):
    from services.review import rehearsal

    monkeypatch.setattr(rehearsal, "faults", lambda path: ["biscuit's R arm is inside mimi's head at 1.20 s (shot 3)"])
    ctx = ep_ctx(tmp_path, monkeypatch)
    with pytest.raises(ValidationError, match="1 contact problem"):
        asyncio.run(es.write_episode(ctx))
    report = json.loads((ctx.dir / ctx.state.artifacts["contact_report"]).read_text(encoding="utf-8"))
    assert report["faults"] and not report["forced"]


def test_force_renders_anyway_and_says_so(tmp_path, monkeypatch):
    from services.review import rehearsal

    monkeypatch.setattr(rehearsal, "faults", lambda path: ["biscuit's R arm is inside mimi's head at 1.20 s (shot 3)"])
    ctx = ep_ctx(tmp_path, monkeypatch, force=True)
    asyncio.run(es.write_episode(ctx))
    assert len(ctx.state.story["shots"]) == len(E08["shots"])          # the storyboard is the director's
    assert any(w.startswith("Dress rehearsal: biscuit's R arm") for w in ctx.state.warnings)
    assert ctx.state.motion["rehearsal"]["faults"] == 1


def test_a_clean_episode_passes_the_rehearsal_quietly(tmp_path, monkeypatch):
    from services.review import rehearsal

    seen: list[Path] = []
    monkeypatch.setattr(rehearsal, "faults", lambda path: seen.append(path) or [])
    ctx = ep_ctx(tmp_path, monkeypatch)
    asyncio.run(es.write_episode(ctx))
    assert seen and json.loads(seen[0].read_text(encoding="utf-8")) == E08        # it rehearses exactly what was sent
    assert not any(w.startswith("Dress rehearsal") for w in ctx.state.warnings)
