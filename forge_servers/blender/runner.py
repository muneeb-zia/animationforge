"""Run one Blender job as a child process and speak its stdout protocol (see ``forge_blender_runtime.jobs``).

* ``--background --factory-startup``: no UI, no user preferences or add-ons — the same Blender behaves the
  same on every machine (architecture §8, determinism).
* Both pipes are drained concurrently (a full stderr pipe would otherwise deadlock Blender).
* Cancellation (gateway timeout, client gone) kills Blender; nothing is left rendering in the background.
* A process-wide semaphore bounds concurrent Blender instances (VRAM: ~0.6–1 GB each at 720p Eevee).
"""

from __future__ import annotations

import collections
import json
import os
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
from anyio.streams.text import TextReceiveStream

from core.blender import find_blender
from core.errors import ErrorCode
from forge_servers.common.errors import ForgeToolError
from forge_servers.common.keepawake import keep_awake

RUNTIME_ENTRY = Path(__file__).resolve().parents[2] / "forge_blender_runtime" / "run.py"
_SEMAPHORE: anyio.Semaphore | None = None

ProgressFn = Callable[[int, int], Awaitable[None]]


def _semaphore() -> anyio.Semaphore:
    global _SEMAPHORE
    if _SEMAPHORE is None:
        _SEMAPHORE = anyio.Semaphore(max(1, int(os.environ.get("BLENDER_MAX_PARALLEL", "2"))))
    return _SEMAPHORE


def blender_command(binary: Path, job_file: Path) -> list[str]:
    return [str(binary), "--background", "--factory-startup", "-noaudio", "--python-exit-code", "3",
            "--python", str(RUNTIME_ENTRY), "--", str(job_file)]


def parse_line(line: str) -> tuple[str, Any] | None:
    """``FORGE_<TAG> <payload>`` -> (tag, payload); anything else Blender prints -> None."""
    if not line.startswith("FORGE_"):
        return None
    tag, _, rest = line.partition(" ")
    if tag == "FORGE_PROGRESS":
        try:
            done, total = rest.split()
            return tag, (int(done), int(total))
        except ValueError:
            return None
    if tag in ("FORGE_RESULT", "FORGE_ERROR"):
        try:
            return tag, json.loads(rest)
        except ValueError:
            return None
    return None


async def run_job(job: dict[str, Any], *, progress: ProgressFn | None = None) -> dict[str, Any]:
    info = find_blender()
    if not info.supported or info.path is None:
        raise ForgeToolError(ErrorCode.ENGINE_UNAVAILABLE, info.reason)
    async with _semaphore():
        with keep_awake, tempfile.TemporaryDirectory(prefix="forge-blender-") as tmp:  # no sleeping mid-render
            job_file = Path(tmp) / "job.json"
            job_file.write_text(json.dumps(job), encoding="utf-8")
            return await _execute(blender_command(info.path, job_file), progress)


async def _execute(cmd: list[str], progress: ProgressFn | None) -> dict[str, Any]:
    tail: collections.deque[str] = collections.deque(maxlen=40)
    state: dict[str, Any] = {"result": None, "error": None}
    proc = await anyio.open_process(cmd, stdin=None)
    try:
        async def pump_stdout() -> None:
            assert proc.stdout is not None
            buf = ""
            async for chunk in TextReceiveStream(proc.stdout, errors="replace"):
                buf += chunk
                *lines, buf = buf.split("\n")
                for raw in lines:
                    line = raw.rstrip("\r")
                    parsed = parse_line(line)
                    if parsed is None:
                        if line.strip():
                            tail.append(line[:300])
                        continue
                    tag, payload = parsed
                    if tag == "FORGE_PROGRESS" and progress is not None:
                        await progress(*payload)
                    elif tag == "FORGE_RESULT":
                        state["result"] = payload
                    elif tag == "FORGE_ERROR":
                        state["error"] = payload

        async def pump_stderr() -> None:
            assert proc.stderr is not None
            async for chunk in TextReceiveStream(proc.stderr, errors="replace"):
                for line in chunk.splitlines():
                    if line.strip():
                        tail.append(line[:300])

        async with anyio.create_task_group() as tg:
            tg.start_soon(pump_stdout)
            tg.start_soon(pump_stderr)
        code = await proc.wait()
    finally:
        if proc.returncode is None:  # cancelled: never leave Blender rendering on its own
            proc.kill()
            with anyio.CancelScope(shield=True):
                await proc.wait()
    if state["result"] is not None and code == 0:
        return state["result"]
    err = state["error"] or {}
    message = err.get("message") or f"Blender exited with code {code}"
    detail = " | ".join(list(tail)[-6:])
    code_name = ErrorCode.INVALID_INPUT if err.get("code") == "INVALID_INPUT" else ErrorCode.ENGINE_ERROR
    raise ForgeToolError(code_name, f"{message}. Last output: {detail}"[:1500])
