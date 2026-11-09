"""EBU R128 loudness normalisation with ffmpeg's ``loudnorm`` (architecture §6.8).

Web platforms normalise to about -14 LUFS, broadcast to -23. Two passes: the first measures the mix, the
second applies a *linear* gain computed from those measurements, which keeps dynamics intact (a single
dynamic pass can pump). Digital silence cannot be normalised (there is nothing to scale), so it is
detected and passed through unchanged with ``normalised: false`` instead of failing the whole render.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from forge_servers.common.errors import invalid
from forge_servers.common.ffmpeg import capture, run_ffmpeg

TARGETS = {"web": -14.0, "broadcast": -23.0}
TRUE_PEAK = -1.5
LRA = 11.0
OUTPUT_RATE = 44100  # loudnorm resamples internally to 192 kHz; pin the output rate back down


def resolve_target(target: str | float | int) -> float:
    if isinstance(target, str) and target in TARGETS:
        return TARGETS[target]
    if isinstance(target, (int, float)) and not isinstance(target, bool) and -40.0 <= float(target) <= -5.0:
        return float(target)
    raise invalid(f"loudness target must be 'web', 'broadcast' or a number between -40 and -5 LUFS, got {target!r}")


def parse_loudnorm(stderr: str) -> dict[str, float] | None:
    """The JSON block ``print_format=json`` prints; ``None`` when absent or when the input was silent."""
    blocks = re.findall(r"\{[^{}]*\}", stderr, re.S)
    if not blocks:
        return None
    try:
        raw = json.loads(blocks[-1])
        out = {k: float(v) for k, v in raw.items() if k != "normalization_type"}
    except (ValueError, TypeError):
        return None
    if any(v in (float("inf"), float("-inf")) for v in out.values()):
        return None
    return out


def first_pass_filter(target: float) -> str:
    return f"loudnorm=I={target}:TP={TRUE_PEAK}:LRA={LRA}:print_format=json"


def second_pass_filter(target: float, m: dict[str, float]) -> str:
    return (f"loudnorm=I={target}:TP={TRUE_PEAK}:LRA={LRA}:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
            f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}"
            ":linear=true:print_format=summary")


def measure(path: Path) -> dict[str, float | None]:
    """Integrated loudness / true peak of a file (ebur128), for verification and reporting."""
    from forge_servers.assembly.qc import parse_loudness

    _, err = capture(["-nostats", "-i", str(path), "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"])
    return parse_loudness(err)


def normalise(src: Path, dst: Path, target: float, channels: int = 1) -> dict[str, Any]:
    """Normalise *src* to *target* LUFS into *dst* (mono, or stereo for Shorts). Returns what was measured and
    whether gain was applied."""
    _, err = capture(["-nostats", "-i", str(src), "-af", first_pass_filter(target), "-f", "null", "-"])
    m = parse_loudnorm(err)
    if m is None:  # silent (or unmeasurable): copy through untouched
        run_ffmpeg(["-i", str(src), "-ar", str(OUTPUT_RATE), "-ac", str(channels), "-sample_fmt", "s16", str(dst)])
        return {"normalised": False, "reason": "input is silent or unmeasurable", "input_lufs": None}
    run_ffmpeg(["-i", str(src), "-af", second_pass_filter(target, m), "-ar", str(OUTPUT_RATE), "-ac", str(channels),
                "-sample_fmt", "s16", str(dst)])
    return {"normalised": True, "input_lufs": m["input_i"], "input_true_peak": m["input_tp"], "target_lufs": target}


CEILING = 0.74  # about -2.6 dB: leaves room for the AAC encoder's overshoot, so a film never clips on a phone speaker


def limit(path: Path, ffmpeg: str) -> None:
    """A brick-wall limiter over a finished mix, in place: the loudness target says how loud on average, not how high
    the peaks are, and a pile-up of sound effects at one moment reached full scale."""
    import subprocess
    import time

    tmp = path.with_name(path.stem + ".limited.wav")
    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(path), "-af",
                    f"alimiter=limit={CEILING}:attack=1:release=80:level=false", "-ar", str(OUTPUT_RATE), str(tmp)], check=True)
    for wait in (0.5, 1.0, 2.0, 4.0, 8.0):  # a synced folder (OneDrive) holds a new file open for a moment
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(wait)
    tmp.replace(path)
