"""Vehicle sound is synthesised from the shot plan (services.audio.vehicle_sfx)."""

from __future__ import annotations

import numpy as np
import pytest

from forge_blender_runtime import vehicle_motion as vm
from services.audio.music import SR
from services.audio.vehicle_sfx import drive_sfx

pytestmark = pytest.mark.unit


def plan(**kw):
    return vm.plan_shot(vm.DriftSpec(**{"duration": 5.0, "seed": 3, **kw}))


def band_energy(x: np.ndarray, lo: float, hi: float) -> float:
    spec = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(x.size, 1 / SR)
    return float(spec[(f >= lo) & (f <= hi)].sum())


def test_the_sound_is_as_long_as_the_shot_audible_and_never_clips():
    p = plan()
    a = drive_sfx(p.frames, 24, seed=3)
    assert a.dtype == np.float32 and abs(a.size / SR - 5.0) < 0.01
    assert 0.5 < np.max(np.abs(a)) <= 0.71 and np.sqrt(np.mean(a ** 2)) > 0.05
    assert np.all(np.isfinite(a)) and abs(a[0]) < 0.05 and abs(a[-1]) < 0.05   # faded in and out


def test_it_is_deterministic():
    p = plan()
    assert np.array_equal(drive_sfx(p.frames, 24, seed=3), drive_sfx(p.frames, 24, seed=3))
    assert not np.array_equal(drive_sfx(p.frames, 24, seed=3), drive_sfx(p.frames, 24, seed=4))


def test_tyre_screech_is_there_while_drifting_and_absent_when_cruising():
    drift, cruise = plan(mode="drift"), plan(mode="cruise")
    hi = lambda p: band_energy(drive_sfx(p.frames, 24, 3), 2000, 4000)  # noqa: E731
    assert hi(drift) > 5 * hi(cruise)


def test_the_engine_gets_higher_and_louder_when_the_car_is_faster():
    slow, fast = plan(mode="cruise", speed=10.0), plan(mode="cruise", speed=32.0)

    def pitch(p):
        a = drive_sfx(p.frames, 24, 3)[SR:4 * SR]
        spec = np.abs(np.fft.rfft(a * np.hanning(a.size)))
        f = np.fft.rfftfreq(a.size, 1 / SR)
        return f[(f > 30) & (f < 400)][np.argmax(spec[(f > 30) & (f < 400)])]

    assert pitch(fast) > 1.4 * pitch(slow)


def test_the_screech_follows_the_slide_in_time():
    p = plan(mode="drift")
    a = drive_sfx(p.frames, 24, 3)
    hi = np.array([band_energy(a[int(i / 24 * SR):int((i + 6) / 24 * SR)], 2000, 4000) for i in range(0, len(p.frames) - 6, 6)])
    slide = np.array([np.mean([f.drift for f in p.frames[i:i + 6]]) for i in range(0, len(p.frames) - 6, 6)])
    assert np.corrcoef(hi, slide)[0, 1] > 0.6
