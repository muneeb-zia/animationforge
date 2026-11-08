"""The car's sound follows the physics: the engine's tone is its revs, and tyres only scream while they slide."""

from __future__ import annotations

import numpy as np

from services.audio import engine_sound as es
from services.audio import eurobeat as eb

SR = es.SR


def _loudest(x: np.ndarray, low: float, high: float) -> float:
    s = np.abs(np.fft.rfft(x * np.hanning(x.size)))
    f = np.fft.rfftfreq(x.size, 1 / SR)
    keep = (f > low) & (f < high)
    return float(f[keep][s[keep].argmax()])


def test_the_engine_tone_is_its_firing_rate():
    for rpm in (3000.0, 6000.0):
        n = SR
        x = es.engine(np.full(n, rpm), np.full(n, 1.0), np.random.default_rng(1))
        assert abs(_loudest(x, 60, 500) - rpm / 30) < 6  # four cylinders fire twice per turn


def test_open_throttle_is_louder_and_brighter_than_closed():
    n = SR // 2
    on = es.engine(np.full(n, 5000.0), np.full(n, 1.0), np.random.default_rng(1))
    off = es.engine(np.full(n, 5000.0), np.full(n, 0.0), np.random.default_rng(1))
    assert np.std(on) > 1.5 * np.std(off)


def test_the_limiter_stutters():
    n = SR
    free = es.engine(np.full(n, 7000.0), np.full(n, 1.0), np.random.default_rng(1))
    cut = es.engine(np.full(n, 7790.0), np.full(n, 1.0), np.random.default_rng(1))
    level = lambda x: np.convolve(np.abs(x), np.ones(300) / 300, "same")[2000:-2000]  # noqa: E731
    assert level(cut).std() / level(cut).mean() > 1.5 * level(free).std() / level(free).mean()


def test_tyres_are_silent_until_they_slide():
    n = SR
    rng = np.random.default_rng(2)
    slip = np.r_[np.zeros(n // 2), np.full(n - n // 2, 0.9)]
    screech, scrub = es.tyres(slip, np.full(n, 18.0), np.zeros(n), rng)
    assert np.std(screech[:n // 4]) < 0.001 and np.std(scrub[:n // 4]) < 0.001
    assert np.std(screech[-n // 4:]) > 0.05


def test_a_tyre_screech_is_noise_that_wanders_not_a_whistle():
    n = SR * 3
    screech, _ = es.tyres(np.full(n, 0.9), np.full(n, 18.0), np.zeros(n), np.random.default_rng(3))
    x = screech[SR // 2:]
    p = np.abs(np.fft.rfft(x * np.hanning(x.size))) ** 2
    f = np.fft.rfftfreq(x.size, 1 / SR)
    p = p[(f > 400) & (f < 6000)]
    top = np.sort(p)[::-1]
    assert top[: top.size // 100].sum() / p.sum() < 0.4  # the first version's few sharp partials read as a whistle
    bands = {round(_loudest(screech[i:i + 4096], 400, 6000), -2) for i in range(SR // 2, n - 4096, SR // 4)}
    assert len(bands) >= 3


def test_the_camera_decides_what_you_hear():
    class F:
        def __init__(self, x):
            self.pos = (x, 0.0, 0.0)

    class C:
        def __init__(self, x, y, aim=0.0):
            self.pos, self.target = (x, y, 1.0), (aim, 0.0, 0.5)

    tone = np.sin(2 * np.pi * 400 * np.arange(SR) / SR)
    frames = [F(0.0)] * 24
    near = es.listen(tone, frames, [C(0.0, -4.0)] * 24, 24)
    far = es.listen(tone, frames, [C(0.0, -40.0)] * 24, 24)
    left = es.listen(tone, frames, [C(4.0, -4.0, aim=4.0)] * 24, 24)  # looking past the car, with it off to one side
    assert np.std(near) > 3 * np.std(far)
    assert abs(np.std(left[:, 0]) - np.std(left[:, 1])) > 0.05  # off to one side, it pans


def test_the_music_drops_on_the_slide_and_keeps_its_length():
    x = eb.track(8.0, 3.0, None, 1)
    assert x.shape == (8 * SR, 2) and np.abs(x).max() <= 1.0
    rms = lambda a: float(np.sqrt(np.mean(a * a)))  # noqa: E731
    assert rms(x[int(3.05 * SR):int(5 * SR)]) > 1.1 * rms(x[:int(1.0 * SR)])


def test_the_same_seed_is_the_same_music():
    assert np.array_equal(eb.track(3.0, 1.0, None, 4), eb.track(3.0, 1.0, None, 4))


def _short_screech() -> np.ndarray:
    """A 2-second stand-in with an attack and a fade, like a real recording."""
    n = 2 * SR
    t = np.arange(n) / SR
    rng = np.random.default_rng(7)
    tone = sum(np.sin(2 * np.pi * f * t + rng.random() * 6) for f in (950, 1150, 1900, 2150))
    return tone * np.minimum(1, t / 0.1) * np.minimum(1, (2 - t) / 0.5) / 4


def test_a_short_recording_stretches_to_any_length_without_a_loop_to_hear():
    n = 6 * SR
    x = es.stretch(_short_screech(), np.full(n, 0.8), np.random.default_rng(1))
    assert x.size == n
    level = np.convolve(np.abs(x), np.ones(SR // 10) / (SR // 10), "same")[SR // 2:-SR // 2]
    assert level.std() / level.mean() < 0.35  # steady: no dips at seams
    body = x[SR:SR * 5] - x[SR:SR * 5].mean()
    spec = np.abs(np.fft.rfft(body, 2 * body.size)) ** 2
    ac = np.fft.irfft(spec)[: body.size]
    ac = ac / ac[0]
    # a plain 2-second loop would repeat itself almost exactly, and the raw body lasts about 1.4 s
    assert np.max(np.abs(ac[int(1.0 * SR):int(2.2 * SR)])) < 0.5


def test_a_harder_slide_raises_the_pitch():
    n = SR * 2
    raw = _short_screech()
    gentle = es.stretch(raw, np.full(n, 0.2), np.random.default_rng(1))
    hard = es.stretch(raw, np.full(n, 1.2), np.random.default_rng(1))
    assert _loudest(hard, 400, 3000) > _loudest(gentle, 400, 3000)


def test_a_recording_is_only_heard_while_the_tyres_slide(tmp_path):
    from services.audio.shorts_audio import write_stereo

    path = tmp_path / "squeal.wav"
    raw = _short_screech().astype(np.float32)
    write_stereo(path, np.stack([raw, raw], axis=1))
    n = 3 * SR
    slip = np.zeros(n)
    slip[SR:2 * SR] = 0.9
    x = es.recorded_tyres(path, slip, np.random.default_rng(2))
    assert np.abs(x[: SR // 2]).max() < 1e-3 and np.abs(x[-SR // 2:]).max() < 1e-3
    assert np.abs(x[SR + SR // 4:2 * SR - SR // 4]).std() > 0.02
