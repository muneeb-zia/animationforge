"""Quality control for a finished video: parse ffmpeg's analysis output, then judge it.

Split in two on purpose. ``parse_*`` turn ffmpeg's stderr into numbers (fixtures in the unit tests are
real ffmpeg 7.1 output, so a format change in a future ffmpeg shows up as a failing parser test);
``evaluate`` turns numbers into a verdict and is pure, so every threshold is unit-testable without media.

What "defect" means here is a product decision, and it errs towards *telling the user* rather than
blocking: only conditions that make a deliverable unusable are ``fail`` (undecodable, wrong length, silent
when audio was promised, clipped, A/V out of sync, mostly-black picture).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO = re.compile(r"Video:\s*(\w+).*?,\s*(\d{2,5})x(\d{2,5})[\s,\[].*?(\d+(?:\.\d+)?)\s*fps")
_AUDIO = re.compile(r"Audio:\s*(\w+).*?,\s*(\d+)\s*Hz,\s*([\w.]+)")

_CHANNELS = {"mono": 1, "stereo": 2, "2.1": 3, "5.1": 6, "7.1": 8}

EDGE_S = 1.0               # black at the very start/end is a fade, not a defect
SYNC_TOLERANCE_S = 0.25
LOUDNESS_TOLERANCE_LU = 3.0


@dataclass
class VideoInfo:
    codec: str
    width: int
    height: int
    fps: float


@dataclass
class AudioInfo:
    codec: str
    sample_rate: int
    channels: int


@dataclass
class MediaInfo:
    container_duration: float | None
    video: VideoInfo | None
    audio: AudioInfo | None


def parse_media_info(text: str) -> MediaInfo:
    d = _DUR.search(text)
    duration = int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else None
    v = _VIDEO.search(text)
    a = _AUDIO.search(text)
    return MediaInfo(
        container_duration=duration,
        video=VideoInfo(v[1], int(v[2]), int(v[3]), float(v[4])) if v else None,
        audio=AudioInfo(a[1], int(a[2]), _CHANNELS.get(a[3], 0)) if a else None)


def parse_black(text: str) -> list[tuple[float, float]]:
    return [(float(s), float(e)) for s, e in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", text)]


def _open_close(text: str, start_key: str, end_key: str, total: float) -> list[tuple[float, float]]:
    """Pair ``*_start`` / ``*_end`` markers; a start with no end runs to the end of the file."""
    spans: list[tuple[float, float]] = []
    open_at: float | None = None
    for m in re.finditer(rf"{start_key}:\s*([\d.]+)|{end_key}:\s*([\d.]+)", text):
        if m[1] is not None:
            open_at = float(m[1])
        elif open_at is not None:
            spans.append((open_at, float(m[2])))
            open_at = None
    if open_at is not None:
        spans.append((open_at, total))
    return spans


def parse_silence(text: str, total: float) -> list[tuple[float, float]]:
    return _open_close(text, "silence_start", "silence_end", total)


def parse_freeze(text: str, total: float) -> list[tuple[float, float]]:
    return _open_close(text, "freeze_start", "freeze_end", total)


def _num(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.M)
    if not m or m[1] in ("-inf", "inf"):
        return None
    return float(m[1])


def parse_loudness(text: str) -> dict[str, float | None]:
    """EBU R128 summary from the ``ebur128`` filter (``-inf`` — digital silence — becomes ``None``)."""
    return {
        "integrated_lufs": _num(r"^\s*I:\s+(-?[\d.]+|-inf)\s+LUFS", text),
        "lra": _num(r"^\s*LRA:\s+([\d.]+)\s+LU", text),
        "true_peak_dbtp": _num(r"^\s*Peak:\s+(-?[\d.]+|-inf)\s+dBFS", text),
    }


def _total(spans: list[tuple[float, float]]) -> float:
    return sum(max(0.0, e - s) for s, e in spans)


def _interior(spans: list[tuple[float, float]], duration: float) -> float:
    """Seconds of *spans* that fall away from the first/last EDGE_S (fades in/out are not defects)."""
    lo, hi = EDGE_S, duration - EDGE_S
    return sum(max(0.0, min(e, hi) - max(s, lo)) for s, e in spans) if hi > lo else 0.0


def _check(name: str, status: str, detail: str, value: Any = None, threshold: Any = None) -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "value": value, "threshold": threshold}


def evaluate(
    *, info: MediaInfo, video_seconds: float | None, audio_seconds: float | None,
    black: list[tuple[float, float]], silence: list[tuple[float, float]], freeze: list[tuple[float, float]],
    loudness: dict[str, float | None], expected_duration: float | None, expect_audio: bool,
    target_lufs: float, decodable: bool,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    if not decodable:
        checks.append(_check("decodable", "fail", "ffmpeg could not decode the file"))
        return _report(checks, info, None)
    checks.append(_check("decodable", "pass", "decoded end to end"))

    checks.append(_check("video_stream", "pass" if info.video else "fail",
                         f"{info.video.width}x{info.video.height} {info.video.codec} @ {info.video.fps:g} fps"
                         if info.video else "no video stream"))
    if info.audio:
        checks.append(_check("audio_stream", "pass", f"{info.audio.codec} {info.audio.sample_rate} Hz"))
    else:
        checks.append(_check("audio_stream", "fail" if expect_audio else "pass",
                             "no audio stream" if expect_audio else "no audio stream (none expected)"))

    duration = video_seconds or info.container_duration or 0.0
    if expected_duration:
        tol = max(0.25, 0.02 * expected_duration)
        ok = abs(duration - expected_duration) <= tol
        checks.append(_check("duration", "pass" if ok else "fail",
                             f"{duration:.2f}s (expected {expected_duration:.2f}s ± {tol:.2f})",
                             round(duration, 3), expected_duration))
    else:
        checks.append(_check("duration", "pass" if duration > 0 else "fail", f"{duration:.2f}s", round(duration, 3)))

    if video_seconds is not None and audio_seconds is not None:
        drift = abs(video_seconds - audio_seconds)
        checks.append(_check("av_sync", "pass" if drift <= SYNC_TOLERANCE_S else "fail",
                             f"audio/video length differ by {drift:.2f}s", round(drift, 3), SYNC_TOLERANCE_S))
    else:
        checks.append(_check("av_sync", "pass", "n/a (single stream)"))

    black_total, black_inside = _total(black), _interior(black, duration)
    if duration and (black_total >= 0.9 * duration or black_inside >= 0.25 * duration):
        checks.append(_check("black_frames", "fail", f"{black_total:.1f}s of black picture", round(black_total, 2)))
    elif black_inside >= 0.5:
        checks.append(_check("black_frames", "warn", f"{black_inside:.1f}s of black inside the film", round(black_inside, 2)))
    else:
        checks.append(_check("black_frames", "pass", "no unexpected black frames", round(black_inside, 2)))

    frozen = _total(freeze)
    checks.append(_check("frozen_video", "warn" if duration and frozen >= 0.6 * duration else "pass",
                         f"{frozen:.1f}s of unchanging picture", round(frozen, 2)))

    silent_total = _total(silence)
    if not expect_audio or not info.audio:
        checks.append(_check("audio_silence", "pass", "audio not expected" if not expect_audio else "n/a"))
    else:
        frac = silent_total / duration if duration else 1.0
        if frac >= 0.98:
            checks.append(_check("audio_silence", "fail", "the audio track is silent", round(frac, 3), 0.98))
        elif frac >= 0.6:
            checks.append(_check("audio_silence", "warn", f"audio is {frac:.0%} silent", round(frac, 3), 0.6))
        else:
            checks.append(_check("audio_silence", "pass", f"{frac:.0%} silent (pauses)", round(frac, 3)))

    lufs, peak = loudness.get("integrated_lufs"), loudness.get("true_peak_dbtp")
    if not expect_audio or not info.audio:
        checks.append(_check("loudness", "pass", "audio not expected"))
        checks.append(_check("true_peak", "pass", "audio not expected"))
    else:
        if lufs is None:
            checks.append(_check("loudness", "warn", "no measurable loudness"))
        else:
            off = abs(lufs - target_lufs)
            checks.append(_check("loudness", "pass" if off <= LOUDNESS_TOLERANCE_LU else "warn",
                                 f"{lufs:.1f} LUFS (target {target_lufs:g})", lufs, target_lufs))
        if peak is None:
            checks.append(_check("true_peak", "pass", "n/a"))
        elif peak > 0.0:
            checks.append(_check("true_peak", "fail", f"true peak {peak:.1f} dBTP: the audio clips", peak, 0.0))
        elif peak > -1.0:
            checks.append(_check("true_peak", "warn", f"true peak {peak:.1f} dBTP: little headroom", peak, -1.0))
        else:
            checks.append(_check("true_peak", "pass", f"true peak {peak:.1f} dBTP", peak, -1.0))

    return _report(checks, info, {"loudness": loudness, "silent_seconds": round(silent_total, 3),
                                  "black_seconds": round(black_total, 3)})


def _report(checks: list[dict[str, Any]], info: MediaInfo, extra: dict[str, Any] | None) -> dict[str, Any]:
    statuses = {c["status"] for c in checks}
    status = "fail" if "fail" in statuses else "warn" if "warn" in statuses else "pass"
    return {
        "status": status, "checks": checks,
        "summary": [f"{c['name']}: {c['detail']}" for c in checks if c["status"] != "pass"],
        "metrics": {"container_duration": info.container_duration,
                    "video": info.video.__dict__ if info.video else None,
                    "audio": info.audio.__dict__ if info.audio else None, **(extra or {})},
    }
