"""Supervised MCP client sessions (architecture §9.3).

One ``ServerSession`` per server manifest: it spawns the server on first use, keeps one connection open,
and *supervises* it — a call that hangs is killed at its timeout, a server that dies is respawned on the
next call, one that cannot start is not retried in a tight loop (exponential backoff), and no code path
leaves an orphaned process behind.

Why an owner task: the SDK's ``stdio_client`` / ``ClientSession`` are async context managers built on
anyio task groups, which must be entered *and exited by the same task*. A pooled connection used by many
request handlers therefore lives inside a single long-running task that parks on an event until asked to
stop; callers just use the session object it exposes. This is the standard pattern for sharing an MCP
connection across tasks.

Failure vocabulary (``details["code"]``, see ``core.errors.ErrorCode``): ENGINE_UNAVAILABLE for anything that
means "the process is gone or not answering" (the router falls back, the breaker counts it), TIMEOUT,
ENGINE_ERROR for an engine that ran and failed, INVALID_INPUT for a caller mistake (no fallback value, never
trips a breaker).
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.shared.dispatcher import ProgressFnT
from mcp.shared.exceptions import MCPError
from mcp_types import CONNECTION_CLOSED, CallToolResult

from core.errors import ErrorCode, ProviderInvocationError
from core.logging import get_logger
from forge_gateway.manifest import ServerManifest

logger = get_logger(__name__)

START_TIMEOUT_S = 90.0
MAX_BACKOFF_S = 30.0
ProgressFn = ProgressFnT  # the SDK's own callback type: (progress, total, message) -> awaitable

# ── process helpers (no psutil: the dependency tree stays small and fully audited) ──

LIVE_PIDS: set[int] = set()


def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_pid(pid: int) -> None:
    """Kill a process *and its children* (a server may have spawned Rhubarb/ffmpeg)."""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15)  # noqa: S603,S607
        else:
            import signal

            os.kill(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    LIVE_PIDS.discard(pid)


@atexit.register
def _reap_orphans() -> None:
    for pid in list(LIVE_PIDS):
        kill_pid(pid)


# ── error text -> code ──

_CODE = re.compile(r"\[(INVALID_INPUT|ENGINE_UNAVAILABLE|TIMEOUT|ENGINE_ERROR)\]\s*(.*)", re.S)


def parse_tool_error(text: str) -> tuple[ErrorCode, str]:
    """``Error executing tool X: [CODE] message`` -> (code, message); SDK validation text -> INVALID_INPUT."""
    m = _CODE.search(text)
    if m:
        return ErrorCode(m[1]), m[2].strip()
    low = text.lower()
    if "validation error" in low or "rejected arguments" in low or "unknown tool" in low:
        return ErrorCode.INVALID_INPUT, text.strip()
    return ErrorCode.ENGINE_ERROR, text.strip()


def _err(code: ErrorCode, message: str, **details: Any) -> ProviderInvocationError:
    return ProviderInvocationError(message, details={"code": code.value, **details})


class ServerSession:
    def __init__(self, manifest: ServerManifest, *, cwd: Path, env: dict[str, str]) -> None:
        self._m = manifest
        self._cwd = cwd
        self._env = env
        self.starts = 0
        self.pid: int | None = None
        self.server_version: str | None = None
        self.tools: dict[str, Any] = {}
        self._reset_state(loop=None)
        self._failures = 0
        self._backoff_until = 0.0

    def _reset_state(self, loop: asyncio.AbstractEventLoop | None) -> None:
        self._loop = loop
        self._lock: asyncio.Lock | None = asyncio.Lock() if loop else None
        self._sem: asyncio.Semaphore | None = asyncio.Semaphore(self._m.max_concurrency) if loop else None
        self._task: asyncio.Task[None] | None = None
        self._session: ClientSession | None = None
        self._stop: asyncio.Event | None = None
        self._ready: asyncio.Event | None = None
        self._start_error: BaseException | None = None

    def _bind_loop(self) -> None:
        """State created on another event loop (tests, scripts) is unusable here: kill its process, start clean."""
        loop = asyncio.get_running_loop()
        if self._loop is loop:
            return
        if self._loop is not None and self.pid:
            kill_pid(self.pid)
        self.pid = None
        self._reset_state(loop)

    @property
    def alive(self) -> bool:
        return self._session is not None and self._task is not None and not self._task.done()

    # ── start ─────────────────────────────────────────

    async def ensure(self) -> None:
        self._bind_loop()
        if self.alive:
            return
        assert self._lock is not None
        async with self._lock:
            if self.alive:
                return
            wait = self._backoff_until - time.monotonic()
            if wait > 0:
                raise _err(ErrorCode.ENGINE_UNAVAILABLE,
                           f"{self._m.name} failed to start recently; retrying in {wait:.0f}s")
            await self._start()

    async def _start(self) -> None:
        self.starts += 1
        self._stop, self._ready, self._start_error = asyncio.Event(), asyncio.Event(), None
        self._task = asyncio.create_task(self._run(), name=f"mcp:{self._m.name}")
        try:
            await asyncio.wait_for(self._ready.wait(), START_TIMEOUT_S)
        except TimeoutError:
            await self._teardown(kill=True)
            self._start_failed(f"did not become ready within {START_TIMEOUT_S:.0f}s")
        if self._start_error is not None or self._session is None:
            reason = f"{type(self._start_error).__name__}: {self._start_error}" if self._start_error else "no session"
            await self._teardown(kill=True)
            self._start_failed(reason[:300])
        self._failures = 0
        logger.info("mcp.server_started", server=self._m.name, pid=self.pid, version=self.server_version)

    def _start_failed(self, reason: str) -> None:
        self._failures += 1
        self._backoff_until = time.monotonic() + min(MAX_BACKOFF_S, 2 ** (self._failures - 1))
        logger.warning("mcp.server_start_failed", server=self._m.name, reason=reason, failures=self._failures)
        raise _err(ErrorCode.ENGINE_UNAVAILABLE, f"{self._m.name} could not start: {reason}")

    async def _run(self) -> None:
        assert self._ready is not None and self._stop is not None
        try:
            if self._m.transport != "stdio":
                raise NotImplementedError(f"transport '{self._m.transport}' is not wired yet (stdio only in Phase 1)")
            cmd = self._m.command or []
            params = StdioServerParameters(command=cmd[0], args=cmd[1:], env=self._env, cwd=str(self._cwd))
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                init = await asyncio.wait_for(session.initialize(), 60)
                self.server_version = init.server_info.version or None
                self.tools = {t.name: t for t in (await session.list_tools()).tools}
                self.pid = await self._learn_pid(session)
                self._session = session
                self._ready.set()
                await self._watch(session)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - includes anyio ExceptionGroups from the transport
            self._start_error = exc
            logger.info("mcp.session_ended", server=self._m.name, error=f"{type(exc).__name__}: {exc}"[:200])
        finally:
            self._session = None
            if self.pid:
                LIVE_PIDS.discard(self.pid)
            self._ready.set()

    async def _learn_pid(self, session: ClientSession) -> int | None:
        """The health tool reports the server's pid; we need it to kill a hung process."""
        try:
            res = await asyncio.wait_for(session.call_tool(self._m.healthcheck.tool, {}), 15)
            pid = (res.structured_content or {}).get("pid")
            if isinstance(pid, int):
                LIVE_PIDS.add(pid)
                return pid
        except Exception as exc:  # health tool missing: supervision still works, killing falls back to the pipe
            logger.debug("mcp.pid_unknown", server=self._m.name, error=str(exc))
        return None

    async def _watch(self, session: ClientSession) -> None:
        """Idle until asked to stop; ping periodically so a silently dead server is noticed."""
        assert self._stop is not None
        interval = max(5.0, self._m.healthcheck.interval_s)
        while True:
            try:
                await asyncio.wait_for(self._stop.wait(), interval)
                return
            except TimeoutError:
                pass
            try:
                await asyncio.wait_for(session.send_ping(), 10)
            except Exception as exc:
                raise ConnectionError("server stopped answering pings") from exc

    # ── call ──────────────────────────────────────────

    async def call_tool(self, tool: str, args: dict[str, Any], *, timeout: float,
                        on_progress: ProgressFn | None = None) -> CallToolResult:
        await self.ensure()
        assert self._sem is not None
        async with self._sem:
            session = self._session
            if session is None:
                raise _err(ErrorCode.ENGINE_UNAVAILABLE, f"{self._m.name} is not running")
            try:
                return await asyncio.wait_for(session.call_tool(tool, args, progress_callback=on_progress), timeout)
            except TimeoutError:
                await self._teardown(kill=True)  # a hung engine will not answer politely; recycle it
                raise _err(ErrorCode.TIMEOUT, f"{self._m.name}.{tool} exceeded {timeout:g}s and was restarted") from None
            except MCPError as exc:
                if exc.code == CONNECTION_CLOSED or not await self._ping_ok(session):
                    await self._teardown(kill=True)
                    raise _err(ErrorCode.ENGINE_UNAVAILABLE, f"{self._m.name} died during {tool}") from exc
                raise _err(parse_tool_error(exc.message)[0], exc.message) from exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await self._teardown(kill=True)
                raise _err(ErrorCode.ENGINE_UNAVAILABLE,
                           f"{self._m.name} connection lost during {tool} ({type(exc).__name__})") from exc

    @staticmethod
    async def _ping_ok(session: ClientSession) -> bool:
        try:
            await asyncio.wait_for(session.send_ping(), 3)
            return True
        except Exception:
            return False

    # ── stop ──────────────────────────────────────────

    async def _teardown(self, *, kill: bool = False) -> None:
        task, stop, pid = self._task, self._stop, self.pid
        if stop is not None:
            stop.set()
        if kill and pid:
            kill_pid(pid)
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), 8)
            except (TimeoutError, asyncio.CancelledError):
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
        self._session, self._task, self.pid = None, None, None

    async def aclose(self) -> None:
        if self._loop is not asyncio.get_running_loop():
            if self.pid:  # created on another loop: all we can do is make sure nothing is left running
                kill_pid(self.pid)
            self.pid = None
            return
        pid = self.pid
        await self._teardown(kill=False)
        if pid and pid_alive(pid):
            kill_pid(pid)
