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
import random
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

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
SYNTH_TAGS = ("sparkle", "slide_up", "slide_down", "drumroll", "splash", "pop_synth")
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


def decode(path: Path, ffmpeg: str, seconds: float | None = None) -> np.ndarray:
    """Any audio file -> float32 stereo (n, 2) at 44.1 kHz."""
    args = [ffmpeg, "-loglevel", "error", "-i", str(path)]
    if seconds:
        args += ["-t", f"{seconds:.3f}"]
    raw = subprocess.run([*args, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True,
                         check=True).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).copy()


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
    # pop_synth: a bright blip
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * (900 + 1400 * t / t[-1]) * t) * _env(n, 0.001, 0.035) * 0.6).astype(np.float32)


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


def music_bed(path: Path, duration: float, ffmpeg: str, *, fade_out: float = 1.5) -> np.ndarray:
    """The track looped (with a 1.5 s crossfade) to *duration*, faded out at the end."""
    track = decode(path, ffmpeg)
    total = int(duration * SR)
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


def cues_for(shots: Sequence[Mapping[str, Any]], captions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Sound cues from the timeline: ``shots`` = timeline shots with ``start``, ``duration`` and ``shot3d``
    (camera keys, actors with action/business); ``captions`` = ``{"text", "start", "end"}``."""
    cues: list[dict[str, Any]] = []
    for sh in shots:
        start, dur = float(sh["start"]), float(sh["duration"])
        spec = sh.get("shot3d") or {}
        keys = sorted((spec.get("camera") or {}).get("keys") or [], key=lambda k: k["t"])
        for a, b in zip(keys, keys[1:], strict=False):  # a cut = two keys a frame apart with a jump
            if b["t"] - a["t"] < 0.06 and a["pos"] != b["pos"]:
                cues.append({"tag": "whoosh_soft", "start": start + b["t"] - 0.05, "gain": 0.22})
        if cues and start > 0.5:
            cues.append({"tag": "whoosh_soft", "start": start - 0.05, "gain": 0.22})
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
                cues.append({"tag": "footsteps", "start": start + 0.1, "gain": 0.35})
        for c in sh.get("sfx") or []:  # the director's own cues
            cues.append({"tag": str(c["tag"]), "start": start + float(c.get("at", 0)), "gain": float(c.get("gain", 0.7))})
    for c in captions:
        cues.append({"tag": "pop", "start": float(c["start"]), "gain": 0.45})
    if shots:
        end = float(shots[-1]["start"]) + float(shots[-1]["duration"])
        cues.append({"tag": "jingle", "start": max(0.0, end - 2.2), "gain": 0.55})
    return sorted(cues, key=lambda c: c["start"])


# ── mix ────────────────────────────────────────────────


def mix_stereo(duration: float, *, voice: Sequence[tuple[np.ndarray, float]], music: np.ndarray | None,
               effects: Sequence[tuple[np.ndarray, float, float, float]], music_gain: float = 0.42,
               duck_gain: float = 0.16) -> np.ndarray:
    """Stereo mix. ``voice``: (mono samples, start); ``effects``: (stereo samples, start, gain, pan -1..1)."""
    total = int(duration * SR)
    v = np.zeros(total, dtype=np.float32)
    for data, start in voice:
        s = int(start * SR)
        if s < total:
            e = min(total, s + len(data))
            v[s:e] += data[: e - s]
    out = np.stack([v, v], axis=1) * 0.95
    if music is not None:
        m = np.zeros((total, 2), dtype=np.float32)
        m[: min(total, len(music))] = music[:total]
        act = (np.abs(v) > 0.02).astype(np.float32)
        win = int(SR * 0.35)
        act = np.convolve(act, np.ones(win, dtype=np.float32) / win, mode="same")
        gain = music_gain + (duck_gain - music_gain) * np.clip(act * 2, 0, 1)
        out += m * gain[:, None]
    for data, start, g, pan in effects:
        s = int(start * SR)
        if s >= total:
            continue
        e = min(total, s + len(data))
        left, right = (1 - max(0.0, pan)) * g, (1 + min(0.0, pan)) * g
        out[s:e, 0] += data[: e - s, 0] * left
        out[s:e, 1] += data[: e - s, 1] * right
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


__all__ = ["SFX_TAGS", "cues_for", "decode", "find_sfx", "mix_stereo", "music_bed", "pan_for", "pick_music",
           "sfx_audio", "synth", "write_stereo"]
