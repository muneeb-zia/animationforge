"""Versioned ComfyUI workflow templates (architecture §6.3).

A workflow is a JSON file: a ComfyUI *API-format* graph plus the metadata the product needs and ComfyUI does not
have — a version, the weights it loads (so the licence gate can refuse it), the minimum hardware tier, and a typed,
bounded parameter list that says which node input each parameter drives.

Why templates instead of "send whatever graph the caller likes":
* **safety** — a caller (or an LLM upstream of one) can only turn the knobs the template exposes, each with bounds;
  it cannot swap in another checkpoint, add a node, or point a loader at an arbitrary path;
* **licensing** — every workflow names its models; a non-commercial model makes the whole workflow unavailable while
  ``COMMERCIAL_MODE=true`` (FLUX.1-dev is the shipped example);
* **reproducibility** — the catalogue fingerprint is part of the server version, so editing a template invalidates
  exactly the cached images that depended on it.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.errors import AnimationForgeError, ErrorCode
from core.hardware import Tier
from core.modelstore import get_spec, models_root
from forge_gateway.licensing import evaluate_license
from forge_servers.common.errors import ForgeToolError, invalid, unavailable

SCHEMA = "animationforge.workflow/1"
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,119}$")
OUTPUT_NODES = ("PreviewImage", "SaveImage")

# Pixels one image may have on each tier. SD 1.5 at 768x768 fits a 4 GB card; bigger belongs on bigger cards.
PIXEL_BUDGET = {Tier.T0: 512 * 512, Tier.T1: 768 * 768, Tier.T2: 1024 * 1024, Tier.T3: 1536 * 1536}


class WorkflowError(AnimationForgeError):
    """A workflow file is malformed or inconsistent (fails at server start, never mid-render)."""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    type: str  # int | float | str | enum | image
    bind: tuple[tuple[str, str], ...]
    default: Any = None
    required: bool = False
    min: float | None = None
    max: float | None = None
    multiple_of: int | None = None
    choices: tuple[str, ...] = ()
    max_len: int = 0

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type, "required": self.required, "default": self.default}
        for key in ("min", "max", "multiple_of", "max_len"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.choices:
            out["choices"] = list(self.choices)
        return out

    def coerce(self, value: Any, workflow: str) -> Any:
        def bad(why: str) -> ForgeToolError:
            return invalid(f"workflow '{workflow}': parameter '{self.name}' {why}")

        if self.type == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise bad("must be an integer")
        elif self.type == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise bad("must be a number")
            value = float(value)
        elif self.type in ("str", "enum", "image"):
            if not isinstance(value, str):
                raise bad("must be a string")
        if self.type == "str" and self.max_len and len(value) > self.max_len:
            raise bad(f"is {len(value)} characters; the limit is {self.max_len}")
        if self.type == "enum" and value not in self.choices:
            raise bad(f"must be one of {', '.join(self.choices)}")
        if self.type == "image" and not _FILENAME.match(value):
            raise bad("must be a plain file name (upload the image first)")
        if self.type in ("int", "float"):
            if self.min is not None and value < self.min:
                raise bad(f"must be >= {self.min:g}")
            if self.max is not None and value > self.max:
                raise bad(f"must be <= {self.max:g}")
            if self.multiple_of and value % self.multiple_of:
                raise bad(f"must be a multiple of {self.multiple_of}")
        return value


@dataclass(frozen=True)
class ModelRef:
    id: str
    file: str  # path inside ComfyUI's model folders, e.g. checkpoints/v1-5-pruned-emaonly.safetensors


@dataclass(frozen=True)
class Workflow:
    id: str
    version: str
    description: str
    min_tier: Tier
    models: tuple[ModelRef, ...]
    params: dict[str, ParamSpec]
    outputs: tuple[str, ...]
    graph: dict[str, Any]
    post: tuple[str, ...] = ()
    experimental: bool = False
    source: str = ""
    max_pixels: int = 0  # a model built for a size above the tier's SD 1.5 budget says so itself (0: the tier's budget)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    # ── hardware ──────────────────────────────────────

    def require_tier(self, tier: Tier) -> None:
        if tier < self.min_tier:
            raise unavailable(f"workflow '{self.id}' needs hardware tier {self.min_tier.name} "
                              f"(this worker is {tier.name})")

    # ── parameters -> graph ───────────────────────────

    def instantiate(self, values: dict[str, Any], *, tier: Tier) -> dict[str, Any]:
        unknown = sorted(set(values) - set(self.params))
        if unknown:
            raise invalid(f"workflow '{self.id}' has no parameter(s) {', '.join(unknown)}; "
                          f"it accepts {', '.join(sorted(self.params))}")
        resolved: dict[str, Any] = {}
        for name, spec in self.params.items():
            if name in values and values[name] is not None:
                resolved[name] = spec.coerce(values[name], self.id)
            elif spec.required:
                raise invalid(f"workflow '{self.id}': parameter '{name}' is required")
            else:
                resolved[name] = spec.default
        if "width" in resolved and "height" in resolved:
            budget = self.max_pixels or PIXEL_BUDGET[tier]
            if resolved["width"] * resolved["height"] > budget:
                raise invalid(f"workflow '{self.id}': {resolved['width']}x{resolved['height']} exceeds the "
                              f"{budget:,}-pixel budget of tier {tier.name}")
        graph = copy.deepcopy(self.graph)
        for name, spec in self.params.items():
            for node_id, input_name in spec.bind:
                graph[node_id]["inputs"][input_name] = resolved[name]
        return graph

    # ── models and licences ───────────────────────────

    def _specs(self) -> list[Any]:
        specs = []
        for ref in self.models:
            try:
                specs.append(get_spec(ref.id))
            except KeyError as exc:
                raise ForgeToolError(ErrorCode.ENGINE_ERROR, f"workflow '{self.id}' names unknown model '{ref.id}' "
                                                             "(catalogue and config/models.yaml disagree)") from exc
        return specs

    def check_licenses(self, *, commercial_mode: bool) -> list[tuple[Any, Any]]:
        """Refuse the workflow if any model's licence forbids this deployment. Always asked FIRST: a licence refusal
        is a definitive answer about the request, whereas a missing tier or file is about this machine."""
        decided = []
        for spec in self._specs():
            decision = evaluate_license(spec.license, commercial_mode=commercial_mode)
            if not decision.allowed:
                raise invalid(f"workflow '{self.id}' uses {spec.display} ({_spdx(spec)}): {decision.reason}")
            decided.append((spec, decision))
        return decided

    def check_models(self, *, commercial_mode: bool) -> list[dict[str, Any]]:
        """Licence first, then presence: a refusal must never look like an outage (and vice versa)."""
        decided = self.check_licenses(commercial_mode=commercial_mode)
        missing = [s for s, _ in decided if not (models_root() / s.dest).exists()]
        if missing:
            raise unavailable("model files missing: " + ", ".join(s.display for s in missing) + "; run: python "
                              "scripts/fetch_models.py --only " + " ".join(s.id for s in missing))
        return [{"id": s.id, "title": s.display, "file": next(r.file for r in self.models if r.id == s.id),
                 "effective_class": s.license.effective_class.value, "notice": d.notice,
                 "license": s.license.model_dump(mode="json", by_alias=True)} for s, d in decided]

    def availability(self, *, tier: Tier, commercial_mode: bool) -> tuple[bool, str]:
        reasons = []
        if tier < self.min_tier:
            reasons.append(f"needs tier {self.min_tier.name} (this worker is {tier.name})")
        try:
            self.check_models(commercial_mode=commercial_mode)
        except ForgeToolError as exc:
            reasons.append(str(exc).split("] ", 1)[-1])
        return (not reasons, "; ".join(reasons))

    def describe(self, *, tier: Tier, commercial_mode: bool) -> dict[str, Any]:
        ok, reason = self.availability(tier=tier, commercial_mode=commercial_mode)
        return {"id": self.id, "version": self.version, "description": self.description,
                "min_tier": self.min_tier.name, "experimental": self.experimental, "available": ok,
                "reason": reason, "models": [m.id for m in self.models],
                "params": {n: p.describe() for n, p in self.params.items()}}


def _spdx(spec: Any) -> str:
    return spec.license.weights_spdx or spec.license.spdx or "unspecified"


# ── loading ─────────────────────────────────────────────


def _link_targets(inputs: dict[str, Any]) -> list[str]:
    """Node ids referenced by ``[node_id, output_index]`` links in a node's inputs."""
    return [v[0] for v in inputs.values()
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)]


def _parse(doc: dict[str, Any], source: str) -> Workflow:
    def fail(msg: str) -> WorkflowError:
        return WorkflowError(f"{source}: {msg}")

    if doc.get("schema") != SCHEMA:
        raise fail(f"schema must be '{SCHEMA}'")
    wid, version = doc.get("id"), doc.get("version", "")
    if not isinstance(wid, str) or not re.fullmatch(r"[a-z0-9_]+", wid):
        raise fail("'id' must be lowercase letters, digits and underscores")
    if not _VERSION.match(str(version)):
        raise fail("'version' must look like 1.0.0")
    graph = doc.get("graph")
    if not isinstance(graph, dict) or not graph:
        raise fail("'graph' must be a non-empty ComfyUI API-format graph")
    for node_id, node in graph.items():
        if not isinstance(node, dict) or "class_type" not in node or not isinstance(node.get("inputs"), dict):
            raise fail(f"node '{node_id}' needs 'class_type' and 'inputs'")
        for target in _link_targets(node["inputs"]):
            if target not in graph:
                raise fail(f"node '{node_id}' links to missing node '{target}'")
    outputs = tuple(doc.get("outputs") or ())
    if not outputs or any(o not in graph or graph[o]["class_type"] not in OUTPUT_NODES for o in outputs):
        raise fail(f"'outputs' must name {'/'.join(OUTPUT_NODES)} nodes of the graph")
    params: dict[str, ParamSpec] = {}
    for name, p in (doc.get("params") or {}).items():
        bind = tuple((str(n), str(i)) for n, i in p.get("bind", []))
        if not bind:
            raise fail(f"parameter '{name}' is not bound to any node input")
        for node_id, input_name in bind:
            if node_id not in graph or input_name not in graph[node_id]["inputs"]:
                raise fail(f"parameter '{name}' binds to {node_id}.{input_name}, which does not exist")
        if p.get("type") not in ("int", "float", "str", "enum", "image"):
            raise fail(f"parameter '{name}' has unknown type '{p.get('type')}'")
        params[name] = ParamSpec(
            name=name, type=p["type"], bind=bind, default=p.get("default"), required=bool(p.get("required")),
            min=p.get("min"), max=p.get("max"), multiple_of=p.get("multiple_of"),
            choices=tuple(p.get("choices", ())), max_len=int(p.get("max_len", 0)))
    try:
        tier = Tier.parse(doc.get("min_tier", "T1"))
    except ValueError as exc:
        raise fail(str(exc)) from exc
    models = tuple(ModelRef(m["id"], m["file"]) for m in doc.get("models", []))
    return Workflow(id=wid, version=str(version), description=str(doc.get("description", "")), min_tier=tier,
                    models=models, params=params, outputs=outputs, graph=graph, post=tuple(doc.get("post", ())),
                    experimental=bool(doc.get("experimental", False)), source=source, max_pixels=int(doc.get("max_pixels", 0)), raw=doc)


class Catalog:
    def __init__(self, workflows: list[Workflow]) -> None:
        ids = [w.id for w in workflows]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise WorkflowError(f"duplicate workflow id(s): {', '.join(dupes)}")
        self.workflows = sorted(workflows, key=lambda w: w.id)
        self._by_id = {w.id: w for w in self.workflows}

    @classmethod
    def load(cls, directory: Path) -> Catalog:
        found = []
        for path in sorted(Path(directory).glob("*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                raise WorkflowError(f"{path.name}: not valid JSON ({exc})") from exc
            found.append(_parse(doc, path.name))
        return cls(found)

    def get(self, workflow_id: str) -> Workflow:
        try:
            return self._by_id[workflow_id]
        except KeyError:
            raise invalid(f"unknown workflow '{workflow_id}'; available: {', '.join(self._by_id)}") from None

    def fingerprint(self) -> str:
        blob = json.dumps([w.raw for w in self.workflows], sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:10]

    def describe(self, *, tier: Tier, commercial_mode: bool) -> list[dict[str, Any]]:
        return [w.describe(tier=tier, commercial_mode=commercial_mode) for w in self.workflows]
