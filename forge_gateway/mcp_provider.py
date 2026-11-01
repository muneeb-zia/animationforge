"""ManifestProvider: a registry-compatible provider backed by an MCP server described in a manifest.

To the router it is just another ``MCPProvider`` (capabilities, health, invoke), which is what lets a
forge-* MCP server and its in-process MVP fallback sit in the same fallback chain.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from core.config import get_settings
from core.errors import ErrorCode, ProviderInvocationError
from core.events import DomainEvent, publish
from core.hardware import worker_tier
from core.logging import get_logger
from core.sandbox import PathSandbox, validate_payload
from forge_gateway import context
from forge_gateway.artifacts import describe_artifact
from forge_gateway.cache import CacheSpec
from forge_gateway.client import MCPProvider
from forge_gateway.gpu import get_gpu_budget
from forge_gateway.manifest import REPO_ROOT, ServerManifest
from forge_gateway.sessions import ServerSession, parse_tool_error

logger = get_logger(__name__)

# Non-secret settings the server may know about. Secrets (API_KEY, DATABASE_URL, MINIO_*, …) are never forwarded:
# a compromised or buggy engine must not be able to read what it has no business with.
_FORWARD_SETTINGS = {"DATA_DIR": "data_dir", "MODELS_DIR": "models_dir", "CONFIG_DIR": "config_dir",
                     "KOKORO_MODEL": "kokoro_model", "RHUBARB_BINARY": "rhubarb_binary",
                     "BLENDER_BINARY": "blender_binary", "GODOT_BINARY": "godot_binary",
                     "ASSET_LIBRARY": "asset_library", "BLENDER_MAX_PARALLEL": "blender_max_parallel",
                     "COMFYUI_DIR": "comfyui_dir", "COMFYUI_URL": "comfyui_url", "COMFY_EXTRA_ARGS": "comfy_extra_args",
                     "COMFY_FREE_AFTER_JOB": "comfy_free_after_job"}


def _skeleton_profile() -> str:
    from forge_blender_runtime.rig import PROFILE

    return PROFILE


def server_environment(manifest: ServerManifest, sandbox: PathSandbox) -> dict[str, str]:
    s = get_settings()
    env = {k: str(getattr(s, attr)) for k, attr in _FORWARD_SETTINGS.items() if getattr(s, attr, "") != ""}
    env.update({
        "FORGE_ALLOWED_PATHS": sandbox.to_env_string(),
        "FORGE_NO_DOTENV": "1",  # the server must not read the repo's .env (which holds secrets)
        "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "COMMERCIAL_MODE": str(s.commercial_mode).lower(),
        # The RESOLVED tier, never "auto": a server in this scrubbed environment cannot probe the GPU itself and would
        # fall back to T0 (seen on real hardware), refusing every GPU workflow on a machine that can run them.
        "WORKER_TIER": worker_tier().name,
        # The skeleton profile RESOLVED here: a server must animate the same skeleton the API compiled for.
        "FORGE_SKELETON": _skeleton_profile(),
    })
    for name in manifest.env:  # explicit, per-manifest pass-through only
        if name in os.environ:
            env[name] = os.environ[name]
    return env


class ManifestProvider(MCPProvider):
    def __init__(self, manifest: ServerManifest, *, cwd: Path = REPO_ROOT) -> None:
        self.manifest = manifest
        self.name = manifest.name
        self.capabilities = list(manifest.capabilities)
        self.cost_tier = manifest.cost_tier
        self.license = manifest.license
        self.min_tier = manifest.min_tier
        self.sandbox = PathSandbox(manifest.sandbox.allowed_paths)
        self.session = ServerSession(manifest, cwd=cwd, env=server_environment(manifest, self.sandbox))

    @property
    def version(self) -> str:  # type: ignore[override]
        """What the running server says it is (``0.1.0+kokoro-v1.0-fp32+rhubarb-1.14.0``); the manifest's
        declared version until the server has been started once."""
        return self.session.server_version or self.manifest.version

    # ── cache hooks used by the router ────────────────

    def cache_spec(self, capability: str) -> CacheSpec | None:
        spec = self.manifest.capabilities.get(capability)
        if spec is None or not spec.cacheable:
            return None
        return CacheSpec(output_args=list(spec.output_args), result_path_keys=list(spec.result_path_keys),
                         content_args=list(spec.content_args))

    async def version_tag(self) -> str:
        """What the server says it is (includes model ids), so a model change invalidates cached results."""
        try:
            await self.session.ensure()
        except ProviderInvocationError:
            return self.manifest.version
        return self.session.server_version or self.manifest.version

    # ── MCPProvider ───────────────────────────────────

    async def health(self) -> dict[str, Any]:
        try:
            res = await self.session.call_tool(self.manifest.healthcheck.tool, {}, timeout=20)
            data = self._structured(res)
            data.setdefault("status", "healthy")
            return data
        except Exception as exc:  # health never raises
            return {"status": "unhealthy", "error": str(exc)[:300]}

    async def invoke(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        spec = self.manifest.capabilities.get(capability)
        if spec is None:
            raise ProviderInvocationError(f"{self.name} does not support '{capability}'")
        validate_payload(payload, spec.path_args, self.sandbox)  # before anything is spawned or sent
        await self.session.ensure()
        tool = self.session.tools.get(spec.tool)
        if tool is None:
            raise ProviderInvocationError(
                f"{self.name} does not expose tool '{spec.tool}' (manifest and server disagree)",
                details={"code": ErrorCode.ENGINE_ERROR.value})
        props = set((getattr(tool, "input_schema", None) or {}).get("properties", {}))
        args = {k: v for k, v in payload.items() if k in props} if props else dict(payload)
        if len(args) != len(payload):
            logger.debug("mcp.payload_keys_dropped", server=self.name, tool=spec.tool,
                         dropped=sorted(set(payload) - set(args)))

        # Capture the per-call context HERE, in the calling task. MCP progress notifications are delivered by
        # the SDK's receive-loop task, whose context variables were copied when the *session* started — i.e.
        # they belong to whichever call happened to spawn the server, not to this one.
        sink = context.progress_sink.get()
        job = context.job_context.get()

        async def on_progress(progress: float, total: float | None, message: str | None) -> None:
            if sink:
                sink(progress, total, message)
            if job and job.get("project_id"):
                publish(DomainEvent(event_type="job.progress", payload={
                    "project_id": job["project_id"], "capability": capability, "provider": self.name,
                    "progress": progress, "total": total, "message": message}))

        try:
            async with get_gpu_budget().lease(self.manifest.gpu_mb):
                res = await self.session.call_tool(spec.tool, args, timeout=spec.timeout_s, on_progress=on_progress)
        except TimeoutError as exc:  # waiting for GPU memory timed out (the call's own timeout is a different error)
            raise ProviderInvocationError(str(exc), details={"code": ErrorCode.TIMEOUT.value, "provider": self.name}) from exc
        if res.is_error:
            text = " ".join(getattr(c, "text", "") for c in res.content)
            code, message = parse_tool_error(text)
            raise ProviderInvocationError(message, details={"code": code.value, "tool": spec.tool, "provider": self.name})
        data = self._structured(res)
        outputs = data.get("outputs") or {}
        data["_artifacts"] = [describe_artifact(k, Path(v), self.sandbox) for k, v in outputs.items()
                              if isinstance(v, str)]
        return data

    async def snapshot(self) -> dict[str, Any]:
        """The server's live ``tools/list`` in a stable form: saved under docs/provider_snapshots and
        compared in contract tests, so a changed tool schema (ours or a third party's) is caught as drift."""
        await self.session.ensure()
        tools = [{"name": t.name, "description": (t.description or "").strip(), "input_schema": t.input_schema}
                 for t in sorted(self.session.tools.values(), key=lambda t: t.name)]
        return {"server": self.name, "tools": tools}

    async def aclose(self) -> None:
        await self.session.aclose()

    @staticmethod
    def _structured(res: Any) -> dict[str, Any]:
        if isinstance(res.structured_content, dict):
            return dict(res.structured_content)
        for part in res.content:
            text = getattr(part, "text", None)
            if text:
                try:
                    obj = json.loads(text)
                    return obj if isinstance(obj, dict) else {"result": obj}
                except ValueError:
                    return {"result": text}
        return {}
