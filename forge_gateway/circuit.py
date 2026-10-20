"""Circuit breaker (architecture §9.3): stop sending work to an engine that keeps failing.

Without one, every call during an outage pays the full timeout before falling back, so a dead TTS server
turns a 12-line film into 12 slow failures. With one, the first few failures open the circuit and later
calls skip the provider instantly; after a cooldown exactly one *probe* call is let through to find out
whether it has recovered.

    CLOSED --(N consecutive failures)--> OPEN --(cooldown elapsed)--> HALF_OPEN
       ^                                   ^                              |
       |                                   +------ probe fails -----------+
       +------------------------------- probe succeeds -------------------+
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from enum import StrEnum


class State(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 30.0, *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._threshold = max(1, failure_threshold)
        self._cooldown = cooldown_s
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at = 0.0
        self._state = State.CLOSED
        self._probe_in_flight = False

    @property
    def state(self) -> State:
        return self._state

    def allow(self) -> bool:
        """May a call go to this provider right now? In HALF_OPEN only one caller (the probe) gets True."""
        with self._lock:
            if self._state is State.CLOSED:
                return True
            if self._state is State.OPEN:
                if self._clock() - self._opened_at < self._cooldown:
                    return False
                self._state = State.HALF_OPEN
                self._probe_in_flight = True
                return True
            if self._probe_in_flight:  # HALF_OPEN: someone is already testing it
                return False
            self._probe_in_flight = True
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._probe_in_flight = False
            self._state = State.CLOSED

    def record_failure(self) -> None:
        with self._lock:
            self._probe_in_flight = False
            if self._state is State.HALF_OPEN:  # the probe failed: back to OPEN with a fresh cooldown
                self._trip()
                return
            self._failures += 1
            if self._failures >= self._threshold:
                self._trip()

    def retry_after(self) -> float:
        """Seconds until a probe will be allowed (0 when calls are allowed)."""
        if self._state is State.OPEN:
            return max(0.0, self._cooldown - (self._clock() - self._opened_at))
        return 0.0

    def _trip(self) -> None:
        self._state = State.OPEN
        self._opened_at = self._clock()


class BreakerBoard:
    """One breaker per provider name, created on first use."""

    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 30.0) -> None:
        self._threshold, self._cooldown = failure_threshold, cooldown_s
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, name: str) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(self._threshold, self._cooldown)
        return self._breakers[name]

    def snapshot(self) -> dict[str, str]:
        return {name: b.state.value for name, b in self._breakers.items()}
