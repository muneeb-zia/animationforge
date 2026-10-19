"""FFmpeg discovery and helpers (bundled binary via imageio-ffmpeg, else PATH)."""

from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache

from core.errors import ProviderInvocationError


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise ProviderInvocationError(
            "FFmpeg not found. Install it or run: pip install imageio-ffmpeg"
        ) from exc


def ffmpeg_available() -> bool:
    try:
        ffmpeg_exe()
        return True
    except ProviderInvocationError:
        return False


def run_ffmpeg(args: list[str], timeout: float = 900) -> None:
    """Run ffmpeg synchronously; raise ProviderInvocationError with stderr on failure."""
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", *args]
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)  # noqa: S603
    if proc.returncode != 0:
        raise ProviderInvocationError(
            f"ffmpeg failed: {proc.stderr.decode('utf-8', 'replace')[-600:]}",
            details={"cmd": cmd[:6]},
        )


def probe_duration(path: str) -> float:
    """Return media duration in seconds by parsing ffmpeg's banner."""
    import re

    proc = subprocess.run(  # noqa: S603
        [ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, timeout=60
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr.decode("utf-8", "replace"))
    if not m:
        raise ProviderInvocationError(f"Cannot read duration of {path}")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
