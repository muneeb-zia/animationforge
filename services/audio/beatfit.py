"""Music that hits the gags: a library track is re-timed so that a beat falls exactly on every big hit.

MGM's composers timed the score to the picture with bar sheets and a metronome: the director set the beat so each
anticipation and impact fell on it (Mark Mayerson, "Bar Sheets and Metronomes", 2006; at 24 fps a 12-frame beat is
120 BPM). Our music is a finished library recording, so the same thing is done the other way round: find the track's
beat, then build a tempo map that plays the stretch between two hits a little faster or slower (at most ``MAX_BEND``)
so that the next hit lands on a beat. The tempo changes only at a hit, under the brass stab, where the ear expects a
change (a stinger hides a cue's tempo change, as film composers do). Rubber Band (in ffmpeg) stretches without changing
pitch, so the music stays in the key the orchestra reads from it.

    grid(mono)                      the track's beat: period and phase, and how steady it is
    tempo_map(grid, hits, length)   pieces of the film, each with where it starts in the track and how fast it plays
    fitted(track, hits, length)     the re-timed track, and a report of where each hit landed
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

SR = 44100
HOP = 441              # onset envelope: one value every 10 ms
N_FFT = 2048
BPM_RANGE = (70.0, 180.0)
BPM_PRIOR = 120.0      # half/double-tempo ties go to the tempo nearest this (librosa uses the same prior)
MAX_BEND = 0.08        # the most a stretch between two hits may speed up or slow down (8% is under half a semitone of
                       # tempo feel and reads as expression, not as a different tune)
MIN_GAP = 0.25         # s: a hit this close after an aligned one is not aligned again (one beat cannot land on both)
XFADE = 0.02           # s: each piece of the re-timed track starts this much early and fades in, ending exactly on its beat
FPS = 24
ONSET_DELAY = 0.013    # s: the flux of a 2048-sample window peaks this early, before the attack itself (measured on clicks)
STEADY = 0.6           # a track whose local beats agree with its global grid less often than this is not re-timed


@dataclass(frozen=True, eq=False)
class Grid:
    period: float      # seconds per beat
    phase: float       # time of the first beat (s), 0 <= phase < period
    steady: float      # share of 8 s windows whose own best phase agrees with the grid (1 = a perfectly steady track)
    env: np.ndarray = field(default_factory=lambda: np.zeros(0, np.float32))  # the track's onset envelope

    @property
    def bpm(self) -> float:
        return 60.0 / self.period

    def beat_at_or_after(self, t: float, step: float = 1.0) -> float:
        p = self.period * step
        return self.phase + np.ceil((t - self.phase) / p - 1e-9) * p

    def strength(self, t: float, before: int = 4) -> float:
        """How strongly the groove leading into track time *t* accents a pulse through t: the mean onset (the peak
        within 20 ms) on t, the beat after it and the *before* beats leading in. The ear expects a hit where the
        groove it has just heard puts the beat; a beat and its off-beat compare by this, since some passages push
        the "and"."""
        if not len(self.env):
            return 1.0
        rate = SR / HOP
        ts = np.round((t - ONSET_DELAY + self.period * np.arange(-before, 1)) * rate).astype(int)
        ts = ts[(ts >= 2) & (ts <= len(self.env) - 3)]
        return float(np.mean([self.env[i - 2:i + 3].max() for i in ts])) if len(ts) else 0.0

    def off(self, t: float) -> float:
        """Signed distance (s) from *t* to the nearest beat."""
        k = np.round((t - self.phase) / self.period)
        return float(t - (self.phase + k * self.period))


def onset_envelope(mono: np.ndarray, sr: int = SR) -> np.ndarray:
    """Spectral flux every ``HOP`` samples: how much new sound starts at each moment. Value i belongs to time i*HOP/sr."""
    x = np.asarray(mono, dtype=np.float32)
    if len(x) < N_FFT:
        return np.zeros(1, dtype=np.float32)
    pad = np.concatenate([np.zeros(N_FFT // 2, np.float32), x, np.zeros(N_FFT // 2, np.float32)])
    n = 1 + (len(pad) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    win = np.hanning(N_FFT).astype(np.float32)
    flux = np.zeros(n, dtype=np.float32)
    step = 2048  # frames per block, to bound memory on a three-minute track
    prev: np.ndarray | None = None
    for b in range(0, n, step):
        mag = np.log1p(100.0 * np.abs(np.fft.rfft(pad[idx[b:b + step]] * win, axis=1)))
        full = mag if prev is None else np.vstack([prev[None, :], mag])
        rise = np.maximum(np.diff(full, axis=0), 0).sum(axis=1)  # frame i against frame i-1
        flux[b + len(mag) - len(rise): b + len(mag)] = rise
        prev = mag[-1]
    flux -= np.convolve(flux, np.ones(31) / 31, mode="same")  # take away the slow level, keep the attacks
    return np.maximum(flux, 0)


def _comb(env: np.ndarray, period: np.ndarray, phase: np.ndarray, rate: float) -> np.ndarray:
    """Mean onset strength on the beats of every (period, phase) pair: shape (len(period), len(phase))."""
    length = (len(env) - 1) / rate
    k = np.arange(int(length / period.min()) + 1)
    t = phase[None, :, None] + period[:, None, None] * k[None, None, :]
    ok = t <= length
    v = np.interp(np.where(ok, t, 0) * rate, np.arange(len(env)), env)
    return (v * ok).sum(axis=2) / np.maximum(ok.sum(axis=2), 1)


def grid(mono: np.ndarray, sr: int = SR) -> Grid:
    """The track's beat. Tempo from the autocorrelation of its onsets (weighted towards ``BPM_PRIOR``), then period and
    phase refined together so the beats sit on the attacks across the whole track."""
    env = onset_envelope(mono, sr)
    rate = sr / HOP
    if len(env) < rate * 4 or not env.any():
        return Grid(0.5, 0.0, 0.0)
    e = env - env.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(e, 2 * len(e))) ** 2)[: len(e)]
    lags = np.arange(int(rate * 60 / BPM_RANGE[1]), int(rate * 60 / BPM_RANGE[0]) + 1)
    bpm = 60 * rate / lags
    prior = np.exp(-0.5 * (np.log2(bpm / BPM_PRIOR) / 0.9) ** 2)
    lag = int(lags[np.argmax(ac[lags] * prior)])
    p0 = lag / rate
    periods = p0 * np.linspace(0.97, 1.03, 121)
    phases = np.arange(0, p0, 0.01)
    s = _comb(env, periods, phases, rate)
    i, j = np.unravel_index(int(np.argmax(s)), s.shape)
    periods = periods[i] * np.linspace(0.9985, 1.0015, 61)
    phases = np.clip(phases[j] + np.arange(-0.012, 0.0121, 0.001), 0, None)
    s = _comb(env, periods, phases, rate)
    i, j = np.unravel_index(int(np.argmax(s)), s.shape)
    period, phase = float(periods[i]), float(phases[j]) % float(periods[i])
    steady = _steadiness(env, rate, period, phase)
    return Grid(period, (phase + ONSET_DELAY) % period, steady, env)


def _steadiness(env: np.ndarray, rate: float, period: float, phase: float, window: float = 8.0) -> float:
    """Share of the track's 8 s windows whose own best beat phase is within 2.5 frames of the global grid's."""
    n, agree, total = int(window * rate), 0, 0
    phases = np.arange(0, period, 0.005)
    for a in range(0, len(env) - n + 1, n):
        part = env[a:a + n]
        if not part.any():
            continue
        start = a / rate
        local = _comb(part, np.array([period]), phases, rate)[0]
        best = (start + phases[int(np.argmax(local))] - phase) % period
        total += 1
        agree += min(best, period - best) <= 2.5 / FPS
    return agree / total if total else 0.0


@dataclass(frozen=True)
class Piece:
    t0: float          # film time where this piece starts
    t1: float          # and ends
    src: float         # track time played at t0
    rate: float        # track seconds per film second (1.04 = 4% faster)


STRONG = 1.0          # a pulse is a beat the groove leads into when it is at least as strong as the off-beats either side
LEAD_BEATS = 4        # the first hit may start the track up to this many beats in (skipping a quiet intro, say)
BEND_COST = 0.3       # an aligned hit is worth 1; bending the tempo by the full MAX_BEND to reach it costs this much


def strong_pulses(g: Grid, lo: float, hi: float) -> np.ndarray:
    """Track times in [lo, hi] where the groove leading in puts its beat: the half-beat pulses that are at least
    ``STRONG`` as strong as the off-beats either side (usually the beats; in a passage that pushes the "and", those)."""
    half = g.period / 2
    pulses = np.arange(g.beat_at_or_after(lo, 0.5), hi + 1e-9, half)
    s = {round(float(p), 6): g.strength(float(p)) for p in np.concatenate([pulses - half, pulses, pulses + half])}
    keep = [p for p in pulses if s[round(float(p), 6)] >= STRONG * max(s[round(float(p - half), 6)], s[round(float(p + half), 6)])]
    return np.array(keep, dtype=np.float64)


def tempo_map(g: Grid, hits: Sequence[float], length: float, *, max_bend: float = MAX_BEND) -> tuple[list[Piece], list[dict[str, Any]]]:
    """Pieces that play the track so a beat falls on as many hits as possible, and per hit: aligned, at what tempo.

    All hits are planned together (dynamic programming over every strong beat each hit could land on), because a
    choice for one hit decides which beats the next can reach: taken one at a time, a hit 1.7 s after another often
    had only an off-beat within the tempo bend. A hit no plan can reach is left off the beat and said so."""
    hs: list[float] = []
    report: dict[float, dict[str, Any]] = {}
    for h in sorted(h for h in hits if 0 < h < length):
        if hs and h - hs[-1] < MIN_GAP:
            report[h] = {"t": round(h, 3), "aligned": False, "rate": None, "why": "too close to the hit before"}
        else:
            hs.append(h)
    if not hs:
        return [Piece(0.0, length, 0.0, 1.0)], list(report.values())
    first, lead = hs[0], LEAD_BEATS * g.period
    cands = [strong_pulses(g, h + (h - first) * -max_bend, h + lead + (h - first) * max_bend) for h in hs]
    # best[j][c]: (score, previous (hit, candidate) or None) for a plan whose last aligned hit is hs[j] on cands[j][c]
    best: list[list[tuple[float, tuple[int, int] | None]]] = []
    for j, h in enumerate(hs):
        row: list[tuple[float, tuple[int, int] | None]] = []
        for c in cands[j]:
            # as the first aligned hit: the track plays at its own tempo from film start, so it may start c - h in
            top: tuple[float, tuple[int, int] | None] = (1.0, None) if h <= c <= h + lead else (-np.inf, None)
            for i in range(j):
                span = h - hs[i]
                for k, ci in enumerate(cands[i]):
                    rate = (c - ci) / span
                    if abs(rate - 1) <= max_bend and best[i][k][0] > -np.inf:
                        score = best[i][k][0] + 1 - BEND_COST * abs(rate - 1) / max_bend
                        if score > top[0]:
                            top = (score, (i, k))
            row.append(top)
        best.append(row)
    ends = [(best[j][c][0], j, c) for j in range(len(hs)) for c in range(len(cands[j]))]
    if not ends or max(e[0] for e in ends) == -np.inf:
        out = [{"t": round(h, 3), "aligned": False, "rate": None, "why": "no strong beat near it"} for h in hs]
        return [Piece(0.0, length, 0.0, 1.0)], sorted(out + list(report.values()), key=lambda r: r["t"])
    _, j, c = max(ends)
    chain: list[tuple[int, float]] = []
    node: tuple[int, int] | None = (j, c)
    while node is not None:
        chain.append((node[0], float(cands[node[0]][node[1]])))
        node = best[node[0]][node[1]][1]
    chain.reverse()
    j0, src0 = chain[0]
    pieces = [Piece(0.0, hs[j0], src0 - hs[j0], 1.0)]
    report[hs[j0]] = {"t": round(hs[j0], 3), "aligned": True, "rate": 1.0}
    for (i, si), (j, sj) in zip(chain, chain[1:], strict=False):
        rate = (sj - si) / (hs[j] - hs[i])
        pieces.append(Piece(hs[i], hs[j], si, rate))
        report[hs[j]] = {"t": round(hs[j], 3), "aligned": True, "rate": round(float(rate), 4)}
    pieces.append(Piece(hs[chain[-1][0]], length, chain[-1][1], 1.0))
    for h in hs:
        report.setdefault(h, {"t": round(h, 3), "aligned": False, "rate": None, "why": "no strong beat within the tempo bend"})
    return pieces, sorted(report.values(), key=lambda r: r["t"])


def _stretch(ffmpeg: str, audio: np.ndarray, rate: float, seconds: float) -> np.ndarray:
    """*audio* played *rate* times as fast, pitch kept, exactly *seconds* long."""
    n = int(round(seconds * SR))
    if abs(rate - 1.0) < 1e-4:
        out = audio
    else:
        raw = subprocess.run([ffmpeg, "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0",
                              "-af", f"rubberband=tempo={rate:.6f}", "-f", "f32le", "-ar", str(SR), "-ac", "2", "pipe:1"],
                             input=np.ascontiguousarray(audio, dtype=np.float32).tobytes(), capture_output=True, check=True).stdout
        out = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()
    if len(out) < n:
        out = np.vstack([out, np.zeros((n - len(out), 2), np.float32)])
    return np.array(out[:n], dtype=np.float32)


def render(track: np.ndarray, pieces: Sequence[Piece], length: float, ffmpeg: str) -> np.ndarray:
    """The film-length music, each piece taken from the track at its start and played at its rate."""
    total = int(round(length * SR))
    out = np.zeros((total, 2), dtype=np.float32)
    x = int(XFADE * SR)
    for i, p in enumerate(pieces):
        early = XFADE if i else 0.0                    # start a little before t0, so the join fades in and ends on the beat
        s = int(round((p.t0 - early) * SR))
        n = int(round((p.t1 - p.t0 + early) * SR)) + (x if i < len(pieces) - 1 else 0)
        a = int(round((p.src - early * p.rate) * SR))
        span = int(np.ceil(n * p.rate)) + 4096
        if a < 0 or n <= 0:
            continue
        piece = _stretch(ffmpeg, _loop(track, a, span), p.rate, n / SR)
        if i:
            piece[:x] *= np.linspace(0, 1, x, dtype=np.float32)[:, None]
        if i < len(pieces) - 1:
            piece[-x:] *= np.linspace(1, 0, x, dtype=np.float32)[:, None]
        e = min(total, s + len(piece))
        out[s:e] += piece[: e - s]
    return out


def _loop(track: np.ndarray, a: int, n: int) -> np.ndarray:
    """n samples of the track from sample a, starting it again if it runs out (a film longer than its track; the beat
    after the join is not on the grid, so a hit there is not on a beat either)."""
    if a + n <= len(track):
        return track[a:a + n]
    out = track[a:].copy()
    while len(out) < n:
        out = np.vstack([out, track[: n - len(out)]])
    return out[:n]


def beat_at(reports: Sequence[dict[str, Any]], t: float) -> float:
    """The length of a beat (s) of the re-timed music playing at film time *t*, from ``fitted``'s reports; 0 if none
    was fitted there."""
    for info in reports:
        for p in info.get("pieces") or []:
            if p["t0"] <= t <= p["t1"]:
                return float(60.0 / info["bpm"] / p["rate"])
    return 0.0


_GRIDS: dict[tuple[str, float], Grid] = {}


def grid_of(path: Any, track: np.ndarray) -> Grid:
    """``grid`` of a library track, worked out once per file (and again if the file changes)."""
    from pathlib import Path

    p = Path(path)
    key = (str(p.resolve()), p.stat().st_mtime if p.is_file() else 0.0)
    if key not in _GRIDS:
        _GRIDS[key] = grid(track.mean(axis=1))
    return _GRIDS[key]


def fitted(track: np.ndarray, hits: Sequence[float], length: float, ffmpeg: str, g: Grid | None = None) -> tuple[np.ndarray, dict[str, Any]]:
    """The track re-timed so a beat lands on every hit it can, with the report of what was done. A track with no steady
    beat (rubato, a free intro) is played as it is: re-timing it would only move the hits onto noise."""
    g = g or grid(track.mean(axis=1))
    info: dict[str, Any] = {"bpm": round(g.bpm, 2), "steady": round(g.steady, 2), "hits": []}
    if g.steady < STEADY or not hits:
        info["fitted"] = False
        return _loop(track, 0, int(round(length * SR))).astype(np.float32), info
    pieces, report = tempo_map(g, hits, length)
    info.update(fitted=True, hits=report, pieces=[p.__dict__ for p in pieces])
    return render(track, pieces, length, ffmpeg), info


__all__ = ["BPM_PRIOR", "FPS", "Grid", "MAX_BEND", "Piece", "fitted", "grid", "onset_envelope", "render", "tempo_map"]
