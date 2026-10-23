"""Keep the machine awake while a long render runs.

A 30-minute render on a laptop that goes to sleep at minute 5 finishes after the user comes back, or never
(found in Phase 2: the 12-shot demo took 83 minutes of wall-clock for ~26 minutes of rendering because Windows
kept entering Modern Standby). While at least one holder is active the OS is asked not to sleep; it is released
when the last one finishes, so an idle server never keeps a machine awake.

Windows: ``SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)``. The request belongs to the calling
thread, so acquire/release must happen on the same thread — true for the server's event loop.
Other platforms: a no-op for now (macOS ``caffeinate`` / Linux ``systemd-inhibit`` are on the roadmap).
UNVERIFIED: that this stops *Modern Standby* specifically (it is documented for classic sleep); see RUNBOOK.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _windows_setter() -> Callable[[int], None] | None:
    if sys.platform != "win32":
        return None
    import ctypes

    fn = ctypes.windll.kernel32.SetThreadExecutionState
    fn.argtypes = [ctypes.c_uint]
    fn.restype = ctypes.c_uint
    return lambda flags: fn(flags)


class KeepAwake:
    """Reference-counted, so overlapping renders share one request and the last one to finish releases it."""

    def __init__(self, setter: Callable[[int], None] | None = None, *, enabled: bool = True) -> None:
        self._setter = setter if setter is not None else (_windows_setter() if enabled else None)
        self._holders = 0

    @property
    def holders(self) -> int:
        return self._holders

    def __enter__(self) -> KeepAwake:
        self._holders += 1
        if self._holders == 1 and self._setter:
            self._setter(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        return self

    def __exit__(self, *_exc: object) -> None:
        self._holders = max(0, self._holders - 1)
        if self._holders == 0 and self._setter:
            self._setter(ES_CONTINUOUS)  # clears the request


keep_awake = KeepAwake()
