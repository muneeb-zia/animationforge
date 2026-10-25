"""Server manifests (architecture §9.2): ``config/mcp_servers/*.yaml`` -> validated ``ServerManifest``.

Adding an MCP server to the product is a YAML file, not a code change. The manifest says how to start the
server, what licence it is under, how good/fast/reliable it is (the registry's scoring inputs), which
capability each tool serves, which arguments are file paths (for the sandbox) and which are output files
(for the cache), and how long each call may take.

Validation is strict (unknown fields are errors) and loading is all-or-nothing per file with the file name
in the message: a typo must fail at startup, not as a mysterious fallback at 3 a.m.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from core.config import get_settings
from core.errors import AnimationForgeError
from core.hardware import Tier
from forge_gateway.licensing import LicenseInfo
from forge_gateway.registry import ProviderScore

REPO_ROOT = Path(__file__).resolve().parent.parent
_VAR = re.compile(r"\$\{([A-Z_]+)\}")


class ManifestError(AnimationForgeError):
    """A manifest is missing, malformed, or inconsistent."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CapabilitySpec(_Strict):
    tool: str
    timeout_s: float = Field(120.0, gt=0)
    progress: bool = False
    cacheable: bool = False
    path_args: list[str] = Field(default_factory=list)      # payload fields that are file paths (sandboxed)
    output_args: list[str] = Field(default_factory=list)    # path fields the tool WRITES (cache restores these)
    content_args: list[str] = Field(default_factory=list)   # input files whose CONTENT (not path) keys the cache
    result_path_keys: list[str] = Field(default_factory=lambda: ["path"])


class ScoreSpec(_Strict):
    quality: float = 0.5
    speed: float = 0.5
    cost: float = 1.0
    reliability: float = 0.5
    license: float = 1.0
    consistency: float = 0.5

    def to_provider_score(self) -> ProviderScore:
        return ProviderScore(**self.model_dump())


class SandboxSpec(_Strict):
    allowed_paths: list[str] = Field(default_factory=list)
    network: bool = False  # declarative today (documented intent); OS-level enforcement arrives with containers


class HealthSpec(_Strict):
    tool: str = "health"
    interval_s: float = Field(30.0, gt=0)


class ServerManifest(_Strict):
    name: str
    version: str
    transport: Literal["stdio", "streamable_http", "sse"]
    command: list[str] | None = None
    url: str | None = None
    license: LicenseInfo
    cost_tier: Literal["free_local", "free_remote", "paid"] = "free_local"
    min_tier: Tier = Tier.T0
    scores: ScoreSpec = Field(default_factory=ScoreSpec)
    capabilities: dict[str, CapabilitySpec]
    healthcheck: HealthSpec = Field(default_factory=HealthSpec)
    sandbox: SandboxSpec = Field(default_factory=SandboxSpec)
    env: list[str] = Field(default_factory=list)  # extra environment variable NAMES to pass through
    max_concurrency: int = Field(1, ge=1)
    # VRAM one concurrent call needs (MiB). The gateway leases it from the shared GPU budget (forge_gateway.gpu).
    gpu_mb: int = Field(0, ge=0)
    enabled: bool = True

    @field_validator("min_tier", mode="before")
    @classmethod
    def _tier(cls, v: object) -> object:
        return Tier.parse(v) if isinstance(v, str) else v

    @field_validator("capabilities")
    @classmethod
    def _non_empty(cls, v: dict[str, CapabilitySpec]) -> dict[str, CapabilitySpec]:
        if not v:
            raise ValueError("a server must declare at least one capability")
        return v

    @model_validator(mode="after")
    def _transport_fields(self) -> ServerManifest:
        if self.transport == "stdio" and not self.command:
            raise ValueError("transport 'stdio' needs a 'command'")
        if self.transport != "stdio" and not self.url:
            raise ValueError(f"transport '{self.transport}' needs a 'url'")
        return self


def default_variables() -> dict[str, str]:
    s = get_settings()
    return {"PYTHON": sys.executable, "DATA_DIR": str(s.data_path), "MODELS_DIR": s.models_dir,
            "CONFIG_DIR": s.config_dir, "REPO_ROOT": str(REPO_ROOT),
            "ASSET_LIBRARY": s.asset_library}


def expand(value: str, variables: dict[str, str]) -> str:
    """Replace ``${NAME}``; an unknown name is an error (a silent empty string would widen a sandbox)."""
    def sub(m: re.Match[str]) -> str:
        if m[1] not in variables:
            raise ManifestError(f"unknown variable ${{{m[1]}}} (known: {', '.join(sorted(variables))})")
        return variables[m[1]]

    return _VAR.sub(sub, value)


def _expand_tree(node: object, variables: dict[str, str]) -> object:
    if isinstance(node, str):
        return expand(node, variables)
    if isinstance(node, list):
        return [_expand_tree(n, variables) for n in node]
    if isinstance(node, dict):
        return {k: _expand_tree(v, variables) for k, v in node.items()}
    return node


def load_manifests(directory: Path | None = None, variables: dict[str, str] | None = None) -> list[ServerManifest]:
    directory = directory or Path(get_settings().config_dir) / "mcp_servers"
    variables = variables if variables is not None else default_variables()
    manifests: list[ServerManifest] = []
    if not directory.exists():
        return manifests
    for path in sorted(directory.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            manifests.append(ServerManifest.model_validate(_expand_tree(raw, variables)))
        except (ValidationError, yaml.YAMLError, ManifestError) as exc:
            raise ManifestError(f"{path.name}: {exc}") from exc
    names = [m.name for m in manifests]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ManifestError(f"duplicate server name(s): {', '.join(dupes)}")
    return manifests
