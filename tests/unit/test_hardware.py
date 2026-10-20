"""Hardware tiers (architecture §4): VRAM -> tier, overrides, graceful degradation when no GPU."""

from __future__ import annotations

import pytest

from core import hardware
from core.hardware import Tier

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("vram_mb,tier", [
    (None, Tier.T0),      # no GPU / nvidia-smi missing -> CPU tier, never a crash
    (0, Tier.T0),
    (2048, Tier.T0),
    (4096, Tier.T1),      # the dev laptop (RTX 3050 4 GB)
    (6144, Tier.T1),
    (8192, Tier.T2),
    (12288, Tier.T2),
    (16384, Tier.T3),
    (24576, Tier.T3),
])
def test_tier_for_vram(vram_mb, tier):
    assert hardware.tier_for_vram(vram_mb) is tier


def test_tiers_order_and_parse():
    assert Tier.T0 < Tier.T1 < Tier.T2 < Tier.T3
    assert Tier.parse("T2") is Tier.T2 and Tier.parse("t1") is Tier.T1
    with pytest.raises(ValueError):
        Tier.parse("T9")


def test_parse_nvidia_smi_output_takes_the_largest_gpu():
    assert hardware.parse_nvidia_smi("4096\n") == 4096
    assert hardware.parse_nvidia_smi("8192\n24576\n") == 24576
    assert hardware.parse_nvidia_smi("") is None
    assert hardware.parse_nvidia_smi("No devices were found") is None


def test_worker_tier_override_wins_over_probe(monkeypatch):
    from core import config

    monkeypatch.setenv("WORKER_TIER", "T3")
    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()
    assert hardware.worker_tier() is Tier.T3
    monkeypatch.setenv("WORKER_TIER", "auto")
    monkeypatch.setattr(hardware, "detect_vram_mb", lambda: 4096)
    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()
    assert hardware.worker_tier() is Tier.T1
    monkeypatch.undo()
    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()


def test_missing_nvidia_smi_means_t0(monkeypatch):
    monkeypatch.setattr(hardware.shutil, "which", lambda _: None)
    assert hardware.detect_vram_mb() is None
