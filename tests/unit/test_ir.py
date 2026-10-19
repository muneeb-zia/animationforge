"""AnimationIR (architecture §7): validation, canonical hashing, JSON-Patch and dirty-shot detection."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from services.ir.hashing import canonical_json, ir_hash, shot_hash, shot_hashes
from services.ir.models import AnimationIR
from services.ir.patching import PatchError, apply_patch, dirty_shots, make_patch

pytestmark = pytest.mark.unit


def raw_ir() -> dict:
    """A small but complete IR: 2 characters, 2 environments, 3 shots."""
    def shot(sid: str, start: float, env: str, chars: list[str], text: str) -> dict:
        return {
            "id": sid, "environment": env, "start_s": start, "duration_s": 4.0, "beat": f"beat {sid}",
            "camera": {"lens_mm": 35, "rig": "dolly", "keys": [
                {"t": 0, "pos": [0, -6, 1.6], "look_at": f"{chars[0]}.head"},
                {"t": 4, "pos": [0, -4, 1.5], "look_at": f"{chars[0]}.head"}]},
            "actors": [{"character": c, "mark": [i * 1.5, 0, 0], "facing": "camera", "tracks": [
                {"type": "clip", "clip": "motion://lib/idle", "t": 0, "blend": 0.3},
                {"type": "emotion", "value": "happy", "t": 0, "intensity": 0.8}]}
                for i, c in enumerate(chars)],
            "dialogue": [{"character": chars[0], "text": text, "t": 0.4}],
            "transitions": {"in": "cut", "out": "dissolve:0.5"},
            "render": {"engine": "eevee", "samples": 64, "passes": ["beauty"]},
        }

    return {
        "ir_version": "2.0",
        "project": {"id": "p-1", "title": "Test", "format": "16:9", "fps": 24, "resolution": [1280, 720],
                    "style_preset": "pixar_like", "duration_target_s": 12,
                    "brand": {"colors": ["#FF7A00"]}},
        "characters": [
            {"id": "pip", "name": "Pip", "role": "hero", "archetype": "robot",
             "base_asset": "asset://quaternius/robot_base@1.2",
             "customisation": {"proportions": {"height": 1.1, "head_scale": 1.3},
                               "materials": {"body": {"base_color": "#F2A33A", "roughness": 0.4}}},
             "voice": {"provider_voice": "legacy:male", "pitch": 0, "speed": 1.0}},
            {"id": "juno", "name": "Juno", "archetype": "creature",
             "customisation": {"materials": {"body": {"base_color": "#8338EC"}}}},
        ],
        "environments": [
            {"id": "workshop", "template": "lab", "time_of_day": "evening",
             "hdri": "asset://polyhaven/studio_small_03@1k", "lighting_preset": "warm_key_cool_rim",
             "props": [{"asset": "asset://kenney/workbench",
                        "transform": {"loc": [1, 0, 0], "rot": [0, 0, 90], "scale": 1}}]},
            {"id": "street", "template": "street", "time_of_day": "night"},
        ],
        "audio": {"music_cues": [{"start_s": 0, "mood": "hopeful", "tempo": 96}], "sfx": []},
        "shots": [
            shot("s01", 0.0, "workshop", ["pip", "juno"], "Hello there"),
            shot("s02", 4.0, "workshop", ["pip"], "Second line"),
            shot("s03", 8.0, "street", ["juno"], "Third line"),
        ],
    }


def make_ir() -> AnimationIR:
    return AnimationIR.model_validate(raw_ir())


# ── validation ──────────────────────────────────────────


def test_example_validates_and_round_trips_through_aliased_json():
    ir = make_ir()
    again = AnimationIR.model_validate(ir.to_json_dict())
    assert again == ir
    assert ir.to_json_dict()["shots"][0]["transitions"]["in"] == "cut"  # "in" alias survives


@pytest.mark.parametrize("mutate,msg", [
    (lambda r: r["characters"].append(copy.deepcopy(r["characters"][0])), "duplicate"),
    (lambda r: r["shots"][0].__setitem__("environment", "nowhere"), "environment"),
    (lambda r: r["shots"][0]["actors"][0].__setitem__("character", "ghost"), "ghost"),
    (lambda r: r["shots"][0]["dialogue"][0].__setitem__("character", "ghost"), "ghost"),
    (lambda r: r["shots"][0].__setitem__("duration_s", 0), "duration_s"),
    (lambda r: r["shots"][0].__setitem__("start_s", -1), "start_s"),
    (lambda r: r["project"].__setitem__("style_preset", "photoreal"), "style_preset"),
    (lambda r: r.__setitem__("ir_version", "1.0"), "ir_version"),
    (lambda r: r["characters"][0].__setitem__("base_asset", "http://evil.example/x.glb"), "base_asset"),
    (lambda r: r["characters"][0].__setitem__("surprise_field", 1), "surprise_field"),
    (lambda r: r["shots"][0]["transitions"].__setitem__("out", "explode"), "transitions"),
    (lambda r: r["project"]["brand"].__setitem__("colors", ["orange"]), "colors"),
])
def test_invalid_ir_is_rejected(mutate, msg):
    raw = raw_ir()
    mutate(raw)
    with pytest.raises(ValidationError) as exc:
        AnimationIR.model_validate(raw)
    assert msg in str(exc.value)


def test_environment_prop_needs_an_asset_or_a_tag():
    raw = raw_ir()
    raw["environments"][1]["props"] = [{"transform": {"loc": [0, 0, 0]}}]
    with pytest.raises(ValidationError):
        AnimationIR.model_validate(raw)
    raw["environments"][1]["props"] = [{"tag": "lamp"}]  # unresolved semantic name is fine
    assert AnimationIR.model_validate(raw).environments[1].props[0].tag == "lamp"


# ── canonical JSON / hashing ────────────────────────────


def test_canonical_json_ignores_key_order_and_int_float_spelling():
    a = {"b": 1, "a": [1.0, {"y": 2, "x": -0.0}]}
    b = {"a": [1, {"x": 0, "y": 2.0}], "b": 1.0}
    assert canonical_json(a) == canonical_json(b)


def test_canonical_json_rejects_non_finite_numbers():
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            canonical_json({"v": bad})


def test_identical_ir_gives_identical_hash_regardless_of_key_order():
    a = make_ir()
    raw = raw_ir()
    reordered = {k: raw[k] for k in reversed(list(raw))}
    reordered["shots"] = [dict(reversed(list(s.items()))) for s in raw["shots"]]
    assert ir_hash(a) == ir_hash(AnimationIR.model_validate(reordered))
    assert len(ir_hash(a)) == 64


def test_any_content_change_changes_the_ir_hash():
    base = ir_hash(make_ir())
    raw = raw_ir()
    raw["shots"][1]["dialogue"][0]["text"] = "Changed"
    assert ir_hash(AnimationIR.model_validate(raw)) != base


def test_none_valued_optional_fields_do_not_affect_the_hash():
    raw = raw_ir()
    raw["characters"][1]["base_asset"] = None  # same meaning as omitted
    assert ir_hash(AnimationIR.model_validate(raw)) == ir_hash(make_ir())


# ── per-shot hash: the cache key that makes partial re-render possible ──


def test_editing_one_dialogue_line_changes_only_that_shots_hash():
    before = shot_hashes(make_ir())
    raw = raw_ir()
    raw["shots"][1]["dialogue"][0]["text"] = "A different line"
    after = shot_hashes(AnimationIR.model_validate(raw))
    assert {k for k in before if before[k] != after[k]} == {"s02"}


def test_editing_a_character_invalidates_only_shots_that_use_it():
    before = shot_hashes(make_ir())
    raw = raw_ir()
    raw["characters"][1]["customisation"]["materials"]["body"]["base_color"] = "#00FF00"  # juno
    after = shot_hashes(AnimationIR.model_validate(raw))
    assert {k for k in before if before[k] != after[k]} == {"s01", "s03"}  # s02 only has pip


def test_editing_an_environment_invalidates_only_its_shots():
    before = shot_hashes(make_ir())
    raw = raw_ir()
    raw["environments"][1]["lighting_preset"] = "moonlit_rim"
    after = shot_hashes(AnimationIR.model_validate(raw))
    assert {k for k in before if before[k] != after[k]} == {"s03"}


def test_lengthening_a_shot_does_not_invalidate_the_shots_after_it():
    """start_s is timeline position, not render content: shifting it must not bust the cache."""
    before = shot_hashes(make_ir())
    raw = raw_ir()
    raw["shots"][0]["duration_s"] = 6.0
    raw["shots"][1]["start_s"] = 6.0
    raw["shots"][2]["start_s"] = 10.0
    after = shot_hashes(AnimationIR.model_validate(raw))
    assert {k for k in before if before[k] != after[k]} == {"s01"}


def test_global_render_settings_invalidate_every_shot():
    before = shot_hashes(make_ir())
    for field, value in (("fps", 30), ("resolution", [1920, 1080]), ("style_preset", "toon")):
        raw = raw_ir()
        raw["project"][field] = value
        after = shot_hashes(AnimationIR.model_validate(raw))
        assert all(before[k] != after[k] for k in before), field


def test_project_title_and_music_do_not_invalidate_shots():
    before = shot_hashes(make_ir())
    raw = raw_ir()
    raw["project"]["title"] = "Renamed"
    raw["audio"]["music_cues"][0]["mood"] = "tense"
    assert shot_hashes(AnimationIR.model_validate(raw)) == before


def test_provider_versions_and_asset_hashes_are_part_of_the_key():
    ir = make_ir()
    base = shot_hash(ir, "s01")
    assert shot_hash(ir, "s01", provider_versions={"forge-blender": "0.1.0"}) != base
    assert shot_hash(ir, "s01", provider_versions={"forge-blender": "0.1.0"}) == \
        shot_hash(ir, "s01", provider_versions={"forge-blender": "0.1.0"})
    h1 = shot_hash(ir, "s01", asset_hashes={"asset://kenney/workbench": "a" * 64})
    h2 = shot_hash(ir, "s01", asset_hashes={"asset://kenney/workbench": "b" * 64})
    assert h1 != h2
    # an asset only used by s01's environment does not touch s03
    assert shot_hash(ir, "s03", asset_hashes={"asset://kenney/workbench": "a" * 64}) == shot_hash(ir, "s03")


def test_unknown_shot_id_raises_keyerror():
    with pytest.raises(KeyError):
        shot_hash(make_ir(), "s99")


# ── JSON-Patch ──────────────────────────────────────────


def test_apply_patch_edits_ir_and_returns_a_new_validated_object():
    ir = make_ir()
    out = apply_patch(ir, [{"op": "replace", "path": "/shots/1/dialogue/0/text", "value": "Patched"}])
    assert out.shots[1].dialogue[0].text == "Patched"
    assert ir.shots[1].dialogue[0].text == "Second line"  # original untouched


def test_patch_can_target_aliased_fields():
    out = apply_patch(make_ir(), [{"op": "replace", "path": "/shots/0/transitions/in", "value": "dissolve:0.4"}])
    assert out.shots[0].transitions.in_ == "dissolve:0.4"


def test_failed_patch_is_atomic_and_reports_the_reason():
    ir = make_ir()
    ops = [{"op": "replace", "path": "/shots/0/beat", "value": "ok"},
           {"op": "replace", "path": "/shots/9/beat", "value": "missing shot"}]
    with pytest.raises(PatchError):
        apply_patch(ir, ops)
    assert ir.shots[0].beat == "beat s01"


def test_patch_that_yields_invalid_ir_is_rejected():
    with pytest.raises(PatchError) as e:
        apply_patch(make_ir(), [{"op": "replace", "path": "/shots/0/duration_s", "value": -2}])
    assert "duration_s" in str(e.value)
    with pytest.raises(PatchError):
        apply_patch(make_ir(), [{"op": "replace", "path": "/shots/0/environment", "value": "nowhere"}])


def test_patch_cannot_change_the_schema_version():
    with pytest.raises(PatchError):
        apply_patch(make_ir(), [{"op": "replace", "path": "/ir_version", "value": "3.0"}])


def test_make_patch_round_trips():
    old = make_ir()
    raw = raw_ir()
    raw["shots"][2]["dialogue"][0]["text"] = "Edited"
    raw["characters"][0]["name"] = "Pip II"
    new = AnimationIR.model_validate(raw)
    ops = make_patch(old, new)
    assert ops and {o["op"] for o in ops} <= {"add", "remove", "replace", "move", "copy"}
    assert apply_patch(old, ops) == new


# ── dirty-shot planning ─────────────────────────────────


def test_dirty_shots_reports_only_changed_shots_in_order():
    old = make_ir()
    new = apply_patch(old, [
        {"op": "replace", "path": "/shots/2/dialogue/0/text", "value": "x"},
        {"op": "replace", "path": "/shots/0/beat", "value": "y"}])
    assert dirty_shots(old, new) == ["s01", "s03"]
    assert dirty_shots(old, old) == []


def test_dirty_shots_includes_added_shots_but_not_removed_ones():
    old = make_ir()
    raw = raw_ir()
    new_shot = copy.deepcopy(raw["shots"][1])
    new_shot.update(id="s04", start_s=12.0)
    raw["shots"].append(new_shot)
    del raw["shots"][0]
    new = AnimationIR.model_validate(raw)
    assert dirty_shots(old, new) == ["s04"]
