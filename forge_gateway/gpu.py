"""GPU memory budget shared by every MCP server on this worker (architecture §4, constraint C7).

On the owner's 4 GB laptop one Stable Diffusion call (~3 GB) and two Blender renders (~1 GB each) cannot run at
once; started together they fail with an out-of-memory error deep inside an engine, or worse take the display
driver down with them. Each server therefore declares what *one call* needs (``gpu_mb`` in its manifest) and the
gateway admits calls only while the sum fits the card, minus headroom for the desktop and the driver.

* strict FIFO — a big job is never starved by a stream of small ones;
* a request larger than the whole budget is clamped to it (it runs alone) rather than waiting forever;
* cancellation- and exception-safe: a lease can never leak;
* no GPU / unknown VRAM / ``gpu_mb: 0`` => never throttles (T0 workers do not offer GPU servers anyway);
* tied to the running event loop: state left over from a finished loop (tests, scripts) is discarded.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from core.config import get_settings
from core.hardware import detect_vram_mb

DEFAULT_HEADROOM = 0.9  # leave 10 % for the OS compositor, the browser and driver overhead
DEFAULT_WAIT_S = 1800.0


class GpuBudget:
    def __init__(self, total_mb: int | None, headroom: float = DEFAULT_HEADROOM) -> None:
        self._capacity = int(total_mb * headroom) if total_mb and total_mb > 0 else 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._used = 0
        self._waiters: deque[tuple[int, asyncio.Future[None]]] = deque()

    @property
    def enforced(self) -> bool:
        return self._capacity > 0

    def snapshot(self) -> dict[str, int]:
        return {"capacity_mb": self._capacity, "used_mb": self._used, "waiting": len(self._waiters)}

    def _bind(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:  # first use, or the previous loop is gone: nothing from it can still release
            self._loop = loop
            self._used = 0
            self._waiters = deque()

    def _pump(self) -> None:
        while self._waiters:
            need, fut = self._waiters[0]
            if fut.done():  # cancelled while queued
                self._waiters.popleft()
                continue
            if self._used + need > self._capacity:
                return
            self._waiters.popleft()
            self._used += need
            fut.set_result(None)

    @asynccontextmanager
    async def lease(self, mb: int, *, timeout: float | None = DEFAULT_WAIT_S) -> AsyncIterator[None]:
        if not self.enforced or mb <= 0:
            yield
            return
        self._bind()
        need = min(int(mb), self._capacity)
        fut: asyncio.Future[None] = self._loop.create_future()  # type: ignore[union-attr]
        self._waiters.append((need, fut))
        self._pump()
        try:
            await asyncio.wait_for(asyncio.shield(fut), timeout)
        except BaseException as exc:
            if fut.done() and not fut.cancelled():
                # the grant landed in the same instant the wait ended: hand the VRAM back
                self._used -= need
            else:
                fut.cancel()
            self._pump()
            if isinstance(exc, TimeoutError):
                raise TimeoutError(f"waited {timeout:.0f}s for {need} MB of GPU memory "
                                   f"({self._used} of {self._capacity} MB in use)") from exc
            raise
        try:
            yield
        finally:
            self._used -= need
            self._pump()


@lru_cache(maxsize=1)
def get_gpu_budget() -> GpuBudget:
    """The process-wide budget: ``GPU_BUDGET_MB`` if set (>0), 0 = 90 % of the detected VRAM, -1 = unlimited."""
    configured = get_settings().gpu_budget_mb
    if configured < 0:
        return GpuBudget(None)
    if configured > 0:
        return GpuBudget(configured, headroom=1.0)
    return GpuBudget(detect_vram_mb())
