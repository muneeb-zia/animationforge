"""forge-comfy workflow catalogue: versioned templates, typed parameters, and the licence gate (architecture §6.3).

The catalogue is data (JSON files), so these tests are the contract customers' own workflows must also meet.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core.errors import ErrorCode
from core.hardware import Tier
from forge_servers.comfy.catalog import Catalog, Workflow, WorkflowError
from forge_servers.common.errors import ForgeToolError

pytestmark = pytest.mark.unit
WORKFLOWS = Path(__file__).resolve().parents[2] / "forge_servers" / "comfy" / "workflows"


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return Catalog.load(WORKFLOWS)


def code_of(exc: ForgeToolError) -> str:
    return exc.code.value


# ── the shipped catalogue ───────────────────────────────


def test_every_workflow_the_spec_names_is_shipped(catalog):
    ids = {w.id for w in catalog.workflows}
    assert {"concept_art_sd15", "turnaround_sd15", "texture_tileable_sd15", "background_sd15",
            "restyle_controlnet_sd15", "concept_art_flux_dev"} <= ids


def test_graphs_are_closed_every_link_and_binding_points_at_something_real(catalog):
    """Loading validates this; the assertions document what 'valid' means."""
    for w in catalog.workflows:
        nodes = w.graph
        for nid, node in nodes.items():
            assert "class_type" in node, (w.id, nid)
            for value in node["inputs"].values():
                if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                    assert value[0] in nodes, (w.id, nid, value)
        for p in w.params.values():
            for node_id, input_name in p.bind:
                assert input_name in nodes[node_id]["inputs"], (w.id, p.name)
        assert all(o in nodes and nodes[o]["class_type"] in ("PreviewImage", "SaveImage") for o in w.outputs)


def test_the_fingerprint_changes_when_any_workflow_changes(catalog, tmp_path):
    before = catalog.fingerprint()
    assert before == Catalog.load(WORKFLOWS).fingerprint()  # stable
    for f in WORKFLOWS.glob("*.json"):
        (tmp_path / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    edited = json.loads((tmp_path / "background_sd15.json").read_text())
    edited["graph"]["5"]["inputs"]["cfg"] = 9.0  # a different default sampler setting is a different workflow
    (tmp_path / "background_sd15.json").write_text(json.dumps(edited))
    assert Catalog.load(tmp_path).fingerprint() != before


def test_loading_rejects_a_broken_workflow_with_the_file_name(tmp_path):
    good = json.loads((WORKFLOWS / "concept_art_sd15.json").read_text())
    bad = copy.deepcopy(good)
    bad["graph"]["5"]["inputs"]["model"] = ["99", 0]  # dangling link
    (tmp_path / "broken.json").write_text(json.dumps(bad))
    with pytest.raises(WorkflowError, match="broken.json.*99"):
        Catalog.load(tmp_path)
    worse = copy.deepcopy(good)
    worse["params"]["seed"]["bind"] = [["5", "no_such_input"]]
    (tmp_path / "broken.json").write_text(json.dumps(worse))
    with pytest.raises(WorkflowError, match="no_such_input"):
        Catalog.load(tmp_path)


# ── instantiating a workflow ────────────────────────────


def test_parameters_are_bound_into_the_graph_and_the_template_is_not_mutated(catalog):
    w = catalog.get("concept_art_sd15")
    snapshot = json.dumps(w.graph, sort_keys=True)
    g = w.instantiate({"prompt": "a robot", "seed": 123, "width": 640, "height": 448, "steps": 30, "cfg": 6.5},
                      tier=Tier.T1)
    assert g["2"]["inputs"]["text"] == "a robot" and g["5"]["inputs"]["seed"] == 123
    assert (g["4"]["inputs"]["width"], g["4"]["inputs"]["height"]) == (640, 448)
    assert g["5"]["inputs"]["steps"] == 30 and g["5"]["inputs"]["cfg"] == 6.5
    assert json.dumps(w.graph, sort_keys=True) == snapshot


def test_defaults_apply_and_required_parameters_are_enforced(catalog):
    w = catalog.get("concept_art_sd15")
    g = w.instantiate({"prompt": "x"}, tier=Tier.T1)
    assert g["5"]["inputs"]["steps"] == 22 and "blurry" in g["3"]["inputs"]["text"]
    with pytest.raises(ForgeToolError) as e:
        w.instantiate({}, tier=Tier.T1)
    assert code_of(e.value) == ErrorCode.INVALID_INPUT.value and "prompt" in str(e.value)


@pytest.mark.parametrize("bad", [
    {"prompt": "x", "width": 100}, {"prompt": "x", "width": 513}, {"prompt": "x", "steps": 500},
    {"prompt": "x", "seed": -1}, {"prompt": "x", "cfg": "high"}, {"prompt": "x", "sampler": "rm -rf"},
    {"prompt": "x" * 5000}, {"prompt": "x", "unknown_parameter": 1}, {"prompt": 7},
    {"prompt": "x", "seed": True},
])
def test_invalid_parameters_are_rejected_before_anything_is_sent_to_the_engine(catalog, bad):
    with pytest.raises(ForgeToolError) as e:
        catalog.get("concept_art_sd15").instantiate(bad, tier=Tier.T1)
    assert code_of(e.value) == ErrorCode.INVALID_INPUT.value


def test_the_pixel_budget_follows_the_hardware_tier(catalog):
    w = catalog.get("concept_art_sd15")
    w.instantiate({"prompt": "x", "width": 768, "height": 768}, tier=Tier.T1)  # 590k px: ok on a 4 GB card
    with pytest.raises(ForgeToolError, match="pixel"):
        w.instantiate({"prompt": "x", "width": 1024, "height": 1024}, tier=Tier.T1)
    w.instantiate({"prompt": "x", "width": 1024, "height": 1024}, tier=Tier.T2)


def test_a_workflow_above_the_workers_tier_is_refused_with_the_reason(catalog):
    with pytest.raises(ForgeToolError, match="T2") as e:
        catalog.get("restyle_controlnet_sd15").require_tier(Tier.T1)
    assert code_of(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value
    catalog.get("restyle_controlnet_sd15").require_tier(Tier.T2)


def test_unknown_workflows_are_invalid_input_and_listed(catalog):
    with pytest.raises(ForgeToolError, match="concept_art_sd15") as e:
        catalog.get("nope")
    assert code_of(e.value) == ErrorCode.INVALID_INPUT.value


# ── the licence gate ────────────────────────────────────


@pytest.fixture
def models_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    from core import config

    config.get_settings.cache_clear()
    yield tmp_path / "models"
    config.get_settings.cache_clear()


def install(models_dir: Path, *relative: str) -> None:
    for rel in relative:
        f = models_dir / "comfy-models" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"weights")


def test_flux_dev_is_refused_in_commercial_mode_even_when_the_weights_are_installed(catalog, models_dir):
    install(models_dir, "unet/flux1-dev.safetensors")
    w = catalog.get("concept_art_flux_dev")
    with pytest.raises(ForgeToolError) as e:
        w.check_models(commercial_mode=True)
    assert code_of(e.value) == ErrorCode.INVALID_INPUT.value  # the caller's choice of workflow, not an outage
    assert "FLUX.1-dev" in str(e.value) and "COMMERCIAL_MODE" in str(e.value)
    assert w.check_models(commercial_mode=False)  # private, non-commercial use may run it


def test_sd15_openrail_is_allowed_commercially_and_reports_its_notice(catalog, models_dir):
    install(models_dir, "checkpoints/v1-5-pruned-emaonly.safetensors")
    used = catalog.get("concept_art_sd15").check_models(commercial_mode=True)
    assert [m["id"] for m in used] == ["sd15-emaonly"]
    assert used[0]["effective_class"] == "open-rail" and used[0]["notice"]
    assert used[0]["license"]["weights_spdx"] == "CreativeML-OpenRAIL-M"  # a valid LicenseInfo, ready for LICENSES.json


def test_missing_weights_are_engine_unavailable_with_the_fix_command(catalog, models_dir):
    with pytest.raises(ForgeToolError) as e:
        catalog.get("concept_art_sd15").check_models(commercial_mode=True)
    assert code_of(e.value) == ErrorCode.ENGINE_UNAVAILABLE.value
    assert "fetch_models.py --only sd15-emaonly" in str(e.value)


def test_the_licence_is_checked_before_the_files_so_a_refusal_never_looks_like_an_outage(catalog, models_dir):
    with pytest.raises(ForgeToolError) as e:  # flux weights NOT installed, commercial mode: still the licence error
        catalog.get("concept_art_flux_dev").check_models(commercial_mode=True)
    assert code_of(e.value) == ErrorCode.INVALID_INPUT.value


def test_listing_marks_which_workflows_can_run_here(catalog, models_dir):
    install(models_dir, "checkpoints/v1-5-pruned-emaonly.safetensors")
    rows = {r["id"]: r for r in catalog.describe(tier=Tier.T1, commercial_mode=True)}
    assert rows["concept_art_sd15"]["available"] is True
    assert rows["restyle_controlnet_sd15"]["available"] is False and "T2" in rows["restyle_controlnet_sd15"]["reason"]
    assert rows["concept_art_flux_dev"]["available"] is False and "COMMERCIAL_MODE" in rows["concept_art_flux_dev"]["reason"]
    assert rows["concept_art_sd15"]["params"]["seed"]["type"] == "int"


def test_workflow_is_a_frozen_value(catalog):
    assert isinstance(catalog.get("background_sd15"), Workflow)
