"""KeepAwake: reference counting and release, tested with a recording setter (no OS calls)."""

from __future__ import annotations

import pytest

from forge_servers.common.keepawake import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, KeepAwake

pytestmark = pytest.mark.unit


def test_overlapping_holders_share_one_request_and_the_last_releases_it():
    calls: list[int] = []
    ka = KeepAwake(calls.append)
    with ka:
        with ka:
            assert ka.holders == 2
        assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED] and ka.holders == 1  # not released yet
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED, ES_CONTINUOUS] and ka.holders == 0


def test_a_failing_render_still_releases():
    calls: list[int] = []
    ka = KeepAwake(calls.append)
    with pytest.raises(RuntimeError), ka:
        raise RuntimeError("blender crashed")
    assert calls[-1] == ES_CONTINUOUS and ka.holders == 0


def test_disabled_or_unsupported_platform_is_a_harmless_noop():
    ka = KeepAwake(enabled=False)
    with ka:
        assert ka.holders == 1
    assert ka.holders == 0


def test_the_real_windows_call_is_accepted_by_the_os():
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows only")
    ka = KeepAwake()
    with ka:  # a real SetThreadExecutionState round-trip: must not raise
        assert ka.holders == 1
