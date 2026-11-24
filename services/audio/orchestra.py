"""A small cartoon orchestra from real recorded instruments: VSCO 2 Community Edition (Versilian Studios, CC0).

Scott Bradley's MGM orchestra played the action of every Tom and Jerry gag ("mickey-mousing"): a xylophone runs up as a
cat winds up, the brass and the timpani hit on the frame of a wild take, a bassoon falls down the stairs with him, a
trombone goes "wah-wah" when the plan fails. The music and the picture are one thing. This is that, done by code:

* each sting is played from the samples in the harmony the film's music is in **at that moment** (``chord_at``): a brass
  stab in another key would sound like a wrong note, which children hear even when they cannot name it;
* a sting knows where its accent is: a run that leads into a hit starts early so the hit lands on the cue's own time;
* the music dips just before a hit and comes back after it (``hit_dips``), so the hit lands in a hole the way a scored
  cartoon's does, instead of fighting the bed.

Samples are found by the note in their file name. VSCO names most notes with middle C as "C3", so they sound an octave
above the name read the usual way; the harp is named the usual way. Both were measured on every sample (librosa pyin,
2026-11-24: +12.0 semitones, spread under 0.2 on the clean instruments; harp -0.1). Timpani names carry no note, so each
drum's pitch is read from its spectrum. Nothing here needs more than numpy and ffmpeg.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 44100
FOLDER = Path("audio") / "orchestra" / "vsco2ce"
ASSET_ID = "orchestra-vsco2ce"

# instrument -> (folder under the pack, semitones it sounds above its file name read with C4 = MIDI 60)
INSTRUMENTS: dict[str, tuple[str, int]] = {
    "trumpet": ("Brass/Trumpet/stac", 12),
    "trombone": ("Brass/Tenor Trombone/stac", 12),
    "tuba": ("Brass/Tuba/stac", 12),
    "trombone_fall": ("Brass/OldTrombone/Fall", 12),
    "bassoon": ("Woodwinds/Bassoon/stac", 12),
    "clarinet": ("Woodwinds/Clarinet/stac", 12),
    "flute": ("Woodwinds/Flute/stac", 12),
    "piccolo": ("Woodwinds/Piccolo/Stac", 12),
    "marimba": ("Percussion/Marimba", 12),
    "glock": ("Percussion/Glock", 12),
    "xylo": ("Percussion/Xylo", 12),
    "harp": ("Strings/Harp", 0),
    "pizz": ("Strings/Violin Section/Pizz", 12),
}
TIMPANI = "Percussion/Timpani"
NOTE = re.compile(r"(?:^|_)([A-G])(#?)(-?\d)(?=_|\.|$)")
VELOCITY = re.compile(r"_v(\d)(?=_|\.|$)")
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
MAX_SHIFT = 4.0  # semitones a sample may be bent before it sounds like a different instrument
TIMPANI_RING = 1.6  # s a timpani hit is left to ring


@dataclass(frozen=True)
class Sample:
    midi: int
    velocity: int
    path: Path


def note_of(stem: str) -> int | None:
    """MIDI note in a file name, read with C4 = 60 (``A#3`` -> 58), or None."""
    m = NOTE.search(stem)
    if not m:
        return None
    return 12 * (int(m.group(3)) + 1) + STEP[m.group(1)] + (1 if m.group(2) else 0)


def root(library: Path) -> Path:
    return library / FOLDER


def available(library: Path) -> bool:
    return (root(library) / "LICENSE").is_file() and (root(library) / INSTRUMENTS["trumpet"][0]).is_dir()


@lru_cache(maxsize=8)
def index(library: Path) -> dict[str, list[Sample]]:
    """Every pitched sample of every instrument, sorted by pitch."""
    out: dict[str, list[Sample]] = {}
    for name, (folder, offset) in INSTRUMENTS.items():
        rows = []
        for p in sorted((root(library) / folder).glob("*.wav")):
            n = note_of(p.stem)
            if n is None:
                continue
            v = VELOCITY.search(p.stem)
            rows.append(Sample(n + offset, int(v.group(1)) if v else 1, p))
        out[name] = sorted(rows, key=lambda s: (s.midi, s.velocity, s.path.name))
    return out


def pick(samples: Sequence[Sample], midi: int, *, loud: bool, seed: int = 0) -> Sample | None:
    """The sample nearest *midi*; the loudest velocity layer for a hit, a middle one otherwise; round robin by seed."""
    if not samples:
        return None
    best = min(abs(s.midi - midi) for s in samples)
    if best > MAX_SHIFT:
        return None
    near = [s for s in samples if abs(s.midi - midi) == best]
    near_pitch = min({s.midi for s in near}, key=lambda m: (abs(m - midi), m))
    near = [s for s in near if s.midi == near_pitch]
    layers = sorted({s.velocity for s in near})
    layer = layers[-1] if loud else layers[(len(layers) - 1) // 2]
    takes = [s for s in near if s.velocity == layer]
    return takes[seed % len(takes)]


@lru_cache(maxsize=512)
def _decode(path: Path, seconds: float = 4.0) -> np.ndarray:
    import imageio_ffmpeg

    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(path), "-t", f"{seconds:.2f}", "-f", "f32le",
                          "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype="<f4").copy()
    lead = int(np.argmax(np.abs(x) > 0.02 * (float(np.abs(x).max()) or 1.0)))  # samples start on the sound, not on silence
    return x[max(0, lead - int(0.002 * SR)):]


def bend(x: np.ndarray, semitones: float) -> np.ndarray:
    """Retune by resampling (shorter when higher, like a real tape or sampler)."""
    if abs(semitones) < 0.01 or x.size < 2:
        return x
    ratio = 2.0 ** (semitones / 12.0)
    return np.interp(np.arange(0, x.size - 1, ratio), np.arange(x.size), x).astype(np.float32)


def _fit(x: np.ndarray, length: float | None) -> np.ndarray:
    if length is None:
        return x
    n = min(x.size, int(length * SR))
    out = x[:n].copy()
    k = min(n, int(0.04 * SR))
    if k:
        out[-k:] *= np.linspace(1, 0, k, dtype=np.float32)
    return out


def note(library: Path, instrument: str, midi: int, *, loud: bool = True, seed: int = 0, length: float | None = None) -> np.ndarray:
    """One played note (mono), or silence when the pack has nothing within ``MAX_SHIFT`` of it."""
    s = pick(index(library).get(instrument, []), midi, loud=loud, seed=seed)
    if s is None:
        return np.zeros(1, dtype=np.float32)
    return _fit(bend(_decode(s.path), midi - s.midi), length)


@lru_cache(maxsize=16)
def drums(library: Path) -> tuple[tuple[float, Path, Path], ...]:
    """Each timpano: (its pitch, its soft hit, its loudest hit). The pitch is the strongest partial between 60 and 330 Hz."""
    out = []
    for i in range(1, 6):
        hits = sorted((root(library) / TIMPANI).glob(f"Timpani{i}_Hit_v*_rr1_Sum.wav"))
        if not hits:
            continue
        x = _decode(hits[-1], 1.0)[int(0.03 * SR): int(0.6 * SR)]
        spec = np.abs(np.fft.rfft(x * np.hanning(x.size), n=1 << 16))
        freqs = np.fft.rfftfreq(1 << 16, 1 / SR)
        band = (freqs > 60) & (freqs < 330)
        f = float(freqs[band][int(np.argmax(spec[band]))])
        out.append((69 + 12 * float(np.log2(f / 440.0)), hits[0], hits[-1]))
    return tuple(out)


def timpani(library: Path, midi: int, *, loud: bool = True) -> np.ndarray:
    """A timpani hit tuned to *midi* (any octave the drums reach), from the drum that needs the least retuning."""
    kit = drums(library)
    if not kit:
        return np.zeros(1, dtype=np.float32)
    best = min(((abs(p - m), p, soft, hard, m) for p, soft, hard in kit for m in (midi - 12, midi, midi + 12)), key=lambda r: r[0])
    _, pitch, soft, hard, target = best
    x = bend(_decode(hard if loud else soft), target - pitch)
    n = min(x.size, int(TIMPANI_RING * SR))  # a drum left ringing for 4 s sits under the next line
    tail = np.ones(n, dtype=np.float32)
    k = int(0.6 * n)
    tail[k:] = np.cos(np.linspace(0, np.pi / 2, n - k, dtype=np.float32)) ** 2
    return x[:n] * tail


# ── harmony: what the music is playing at a moment ──────────────────────────

MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])  # Krumhansl-Kessler
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
Chord = tuple[int, bool]  # (root pitch class 0 = C, major?)


def chroma(x: np.ndarray) -> np.ndarray:
    """How much of each of the 12 pitch classes a stretch of (mono) audio holds."""
    n, hop = 8192, 4096
    out = np.zeros(12)
    if x.size < n:
        return out
    freqs = np.fft.rfftfreq(n, 1 / SR)
    band = (freqs > 65) & (freqs < 2100)
    pcs = (np.round(12 * np.log2(freqs[band] / 440.0)).astype(int) + 9) % 12
    win = np.hanning(n)
    for s in range(0, x.size - n, hop):
        mag = np.abs(np.fft.rfft(x[s:s + n] * win))[band]
        out += np.bincount(pcs, weights=mag, minlength=12)
    return out


def key_of(c: np.ndarray) -> Chord:
    """The key a chroma vector is in (tonic, major?), by correlation with the Krumhansl-Kessler profiles."""
    if c.sum() <= 0:
        return 0, True
    best = max(((float(np.corrcoef(np.roll(prof, k), c)[0, 1]), k, major) for k in range(12)
                for prof, major in ((MAJOR_PROFILE, True), (MINOR_PROFILE, False))), key=lambda r: r[0])
    return best[1], best[2]


def diatonic(key: Chord) -> list[Chord]:
    """The key's own triads: I ii iii IV V vi in major; i III iv v VI VII and the major V in minor."""
    k, major = key
    if major:
        return [((k + d) % 12, q) for d, q in ((0, True), (2, False), (4, False), (5, True), (7, True), (9, False))]
    return [((k + d) % 12, q) for d, q in ((0, False), (3, True), (5, False), (7, True), (7, False), (8, True), (10, True))]


def triad(chord: Chord) -> tuple[int, int, int]:
    r, major = chord
    return r, (r + (4 if major else 3)) % 12, (r + 7) % 12


def _mono(music: np.ndarray) -> np.ndarray:
    return music.mean(axis=1) if music.ndim == 2 else music


def key_at(music: np.ndarray | None, t: float) -> Chord:
    """The key the music is in around *t* (12 s of it). C major with no music."""
    if music is None or music.size == 0:
        return 0, True
    x = _mono(music)
    return key_of(chroma(x[int(max(0.0, t - 6.0) * SR): int((t + 6.0) * SR)]))


def chord_at(music: np.ndarray | None, t: float) -> Chord:
    """The chord sounding just before *t*: the best of the key's own triads over the last second. C major with no music."""
    if music is None or music.size == 0:
        return 0, True
    x = _mono(music)
    s = int(max(0.0, t - 6.0) * SR)
    key = key_of(chroma(x[s: int((t + 6.0) * SR)]))
    here = chroma(x[int(max(0.0, t - 1.0) * SR): int((t + 0.15) * SR)])
    if here.sum() <= 1e-6:
        return (key[0], key[1])
    here = here / here.sum()

    def fit(ch: Chord) -> float:
        r, third, fifth = triad(ch)
        return here[r] * 1.0 + here[third] * 0.8 + here[fifth] * 0.9 + (0.02 if ch == key else 0.0)

    return max(diatonic(key), key=fit)


def near(pc: int, target: float) -> int:
    """The MIDI note of pitch class *pc* nearest *target*."""
    base = int(round(target)) - ((int(round(target)) - pc) % 12)
    return min((base, base + 12), key=lambda m: abs(m - target))


# ── the stings ──────────────────────────────────────────────────────────────

def _lay(parts: Sequence[tuple[np.ndarray, float, float]]) -> np.ndarray:
    """Mix (mono, start s, gain) parts into one buffer."""
    end = max(int(s * SR) + x.size for x, s, _ in parts)
    out = np.zeros(end, dtype=np.float32)
    for x, s, g in parts:
        i = int(s * SR)
        out[i:i + x.size] += x * g
    return out


def _run(library: Path, instrument: str, notes: Sequence[int], gap: float, *, loud: bool, seed: int, length: float = 0.5,
         start: float = 0.0, gain: float = 1.0) -> list[tuple[np.ndarray, float, float]]:
    return [(note(library, instrument, m, loud=loud, seed=seed + i, length=length), start + i * gap, gain) for i, m in enumerate(notes)]


def _climb(chord: Chord, low: float, count: int) -> list[int]:
    """Chord tones climbing from near *low*, one after another."""
    tones = sorted({near(pc, low + o) for pc in triad(chord) for o in (0, 12, 24)})
    return [m for m in tones if m >= low - 2][:count]


Sting = Callable[[Path, Chord, int, bool], tuple[np.ndarray, float]]


def take(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """The wild take's accent: brass stab with a timpani hit. The root is doubled and the fifth is not (an arranger's rule:
    a fifth's own overtones sound the note above it, and two of them made a G chord ring with an A)."""
    return _lay([*_stab(library, chord, seed, loud, 0.5), (timpani(library, near(chord[0], 43), loud=loud), 0.0, 0.9)]), 0.0


def _stab(library: Path, chord: Chord, seed: int, loud: bool, length: float, at: float = 0.0) -> list[tuple[np.ndarray, float, float]]:
    """Trumpets on the root (on top) and the third, trombones on a light fifth and the root, a soft tuba on the root.

    Chosen by measurement from five voicings, every one played in all 24 keys and named by chord fit
    (``tests/unit/test_orchestra.py``): this one is heard as the chord it is meant to be with the widest margin. A loud low
    root rings with its own major third (the 5th harmonic), and a doubled third reads as the relative major."""
    r, third, fifth = triad(chord)
    voices = [("trumpet", near(r, 79), 0.9), ("trumpet", near(third, 75), 0.75), ("trombone", near(fifth, 62), 0.6),
              ("trombone", near(r, 55), 0.8), ("tuba", near(r, 40), 0.5)]
    return [(note(library, ins, m, loud=loud, seed=seed + i, length=length), at, g) for i, (ins, m, g) in enumerate(voices)]


def land(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """Something lands: timpani and tuba on the root, a low pizzicato on top."""
    r = chord[0]
    return _lay([(timpani(library, near(r, 43), loud=loud), 0.0, 1.0),
                 (note(library, "tuba", near(r, 36), loud=loud, seed=seed, length=0.5), 0.0, 0.7),
                 (note(library, "pizz", near(r, 55), loud=loud, seed=seed, length=0.4), 0.0, 0.5)]), 0.0


def dash(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """Off like a shot: a piccolo flies up the chord."""
    return _lay(_run(library, "piccolo", _climb(chord, 74, 5), 0.035, loud=loud, seed=seed, length=0.25)), 0.0


def fall(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """A topple: the bassoon tumbles down the chord."""
    down = list(reversed(_climb(chord, 46, 6)))
    return _lay(_run(library, "bassoon", down, 0.09, loud=loud, seed=seed, length=0.3)), 0.0


def hop(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """A little jump: two marimba notes, fifth then root above."""
    r, _, fifth = triad(chord)
    return _lay(_run(library, "marimba", [near(fifth, 67), near(r, 72)], 0.08, loud=loud, seed=seed, length=0.5)), 0.0


def sad(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """The plan failed: the trombone's "wah-wah", a short fall then a longer one a step lower."""
    r = chord[0]
    first = note(library, "trombone_fall", near((r + 2) % 12, 52), loud=loud, seed=seed, length=0.55)
    second = note(library, "trombone_fall", near(r, 50), loud=loud, seed=seed + 1, length=1.3)
    return _lay([(first, 0.0, 0.9), (second, 0.62, 1.0)]), 0.0


def tada(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """Ta-DA: a short stab, then the long one with the timpani."""
    parts = [*_stab(library, chord, seed, loud, 0.14), *_stab(library, chord, seed + 1, loud, 0.9, at=0.2),
             (timpani(library, near(chord[0], 43), loud=loud), 0.2, 0.8)]
    return _lay(parts), 0.0


def _harp(up: bool) -> Sting:
    def play(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
        notes = _climb(chord, 55, 9)
        return _lay(_run(library, "harp", notes if up else notes[::-1], 0.045, loud=loud, seed=seed, length=1.2)), 0.0
    return play


def _xylo(up: bool) -> Sting:
    def play(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
        notes = _climb(chord, 67, 6)
        return _lay(_run(library, "xylo", notes if up else notes[::-1], 0.055, loud=loud, seed=seed, length=0.5)), 0.0
    return play


def tiptoe(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    """Sneaking: pizzicato on the fifth and the third, step by step."""
    _, third, fifth = triad(chord)
    steps = [near(fifth, 67), near(third, 64)] * 2
    return _lay(_run(library, "pizz", steps, 0.36, loud=False, seed=seed, length=0.3)), 0.0


def drumroll(library: Path, chord: Chord, seed: int, loud: bool) -> tuple[np.ndarray, float]:
    rolls = sorted((root(library) / TIMPANI / "Rolls").glob("*.wav"))
    if not rolls:
        return np.zeros(1, dtype=np.float32), 0.0
    return _fit(_decode(rolls[seed % len(rolls)], 3.0), 2.2), 0.0


STINGS: dict[str, Sting] = {
    "sting_take": take, "sting_land": land, "sting_dash": dash, "sting_fall": fall, "sting_hop": hop,
    "sad_trombone": sad, "tada": tada, "harp_up": _harp(True), "harp_down": _harp(False), "xylo_up": _xylo(True),
    "xylo_down": _xylo(False), "tiptoe": tiptoe, "drumroll": drumroll,
}
# what a sting falls back to when the pack is not installed (a synthesised or library effect)
FALLBACK = {"sting_take": "boing", "sting_land": "thump", "sting_dash": "zip", "sting_fall": "slide_down", "sting_hop": "pip_hop"}
HITS = ("sting_take", "sting_land", "tada")  # the music makes room for these
HOME = ("tada",)  # a win resolves to the key's own home chord, not to whatever chord is passing (a ta-da in E minor sounds sad)


def handles(tag: str) -> bool:
    return tag in STINGS


def play(library: Path, tag: str, music: np.ndarray | None, at: float, *, seed: int = 0, loud: bool = True) -> tuple[np.ndarray, float] | None:
    """(stereo samples peaking at 0.9, seconds of lead-in before the accent), or None when the pack is missing."""
    if tag not in STINGS or not available(library):
        return None
    chord = key_at(music, at) if tag in HOME else chord_at(music, at)
    mono, lead = STINGS[tag](library, chord, seed, loud)
    peak = float(np.abs(mono).max())
    if peak <= 1e-6:
        return None
    mono = mono * (0.9 / peak)
    return np.stack([mono, mono], axis=1).astype(np.float32), lead


# ── the hole a hit lands in ─────────────────────────────────────────────────

DIP_DB = 8.0       # how far the music steps back for a hit
DIP_LEAD = 0.16    # s: it starts going down this long before the accent
DIP_HOLD = 0.12    # s: stays down through the hit
DIP_BACK = 0.45    # s: comes back after it


def hit_dips(total: int, hits: Sequence[float]) -> np.ndarray:
    """Music gain (1 = untouched) with a short dip around each hit time, smooth on both sides."""
    g = np.ones(total, dtype=np.float32)
    floor = 10 ** (-DIP_DB / 20)
    t = np.arange(total, dtype=np.float32) / SR
    for h in hits:
        a, b, c = h - DIP_LEAD, h + DIP_HOLD, h + DIP_HOLD + DIP_BACK
        lo, hi = max(0, int(a * SR)), min(total, int(c * SR) + 1)
        if hi <= lo:
            continue
        tt = t[lo:hi]
        down = np.clip((tt - a) / DIP_LEAD, 0, 1)
        up = np.clip((tt - b) / DIP_BACK, 0, 1)
        depth = 0.5 - 0.5 * np.cos(np.pi * down) - (0.5 - 0.5 * np.cos(np.pi * up))
        g[lo:hi] = np.minimum(g[lo:hi], 1 - (1 - floor) * np.clip(depth, 0, 1))
    return g


STOPS = ("sting_take",)  # the music stops dead for these: a wild take is the one moment a cartoon score goes silent
STOP_OUT = 0.03    # s: the music cuts out this fast, a beat before the take's accent
STOP_IN = 0.012    # s: and is back this fast, just before the next beat, so that beat's attack is heard whole
STOP_BEAT = 0.5    # s: the beat to use when the music's own is not known (120 BPM, a 12-frame beat at 24 fps)
STOP_MAX = 0.75    # s: never silent for longer than this either side of the accent, however slow the music


STOP_GAP = 8.0     # s: after the music stops for a take, a take within this long only gets the usual dip


def spaced(times: Sequence[float], gap: float = STOP_GAP) -> list[float]:
    """The takes the music stops for: the first, then each one at least *gap* after the last stop. A silence is a big
    moment's device; Episode 4 has a take every 6 s, and thirteen stops in 79 s would chop the score to pieces."""
    out: list[float] = []
    for t in sorted(times):
        if not out or t - out[-1] >= gap:
            out.append(t)
    return out


def take_stops(total: int, stops: Sequence[tuple[float, float]]) -> np.ndarray:
    """Music gain (1 = untouched) that cuts the score dead one beat before each take's accent and brings it back on the
    beat after, so the whistle and the brass stab play into silence. MGM's scores went quiet for the biggest gags;
    no source states the rule (research notes, sound.md 2), so the length is the craft inference: one beat."""
    g = np.ones(total, dtype=np.float32)
    t = np.arange(total, dtype=np.float32) / SR
    for h, beat in stops:
        beat = min(STOP_MAX, beat if beat > 0 else STOP_BEAT)
        a, b = h - beat, h + beat
        lo, hi = max(0, int(a * SR)), min(total, int(b * SR) + 1)
        if hi <= lo:
            continue
        tt = t[lo:hi]
        down = np.clip((tt - a) / STOP_OUT, 0, 1)
        up = np.clip((tt - (b - STOP_IN)) / STOP_IN, 0, 1)
        g[lo:hi] = np.minimum(g[lo:hi], 1 - down + up)
    return g


__all__ = ["ASSET_ID", "FALLBACK", "HITS", "INSTRUMENTS", "STINGS", "STOPS", "Sample", "available", "bend", "chord_at", "chroma", "spaced",
           "diatonic", "drums", "handles", "hit_dips", "index", "key_at", "key_of", "near", "note", "note_of", "pick", "play",
           "take_stops", "timpani", "triad"]
