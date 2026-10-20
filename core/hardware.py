"""Hardware tiers (architecture §4).

Workers advertise a tier; providers declare the minimum tier per capability; the registry only offers a
provider to a worker that can run it. The probe is deliberately dumb and safe: no GPU, no ``nvidia-smi``,
or any error at all means T0 (CPU), never a crash — "degrade gracefully" is constraint C7.
"""

from __future__ import annotations

import shutil
import subprocess
from enum import IntEnum
from functools import lru_cache

from core.config import get_settings


class Tier(IntEnum):
    T0 = 0  # CPU only
    T1 = 1  # GPU 4-6 GB   (the dev laptop: RTX 3050)
    T2 = 2  # GPU 8-12 GB
    T3 = 3  # GPU 16 GB+

    @classmethod
    def parse(cls, value: str) -> Tier:
        try:
            return cls[value.strip().upper()]
        except KeyError as exc:
            raise ValueError(f"unknown tier '{value}' (expected T0..T3)") from exc


# Thresholds sit between the VRAM sizes real cards report (4096, 6144, 8192, 12288, 16384, 24576 MiB).
_T3_MB, _T2_MB, _T1_MB = 15000, 7000, 3500


def tier_for_vram(vram_mb: int | None) -> Tier:
    if not vram_mb:
        return Tier.T0
    if vram_mb >= _T3_MB:
        return Tier.T3
    if vram_mb >= _T2_MB:
        return Tier.T2
    if vram_mb >= _T1_MB:
        return Tier.T1
    return Tier.T0


def parse_nvidia_smi(output: str) -> int | None:
    """Largest GPU's memory in MiB from ``--query-gpu=memory.total --format=csv,noheader,nounits``."""
    sizes = [int(line.strip()) for line in output.splitlines() if line.strip().isdigit()]
    return max(sizes) if sizes else None


def detect_vram_mb() -> int | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(  # noqa: S603
            [exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_nvidia_smi(out)


@lru_cache(maxsize=1)
def worker_tier() -> Tier:
    """This worker's tier: ``WORKER_TIER`` if set to T0..T3, otherwise probed once and cached."""
    setting = get_settings().worker_tier.strip()
    if setting.lower() != "auto":
        return Tier.parse(setting)
    return tier_for_vram(detect_vram_mb())
