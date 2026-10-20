"""FFmpeg helpers for analysis runs (the MVP wrapper only supports 'run and fail on error')."""

from __future__ import annotations

import re
import subprocess

from services.render.ffmpeg import ffmpeg_exe, run_ffmpeg

__all__ = ["capture", "ffmpeg_exe", "last_time", "run_ffmpeg"]

_TIME = re.compile(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)")


def capture(args: list[str], timeout: float = 600) -> tuple[int, str]:
    """Run ffmpeg and return ``(returncode, stderr)`` — analysis filters print their findings to stderr."""
    proc = subprocess.run(  # noqa: S603
        [ffmpeg_exe(), "-hide_banner", "-y", *args], capture_output=True, timeout=timeout)
    return proc.returncode, proc.stderr.decode("utf-8", "replace")


def last_time(stderr: str) -> float | None:
    """Seconds from the final ``time=HH:MM:SS.xx`` progress stamp (= how much media was processed)."""
    stamps = _TIME.findall(stderr)
    if not stamps:
        return None
    h, m, s = stamps[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)
