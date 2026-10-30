"""Engine, tyre-screech and wind sound for a vehicle shot, synthesised from the shot's own plan (numpy only).

The same ``vehicle_motion`` plan that places the car drives the sound: the engine's pitch follows the car's speed
and rises while the rear wheels spin up in a drift, the tyre screech is band-limited noise gated by how hard the car
is sliding, and wind follows speed. Because it is computed from the plan it is perfectly in sync with the picture,
free, offline and identical on every run.
"""

from __future__ import annotations

import numpy as np

from forge_blender_runtime import vehicle_motion as vm
from services.audio.music import SR


def _band(noise: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Zero-phase band-pass by FFT masking (the clip is short, so this is cheap)."""
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(noise.size, 1.0 / SR)
    spec[(freqs < lo) | (freqs > hi)] = 0.0
    return np.fft.irfft(spec, n=noise.size)


def _control(values: list[float], fps: int, n: int) -> np.ndarray:
    """A per-frame control curve resampled to audio rate (linear)."""
    t_frames = np.arange(len(values)) / fps
    t_audio = np.arange(n) / SR
    return np.interp(t_audio, t_frames, np.asarray(values, dtype=np.float64))


def drive_sfx(frames: list[vm.CarFrame], fps: int, seed: int = 0) -> np.ndarray:
    """Mono float32 audio (peak about -3 dB) the length of the shot."""
    n = int(round(len(frames) / fps * SR))
    rng = np.random.default_rng(seed)
    speed = _control([f.speed for f in frames], fps, n)
    drift = _control([f.drift for f in frames], fps, n)
    rate = _control([getattr(f, "rate", 1.0) for f in frames], fps, n)       # playback rate: < 1 in slow motion
    # smooth the controls so pitch glides instead of stepping at frame boundaries
    k = np.ones(int(SR * 0.05)) / int(SR * 0.05)
    speed, drift, rate = np.convolve(speed, k, "same"), np.convolve(drift, k, "same"), np.convolve(rate, k, "same")

    rpm_hz = (38.0 + 3.1 * speed + 70.0 * drift) * (0.45 + 0.55 * rate)   # a four-cylinder; slow motion drops the pitch
    phase = 2 * np.pi * np.cumsum(rpm_hz) / SR
    engine = sum(np.sin(h * phase + h) / h ** 1.15 for h in range(1, 9))
    engine += 0.35 * np.sin(0.5 * phase)                 # firing-order rumble below the fundamental
    engine *= 1.0 + 0.25 * np.sin(2 * np.pi * 7.0 * np.arange(n) / SR)
    engine = np.tanh(1.6 * engine / np.max(np.abs(engine)))
    engine *= 0.55 + 0.45 * np.clip(drift * 1.4 + 0.35, 0, 1)   # louder when it is working hard

    noise = rng.standard_normal(n)
    screech = _band(noise, 1500.0, 4200.0)
    screech_slow = _band(noise, 500.0, 1400.0)   # the same screech an octave down, used while slowed
    screech /= max(np.max(np.abs(screech)), 1e-9)
    screech_slow /= max(np.max(np.abs(screech_slow)), 1e-9)
    screech = rate * screech + (1.0 - rate) * screech_slow
    gate = np.clip((drift - 0.1) / 0.5, 0, 1) ** 1.3
    screech *= gate * (0.7 + 0.3 * np.sin(2 * np.pi * (11.0 + 6.0 * drift) * np.arange(n) / SR + 2.0))
    rumble = _band(rng.standard_normal(n), 60.0, 400.0)  # tyres scrubbing the tarmac
    rumble = rumble / max(np.max(np.abs(rumble)), 1e-9) * gate

    wind = _band(rng.standard_normal(n), 120.0, 1800.0)
    wind = wind / max(np.max(np.abs(wind)), 1e-9) * np.clip(speed / 35.0, 0, 1) ** 1.5

    out = 0.50 * engine + 0.34 * screech + 0.18 * rumble + 0.16 * wind
    fade = min(int(SR * 0.08), n // 4)
    ramp = np.linspace(0.0, 1.0, fade)
    out[:fade] *= ramp
    out[-fade:] *= ramp[::-1]
    out *= 0.7 / max(np.max(np.abs(out)), 1e-9)
    return out.astype(np.float32)
