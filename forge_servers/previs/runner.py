"""Run one Godot movie render as a child process and speak its stdout protocol (``forge_godot_runtime/main.gd``).

* Each render gets its own throw-away project directory: the runtime script and scene are copied in, ``project.godot``
  is generated with the animatic's size, and the compiled scene (``previs.json``, ``tracks.bin``) is copied next to
  them. Nothing outside that directory is read or written by Godot, and nothing is left behind afterwards.
* ``--write-movie`` renders frame by frame at a fixed rate (not real time) and writes a PNG sequence.
* Both pipes are drained concurrently (a full pipe would deadlock the engine); a wall-clock limit and cancellation
  both kill Godot, so a stuck render never leaves a window and a GPU context behind.
* One Godot at a time per worker: it is a GPU context and the gateway leases its VRAM.
"""

from __future__ import annotations

import collections
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
from anyio.streams.text import TextReceiveStream

from core.errors import ErrorCode
from core.godot import find_godot
from forge_servers.common.errors import ForgeToolError
from forge_servers.common.keepawake import keep_awake

RUNTIME_DIR = Path(__file__).resolve().parents[2] / "forge_godot_runtime"
_SEMAPHORE: anyio.Semaphore | None = None

ProgressFn = Callable[[int, int], Awaitable[None]]


def _semaphore() -> anyio.Semaphore:
    global _SEMAPHORE
    if _SEMAPHORE is None:
        _SEMAPHORE = anyio.Semaphore(1)
    return _SEMAPHORE


def project_settings(width: int, height: int) -> str:
    return (RUNTIME_DIR / "project.godot.tmpl").read_text(encoding="utf-8").format(width=width, height=height)


def godot_command(binary: Path, project: Path, frames_dir: Path, *, fps: int, frames: int) -> list[str]:
    return [str(binary), "--path", str(project), "--rendering-method", "gl_compatibility",
            "--fixed-fps", str(fps), "--write-movie", str(frames_dir / "f.png"),
            "--quit-after", str(frames + 60),  # a watchdog behind the script's own clean quit
            "--position", "-30000,-30000"]      # the engine opens a window; keep it off the user's screen


def parse_line(line: str) -> tuple[str, Any] | None:
    """``PREVIS_<TAG> <payload>`` -> (tag, payload); anything else the engine prints -> None."""
    if not line.startswith("PREVIS_"):
        return None
    tag, _, rest = line.partition(" ")
    if tag == "PREVIS_PROGRESS":
        try:
            done, total = rest.split()
            return tag, (int(done), int(total))
        except ValueError:
            return None
    if tag in ("PREVIS_READY", "PREVIS_DONE"):
        try:
            return tag, int(rest)
        except ValueError:
            return None
    return (tag, rest.strip()) if tag == "PREVIS_ERROR" else None


async def render_frames(*, doc_path: Path, tracks_path: Path, frames_dir: Path, width: int, height: int, fps: int,
                        frames: int, timeout_s: float, progress: ProgressFn | None = None) -> dict[str, Any]:
    """Render the animatic to ``frames_dir/f########.png``. Returns engine metrics."""
    info = find_godot()
    if not info.supported or info.path is None:
        raise ForgeToolError(ErrorCode.ENGINE_UNAVAILABLE, info.reason)
    frames_dir.mkdir(parents=True, exist_ok=True)
    async with _semaphore():
        with keep_awake, tempfile.TemporaryDirectory(prefix="forge-previs-") as tmp:
            project = Path(tmp)
            for name in ("main.gd", "main.tscn"):
                shutil.copy2(RUNTIME_DIR / name, project / name)
            (project / "project.godot").write_text(project_settings(width, height), encoding="utf-8")
            shutil.copy2(doc_path, project / "previs.json")
            shutil.copy2(tracks_path, project / "tracks.bin")
            cmd = godot_command(info.path, project, frames_dir, fps=fps, frames=frames)
            return await _execute(cmd, progress, timeout_s, info.version)


async def _execute(cmd: list[str], progress: ProgressFn | None, timeout_s: float, version: str) -> dict[str, Any]:
    tail: collections.deque[str] = collections.deque(maxlen=40)
    state: dict[str, Any] = {"done": None, "error": None}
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
                    if tag == "PREVIS_PROGRESS" and progress is not None:
                        await progress(*payload)
                    elif tag == "PREVIS_DONE":
                        state["done"] = payload
                    elif tag == "PREVIS_ERROR":
                        state["error"] = payload

        async def pump_stderr() -> None:
            assert proc.stderr is not None
            async for chunk in TextReceiveStream(proc.stderr, errors="replace"):
                for line in chunk.splitlines():
                    if line.strip():
                        tail.append(line[:300])

        try:
            with anyio.fail_after(timeout_s):
                async with anyio.create_task_group() as tg:
                    tg.start_soon(pump_stdout)
                    tg.start_soon(pump_stderr)
                code = await proc.wait()
        except TimeoutError:
            raise ForgeToolError(ErrorCode.TIMEOUT, f"Godot did not finish within {timeout_s:.0f} s") from None
    finally:
        if proc.returncode is None:  # cancelled or timed out: never leave a render running on its own
            proc.kill()
            with anyio.CancelScope(shield=True):
                await proc.wait()
    if state["done"] is not None and code == 0:
        return {"frames": state["done"], "godot": version}
    detail = " | ".join(list(tail)[-6:])
    message = state["error"] or f"Godot exited with code {code} before finishing the animatic"
    code_name = ErrorCode.INVALID_INPUT if state["error"] else ErrorCode.ENGINE_ERROR
    raise ForgeToolError(code_name, f"{message}. Last output: {detail}"[:1500])
