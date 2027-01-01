"""The place you see is the place you hear: ambience beds, room acoustics for voices, and music that follows the feeling.

* **Ambience**: each set has layers, real CC0 recordings under ``ASSET_LIBRARY/audio/ambience`` (birds, waves, a street,
  a crowd ...) plus the room sounds no free recording covers cleanly, synthesised here deterministically (room tone,
  fridge hum, a simmering pot, a clock, wind). Night swaps birds for crickets. A place keeps playing across shots and
  crossfades quickly at a change of place, so the sound cuts with the picture. A low-pass is "heard through a window".
* **Rooms**: a voice on screen gets the acoustic of where its speaker stands (a short room, a big stage). The narrator
  stays dry: the storyteller is not in the scene.
* **Music**: a film may change track between shots; a sad or scared beat gets a tender pad unless the director names a
  mood, so the score turns with the story instead of bouncing through the saddest moment.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

SR = 44100
LEVEL = 0.1          # every recording is brought to this RMS, so a layer's gain means the same for all of them
FADE_PLACE = 0.18    # seconds of crossfade at a change of place
FADE_MUSIC = 0.7
DUCK = 0.66          # the bed sinks by this share under speech
MAX_CREST = 6.0      # how far a source's peaks may stand above its level

# Layer: (source, gain, low-pass Hz; 0 = none)
Layer = tuple[str, float, float]
PLACES: dict[str, list[Layer]] = {
    "playground": [("birds", 0.36, 0), ("wind", 0.1, 0), ("chimes", 0.05, 0)],
    "park": [("birds", 0.42, 0), ("wind", 0.12, 0), ("stream", 0.06, 0)],
    "forest": [("birds", 0.46, 0), ("stream", 0.16, 0), ("wind", 0.16, 0)],
    "beach": [("waves", 0.62, 0), ("wind", 0.16, 0)],
    "snow_hill": [("wind", 0.34, 0), ("room", 0.1, 0)],
    "garden": [("birds", 0.4, 0), ("chimes", 0.1, 0), ("wind", 0.08, 0)],
    "street": [("city", 0.42, 0), ("birds", 0.08, 0)],
    "sports_track": [("crowd", 0.2, 4000), ("wind", 0.16, 0), ("birds", 0.08, 0)],
    "talent_stage": [("crowd", 0.32, 3000), ("hall", 0.12, 0)],
    "toy_kitchen": [("fridge", 0.2, 0), ("simmer", 0.16, 0), ("room", 0.16, 0), ("birds", 0.06, 1000)],
    "bedroom": [("room", 0.18, 0), ("clock", 0.07, 0), ("birds", 0.13, 1200)],
    "living_room": [("room", 0.18, 0), ("clock", 0.1, 0), ("birds", 0.08, 1000)],
    "classroom": [("room", 0.2, 0), ("clock", 0.08, 0), ("birds", 0.08, 1100)],
    "shop": [("room", 0.2, 0), ("crowd", 0.1, 1800), ("fridge", 0.1, 0)],
    "outdoors": [("birds", 0.3, 0), ("wind", 0.12, 0)],
    "indoors": [("room", 0.2, 0), ("birds", 0.06, 1000)],
}
NIGHT_SWAP = {"birds": "night", "chimes": "night", "city": "wind"}
SURFACES = {"playground": "grass", "park": "grass", "forest": "grass", "garden": "grass", "beach": "sand",
            "snow_hill": "snow", "street": "stone", "sports_track": "stone", "talent_stage": "wood",
            "toy_kitchen": "tile", "bedroom": "wood", "living_room": "wood", "classroom": "wood", "shop": "tile"}
# room -> (decay seconds, wet level). Outdoors has almost no reflections, a stage has plenty.
ROOMS: dict[str, tuple[float, float]] = {"bedroom": (0.3, 0.13), "living_room": (0.36, 0.14), "toy_kitchen": (0.42, 0.18),
                                         "classroom": (0.5, 0.16), "shop": (0.6, 0.15), "talent_stage": (1.5, 0.22),
                                         "sports_track": (0.5, 0.06)}
TENDER_FEELINGS = {"sad", "afraid", "crying", "scared", "worried"}


def place_of(scene: Mapping[str, Any] | None) -> str:
    """The sound world of a storyboard scene: its ``ambience`` if the director named one, else its set."""
    if not scene:
        return "outdoors"
    for key in ("ambience", "set"):
        name = scene.get(key)
        if isinstance(name, str) and name in PLACES:
            return name
    env = str(scene.get("environment") or "")
    return "indoors" if env in ("indoor", "kitchen", "classroom", "bedroom", "office", "shop", "stage") else "outdoors"


def surface_of(place: str) -> str:
    return SURFACES.get(place, "grass")


def segments_for(shots: Sequence[Mapping[str, Any]], scenes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Runs of one place over the film's timeline: ``{"t0", "t1", "place", "night", "extra"}``. A shot's own
    ``ambience`` (a list of source names: "rain") adds layers for just that stretch."""
    by_id = {str(s.get("id")): s for s in scenes}
    out: list[dict[str, Any]] = []
    for sh in shots:
        scene = by_id.get(str(sh.get("scene_id")))
        place = place_of(scene)
        night = str((scene or {}).get("time_of_day") or "") == "night"
        extra = [str(x) for x in (sh.get("ambience") or []) if str(x)]
        t0, t1 = float(sh["start"]), float(sh["start"]) + float(sh["duration"])
        if out and out[-1]["place"] == place and out[-1]["night"] == night and out[-1]["extra"] == extra:
            out[-1]["t1"] = t1
        else:
            out.append({"t0": t0, "t1": t1, "place": place, "night": night, "extra": extra})
    return out


# ── sources ────────────────────────────────────────────


def _rng(name: str, seed: int) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha1(f"{name}:{seed}".encode()).hexdigest()[:8], 16))


def band(x: np.ndarray, low: float = 0.0, high: float = 0.0, order: int = 2) -> np.ndarray:
    """A smooth band-pass (either edge optional) along the time axis, by FFT: no filter state, so no pops at the ends."""
    n = x.shape[0]
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    gain = np.ones_like(f)
    if high:
        gain = gain / np.sqrt(1 + (f / high) ** (2 * order))
    if low:
        gain = gain * (1 - 1 / np.sqrt(1 + (f / low) ** (2 * order)))
    if x.ndim == 2:
        gain = gain[:, None]
    return np.fft.irfft(spec * gain, n=n, axis=0).astype(np.float32)


def _noise(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.standard_normal((n, 2)).astype(np.float32)


def _pink(n: int, rng: np.random.Generator) -> np.ndarray:
    spec = np.fft.rfft(_noise(n, rng), axis=0)
    f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 20.0)
    return np.fft.irfft(spec / np.sqrt(f)[:, None], n=n, axis=0).astype(np.float32)


def _lfo(n: int, rng: np.random.Generator, rates: Sequence[float]) -> np.ndarray:
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    for r in rates:
        out += np.sin(2 * np.pi * r * t + rng.uniform(0, 6.28)).astype(np.float32)
    return out / len(rates)


def _events(n: int, rate: float, rng: np.random.Generator) -> np.ndarray:
    count = rng.poisson(rate * n / SR)
    return np.sort(rng.integers(0, max(1, n), size=count))


def synth_source(name: str, n: int, seed: int = 0) -> np.ndarray | None:
    """A synthesised layer (stereo float32), or None when *name* is not one of them."""
    rng = _rng(name, seed)
    if name == "room":  # air in a quiet room: a little low rumble, never silence
        return band(_pink(n, rng), 30, 450)
    if name == "hall":
        return band(_pink(n, rng), 60, 1500)
    if name == "wind":  # gusts: two noise bands breathing at slow, unrelated rates
        low = band(_pink(n, rng), 120, 500) * (0.65 + 0.35 * _lfo(n, rng, (0.11, 0.23, 0.37)))[:, None]
        high = band(_noise(n, rng), 600, 1900) * np.maximum(0.0, _lfo(n, rng, (0.07, 0.19, 0.31)))[:, None] * 0.12
        return low + high
    if name == "fridge":  # mains hum and its harmonics, slowly beating, over a soft fan
        t = np.arange(n) / SR
        hum = sum(a * np.sin(2 * np.pi * f * t) for f, a in ((100, 1.0), (200, 0.5), (300, 0.22), (401, 0.1)))
        hum = (hum * (0.9 + 0.1 * np.sin(2 * np.pi * 0.17 * t))).astype(np.float32)
        return np.stack([hum, hum], axis=1) * 0.5 + band(_noise(n, rng), 100, 700) * 0.25
    if name == "simmer":  # a pot on the stove: bubbles rising through a soft rumble
        out = band(_pink(n, rng), 60, 900) * 0.25
        for s in _events(n, 16.0, rng):
            d = int(rng.uniform(0.018, 0.05) * SR)
            f0 = rng.uniform(280, 820)
            t = np.arange(d) / SR
            pop = np.sin(2 * np.pi * (f0 * t + f0 * 5 * t * t)) * np.exp(-t / 0.012) * rng.uniform(0.3, 1.0)
            pan = rng.uniform(0.2, 0.8)
            e = min(n, s + d)
            out[s:e, 0] += (pop[: e - s] * pan).astype(np.float32)
            out[s:e, 1] += (pop[: e - s] * (1 - pan)).astype(np.float32)
        return out
    if name == "clock":  # tick ... tock, one per second
        out = np.zeros((n, 2), dtype=np.float32)
        d = int(0.02 * SR)
        click = np.random.default_rng(3).standard_normal(d) * np.exp(-np.arange(d) / SR / 0.0035)
        tick, tock = band(click.astype(np.float32), 2500, 7000), band(click.astype(np.float32), 1200, 3800)
        tick, tock = tick / max(1e-6, float(np.abs(tick).max())), tock / max(1e-6, float(np.abs(tock).max()))  # a tick is the sharpest thing in a quiet room: its level has to mean its peak
        for i, s in enumerate(range(0, n, SR)):
            e = min(n, s + d)
            sound = tick if i % 2 == 0 else tock
            out[s:e] += sound[: e - s, None]
        return out
    return None


def _recording(path: Path, n: int, ffmpeg: str, seed: int) -> np.ndarray:
    """*n* stereo samples of a recording, from a seeded place in it, looped with a crossfade if it is short."""
    from services.audio.shorts_audio import decode, media_seconds

    total = media_seconds(path, ffmpeg)
    need = n / SR
    start = 0.0
    if total > need + 2:
        start = float(_rng(path.stem, seed).uniform(0, total - need - 1))
    data = decode(path, ffmpeg, seconds=min(need + 1, total), start=start)
    xf = int(0.8 * SR)
    while len(data) < n:
        k = min(xf, len(data) // 2)
        ramp = np.linspace(0, 1, k, dtype=np.float32)[:, None]
        data = np.concatenate([data[:-k], data[-k:] * (1 - ramp) + data[:k] * ramp, data[k:]])
    return data[:n]


def source_audio(name: str, n: int, library: Path, ffmpeg: str, seed: int = 0) -> tuple[np.ndarray, str | None]:
    """(stereo samples at the common level, asset id or None when synthesised). An unknown source is silence."""
    found = sorted((library / "audio" / "ambience").glob(f"{name}.*"))
    if found:
        data, asset = _recording(found[0], n, ffmpeg, seed), f"amb-{name}"
    else:
        made = synth_source(name, n, seed)
        data, asset = (made if made is not None else np.zeros((n, 2), dtype=np.float32)), None
    rms = float(np.sqrt(np.mean(np.square(data)))) if data.size else 0.0
    peak = float(np.abs(data).max()) if data.size else 0.0
    measure = max(rms, peak / MAX_CREST)  # a clock is nearly all silence: levelled by its average, its ticks came out as loud as the whole mix
    return (data * (LEVEL / measure) if measure > 1e-6 else data), asset


def layers_of(segment: Mapping[str, Any]) -> list[Layer]:
    layers: list[Layer] = list(PLACES.get(str(segment.get("place")), PLACES["outdoors"]))
    if segment.get("night"):
        swapped: dict[str, Layer] = {}
        for src, gain, cut in layers:
            name = NIGHT_SWAP.get(src, src)
            if name not in swapped or swapped[name][1] < gain:
                swapped[name] = (name, gain, cut)
        layers = list(swapped.values())
    return layers + [(str(x), 0.5, 0.0) for x in segment.get("extra") or []]


def bed(duration: float, segments: Sequence[Mapping[str, Any]], library: Path, ffmpeg: str,
        seed: int = 0) -> tuple[np.ndarray, set[str]]:
    """The film's ambience (stereo, undocked) and the recordings it used, for the licence file. A segment's ``gain`` makes
    its place quieter: under a lullaby, crickets at full level are louder than the tune."""
    total = int(duration * SR)
    out = np.zeros((total, 2), dtype=np.float32)
    used: set[str] = set()
    fade = int(FADE_PLACE * SR)
    for i, seg in enumerate(segments):
        s = max(0, int(float(seg["t0"]) * SR) - (fade // 2 if i else 0))
        e = min(total, int(float(seg["t1"]) * SR) + (fade // 2 if i < len(segments) - 1 else 0))
        n = e - s
        if n <= 0:
            continue
        part = np.zeros((n, 2), dtype=np.float32)
        for src, gain, cut in layers_of(seg):
            data, asset = source_audio(src, n, library, ffmpeg, seed + i)
            if asset:
                used.add(asset)
            part += (band(data, high=cut) if cut else data) * gain
        k = min(fade, n // 2)
        if k:
            ramp = np.sqrt(np.linspace(0, 1, k, dtype=np.float32))[:, None]
            if i:
                part[:k] *= ramp
            if i < len(segments) - 1:
                part[-k:] *= ramp[::-1]
        out[s:e] += part * float(seg.get("gain", 1.0))
    return out, used


def duck(ambience: np.ndarray, voice: np.ndarray) -> np.ndarray:
    """The bed sinks a little under speech, smoothly."""
    n = min(len(ambience), len(voice))
    act = (np.abs(voice[:n]) > 0.02).astype(np.float32)
    win = int(SR * 0.4)
    act = np.convolve(act, np.ones(win, dtype=np.float32) / win, mode="same")
    out = ambience.copy()
    out[:n] *= (1 - DUCK * np.clip(act * 2.2, 0, 1))[:, None]
    return out


# ── rooms ──────────────────────────────────────────────


def room_tail(mono: np.ndarray, room: str, seed: int = 0) -> np.ndarray | None:
    """The reflections of a dry voice in *room* (stereo: the dry voice stays in the middle), or None for no room."""
    spec = ROOMS.get(room)
    if spec is None or mono.size == 0:
        return None
    decay, wet = spec
    n = int(decay * SR)
    rng = _rng(f"room:{room}", seed)
    env = np.exp(-np.arange(n) / SR / (decay / 6.9))  # -60 dB at the decay time
    pre = int(0.012 * SR)  # the first reflection arrives a moment after the voice
    tail = np.zeros((n + pre, 2), dtype=np.float32)
    tail[pre:] = band(_noise(n, rng), 180, 5200) * env[:, None]
    tail /= float(np.sqrt(np.sum(np.square(tail), axis=0)).mean()) or 1.0
    size = mono.size + tail.shape[0]
    x = np.fft.rfft(mono, size)
    wet_l = np.fft.irfft(x * np.fft.rfft(tail[:, 0], size), size)
    wet_r = np.fft.irfft(x * np.fft.rfft(tail[:, 1], size), size)
    return (np.stack([wet_l, wet_r], axis=1) * wet).astype(np.float32)


# ── music ──────────────────────────────────────────────


def music_segments(shots: Sequence[Mapping[str, Any]], default: str) -> list[dict[str, Any]]:
    """Which music plays when. A shot's ``music`` ({"mood": "...", "level": 0.6}, level 0 = silence) wins; else a sad or
    scared lead gets the tender pad; else the film's mood."""
    out: list[dict[str, Any]] = []
    for sh in shots:
        own = sh.get("music") or {}
        mood = str(own.get("mood") or "")
        if not mood:
            lead = next(iter((sh.get("shot3d") or {}).get("actors") or []), None) or {}
            mood = "tender" if str(lead.get("emotion") or "") in TENDER_FEELINGS else default
        level = float(own["level"]) if own.get("level") is not None else 1.0
        t0, t1 = float(sh["start"]), float(sh["start"]) + float(sh["duration"])
        if out and out[-1]["mood"] == mood and out[-1]["level"] == level:
            out[-1]["t1"] = t1
        else:
            out.append({"t0": t0, "t1": t1, "mood": mood, "level": level})
    return out


def _note(freq: float, seconds: float, *, attack: float, decay: float, partials: Sequence[tuple[float, float]]) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    wave = sum(a * np.sin(2 * np.pi * freq * r * t) for r, a in partials)
    return (wave * np.minimum(1.0, t / attack) * np.exp(-t / decay)).astype(np.float32)


CHORDS = ((261.63, 329.63, 392.0), (220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66))


def tender_pad(seconds: float, seed: int = 0) -> np.ndarray:
    """A soft pad under a slow music box: for the moment a child feels sad. Same seed, same notes. Stereo."""
    bar = 3.2
    rng = _rng("tender", seed)
    total = int((seconds + bar) * SR)
    left, right = np.zeros(total, dtype=np.float32), np.zeros(total, dtype=np.float32)
    for b in range(int(seconds / bar) + 2):
        chord = CHORDS[b % len(CHORDS)]
        s = min(total, int(b * bar * SR))
        for f in chord:
            tone = _note(f / 2, bar * 1.5, attack=0.8, decay=2.4, partials=((1, 1.0), (2, 0.18), (3.003, 0.05))) * 0.3
            e = min(total, s + len(tone))
            left[s:e] += tone[: e - s]
            right[s:e] += tone[: e - s] * 0.9
        for i in range(4):  # the music box
            f = chord[rng.integers(0, 3)] * 2
            tone = _note(f, 1.8, attack=0.002, decay=0.55, partials=((1, 1.0), (3.01, 0.22), (5.4, 0.06))) * 0.16
            at = min(total, s + int(i * bar / 4 * SR))
            e = min(total, at + len(tone))
            pan = rng.uniform(0.3, 0.7)
            left[at:e] += tone[: e - at] * pan
            right[at:e] += tone[: e - at] * (1 - pan)
    out = np.stack([left, right], axis=1)[: int(seconds * SR)]
    return out * (0.34 / max(1e-6, float(np.abs(out).max())))


def music_track(duration: float, segments: Sequence[Mapping[str, Any]], library: Path, ffmpeg: str,
                seed: int = 0, hits: Sequence[float] = (), report: list[dict[str, Any]] | None = None) -> tuple[np.ndarray | None, list[str]]:
    """The score: each segment plays its mood's track from where that track had got to, so returning to the happy tune
    picks it up instead of restarting it. Returns (stereo or None, the asset ids used).

    *hits*: film times of the gags' big accents; a library track is re-timed so its beats land on the ones in its own
    segments (``shorts_audio.music_bed``), and *report* says how."""
    from services.audio import lullaby
    from services.audio.shorts_audio import music_bed, pick_music

    total = int(duration * SR)
    if not segments or total <= 0:
        return None, []
    out = np.zeros((total, 2), dtype=np.float32)
    beds: dict[str, np.ndarray] = {}
    used: list[str] = []
    fade = int(FADE_MUSIC * SR)
    for i, seg in enumerate(segments):
        mood, level = str(seg["mood"]), float(seg.get("level", 1.0))
        if mood not in beds:
            if mood == "tender":
                beds[mood] = tender_pad(duration + 1, seed)
            elif mood in lullaby.MOODS:  # written for the film, not picked from a library
                beds[mood] = lullaby.track(duration + 1, mood, seed)
            else:
                picked = pick_music(library, mood, seed)
                if picked is None:
                    continue
                mine = [h for h in hits if any(s["mood"] == mood and float(s["t0"]) <= h < float(s["t1"]) for s in segments)]
                beds[mood] = music_bed(picked[0], duration + 1, ffmpeg, fade_out=0.01, hits=mine, report=report)
                if picked[1] not in used:
                    used.append(picked[1])
        s = max(0, int(float(seg["t0"]) * SR) - (fade // 2 if i else 0))
        e = min(total, int(float(seg["t1"]) * SR) + (fade // 2 if i < len(segments) - 1 else 0))
        if e <= s:
            continue
        part = beds[mood][s:e].copy() * level
        k = min(fade, (e - s) // 2)
        if k:
            ramp = np.sqrt(np.linspace(0, 1, k, dtype=np.float32))[:, None]
            if i:
                part[:k] *= ramp
            if i < len(segments) - 1:
                part[-k:] *= ramp[::-1]
        out[s:e] += part
    tail = min(int(1.5 * SR), total)
    out[-tail:] *= np.linspace(1, 0, tail, dtype=np.float32)[:, None]
    return out, used


__all__ = ["PLACES", "ROOMS", "SURFACES", "band", "bed", "duck", "layers_of", "music_segments", "music_track", "place_of",
           "room_tail", "segments_for", "source_audio", "surface_of", "synth_source", "tender_pad"]
