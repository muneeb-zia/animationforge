"""Shorts audio: a busy kids' soundtrack from free libraries — music bed, sound effects on every beat, stereo.

* **Sound effects** are found by tag (pop, whoosh, boing, ding, cheer, footsteps, jingle ...) in the CC0 / CC-BY
  packs that ``scripts/fetch_assets.py`` installs under ``ASSET_LIBRARY/audio/sfx`` (see config/assets.yaml); the
  tags no free pack covers well (sparkle, slide whistle, drumroll, splash) are synthesised here, deterministically.
* **Music** is a real track from ``ASSET_LIBRARY/audio/music`` chosen by the storyboard's mood, looped with a
  crossfade to the film's length.
* **Cues** come from the film itself: a soft whoosh on every cut, a pop when a caption lands, a splash when a bowl is
  dropped, a ding on a hand-over, a boing on a jump, cheers on a celebration — plus any the director writes.
* The mix is **stereo** (effects panned a little left/right, voices in the middle, the music ducked under speech);
  forge-audio then normalises it to -14 LUFS.
"""

from __future__ import annotations

import hashlib
import math
import random
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from services.audio import doc_sfx

SR = 44100

# tag -> (relative glob patterns under audio/sfx, in order of preference)
SFX_TAGS: dict[str, tuple[str, ...]] = {
    "pop": ("silly/bloop.*", "kenney-interface/**/drop_00*.ogg", "random-sfx-18/**/bloops*"),
    "click": ("kenney-interface/**/click_00*.ogg", "kenney-ui-sfx/**/click*"),
    "ding": ("kenney-interface/**/glass_00*.ogg", "kenney-interface/**/confirmation_00*.ogg"),
    "whoosh": ("whoosh/*", "random-sfx-18/**/whoosh*"),
    "whoosh_soft": ("kenney-interface/**/maximize_00*.ogg", "kenney-interface/**/minimize_00*.ogg"),
    "boing": ("boing/*", "boings/*", "random-sfx-18/**/boing*"),
    "bounce": ("boings/*", "silly/blung*"),
    "footsteps": ("kenney-rpg/**/footstep*",),
    "cheer": ("cheering/**/*05 - Soft cheering - I*", "cheering/**/*04 - Strong cheering - II - Short*"),
    "jingle": ("kenney-jingles/**/jingles_PIZZA*", "kenney-jingles/**/jingles_HIT*"),
    "coins": ("kenney-rpg/**/handleCoins*",),
    "thump": ("random-sfx-18/**/thump*", "kenney-rpg/**/dropLeather*"),
    "squeak": ("random-sfx-18/**/squeak*",),
    "error": ("kenney-interface/**/error_00*.ogg",),
    "pot": ("kenney-rpg/**/metalPot*",),
}
SYNTH_TAGS = (*doc_sfx.TAGS, "sparkle", "slide_up", "slide_down", "drumroll", "splash", "pop_synth", "splat", "crash", "balloon_pop",
              "inflate", "wobble", "squeak_toy", "zip", "munch", "gulp", "bonk", "poof", "tada", "sad_trombone", "harp_up",
              "harp_down", "xylo_up", "xylo_down", "tick", "thunder", "step_grass", "step_wood", "step_tile", "step_stone",
              "step_sand", "step_snow", "plink", "tiptoe", "chime_big", "pip_hop", "pip_happy", "pip_sad", "pip_question", "hiccup", "sneeze")
MUSIC_BY_MOOD = {
    "upbeat": ("childrens_march", "la_spensierata_polka"),
    "playful": ("caketown", "la_spensierata_polka", "curious_critters"),
    "calm": ("feel_good_island", "caketown"),
    "mysterious": ("curious_critters",),
    "dramatic": ("circus_dilemma", "curious_critters"),
}
MUSIC_IDS = {"childrens_march": "music-childrens-march", "la_spensierata_polka": "music-spensierata-polka",
             "caketown": "music-caketown", "feel_good_island": "music-feel-good-island",
             "curious_critters": "music-curious-critters", "circus_dilemma": "music-circus-dilemma"}


def decode(path: Path, ffmpeg: str, seconds: float | None = None, start: float = 0.0) -> np.ndarray:
    """Any audio file -> float32 stereo (n, 2) at 44.1 kHz, optionally from *start* for *seconds*."""
    args = [ffmpeg, "-loglevel", "error"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(path)]
    if seconds:
        args += ["-t", f"{seconds:.3f}"]
    raw = subprocess.run([*args, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True,
                         check=True).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).copy()


def media_seconds(path: Path, ffmpeg: str) -> float:
    """A file's length, read from the header (a long recording need not be decoded to pick a place in it)."""
    info = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


# ── sound effects ──────────────────────────────────────


def find_sfx(library: Path, tag: str, seed: int = 0) -> Path | None:
    """A library file for *tag* (deterministic for a seed), or None when no pack has one."""
    root = library / "audio" / "sfx"
    for pattern in SFX_TAGS.get(tag, ()):
        hits = sorted(p for p in root.glob(pattern) if p.suffix.lower() in (".ogg", ".wav", ".mp3"))
        if hits:
            return hits[seed % len(hits)]
    return None


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / max(decay, 1e-4))


def synth(tag: str, seed: int = 0) -> np.ndarray:
    """Synthesised effects for tags no free pack covers well (mono float32, peak 0.9)."""
    x = _synth(tag, seed).astype(np.float32)
    peak = float(np.abs(x).max()) or 1.0
    return x * (0.9 / peak)


def _synth(tag: str, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed + sum(map(ord, tag)))
    if tag in doc_sfx.TAGS:
        return doc_sfx.make(tag, rng)
    if tag == "sparkle":  # a quick rising arpeggio of glassy pings
        out = np.zeros(int(0.9 * SR), dtype=np.float32)
        for i, f in enumerate((1568, 2093, 2637, 3136, 4186)):
            n = int(0.45 * SR)
            t = np.arange(n) / SR
            ping = np.sin(2 * np.pi * f * t) * _env(n, 0.002, 0.12) * 0.5
            s = int(i * 0.07 * SR)
            out[s:s + n] += ping[: len(out) - s]
        return out
    if tag in ("slide_up", "slide_down"):  # a slide whistle
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        f0, f1 = (500, 1600) if tag == "slide_up" else (1500, 380)
        freq = f0 * (f1 / f0) ** (t / t[-1])
        vib = 1 + 0.012 * np.sin(2 * np.pi * 6 * t)
        phase = 2 * np.pi * np.cumsum(freq * vib) / SR
        return (np.sin(phase) * np.minimum(1, t / 0.03) * np.minimum(1, (t[-1] - t) / 0.08) * 0.45).astype(np.float32)
    if tag == "drumroll":  # snare noise bursts accelerating into a hit
        out = np.zeros(int(1.6 * SR), dtype=np.float32)
        t, step = 0.0, 0.06
        while t < 1.35:
            n = int(0.05 * SR)
            hit = rng.standard_normal(n).astype(np.float32) * _env(n, 0.001, 0.02) * 0.35
            s = int(t * SR)
            out[s:s + n] += hit
            t += step
            step = max(0.028, step * 0.96)
        n = int(0.25 * SR)
        s = int(1.35 * SR)
        out[s:s + n] += rng.standard_normal(n).astype(np.float32) * _env(n, 0.001, 0.08) * 0.8
        return out
    if tag == "splash":  # a wet burst: noise through a falling low-pass
        n = int(0.7 * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        out, y = np.zeros(n, dtype=np.float32), 0.0
        for i in range(n):
            a = 0.35 * (1 - i / n) + 0.04
            y += a * (noise[i] - y)
            out[i] = y
        return out * _env(n, 0.004, 0.18) * 1.6
    made = _comic(tag, rng)
    if made is not None:
        return made
    # pop_synth: a bright blip
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * (900 + 1400 * t / t[-1]) * t) * _env(n, 0.001, 0.035) * 0.6).astype(np.float32)


def _sweep(f0: float, f1: float, seconds: float, *, curve: float = 1.0) -> np.ndarray:
    """A sine gliding from *f0* to *f1*."""
    n = int(seconds * SR)
    u = (np.arange(n) / max(1, n - 1)) ** curve
    return np.sin(2 * np.pi * np.cumsum(f0 * (f1 / f0) ** u) / SR)


def _lowpass_noise(n: int, rng: np.random.Generator, a: float) -> np.ndarray:
    """Noise through a short moving average (smaller *a* = darker)."""
    width = max(1, int(1 / max(a, 1e-3)))
    return np.convolve(rng.standard_normal(n), np.ones(width) / width, mode="same") * np.sqrt(width)


def _pluck(freq: float, seconds: float, decay: float, partials: Sequence[tuple[float, float]]) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    return sum(a * np.sin(2 * np.pi * freq * r * t) for r, a in partials) * np.exp(-t / decay) * np.minimum(1, t / 0.002)


def _run(notes: Sequence[float], gap: float, tail: float, decay: float, partials: Sequence[tuple[float, float]]) -> np.ndarray:
    """Notes struck one after another: a harp run, a xylophone."""
    out = np.zeros(int((gap * len(notes) + tail) * SR))
    for i, f in enumerate(notes):
        s = int(i * gap * SR)
        tone = _pluck(f, tail, decay, partials)
        out[s:s + len(tone)] += tone[: len(out) - s]
    return out


# floor -> (noise brightness, body pitch Hz, body level, length s): what a small foot sounds like on it
STEPS = {"grass": (0.1, 110, 0.5, 0.11), "wood": (0.3, 165, 1.0, 0.09), "tile": (0.8, 620, 0.5, 0.05),
         "stone": (0.55, 240, 0.6, 0.06), "sand": (0.06, 90, 0.35, 0.14), "snow": (0.08, 120, 0.3, 0.16)}
HARP = (1, 1.0), (2, 0.42), (3, 0.14), (4, 0.05)
XYLO = (1, 1.0), (3.93, 0.32), (9.2, 0.08)
SCALE = (523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.51, 1567.98, 1760.0, 2093.0)


CELESTA = (1, 1.0), (2, 0.14), (4, 0.42), (8, 0.1)


def _pip(tag: str) -> np.ndarray | None:
    """A little star has no words. It talks in glass notes, and a child understands every one of them."""
    c6, d6, e6, g6, a6, c7, e7 = 1046.5, 1174.66, 1318.51, 1567.98, 1760.0, 2093.0, 2637.0
    if tag == "pip_hop":
        return _pluck(g6, 0.45, 0.13, CELESTA)
    if tag == "pip_happy":  # up, and up again
        return _run((c6, e6, g6, c7, e7), 0.085, 1.0, 0.3, CELESTA)
    if tag == "pip_question":  # two notes, the second higher and held: "...yes?"
        return _run((e6, a6), 0.17, 1.0, 0.36, CELESTA)
    if tag == "pip_sad":  # two notes falling, slowly
        return _run((g6, d6, c6 * 0.89), 0.28, 1.3, 0.42, CELESTA)
    if tag == "plink":  # something tiny lands, bright as a dropped glass bead
        return _run((c7, g6 * 2.0, e7), 0.05, 0.9, 0.22, CELESTA)
    if tag == "hiccup":  # a small voice caught by surprise: a quick rising yip with a little air in it
        n = int(0.17 * SR)
        t = np.arange(n) / SR
        rng = np.random.default_rng(11)
        pitch = 420.0 + 760.0 * np.minimum(1.0, t / 0.05)
        voice = np.sin(2 * np.pi * np.cumsum(pitch) / SR) + 0.5 * np.sin(4 * np.pi * np.cumsum(pitch) / SR) + 0.25 * np.sin(6 * np.pi * np.cumsum(pitch) / SR)
        air = _lowpass_noise(n, rng, 0.5) * np.exp(-t / 0.015) * 0.5
        return (voice * np.exp(-t / 0.05) * np.minimum(1, t / 0.004) + air) * 0.55
    if tag == "sneeze":  # all the air at once, then a little squeak on the way out
        n = int(0.55 * SR)
        t = np.arange(n) / SR
        rng = np.random.default_rng(13)
        blast = _lowpass_noise(n, rng, 0.45) * np.minimum(1, t / 0.012) * np.exp(-t / 0.13)
        pitch = 880.0 - 460.0 * np.minimum(1.0, t / 0.3)
        voice = np.sin(2 * np.pi * np.cumsum(pitch) / SR) * np.exp(-t / 0.1) * np.minimum(1, t / 0.01) * 0.55
        return (blast + voice) * 0.7
    if tag == "tiptoe":
        out = np.zeros(int(1.6 * SR))
        for i, f in enumerate((392.0, 329.63, 392.0, 329.63)):
            tone = _pluck(f, 0.3, 0.05, ((1, 1.0), (2, 0.3)))
            s = int(i * 0.36 * SR)
            out[s:s + len(tone)] += tone
        return out
    if tag == "chime_big":  # the heart in the sky fills in: a long bright chord that opens and rings
        n = int(2.95 * SR)
        t = np.arange(n) / SR
        out = np.zeros(n)
        for i, f in enumerate((261.63, 392.0, 523.25, 659.25, 783.99, 1046.5, 1318.51, 1567.98, 2093.0)):
            s = int(i * 0.06 * SR)
            k = n - s
            out[s:] += (np.sin(2 * np.pi * f * t[:k]) + 0.3 * np.sin(2 * np.pi * f * 2.0 * t[:k])) * np.exp(-t[:k] / (1.3 - i * 0.07)) * np.minimum(1, t[:k] / 0.012)
        return out / 4.5
    return None


def _comic(tag: str, rng: np.random.Generator) -> np.ndarray | None:
    """The comedy kit: every prop gag has its own sound. None when *tag* is not one of these."""
    made = _pip(tag)
    if made is not None:
        return made
    if tag.startswith("step_"):
        a, body, level, seconds = STEPS.get(tag[5:], STEPS["grass"])
        n = int(seconds * SR)
        t = np.arange(n) / SR
        pitch = body * rng.uniform(0.92, 1.1)
        return (_lowpass_noise(n, rng, a) * np.exp(-t / (seconds * 0.28)) * 0.8
                + level * np.sin(2 * np.pi * pitch * t) * np.exp(-t / (seconds * 0.3))) * np.minimum(1, t / 0.002)
    if tag == "splat":  # a wet slap, then the drip of whatever it was
        n = int(0.55 * SR)
        t = np.arange(n) / SR
        slap = _lowpass_noise(n, rng, 0.35) * np.exp(-t / 0.05)
        goo = np.sin(2 * np.pi * np.cumsum(240 - 170 * np.minimum(1, t / 0.25)) / SR) * np.exp(-t / 0.13) * 0.8
        return slap + goo
    if tag == "crash":  # toy blocks: a burst of knocks, thinning out
        out = np.zeros(int(1.1 * SR))
        for _ in range(26):
            s = int(rng.exponential(0.2) * SR)
            if s >= len(out) - 4000:
                continue
            tone = _pluck(rng.uniform(320, 1250), 0.07, 0.016, ((1, 1.0), (2.76, 0.5)))
            out[s:s + len(tone)] += tone * rng.uniform(0.4, 1.0)
        return out
    if tag == "balloon_pop":
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        # not pure white noise from a standing start: that is what an AAC encoder overshoots by 3 dB, and the film clips
        return (_lowpass_noise(n, rng, 0.45) * np.exp(-t / 0.016) + np.sin(2 * np.pi * 180 * t) * np.exp(-t / 0.03) * 0.8) * np.minimum(1, t / 0.0012)
    if tag == "inflate":  # puffs of air into a balloon, the pitch climbing
        out = np.zeros(int(1.5 * SR))
        for i in range(4):
            s = int(i * 0.37 * SR)
            n = int(0.3 * SR)
            t = np.arange(n) / SR
            shape = np.sin(np.pi * t / t[-1])
            out[s:s + n] += _lowpass_noise(n, rng, 0.25) * shape * 0.5 + _sweep(240 + 110 * i, 330 + 130 * i, 0.3) * shape * 0.34
        return out
    if tag == "wobble":  # a jelly: a slow boing that keeps shaking
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        f = 210 * (1 + 0.22 * np.sin(2 * np.pi * 9 * t) * np.exp(-t / 0.5))
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.33) * np.minimum(1, t / 0.01)
    if tag == "squeak_toy":
        n = int(0.26 * SR)
        t = np.arange(n) / SR
        f = 1050 + 620 * np.sin(np.pi * t / t[-1])
        phase = 2 * np.pi * np.cumsum(f) / SR
        return (np.sin(phase) + 0.45 * np.sin(2 * phase) + 0.2 * np.sin(3 * phase)) * np.sin(np.pi * t / t[-1])
    if tag == "zip":  # a very fast exit
        n = int(0.22 * SR)
        t = np.arange(n) / SR
        shape = np.sin(np.pi * t / t[-1])
        return _sweep(300, 3200, 0.22, curve=1.4)[:n] * shape * 0.7 + _lowpass_noise(n, rng, 0.6) * shape * 0.25
    if tag == "munch":  # three crunchy bites
        out = np.zeros(int(0.75 * SR))
        for i in range(3):
            n = int(0.13 * SR)
            t = np.arange(n) / SR
            bite = rng.standard_normal(n) * (np.sin(2 * np.pi * 95 * t) > 0) * np.exp(-t / 0.05)
            s = int(i * 0.24 * SR)
            out[s:s + n] += bite * rng.uniform(0.7, 1.0)
        return out
    if tag == "gulp":
        n = int(0.26 * SR)
        t = np.arange(n) / SR
        return _sweep(420, 130, 0.26, curve=0.7)[:n] * np.sin(np.pi * t / t[-1]) ** 2
    if tag == "bonk":  # a hollow knock on a toy head
        n = int(0.3 * SR)
        t = np.arange(n) / SR
        f = 390 - 150 * np.minimum(1, t / 0.16)
        return (np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.4 * np.sin(2 * np.pi * np.cumsum(f * 2.42) / SR)) * np.exp(-t / 0.075)
    if tag == "poof":  # a soft puff of magic smoke
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        return _lowpass_noise(n, rng, 0.12) * np.minimum(1, t / 0.03) * np.exp(-t / 0.17)
    if tag == "tada":  # a little fanfare: a major chord, two stabs
        out = np.zeros(int(1.3 * SR))
        for at, gain in ((0.0, 0.7), (0.17, 1.0)):
            for f in (523.25, 659.25, 783.99, 1046.5):
                tone = _pluck(f, 1.1, 0.42 if at else 0.07, ((1, 1.0), (2, 0.55), (3, 0.34), (4, 0.2), (5, 0.12)))
                s = int(at * SR)
                out[s:s + len(tone)] += tone * gain
        return out
    if tag == "sad_trombone":  # wah, wah, wah, waaah
        out = np.zeros(int(2.5 * SR))
        for at, f, seconds in ((0.0, 311.13, 0.34), (0.42, 293.66, 0.34), (0.84, 277.18, 0.34), (1.26, 261.63, 1.15)):
            n = int(seconds * SR)
            t = np.arange(n) / SR
            vib = 1 + (0.03 * np.sin(2 * np.pi * 5.6 * t) if seconds > 1 else 0.0)
            phase = 2 * np.pi * np.cumsum(f * vib * (1 - 0.05 * t)) / SR
            tone = sum(a * np.sin(r * phase) for r, a in ((1, 1.0), (2, 0.6), (3, 0.42), (4, 0.2), (5, 0.1)))
            s = int(at * SR)
            out[s:s + n] += tone * np.minimum(1, t / 0.03) * np.minimum(1, (t[-1] - t) / 0.06)
        return out
    if tag in ("harp_up", "harp_down"):  # the classic sound of "and then, in her dream ..."
        notes = SCALE if tag == "harp_up" else SCALE[::-1]
        return _run(notes, 0.055, 1.1, 0.38, HARP)
    if tag in ("xylo_up", "xylo_down"):
        notes = SCALE[:8] if tag == "xylo_up" else SCALE[:8][::-1]
        return _run(notes, 0.07, 0.4, 0.09, XYLO)
    if tag == "tick":
        return _pluck(1900.0, 0.05, 0.008, ((1, 1.0), (2.4, 0.4)))
    if tag == "thunder":
        n = int(2.4 * SR)
        t = np.arange(n) / SR
        rumble = _lowpass_noise(n, rng, 0.012) * (0.55 + 0.45 * np.sin(2 * np.pi * 2.3 * t + 1))
        return rumble * np.minimum(1, t / 0.05) * np.exp(-t / 0.75)
    return None


def sfx_audio(library: Path, tag: str, ffmpeg: str, seed: int = 0) -> tuple[np.ndarray, str | None]:
    """(stereo samples, library file or None if synthesised) for a tag."""
    path = find_sfx(library, tag, seed)
    if path is not None:
        return decode(path, ffmpeg, seconds=4.0), str(path)
    mono = synth(tag if tag in SYNTH_TAGS else "pop_synth", seed)
    return np.stack([mono, mono], axis=1), None


# ── music ──────────────────────────────────────────────


def pick_music(library: Path, mood: str, seed: int = 0) -> tuple[Path, str] | None:
    """(file, asset id) of a library track for the mood (deterministic for a seed)."""
    names = MUSIC_BY_MOOD.get(mood) or MUSIC_BY_MOOD["playful"]
    music = library / "audio" / "music"
    files = [p for n in names for p in sorted(music.glob(n + ".*"))]
    if not files:
        return None
    f = files[seed % len(files)]
    return f, MUSIC_IDS.get(f.stem, f.stem)


def music_bed(path: Path, duration: float, ffmpeg: str, *, fade_out: float = 1.5, hits: Sequence[float] = (),
              report: list[dict[str, Any]] | None = None) -> np.ndarray:
    """The track looped (with a 1.5 s crossfade) to *duration*, faded out at the end.

    With *hits* (film times of the gags' big accents) and a track with a steady beat, the track is re-timed so a beat
    lands on each hit it can reach (``beatfit``); what was done is appended to *report*."""
    track = decode(path, ffmpeg)
    total = int(duration * SR)
    if hits:
        from services.audio import beatfit

        fitted, info = beatfit.fitted(track, hits, duration, ffmpeg, beatfit.grid_of(path, track))
        if report is not None:
            report.append({"track": path.stem, **info})
        if info.get("fitted"):
            fo = min(int(fade_out * SR), total)
            fitted[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            return fitted
    xf = int(1.5 * SR)
    out = track[:total].copy()
    while len(out) < total:
        nxt = track[: total - len(out) + xf]
        k = min(xf, len(out), len(nxt))
        ramp = np.linspace(0, 1, k, dtype=np.float32)[:, None]
        out[-k:] = out[-k:] * (1 - ramp) + nxt[:k] * ramp
        out = np.concatenate([out, nxt[k:]])
    out = out[:total]
    fo = min(int(fade_out * SR), total)
    out[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    return out


# ── cues ───────────────────────────────────────────────


FX_SOUND = {"impact": "thump", "dust": "thump", "speed_lines": "whoosh", "whip": "whoosh", "heart": "sparkle", "hearts_burst": "sparkle", "star": "sparkle", "stars_burst": "sparkle", "sparkle": "sparkle",
            "question": "pop", "exclaim": "pop", "idea": "ding", "check": "ding", "counter": "ding", "word": "pop",
            "thought": "pop", "speech": "pop", "confetti": "cheer", "note": "pop", "ball": "pop", "cookie": "pop"}


def gag_cues(gag: Mapping[str, Any], start: float) -> list[dict[str, Any]]:
    """Each gag sounds like what it does, exactly when it does it. ``"silent": true`` leaves it to the director."""
    if gag.get("silent"):
        return []
    kind, at = str(gag.get("kind")), start + float(gag.get("at", 1.0))
    if kind == "tower":
        return [{"tag": "crash", "start": at, "gain": 0.75}]
    if kind == "balloon":
        t0 = start + float(gag.get("t0", max(0.0, float(gag.get("at", 2.0)) - 1.6)))
        return [{"tag": "inflate", "start": t0, "gain": 0.45}, {"tag": "balloon_pop", "start": at, "gain": 0.62}]
    if kind == "pie":
        return [{"tag": "whoosh", "start": at - float(gag.get("flight", 0.55)), "gain": 0.5},
                {"tag": "splat", "start": at, "gain": 0.85}]
    if kind == "jelly":
        return [{"tag": "wobble", "start": at, "gain": 0.6}]
    if kind == "drop_on":
        return [{"tag": "slide_down", "start": at - float(gag.get("fall", 0.7)), "gain": 0.4},
                {"tag": "bonk", "start": at, "gain": 0.85}]
    if kind == "poof":
        return [{"tag": "poof", "start": at, "gain": 0.65}, {"tag": "sparkle", "start": at + 0.05, "gain": 0.3}]
    if kind == "burst":
        return [{"tag": "pop", "start": at, "gain": 0.5}]
    return []


def acting_cues(beats: Sequence[Mapping[str, Any]], start: float, surface: str, gentle: bool) -> list[dict[str, Any]]:
    """Sound on the frame of what the acting does (Tom and Jerry: a wild take needs a wild sound; every landing is heard).

    Timed by the acting layer's own numbers, so a sound cannot drift from its picture: a take's whistle rises through the
    wind-up and peaks on the accent; a hop lands with a footfall exactly when ``acting.hop_state`` puts the feet down.

    Two layers, the way MGM did it: the effect (whistle, bonk, zip) and the orchestra playing the same action
    (``orchestra``: a brass stab on a take's accent, timpani and tuba where something lands, the bassoon falling with a
    topple, a piccolo flying off with a dash). Without the sample pack each sting falls back to its plain effect."""
    from forge_blender_runtime import acting

    g = 0.7 if gentle else 1.0
    out: list[dict[str, Any]] = []
    ant, hit = acting.SPEEDS["take"][0], acting.SPEEDS["take"][1]
    for b in acting.takes([dict(x) for x in beats]):
        t = float(b.get("t") or 0.0)
        if b.get("speed") == "take":
            out.append({"tag": "slide_up", "start": start + t - ant, "gain": 0.4 * g})
            out.append({"tag": "sting_take", "start": start + t + hit, "gain": 0.45 * g})
        hop = float(b.get("hop") or 0.0)
        if hop > 0.04:
            air = acting.AIR_BASE + acting.AIR_PER_METRE * hop
            out.append({"tag": f"step_{surface}", "start": start + t + air, "gain": min(0.55, 0.2 + hop) * g})
            if hop >= 0.25:
                out.append({"tag": "boing", "start": start + t, "gain": 0.25 * g})
        if b.get("squash") is not None and b.get("speed") != "take":
            # a take squashes by itself and has its own stab 60 ms later: a landing sting on the same beat smeared the
            # two into one blurred hit, two frames off either way (scripts/hit_check.py on reel v5, 2026-11-25)
            out.append({"tag": "bonk", "start": start + t, "gain": 0.35 * g})
            out.append({"tag": "sting_land", "start": start + t, "gain": 0.3 * g})
        if b.get("tip"):  # a topple: the whistle and the bassoon fall with it, and it lands with a bonk and the timpani
            out.append({"tag": "slide_down", "start": start + t, "gain": 0.3 * g})
            out.append({"tag": "sting_fall", "start": start + t, "gain": 0.3 * g})
            out.append({"tag": "bonk", "start": start + t + acting.TIP_DUR, "gain": 0.45 * g})
            out.append({"tag": "sting_land", "start": start + t + acting.TIP_DUR, "gain": 0.4 * g})
        if b.get("spin"):
            out.append({"tag": "whoosh", "start": start + t, "gain": 0.35 * g})
        if b.get("to") and float(b.get("dur") or acting.DASH_DUR) <= acting.DASH_DUR + 1e-9 and not b.get("gait"):
            out.append({"tag": "zip", "start": start + t, "gain": 0.3 * g})  # a cartoon dash zips off
            out.append({"tag": "sting_dash", "start": start + t, "gain": 0.25 * g})
    return out


def prop_cues(gag: Mapping[str, Any], start: float, gentle: bool) -> list[dict[str, Any]]:
    """A held prop's own sounds from its keys: a soft tick when a hand takes it, a thump where it lands after being let go."""
    if gag.get("kind") != "prop" or gag.get("silent"):
        return []
    keys = sorted((k for k in gag.get("keys") or [] if isinstance(k, Mapping)), key=lambda k: float(k.get("t", 0)))
    g = 0.7 if gentle else 1.0
    size = gag.get("size", 0.1)
    half = float(size[0] if isinstance(size, (list, tuple)) else size)
    out: list[dict[str, Any]] = []
    held = bool(gag.get("on") and gag.get("hand"))
    for i, k in enumerate(keys):
        now_held = bool(k.get("hand")) if ("hand" in k or k.get("free")) else held
        if k.get("free"):
            now_held = False
        t = start + float(k.get("t", 0))
        if now_held and not held:
            out.append({"tag": "tick", "start": t, "gain": 0.3 * g})
        if held and not now_held:  # let go: it lands where this key (or the next one) puts it, if that is low
            for land in keys[i:i + 2]:
                pos = land.get("pos") or [0, 0, 1]
                if len(pos) > 2 and float(pos[2]) <= half * 1.5 + 0.05:
                    out.append({"tag": "thump", "start": start + float(land.get("t", 0)), "gain": 0.45 * g})
                    break
        held = now_held
    return out


STEP_EVERY = 0.15  # seconds between footfalls of a small running toy
STEP_GAIN = 0.2


def footfalls(beats: Sequence[Mapping[str, Any]], surface: str, start: float) -> list[dict[str, Any]]:
    """A footstep for every stride of each dash in an actor's acting, in the sound of the floor it runs on."""
    out: list[dict[str, Any]] = []
    for b in beats:
        if not b.get("to"):
            continue
        t, dur = float(b.get("t") or 0.0), float(b.get("dur") or 0.6)
        for i in range(max(1, int(dur / STEP_EVERY))):
            out.append({"tag": f"step_{surface}", "start": start + t + i * STEP_EVERY,
                        "gain": STEP_GAIN * (0.82 if i % 2 else 1.0)})
    return out


def cues_for(shots: Sequence[Mapping[str, Any]], captions: Sequence[Mapping[str, Any]], *,
             gentle: bool = False, surfaces: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Sound cues from the timeline: ``shots`` = timeline shots with ``start``, ``duration`` and ``shot3d``
    (camera keys, actors with action/business); ``captions`` = ``{"text", "start", "end"}``. *gentle* (ages 3-7): the
    voice carries the film, so cuts are nearly silent and caption pops are soft. *surfaces* (scene id -> floor) puts the
    right footsteps under every run."""
    cues: list[dict[str, Any]] = []
    cut_gain, pop_gain = (0.06, 0.2) if gentle else (0.22, 0.45)
    for sh in shots:
        start, dur = float(sh["start"]), float(sh["duration"])
        spec = sh.get("shot3d") or {}
        keys = sorted((spec.get("camera") or {}).get("keys") or [], key=lambda k: k["t"])
        for a, b in zip(keys, keys[1:], strict=False):  # a cut = two keys a frame apart with a jump
            moving = a.get("free") and b.get("free")  # a move has a key on every frame: only a real jump is a cut
            if b["t"] - a["t"] < 0.06 and a["pos"] != b["pos"] and (not moving or math.dist(a["pos"], b["pos"]) > 0.35):
                cues.append({"tag": "whoosh_soft", "start": start + b["t"] - 0.05, "gain": cut_gain})
        if cues and start > 0.5:
            cues.append({"tag": "whoosh_soft", "start": start - 0.05, "gain": cut_gain})
        for a in spec.get("actors") or []:
            act, biz = a.get("action"), (a.get("business") or {})
            hit = start + dur * 0.6
            do = biz.get("do")
            if do == "drop":
                cues.append({"tag": "splash", "start": hit, "gain": 0.8})
                cues.append({"tag": "slide_down", "start": hit - 0.5, "gain": 0.45})
            elif do == "give":
                cues.append({"tag": "ding", "start": hit, "gain": 0.6})
            elif do == "grab":
                cues.append({"tag": "pop", "start": hit, "gain": 0.6})
            elif do == "throw":
                cues.append({"tag": "whoosh", "start": hit - 0.2, "gain": 0.7})
            if act == "jump":
                cues.append({"tag": "boing", "start": start + 0.4, "gain": 0.7})
            elif act in ("celebrate", "dance"):
                cues.append({"tag": "cheer", "start": start + 0.2, "gain": 0.5})
                cues.append({"tag": "sparkle", "start": start + 0.3, "gain": 0.5})
            elif act == "flinch":
                cues.append({"tag": "boing", "start": start + 0.3, "gain": 0.45})
            elif act in ("walk_in", "run_in"):
                step = (surfaces or {}).get(str(sh.get("scene_id")))
                cues.append({"tag": f"step_{step}" if step else "footsteps", "start": start + 0.1, "gain": 0.35})
            if surfaces:
                cues += footfalls(a.get("acting") or [], surfaces.get(str(sh.get("scene_id")), "grass"), start)
            cues += acting_cues(a.get("acting") or [], start, (surfaces or {}).get(str(sh.get("scene_id")), "wood"), gentle)
        for f in sh.get("fx") or []:
            tag = FX_SOUND.get(str(f.get("kind")))
            if tag:
                cues.append({"tag": tag, "start": start + float(f.get("at") or 0.0), "gain": 0.4})
        for g in sh.get("gags") or []:
            cues += gag_cues(g, start)
            cues += prop_cues(g, start, gentle)
        for c in sh.get("sfx") or []:  # the director's own cues
            gain = float(c.get("gain", 0.7)) * (0.72 if gentle else 1.0)  # in a gentle film the voice stays on top
            cues.append({"tag": str(c["tag"]), "start": start + float(c.get("at", 0)), "gain": gain})
    for c in captions:
        cues.append({"tag": "pop", "start": float(c["start"]), "gain": pop_gain})
    if shots:
        end = float(shots[-1]["start"]) + float(shots[-1]["duration"])
        cues.append({"tag": "jingle", "start": max(0.0, end - 2.2), "gain": 0.55})
    return one_hit_per_moment(sorted(cues, key=lambda c: c["start"]))


HIT_RANK = {"tada": 3, "sting_take": 2, "sting_land": 1}  # when two big hits meet, the bigger one plays
HIT_MERGE = 0.15  # s: big hits closer than this are one moment


def one_hit_per_moment(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One orchestra hit per moment. Episode 7 had one character's landing sting and another's take stab 10 ms apart
    (scripts/hit_check.py, 2026-11-25): two stabs that close are heard as one smeared hit, so only the bigger stays."""
    out: list[dict[str, Any]] = []
    group: list[dict[str, Any]] = []

    def flush() -> None:
        if group:
            out.append(max(group, key=lambda c: (HIT_RANK[c["tag"]], float(c["gain"]))))
            group.clear()

    for c in cues:
        if c["tag"] in HIT_RANK:
            if group and float(c["start"]) - float(group[0]["start"]) >= HIT_MERGE:
                flush()
            group.append(c)
        else:
            out.append(c)
    flush()
    return sorted(out, key=lambda c: c["start"])


# ── mix ────────────────────────────────────────────────


VOICE_LIFT = 1.7   # measured on a finished film: voices sat 5 dB over the background, and they should sit 10 or more
SFX_DUCK = 0.45    # sound effects step back while someone speaks, without vanishing
END_FADE = 1.6     # seconds over which the music and the place's air go down at the very end of a film


KIDS_BED = 0.36       # the kids music bed overall (-9 dB): at 0.45 the voices sat 9 dB over it (E8, 1080p); TV keeps about 12
KIDS_DUCK_DB = 8.0    # and it dips this far more while someone speaks
KIDS_BRIDGE = 0.8     # s: a pause shorter than this keeps it down
KIDS_ATTACK = 0.15    # s to go down when a line starts (lines in a cartoon come quick)
KIDS_RELEASE = 0.7    # s to come back after a real pause
DOC_DUCK_DB = 7.0     # a documentary bed dips this far under the narrator, no more: 13 dB of dip read as pumping
DOC_BRIDGE = 1.2      # s: a pause shorter than this keeps the music down, so it does not surge between two phrases
DOC_ATTACK = 0.3      # s for the bed to go down when the narrator starts
DOC_RELEASE = 1.2     # s for it to come back after a real pause


BED_SWELL_DB = 3.0      # a documentary bed may rise this far above its own usual level, no further
BED_SHELF = (2000.0, 4000.0, 0.5)  # Hz where the bed's highs start and finish going down, and how far (-6 dB): room for the voice


def documentary_bed(music: np.ndarray) -> np.ndarray:
    """A music bed made steady for a narrator: highs above ~3 kHz down 6 dB (where the voice lives and where a sudden
    violin cuts through), and any swell held to BED_SWELL_DB over the bed's usual level, slowly, so it never pumps.
    The user heard "a sudden high violin" when Long Note Four's strings burst in 25 dB louder; this keeps a surprise in
    any track to a murmur."""
    if music.size == 0:
        return music
    m = music.astype(np.float32)
    spec = np.fft.rfft(m, axis=0)
    freqs = np.fft.rfftfreq(len(m), 1 / SR)
    lo, hi, floor = BED_SHELF
    shelf = np.clip(1.0 - (freqs - lo) / (hi - lo), 0.0, 1.0) * (1.0 - floor) + floor
    m = np.fft.irfft(spec * shelf[:, None], n=len(m), axis=0).astype(np.float32)
    hop = SR // 100
    n = len(m) // hop
    if n < 10:
        return m
    power = (m[: n * hop] ** 2).mean(axis=1).reshape(n, hop).mean(axis=1)
    win = 150  # 1.5 s of frames: the bed's short-term level
    level = np.sqrt(np.convolve(power, np.ones(win, dtype=np.float32) / win, mode="same")) + 1e-9
    usual = float(np.median(level[level > level.max() * 1e-3])) if (level > level.max() * 1e-3).any() else float(level.max())
    want = np.minimum(1.0, usual * 10 ** (BED_SWELL_DB / 20) / level).astype(np.float32)
    env = np.empty(n, dtype=np.float32)
    g = 1.0
    down, up = 1 - np.exp(-1 / 20.0), 1 - np.exp(-1 / 150.0)  # 0.2 s to hold a swell, 1.5 s to let go
    for k in range(n):
        g += (want[k] - g) * (down if want[k] < g else up)
        env[k] = g
    gain = np.interp(np.arange(len(m), dtype=np.float32), np.arange(n, dtype=np.float32) * hop + hop / 2, env)
    return (m * gain[:, None]).astype(np.float32)


DUCK_LOOKAHEAD = 2.0  # the duck starts this many attack times before a line, so its first word is never under full music,
LOOKAHEAD_MAX = 0.3   # but never more than this many seconds early (a documentary's slow 0.3 s attack would dip 0.6 s early)


def documentary_duck(v: np.ndarray, total: int, *, duck_db: float = DOC_DUCK_DB, bridge: float = DOC_BRIDGE, attack: float = DOC_ATTACK,
                     release: float = DOC_RELEASE) -> np.ndarray:
    """The music's gain under a narrator: 1 in real pauses, DOC_DUCK_DB down while he speaks, short breaths bridged,
    slow to move both ways. Worked at 100 frames a second, then spread back over the samples.

    It looks ahead, as a mixer rides the fader before the line: the 2026-11-24 test reel lost "One" of "One block in!" and
    "Biscuit" of "Biscuit is quick!" to the music, though both were in the voice clips, because the music only began to
    go down once the voice had started, and a short first word is over before an attack of 0.15 s has done much."""
    hop = SR // 100
    n = (total + hop - 1) // hop
    pad = np.zeros(n * hop, dtype=np.float32)
    pad[:total] = np.abs(v[:total])
    speaking = pad.reshape(n, hop).max(axis=1) > 0.02
    lead = int(round(min(DUCK_LOOKAHEAD * attack, LOOKAHEAD_MAX) * 100))
    if lead:
        early = speaking.copy()
        for k in range(1, lead + 1):
            early[:-k] |= speaking[k:]
        speaking = early
    gap = int(bridge * 100)
    i = 0
    while i < n:  # fill the breaths between phrases
        if not speaking[i]:
            j = i
            while j < n and not speaking[j]:
                j += 1
            if 0 < i and j < n and j - i < gap:
                speaking[i:j] = True
            i = j
        else:
            i += 1
    want = np.where(speaking, 10 ** (-duck_db / 20), 1.0).astype(np.float32)
    env = np.empty(n, dtype=np.float32)
    level = 1.0
    down, up = 1 - np.exp(-1 / (attack * 100)), 1 - np.exp(-1 / (release * 100))
    for k in range(n):
        level += (want[k] - level) * (down if want[k] < level else up)
        env[k] = level
    # a straight line between the frame values: a gain held in 10 ms steps would buzz (zipper noise)
    return np.interp(np.arange(total, dtype=np.float32), np.arange(n, dtype=np.float32) * hop + hop / 2, env).astype(np.float32)


def mix_stereo(duration: float, *, voice: Sequence[tuple[np.ndarray, float]], music: np.ndarray | None,
               effects: Sequence[tuple[np.ndarray, float, float, float]], music_gain: float = 0.42,
               duck_gain: float = 0.09, ambience: np.ndarray | None = None, style: str = "kids",
               hits: Sequence[float] = (), stops: Sequence[tuple[float, float]] = ()) -> np.ndarray:
    """Stereo mix. ``voice``: (mono samples, start); ``effects``: (stereo samples, start, gain, pan -1..1);
    ``ambience``: the place's bed (stereo), which sinks under speech (``ambience.duck``). ``style="documentary"`` lays the
    music as a steady bed under a narrator (``documentary_duck``) and leaves out the soft clipper. ``hits``: times the
    orchestra hits on; the music steps back around each (``orchestra.hit_dips``) so the hit lands in a hole. ``stops``:
    (time, beat length) of the big takes; the music stops dead a beat before and comes back on the next beat
    (``orchestra.take_stops``)."""
    total = int(duration * SR)
    v = np.zeros(total, dtype=np.float32)
    for data, start in voice:
        s = int(start * SR)
        if s < total:
            e = min(total, s + len(data))
            v[s:e] += data[: e - s]
    out = np.stack([v, v], axis=1) * VOICE_LIFT
    ending = np.ones(total, dtype=np.float32)  # a film ends with its music and its air going down, not cut off
    tail = min(total // 10, int(END_FADE * SR))  # never more than a tenth of a short clip
    if tail:
        ending[-tail:] = np.cos(np.linspace(0.0, np.pi / 2, tail, dtype=np.float32)) ** 2
    # how much speech there is at each moment: everything else makes room for it
    talking = np.convolve((np.abs(v) > 0.02).astype(np.float32), np.ones(int(SR * 0.3), dtype=np.float32) / int(SR * 0.3), mode="same")
    talking = np.clip(talking * 2.2, 0, 1)
    if music is not None:
        m = np.zeros((total, 2), dtype=np.float32)
        m[: min(total, len(music))] = music[:total]
        if style == "documentary":
            m = documentary_bed(m)
            gain = music_gain * documentary_duck(v, total)
        else:
            # a steady bed under the voices, like a TV show's: it dipped 13 dB under every line and jumped back in every
            # pause, so between lines it sat only 4-5 dB under the voices and pumped (measured on E7 and E8, 2026-11-20)
            gain = music_gain * KIDS_BED * documentary_duck(v, total, duck_db=KIDS_DUCK_DB, bridge=KIDS_BRIDGE, attack=KIDS_ATTACK,
                                                            release=KIDS_RELEASE)
        if hits:
            from services.audio.orchestra import hit_dips

            gain = gain * hit_dips(total, hits)
        if stops:
            from services.audio.orchestra import take_stops

            gain = gain * take_stops(total, stops)
        out += m * (gain * ending)[:, None]
    if ambience is not None:
        from services.audio.ambience import duck

        bed = np.zeros((total, 2), dtype=np.float32)
        bed[: min(total, len(ambience))] = ambience[:total]
        out += duck(bed, v) * ending[:, None]
    fx = np.zeros((total, 2), dtype=np.float32)
    for data, start, g, pan in effects:
        s = int(start * SR)
        if s >= total:
            continue
        e = min(total, s + len(data))
        left, right = (1 - max(0.0, pan)) * g, (1 + min(0.0, pan)) * g
        fx[s:e, 0] += data[: e - s, 0] * left
        fx[s:e, 1] += data[: e - s, 1] * right
    out += fx * (1 - SFX_DUCK * talking)[:, None]
    if style == "documentary":  # clean: the loudness step and the true-peak limiter after it do the rest, no saturation
        peak = float(np.abs(out).max()) if len(out) else 0.0
        return out * (0.97 / peak) if peak > 0.97 else out
    return np.tanh(out * 1.05) * 0.97  # a soft limiter that can never exceed full scale


def write_stereo(path: Path, audio: np.ndarray) -> Path:
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def pan_for(i: int, start: float) -> float:
    """A little deterministic left/right movement so stacked effects do not sit on top of each other."""
    h = int(hashlib.sha1(f"{i}:{start:.2f}".encode()).hexdigest()[:6], 16)
    return round(random.Random(h).uniform(-0.45, 0.45), 2)


__all__ = ["SFX_TAGS", "cues_for", "decode", "find_sfx", "footfalls", "gag_cues", "media_seconds", "mix_stereo", "music_bed", "pan_for",
           "pick_music", "sfx_audio", "synth", "write_stereo"]
