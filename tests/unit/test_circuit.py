"""Circuit breaker: stop hammering a dead engine, probe it again after a cooldown."""

from __future__ import annotations

import pytest

from forge_gateway.circuit import BreakerBoard, CircuitBreaker, State

pytestmark = pytest.mark.unit


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def make(threshold=3, cooldown=30.0) -> tuple[CircuitBreaker, Clock]:
    clock = Clock()
    return CircuitBreaker(failure_threshold=threshold, cooldown_s=cooldown, clock=clock), clock


def test_closed_allows_and_opens_after_consecutive_failures():
    cb, _ = make(threshold=3)
    for _ in range(2):
        assert cb.allow()
        cb.record_failure()
    assert cb.state is State.CLOSED and cb.allow()
    cb.record_failure()
    assert cb.state is State.OPEN
    assert not cb.allow()


def test_success_resets_the_failure_streak():
    cb, _ = make(threshold=3)
    cb.record_failure()
    cb.record_failure()
    cb.record_success()
    cb.record_failure()
    cb.record_failure()
    assert cb.state is State.CLOSED  # streak was broken, so 2 < 3


def test_open_becomes_half_open_after_cooldown_and_allows_exactly_one_probe():
    cb, clock = make(threshold=1, cooldown=30)
    cb.record_failure()
    assert not cb.allow()
    clock.t += 29
    assert not cb.allow()
    clock.t += 2
    assert cb.allow()                  # the probe
    assert cb.state is State.HALF_OPEN
    assert not cb.allow()              # a second caller must wait for the probe's verdict


def test_probe_success_closes_and_probe_failure_reopens_with_fresh_cooldown():
    cb, clock = make(threshold=1, cooldown=30)
    cb.record_failure()
    clock.t += 31
    assert cb.allow()
    cb.record_success()
    assert cb.state is State.CLOSED and cb.allow()

    cb.record_failure()
    clock.t += 31
    assert cb.allow()
    cb.record_failure()                # probe fails
    assert cb.state is State.OPEN
    clock.t += 29
    assert not cb.allow()              # cooldown restarted from the failed probe
    clock.t += 2
    assert cb.allow()


def test_retry_after_reports_remaining_cooldown():
    cb, clock = make(threshold=1, cooldown=30)
    assert cb.retry_after() == 0
    cb.record_failure()
    clock.t += 10
    assert cb.retry_after() == pytest.approx(20)


def test_board_gives_each_provider_its_own_breaker():
    board = BreakerBoard(failure_threshold=1, cooldown_s=30)
    board.get("a").record_failure()
    assert not board.get("a").allow() and board.get("b").allow()
    assert board.snapshot() == {"a": "open", "b": "closed"}
