"""GpuBudget: servers that share one GPU lease VRAM instead of discovering the limit by crashing.

Phase 3 puts Stable Diffusion (~3 GB) next to Blender (~1 GB per process) on a 4 GB card. Each server declares
what one call needs (`gpu_mb` in its manifest); the gateway admits calls only while the sum fits.
"""

from __future__ import annotations

import asyncio

import pytest

from forge_gateway.gpu import GpuBudget

pytestmark = pytest.mark.unit


async def spin() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


async def test_calls_that_fit_run_together_and_the_one_that_does_not_waits():
    b = GpuBudget(total_mb=4096, headroom=1.0)
    order: list[str] = []
    gate = asyncio.Event()

    async def job(name: str, mb: int) -> None:
        async with b.lease(mb):
            order.append(f"{name}:start")
            await gate.wait()
            order.append(f"{name}:end")

    t1 = asyncio.create_task(job("blender1", 900))
    t2 = asyncio.create_task(job("blender2", 900))
    t3 = asyncio.create_task(job("sd", 3000))  # 900 + 900 + 3000 > 4096
    await spin()
    assert order == ["blender1:start", "blender2:start"] and b.snapshot()["waiting"] == 1
    gate.set()
    await asyncio.gather(t1, t2, t3)
    assert order.index("sd:start") > order.index("blender1:end")
    assert b.snapshot() == {"capacity_mb": 4096, "used_mb": 0, "waiting": 0}


async def test_headroom_is_reserved_for_the_desktop_and_driver():
    b = GpuBudget(total_mb=4096, headroom=0.9)
    assert b.snapshot()["capacity_mb"] == 3686  # int(4096 * 0.9)


async def test_a_request_bigger_than_the_whole_gpu_runs_alone_instead_of_deadlocking():
    b = GpuBudget(total_mb=2048, headroom=1.0)
    async with b.lease(6000):  # clamped to the capacity: it may use everything, but only by itself
        assert b.snapshot()["used_mb"] == 2048
        small = asyncio.create_task(_try(b, 100))
        await spin()
        assert not small.done()
    assert await small is True


async def _try(b: GpuBudget, mb: int) -> bool:
    async with b.lease(mb):
        return True


async def test_waiters_are_served_in_arrival_order_so_a_big_job_is_not_starved():
    b = GpuBudget(total_mb=3000, headroom=1.0)
    started: list[str] = []
    release_first = asyncio.Event()

    async def first() -> None:
        async with b.lease(1000):
            await release_first.wait()

    async def waiter(name: str, mb: int) -> None:
        async with b.lease(mb):
            started.append(name)

    t0 = asyncio.create_task(first())
    await spin()
    big = asyncio.create_task(waiter("big", 2500))   # cannot fit next to the first job
    await spin()
    small = asyncio.create_task(waiter("small", 500))  # would fit, but arrived after "big"
    await spin()
    assert started == []  # strict FIFO: small does not jump the queue
    release_first.set()
    await asyncio.gather(t0, big, small)
    assert started == ["big", "small"]


async def test_a_cancelled_waiter_leaves_the_queue_and_never_leaks_vram():
    b = GpuBudget(total_mb=1000, headroom=1.0)
    hold = asyncio.Event()

    async def holder() -> None:
        async with b.lease(1000):
            await hold.wait()

    t0 = asyncio.create_task(holder())
    await spin()
    victim = asyncio.create_task(_try(b, 600))
    await spin()
    assert b.snapshot()["waiting"] == 1
    victim.cancel()
    with pytest.raises(asyncio.CancelledError):
        await victim
    assert b.snapshot()["waiting"] == 0
    hold.set()
    await t0
    assert b.snapshot()["used_mb"] == 0
    assert await _try(b, 1000) is True  # the full budget is available again


async def test_an_exception_inside_the_lease_still_releases_it():
    b = GpuBudget(total_mb=1000, headroom=1.0)
    with pytest.raises(RuntimeError):
        async with b.lease(800):
            raise RuntimeError("render crashed")
    assert b.snapshot()["used_mb"] == 0


async def test_no_gpu_or_zero_cost_calls_are_never_throttled():
    for b in (GpuBudget(total_mb=None), GpuBudget(total_mb=0)):
        async with b.lease(3000), b.lease(3000):
            assert b.snapshot()["used_mb"] == 0
    async with GpuBudget(total_mb=1000, headroom=1.0).lease(0):
        pass


async def test_waiting_longer_than_the_timeout_is_a_timeout_error():
    b = GpuBudget(total_mb=1000, headroom=1.0)
    async with b.lease(1000):
        with pytest.raises(TimeoutError, match="GPU"):
            async with b.lease(500, timeout=0.05):
                pass
    assert b.snapshot() == {"capacity_mb": 1000, "used_mb": 0, "waiting": 0}


def test_the_budget_follows_the_event_loop_it_is_used_on():
    """Tests and scripts create several loops; leftover state from a dead loop must not wedge the next one."""
    b = GpuBudget(total_mb=1000, headroom=1.0)

    async def leak() -> None:
        b.lease(1000).__aenter__  # noqa: B018 - touching the API without ever releasing

    asyncio.run(_hold_forever_then_abandon(b))
    assert asyncio.run(_try(b, 1000)) is True


async def _hold_forever_then_abandon(b: GpuBudget) -> None:
    cm = b.lease(1000)
    await cm.__aenter__()  # never exited: the loop ends with the lease held
