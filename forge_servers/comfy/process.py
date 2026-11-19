"""Run ComfyUI as a supervised child process (or talk to one somebody else runs).

Managed mode starts the engine on first use, bound to loopback on a free port, with the settings that matter for a
product that must stay zero-cost and safe:

* ``--offline`` / ``--disable-partner-nodes`` — no paid "API nodes", no calls home (architecture §6.3: cloud and partner
  nodes disabled);
* ``--disable-all-custom-nodes`` — only ComfyUI's own nodes ever run (custom nodes are arbitrary third-party code);
* ``--extra-model-paths-config`` — weights come from OUR model store, so upgrading ComfyUI cannot lose or swap them;
* scratch directories under ``DATA_DIR`` for input/output/temp/user data, an in-memory database, no prompt metadata;
* a scrubbed environment (no API keys or tokens from the parent) and offline Hugging Face flags.

``COMFYUI_URL`` switches to external mode: connect to an engine we do not manage (a GPU box on the LAN, a developer's
own instance). The tests use it with a fake engine.
"""

from __future__ import annotations

import asyncio
import atexit
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from core.comfy import FIX, ComfyInstall, find_comfyui, write_extra_model_paths
from core.config import get_settings
from core.errors import ErrorCode
from core.hardware import Tier, worker_tier
from core.logging import get_logger
from forge_servers.comfy.client import ComfyClient, ComfyError
from forge_servers.common.errors import ForgeToolError, unavailable
from forge_servers.common.proc import free_port, kill_tree, minimal_env

logger = get_logger(__name__)
STARTUP_TIMEOUT_S = 240.0  # first start imports PyTorch and initialises CUDA: 20-60 s on a laptop, more on a cold disk


def launch_args(install: ComfyInstall, *, port: int, scratch: Path, extra_models: Path, extra: str = "") -> list[str]:
    return [
        str(install.python), "-s", str(install.main),
        "--listen", "127.0.0.1", "--port", str(port),
        "--disable-auto-launch", "--disable-all-custom-nodes", "--offline", "--disable-metadata",
        "--extra-model-paths-config", str(extra_models),
        "--input-directory", str(scratch / "input"), "--output-directory", str(scratch / "output"),
        "--temp-directory", str(scratch / "temp"), "--user-directory", str(scratch / "user"),
        "--database-url", "sqlite:///:memory:",
        *shlex.split(extra),
    ]


class ComfyRuntime:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._proc: asyncio.subprocess.Process | None = None
        self._client: ComfyClient | None = None
        self._url = ""
        self._log: Path | None = None
        atexit.register(self.kill_now)

    # ── introspection (never starts anything) ─────────

    @property
    def external(self) -> bool:
        return bool(get_settings().comfyui_url)

    def status(self) -> dict[str, Any]:
        if self.external:
            return {"mode": "external", "installed": True, "version": "external", "running": self._client is not None,
                    "url": get_settings().comfyui_url}
        install = find_comfyui()
        return {"mode": "managed", "installed": install is not None, "version": install.version if install else None,
                "running": self._proc is not None and self._proc.returncode is None, "url": self._url or None,
                "pid": self._proc.pid if self._proc and self._proc.returncode is None else None}

    # ── lifecycle ─────────────────────────────────────

    async def client(self) -> ComfyClient:
        async with self._lock:
            if self.external:
                if self._client is None:
                    self._client = ComfyClient(get_settings().comfyui_url)
                try:
                    await self._client.wait_ready(timeout=20)
                except ComfyError as exc:
                    raise ForgeToolError(exc.code, str(exc)) from exc
                return self._client
            if self._proc is not None and self._proc.returncode is None and self._client is not None:
                return self._client
            await self._start()
            assert self._client is not None
            return self._client

    async def _start(self) -> None:
        install = find_comfyui()
        if install is None:
            raise unavailable(f"ComfyUI is not installed; {FIX}")
        settings = get_settings()
        scratch = settings.data_path / "comfy"
        for sub in ("input", "output", "temp", "user"):
            (scratch / sub).mkdir(parents=True, exist_ok=True)
        extra_models = write_extra_model_paths(scratch / "extra_model_paths.yaml")
        port = free_port()
        self._url = f"http://127.0.0.1:{port}"
        self._log = scratch / "comfyui.log"
        extra = settings.comfy_extra_args or ("--lowvram" if worker_tier() <= Tier.T1 else "")  # a 4 GB card only holds the big models in pieces
        cmd = launch_args(install, port=port, scratch=scratch, extra_models=extra_models, extra=extra)
        env = minimal_env({"PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
                           "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "DO_NOT_TRACK": "1",
                           "HF_HOME": str(scratch / "hf")})
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
        logger.info("comfy.starting", version=install.version, port=port, source=install.source)
        with self._log.open("wb") as log:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, cwd=str(install.root), stdout=log, stderr=asyncio.subprocess.STDOUT, env=env, creationflags=flags)
        self._client = ComfyClient(self._url)
        ready = asyncio.ensure_future(self._client.wait_ready(timeout=STARTUP_TIMEOUT_S))
        died = asyncio.ensure_future(self._proc.wait())
        try:
            await asyncio.wait({ready, died}, return_when=asyncio.FIRST_COMPLETED)
            if died.done():
                raise unavailable(f"ComfyUI exited while starting (code {died.result()}): {self._log_tail()}")
            await ready  # re-raises ComfyError on timeout
        except ComfyError as exc:
            self.kill_now()
            raise unavailable(f"{exc}; last output: {self._log_tail()}") from exc
        except BaseException:
            self.kill_now()
            raise
        finally:
            for t in (ready, died):
                t.cancel()
        logger.info("comfy.ready", url=self._url, pid=self._proc.pid)

    def _log_tail(self, lines: int = 12) -> str:
        try:
            text = (self._log.read_text(encoding="utf-8", errors="replace") if self._log else "").strip().splitlines()
            return " | ".join(line.strip() for line in text[-lines:] if line.strip())[:900] or "(no output)"
        except OSError:
            return "(log unreadable)"

    def kill_now(self) -> None:
        if self._proc is not None and self._proc.returncode is None:
            kill_tree(self._proc.pid)
        self._proc = None

    async def stop(self) -> None:
        self.kill_now()
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def to_tool_error(exc: ComfyError) -> ForgeToolError:
    return ForgeToolError(exc.code if isinstance(exc.code, ErrorCode) else ErrorCode.ENGINE_ERROR, str(exc))
