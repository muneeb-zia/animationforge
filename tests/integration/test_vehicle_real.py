"""Vehicle shots on the real Blender (skips itself without Blender 5.2): the forge-blender tool renders an MP4 of the
planned length, with the car on screen, smoke and cuts, in the time budget."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from core.blender import find_blender
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from services.render.ffmpeg import ffmpeg_exe, probe_duration

pytestmark = pytest.mark.integration
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")


def provider(tmp_path):
    variables = {**default_variables(), "DATA_DIR": str(tmp_path / "data")}
    ms = {m.name: m for m in load_manifests(variables=variables)}
    return ManifestProvider(ms["forge-blender"])


def frame(video: Path, t: float, out: Path):
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", str(out)],
                   check=True)
    from PIL import Image

    return Image.open(out).convert("RGB")


@needs_blender
async def test_a_drift_renders_to_an_mp4_of_the_planned_length_with_the_car_smoke_and_cuts(tmp_path):
    work = tmp_path / "data" / "projects" / "p1"
    work.mkdir(parents=True)
    out = work / "drift.mp4"
    blender = provider(tmp_path)
    t0 = time.perf_counter()
    try:
        res = await blender.invoke("vehicle.shot", {
            "vehicle": {"duration_s": 3.0, "seed": 3, "body": "hatchback", "color": "#F4F4F0", "stripe": "#16161A",
                        "time_of_day": "evening", "corners": 1},
            "out_path": str(out), "quality": "preview", "fps": 12, "resolution": [640, 360]})
    finally:
        await blender.aclose()
    elapsed = time.perf_counter() - t0
    m = res["metrics"]
    print(f"\nvehicle preview: {res['frames']} frames, {m['seconds_per_frame']} s/frame, {elapsed:.1f} s total, "
          f"{m['puffs']} smoke puffs, {m['skid_marks']} skid marks, cameras {m['cameras']}")
    assert res["frames"] == 36 and abs(probe_duration(str(out)) - 3.0) < 0.2
    assert m["puffs"] > 0 and len(m["cameras"]) >= 2
    assert m["corners"] == 1
    # every cut shows a real picture (not black, not flat) and the white car is on screen: the cut angles change with
    # the shot's plan, so the test looks at several moments instead of assuming where the sky is
    lum = lambda p: 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2]  # noqa: E731
    for t in (0.4, 1.0, 1.6, 2.4):
        img = frame(out, t, tmp_path / f"f{t}.png")
        values = [lum(p) for p in img.getdata()][::17]
        mean = sum(values) / len(values)
        spread = (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5
        assert 15 < mean < 245 and spread > 20, f"t={t}: mean {mean:.0f}, spread {spread:.0f}: a blank or flat frame"
    img = frame(out, 1.0, tmp_path / "car.png")
    assert sum(1 for p in list(img.getdata())[::9] if lum(p) > 200) > 20, "no white car on screen at t=1.0"


@needs_blender
@pytest.mark.parametrize("location", ["city", "desert", "snow", "coast"])
async def test_every_location_builds_quickly_and_renders_a_real_picture(tmp_path, location):
    """Each location dresses the same planned road; a build must stay fast (a few hundred plants in one mesh once took
    25 minutes) and the frame must show a picture, not a blank."""
    from forge_servers.blender.runner import run_job

    still = tmp_path / f"{location}.png"
    res = await run_job({"kind": "vehicle", "vehicle": {"duration_s": 4.0, "seed": 5, "location": location,
                                                        "time_of_day": "evening", "body": "coupe", "color": "#C62828"},
                         "fps": 24, "resolution": [480, 270], "quality": "preview", "hdri": None,
                         "still_path": str(still), "t": 0.8})
    print(f"\n{location}: build {res['build_seconds']} s, render {res['render_seconds']} s, {res['vehicle']}")
    assert res["vehicle"]["location"] == location
    assert res["build_seconds"] < 30
    from PIL import Image

    img = Image.open(still).convert("L")
    values = list(img.getdata())[::7]
    mean = sum(values) / len(values)
    spread = (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5
    assert 10 < mean < 245 and spread > 15
