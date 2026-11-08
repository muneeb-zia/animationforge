"""A car you can hear working (numpy): engine, exhaust, tyres and wind, built from what the physics did on every frame.

**The engine** is modelled the way a four-cylinder makes sound. Four firings every two turns of the crank give a strong tone at
twice the engine speed, and slight differences between cylinders put in the half-orders that make it rasp instead of hum. That passes
through the fixed resonances of the exhaust, so as the revs climb the tone sweeps through them and the sound opens up, which is what a
rising note can never do by just changing pitch. Throttle sets how loud and how bright. Lifting at high revs crackles, and sitting on
the limiter stutters.

**The rotary** is built differently, because it is a different machine. Two rotors fire once per turn of the shaft each: an even, buzzing pulse, and at high revs a hard
"brap" where a piston engine would sing. It has almost none of the half-orders, its exhaust is shorter and rawer, and the turbos add a rising whine and a chirp when the throttle shuts.

**The tyres** screech: narrow bands of noise that wander and flutter as rubber skips on asphalt, not notes, which whistle. **The camera** decides what you hear: distance sets level
and dulls the top, a car passing close bends the pitch (Doppler), and the side it is on sets the pan, so each cut has its own sound.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

SR = 44100
ORDERS = 56            # half-orders of the crank speed
EXHAUST = ((105.0, 34.0, 2.6), (210.0, 60.0, 2.0), (395.0, 90.0, 1.7), (760.0, 170.0, 1.25), (1450.0, 340.0, 0.8), (2900.0, 700.0, 0.4))


def _curve(frames: Sequence[Any], name: str, fps: int, n: int, smooth: float = 0.03) -> np.ndarray:
    """A per-frame value as a smooth audio-rate control."""
    t_frames = np.arange(len(frames)) / fps
    values = np.array([float(getattr(f, name)) for f in frames], dtype=np.float64)
    out = np.interp(np.arange(n) / SR, t_frames, values)
    if smooth > 0:
        k = max(1, int(SR * smooth))
        out = np.convolve(out, np.ones(k) / k, "same")
    return out


def _filter(x: np.ndarray, gain) -> np.ndarray:
    n = x.shape[0]
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = gain(f)
    return np.fft.irfft(spec * (g[:, None] if x.ndim == 2 else g), n=n, axis=0)


def band(x: np.ndarray, low: float, high: float) -> np.ndarray:
    return _filter(x, lambda f: (1 - 1 / (1 + (f / max(low, 1e-3)) ** 4)) / (1 + (f / high) ** 4))


def _wander(n: int, step: int, rng: np.random.Generator) -> np.ndarray:
    """Slow random drift: nothing mechanical is perfectly steady."""
    xp = np.arange(0, n + step, step)
    return np.interp(np.arange(n), xp, rng.standard_normal(len(xp)))


def _peak(x: np.ndarray, level: float = 1.0) -> np.ndarray:
    return x * (level / max(float(np.abs(x).max()), 1e-9))


def engine(rpm: np.ndarray, load: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """The engine and exhaust. *rpm* and *load* (0-1) at audio rate."""
    n = rpm.size
    jitter = _wander(n, 500, rng) * 0.012
    crank = 2 * np.pi * np.cumsum(rpm / 60.0) / SR + jitter
    hz = rpm / 60.0
    out = np.zeros(n)
    tilt = 1.25 - 0.5 * load  # more throttle, more top end
    for k in range(1, ORDERS + 1):
        order = k / 2.0
        firing = k % 4 == 0
        weight = 1.0 if firing else (0.3 if k % 2 == 0 else 0.13 + 0.12 * load)  # cylinders are never identical: this is the rasp
        amp = weight / order ** tilt
        amp = amp * (order * hz < 15000)
        out += amp * np.sin(order * crank + 1.7 * k)
    # every firing is a little different in strength
    firings = np.floor(crank / np.pi).astype(np.int64)
    rough = rng.normal(1.0, 0.09 + 0.04 * float(load.mean()), int(firings.max() - firings.min()) + 2)
    out *= rough[firings - firings.min()]

    def pipes(f: np.ndarray) -> np.ndarray:
        gain = 0.28 + sum(g / (1 + ((f - c) / w) ** 2) for c, w, g in EXHAUST)
        return gain * (1 - 1 / (1 + (f / 42.0) ** 4)) / (1 + (f / 9000.0) ** 2)

    out = _filter(_peak(out), pipes)
    # the breath of the intake: noise shaped to the firing pulses, and it only sings with the throttle open
    pulse = 0.5 + 0.5 * np.sin(2 * crank)
    air = band(rng.standard_normal(n), 900.0, 5200.0) * pulse ** 2 * (0.08 + load)
    out = _peak(out) + 0.24 * _peak(air)
    out = np.tanh(out * (1.3 + 1.6 * load))
    gate = 0.34 + 0.66 * load ** 0.7
    limit = np.clip((rpm - 7580.0) / 90.0, 0, 1)  # the fuel cut: a hard stutter against the limiter
    stutter = 0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 27.0 * np.arange(n) / SR))
    return out * gate * (1 - limit * (1 - 0.25) * (1 - stutter))


ROTARY_ORDERS = 40      # whole orders of the shaft speed
ROTARY_EXHAUST = ((135.0, 45.0, 2.4), (290.0, 80.0, 2.2), (620.0, 150.0, 1.9), (1180.0, 280.0, 1.5), (2300.0, 620.0, 1.1), (4200.0, 1200.0, 0.55))


def rotary(rpm: np.ndarray, load: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """A twin-rotor engine with twin turbos. Its firing rate is twice the shaft speed, as a four-cylinder's is, so it would sit on the same note: what tells them apart is the
    pulse. Rotors fire evenly and sharply, with overlap at the ports, so the wave is a buzz rich in high orders, not a rounded rasp."""
    n = rpm.size
    # a rotary revs higher, and these cars are driven in a lower gear for the same road speed
    shaft = rpm * 1.12
    shaft_angle = 2 * np.pi * np.cumsum(shaft / 60.0) / SR + _wander(n, 700, rng) * 0.008
    hz = shaft / 60.0
    out = np.zeros(n)
    tilt = 0.92 - 0.3 * load
    for k in range(1, ROTARY_ORDERS + 1):
        firing = k % 2 == 0
        weight = 1.0 if firing else 0.09 + 0.05 * load  # the odd orders come only from one rotor differing from the other
        amp = weight / k ** tilt * (k * hz < 16000)
        out += amp * np.sin(k * shaft_angle + 0.9 * k * k)
    firings = np.floor(shaft_angle / np.pi).astype(np.int64)
    strength = rng.normal(1.0, 0.05, int(firings.max() - firings.min()) + 2)
    out *= strength[firings - firings.min()]

    def pipes(f: np.ndarray) -> np.ndarray:
        gain = 0.42 + sum(g / (1 + ((f - c) / w) ** 2) for c, w, g in ROTARY_EXHAUST)
        return gain * (1 - 1 / (1 + (f / 58.0) ** 4)) / (1 + (f / 11000.0) ** 2)

    out = _filter(_peak(out), pipes)
    out = np.sign(out) * np.abs(_peak(out)) ** 0.82  # the brap: pulses with hard shoulders
    # the turbos: a whine that climbs with boost, which takes a moment to build
    k_boost = int(SR * 0.28)
    boost = np.convolve(load * np.clip(shaft / 8200.0, 0, 1) ** 1.2, np.ones(k_boost) / k_boost, "same")
    whine_hz = 2100.0 + 4200.0 * boost
    whine = np.sin(2 * np.pi * np.cumsum(whine_hz) / SR) + 0.4 * np.sin(2 * np.pi * np.cumsum(whine_hz * 1.51) / SR)
    # the blow-off: a chirp of air each time the throttle shuts on boost
    air = np.zeros(n)
    shut = np.where((load[1:] < 0.3) & (load[:-1] >= 0.3) & (boost[1:] > 0.28))[0]
    last = -SR
    for at in shut:
        if at - last < SR // 2:
            continue
        last = int(at)
        d = int(0.32 * SR)
        t = np.arange(d) / SR
        chirp = band(rng.standard_normal(d), 1800.0, 6400.0) * np.exp(-t / 0.08) * np.minimum(1, t / 0.006)
        flutter = 0.65 + 0.35 * np.sign(np.sin(2 * np.pi * 22 * t))
        e = min(n, at + d)
        air[at:e] += (chirp * flutter)[: e - at]
    mix = _peak(out) + 0.055 * whine * np.clip(boost, 0, 1) + 0.3 * _peak(air) * float(np.abs(air).max() > 0)
    mix = np.tanh(mix * (1.5 + 1.5 * load))
    gate = 0.32 + 0.68 * load ** 0.6
    limit = np.clip((shaft - 8500.0) / 100.0, 0, 1)
    stutter = 0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 34.0 * np.arange(n) / SR))
    return mix * gate * (1 - limit * 0.75 * (1 - stutter))


def popup_clack(mix: np.ndarray, off_at: float, on_at: float, level: float = 0.14) -> None:
    """The little electric motor and the stop at the end of its travel, on the car's own soundtrack: the pop-ups going down, and coming up."""
    rng = np.random.default_rng(9)
    for when in (off_at, on_at):
        d = int(0.55 * SR)
        t = np.arange(d) / SR
        motor = (np.sin(2 * np.pi * 240 * t) + 0.5 * np.sign(np.sin(2 * np.pi * 480 * t))) * np.minimum(1, t / 0.02) * np.clip((0.42 - t) / 0.05, 0, 1) * 0.3
        clack_at = int(0.42 * SR)
        clack = np.zeros(d)
        m = d - clack_at
        tc = np.arange(m) / SR
        clack[clack_at:] = (np.sin(2 * np.pi * 620 * tc) * 0.6 + rng.standard_normal(m) * 0.7) * np.exp(-tc / 0.012)
        s = int(when * SR)
        e = min(mix.shape[0], s + d)
        if s < e:
            mix[s:e] += ((motor + clack)[: e - s] * level)[:, None]


def crackle(rpm: np.ndarray, throttle: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Unburnt fuel popping in the exhaust after a lift at high revs."""
    n = rpm.size
    out = np.zeros(n)
    lift = np.diff(throttle, prepend=throttle[0]) < -0.0006
    hot = np.convolve(lift.astype(np.float64), np.ones(int(SR * 0.55)), "full")[:n] > 0
    live = hot & (rpm > 4300) & (throttle < 0.25)
    i = 0
    while i < n:
        if live[i] and rng.random() < 14.0 / SR * 80:
            d = int(rng.uniform(0.006, 0.03) * SR)
            t = np.arange(d) / SR
            burst = rng.standard_normal(d) * np.exp(-t / 0.006) + 1.6 * np.sin(2 * np.pi * rng.uniform(70, 130) * t) * np.exp(-t / 0.012)
            e = min(n, i + d)
            out[i:e] += burst[: e - i] * rng.uniform(0.25, 1.0)
            i += int(rng.uniform(0.025, 0.11) * SR)
        else:
            i += 80
    return out


TYRE_BANDS = ((820.0, 75.0), (1180.0, 95.0), (1640.0, 120.0), (2260.0, 170.0), (3050.0, 240.0))


def _rough(n: int, rng: np.random.Generator) -> np.ndarray:
    """Rubber skipping on asphalt: an uneven flutter, 40 to 170 times a second, that never settles into a pitch."""
    raw = rng.standard_normal(n)
    flutter = band(raw, 40.0, 170.0)
    return np.clip(0.55 + 1.5 * flutter / max(float(np.std(flutter)) * 3, 1e-9), 0.05, 1.0)


def tyres(slip: np.ndarray, speed: np.ndarray, brake: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """(the screech of the sliding rears, the low scrub under it). A screech is narrow bands of noise, not notes: tones whistle. Which
    bands sing wanders on its own and climbs as the slide gets harder, so it never holds one pitch."""
    n = slip.size
    gate = np.clip((slip - 0.16) / 0.5, 0, 1) ** 1.4
    k = int(SR * 0.07)
    gate = np.convolve(gate, np.ones(k) / k, "same")  # rubber takes a moment to start singing
    hard = np.clip(slip / 1.1, 0, 1)
    noise = rng.standard_normal(n)
    screech = np.zeros(n)
    for i, (centre, width) in enumerate(TYRE_BANDS):
        sing = _filter(noise, lambda f, c=centre, w=width: 1 / (1 + ((f - c) / w) ** 2))
        sing = sing / max(float(np.std(sing)), 1e-9)
        place = i / (len(TYRE_BANDS) - 1)
        wander = _wander(n, 3300, rng)  # 13 times a second this band opens or closes
        weight = np.clip(0.42 + 0.34 * wander + 0.75 * (hard - 0.5) * (place - 0.5), 0.0, 1.0) ** 2
        screech += sing * weight
    screech = screech / max(float(np.std(screech)) * 3.2, 1e-9)
    screech = np.tanh(screech) * _rough(n, rng) * gate
    under_brake = _peak(band(rng.standard_normal(n), 900.0, 2600.0)) * 0.1 * np.clip(brake, 0, 1) * np.clip(speed / 20, 0, 1)
    scrub = _peak(band(rng.standard_normal(n), 70.0, 620.0)) * gate * (0.7 + 0.3 * _rough(n, rng))
    return screech + under_brake, scrub


GRAIN_SECONDS = (0.09, 0.2)
GRAIN_SPACING = 0.035


def stretch(raw: np.ndarray, slip: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Any length of sound from a short recording, with no loop to hear: hundreds of tiny overlapping slices, each from a random place
    in its steady middle, and each pitched by how hard the tyres are sliding at that moment."""
    n = slip.size
    length = raw.size
    env = np.convolve(np.abs(raw), np.ones(2205) / 2205, "same")
    level = np.sqrt(np.convolve(raw * raw, np.ones(4410) / 4410, "same"))
    keep = np.where(env > 0.4 * env.max())[0]
    lo, hi = (int(keep[0]), int(keep[-1])) if keep.size > SR // 4 else (0, length - 1)
    settle = min(lo + int(0.1 * SR), hi - int(0.3 * SR))  # past the bite of the attack
    out = np.zeros(n)
    weight = np.zeros(n)
    t = 0
    while t < n:
        size = int(rng.uniform(*GRAIN_SECONDS) * SR)
        ratio = (0.9 + 0.3 * min(1.0, float(slip[t]) / 1.2)) * rng.uniform(0.975, 1.025)
        span = int(size * ratio)
        at = int(rng.integers(settle, max(settle + 1, hi - span)))
        grain = np.interp(np.arange(size) * ratio, np.arange(span + 1), raw[at:at + span + 1]) if at + span + 1 <= length else None
        if grain is not None:
            grain = grain / max(float(level[at + span // 2]), 1e-3)  # every slice equally loud: the slide's shape comes from the physics
            win = np.hanning(size)
            e = min(n, t + size)
            out[t:e] += (grain * win)[: e - t]
            weight[t:e] += (win * win)[: e - t]
        t += int(GRAIN_SPACING * SR * rng.uniform(0.7, 1.3))
    return out / np.sqrt(np.maximum(weight, 0.05))


def recorded_tyres(path: Path, slip: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """A real recording, as long as the slide needs. Each slide starts with the recording's own bite, then runs on the stretched
    body, and it is only there while the tyres are sliding."""
    import imageio_ffmpeg

    from services.audio.shorts_audio import decode

    raw = decode(path, imageio_ffmpeg.get_ffmpeg_exe()).mean(axis=1).astype(np.float64)
    n = slip.size
    body = stretch(raw, slip, rng)
    body = body / max(float(np.std(body)) * 3.2, 1e-9)
    gate = np.clip((slip - 0.16) / 0.5, 0, 1) ** 1.2
    k = int(SR * 0.045)
    gate = np.convolve(gate, np.ones(k) / k, "same")
    out = np.tanh(body) * gate
    # the real attack on the front of each slide
    on = gate > 0.12
    starts = np.where(on[1:] & ~on[:-1])[0]
    env = np.convolve(np.abs(raw), np.ones(2205) / 2205, "same")
    first = int(np.argmax(env > 0.25 * env.max()))
    bite = raw[first:first + int(0.26 * SR)]
    bite = bite / max(float(np.abs(bite).max()), 1e-9) * 0.9
    fade = np.linspace(1, 0, bite.size) ** 1.5
    last = -SR
    for at in starts:
        if at - last < SR:  # a wiggle in one slide is not a new slide
            continue
        last = int(at)
        e = min(n, at + bite.size)
        out[at:e] += (bite * fade)[: e - at]
    return out


def events(frames: Sequence[Any], fps: int, n: int, rng: np.random.Generator) -> np.ndarray:
    """The mechanical clunks: each gear change and the handbrake."""
    out = np.zeros(n)
    prev_gear, prev_hand = frames[0].gear, frames[0].hand
    for f in frames:
        i = int(f.t * SR)
        if f.gear != prev_gear or (f.hand and not prev_hand):
            d = int(0.05 * SR)
            t = np.arange(d) / SR
            knock = np.sin(2 * np.pi * 210 * t) * np.exp(-t / 0.012) + 0.4 * rng.standard_normal(d) * np.exp(-t / 0.006)
            e = min(n, i + d)
            out[i:e] += knock[: e - i]
        prev_gear, prev_hand = f.gear, f.hand
    return out


def listen(car: np.ndarray, frames: Sequence[Any], cameras: Sequence[Any], fps: int) -> np.ndarray:
    """Mono car sound as heard from each frame's camera: level by distance, duller far away, Doppler on a close pass, panned."""
    n = car.size
    t_f = np.arange(len(frames)) / fps
    t_a = np.arange(n) / SR
    pos = np.array([f.pos for f in frames])
    cam = np.array([c.pos for c in cameras])
    aim = np.array([c.target for c in cameras])
    gap = pos + np.array([0.0, 0.0, 0.6]) - cam
    dist = np.maximum(np.linalg.norm(gap, axis=1), 0.8)
    fwd = aim - cam
    fwd /= np.maximum(np.linalg.norm(fwd, axis=1, keepdims=True), 1e-6)
    right = np.stack([fwd[:, 1], -fwd[:, 0], np.zeros(len(fwd))], axis=1)
    right /= np.maximum(np.linalg.norm(right, axis=1, keepdims=True), 1e-6)
    pan = np.clip(np.sum(gap * right, axis=1) / dist, -1, 1)
    d_a = np.interp(t_a, t_f, dist)
    delayed = np.interp(t_a - d_a / 343.0, t_a, car)  # a shorter or longer path bends the pitch by itself
    dull = _filter(delayed, lambda f: 1 / (1 + (f / 1400.0) ** 2))
    far = np.clip((d_a - 5.0) / 22.0, 0, 1)
    heard = delayed * (1 - far) + dull * far
    level = 1 / np.maximum(1.0, d_a / 5.5) ** 0.85
    p = np.interp(t_a, t_f, pan) * 0.72
    return np.stack([heard * level * np.sqrt((1 - p) / 2), heard * level * np.sqrt((1 + p) / 2)], axis=1) * 1.41


def _pitched(x: np.ndarray, ratio: float) -> np.ndarray:
    if ratio == 1.0:
        return x
    return np.interp(np.arange(x.size) * ratio, np.arange(x.size), x, right=0.0)


def drive(frames: Sequence[Any], cameras: Sequence[Any], fps: int, seed: int = 0, tyre_recording: Path | None = None, *, sound: str = "i4", tyre_pitch: float = 1.0) -> np.ndarray:
    """Stereo sound of the car for the whole shot, as heard from the cameras. *tyre_recording*: a real squeal to use instead of the
    synthesised one. *sound*: "i4" or "rotary". *tyre_pitch*: a different car, on different rubber."""
    n = int(round(len(frames) / fps * SR))
    rng = np.random.default_rng(seed + 11)
    rpm = _curve(frames, "rpm", fps, n, 0.012)
    throttle = _curve(frames, "throttle", fps, n, 0.012)
    speed = _curve(frames, "speed", fps, n)
    slip = _curve(frames, "rear_slip", fps, n, 0.05)
    brake = _curve(frames, "brake", fps, n)
    eng = rotary(rpm, throttle, rng) if sound == "rotary" else engine(rpm, throttle, rng)
    pops = crackle(rpm, throttle, rng)
    howl, scrub = tyres(slip, speed, brake, rng)
    screech_level = 0.27
    if tyre_recording is not None:
        howl = recorded_tyres(tyre_recording, slip, rng)
        screech_level = 0.36  # a real tyre sits in the mix more easily than a synthesised one
    howl, scrub = _pitched(howl, tyre_pitch), _pitched(scrub, tyre_pitch)
    wind = _peak(band(rng.standard_normal(n), 140.0, 2400.0)) * np.clip(speed / 34.0, 0, 1) ** 1.6
    knocks = events(frames, fps, n, rng)
    car = 0.68 * eng + 0.42 * _peak(pops) * (np.abs(pops).max() > 0) + screech_level * howl + 0.16 * scrub + 0.1 * wind + 0.2 * _peak(knocks)
    heard = listen(car, frames, cameras, fps)
    fade = min(int(SR * 0.05), n // 4)
    ramp = np.linspace(0, 1, fade)[:, None]
    heard[:fade] *= ramp
    heard[-fade:] *= ramp[::-1]
    return heard.astype(np.float32)


__all__ = ["band", "crackle", "drive", "engine", "listen", "popup_clack", "recorded_tyres", "rotary", "stretch", "tyres"]
