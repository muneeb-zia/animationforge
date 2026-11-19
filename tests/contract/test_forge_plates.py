"""forge-plates through the real gateway: a real MCP server subprocess, real OpenCV and ffmpeg, a depth map painted by the test."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from core.errors import ProviderInvocationError, SandboxViolationError
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider

pytestmark = pytest.mark.contract


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "data" / "projects" / "p1"
    d.mkdir(parents=True)
    rng = np.random.default_rng(1)
    picture = np.repeat(rng.uniform(0, 255, (256, 144, 1)).astype(np.uint8), 3, axis=2)  # detail, but no colour speckle
    Image.fromarray(picture).save(d / "door.png")
    ramp = np.tile(np.linspace(0, 255, 256).astype(np.uint8)[:, None], (1, 144))
    Image.fromarray(ramp).save(d / "door_depth.png")
    return d


@pytest.fixture
async def plates(tmp_path):
    p = ManifestProvider({m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp_path / "data")})}["forge-plates"])
    yield p
    await p.aclose()


async def test_a_plate_is_filmed_at_the_asked_size_and_length(plates, work):
    out = await plates.invoke("plate.render", {"image": str(work / "door.png"), "out_path": str(work / "s.mp4"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256,
                                               "doc": {"zoom": [1.05, 1.2], "parallax": 0.04, "fx": [{"kind": "rain", "amount": 0.2}]}})
    assert (work / "s.mp4").stat().st_size > 500 and out["duration"] == 0.5


async def test_a_camera_move_changes_the_frame(plates, work):
    args = {"image": str(work / "door.png"), "seconds": 1.0, "fps": 12, "width": 144, "height": 256, "doc": {"zoom": [1.05, 1.4]}}
    await plates.invoke("plate.still", {**args, "out_path": str(work / "a.png"), "at": 0.0})
    await plates.invoke("plate.still", {**args, "out_path": str(work / "b.png"), "at": 1.0})
    a, b = np.asarray(Image.open(work / "a.png"), float), np.asarray(Image.open(work / "b.png"), float)
    assert a.shape == (256, 144, 3) and np.abs(a - b).mean() > 5


async def test_an_unknown_setting_is_refused_by_name(plates, work):
    with pytest.raises(ProviderInvocationError, match="wobble"):
        await plates.invoke("plate.still", {"image": str(work / "door.png"), "out_path": str(work / "c.png"), "seconds": 1.0, "width": 144, "height": 256, "doc": {"wobble": 1}})


async def test_paths_stay_inside_the_sandbox(plates, work, tmp_path):
    with pytest.raises(SandboxViolationError):
        await plates.invoke("plate.still", {"image": str(work / "door.png"), "out_path": str(tmp_path / "outside.png"), "seconds": 1.0, "width": 144, "height": 256})


async def test_extremes_are_measured_and_the_sheet_names_each_plate(plates, work):
    Image.new("RGB", (144, 256), (1, 1, 1)).save(work / "night.png")
    Image.new("L", (144, 256), 128).save(work / "night_depth.png")
    out = await plates.invoke("plate.check", {"images": [str(work / "door.png"), str(work / "night.png")]})
    rows = {r["name"]: r for r in out["plates"]}
    assert rows["door"]["notes"] == [] and "nearly black" in rows["night"]["notes"] and any("flat depth" in n for n in rows["night"]["notes"]) and out["flagged"] == ["night"]
    Image.fromarray(np.random.default_rng(2).uniform(0, 255, (256, 144, 3)).astype(np.uint8)).save(work / "glitter.png")
    broken = await plates.invoke("plate.check", {"images": [str(work / "glitter.png")]})
    assert any("glitter" in n for n in broken["plates"][0]["notes"])
    await plates.invoke("plate.sheet", {"images": [str(work / "door.png"), str(work / "night.png")], "out_path": str(work / "sheet.jpg"), "cols": 2, "width": 100})
    assert Image.open(work / "sheet.jpg").size[0] == 200


async def test_weather_is_laid_over_any_clip_and_nothing_else_is_taken(plates, work):
    import cv2

    Image.new("RGB", (144, 256), (60, 60, 60)).save(work / "grey.png")
    Image.new("L", (144, 256), 128).save(work / "grey_depth.png")
    await plates.invoke("plate.render", {"image": str(work / "grey.png"), "out_path": str(work / "dry.mp4"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256, "doc": {"zoom": [1.0, 1.01]}})
    out = await plates.invoke("plate.weather", {"clip": str(work / "dry.mp4"), "out_path": str(work / "wet.mp4"), "fps": 12, "doc": {"fx": [{"kind": "rain", "amount": 1.0, "gain": 0.6}]}})
    assert out["frames"] == 6

    def frames(name: str) -> list:
        cap = cv2.VideoCapture(str(work / name))
        got = [cap.read()[1] for _ in range(6)]
        cap.release()
        return got

    dry, wet = frames("dry.mp4"), frames("wet.mp4")
    assert wet[3].shape == dry[3].shape and float(np.abs(wet[3].astype(float) - dry[3].astype(float)).max()) > 40  # streaks of rain
    with pytest.raises(ProviderInvocationError, match="zoom"):
        await plates.invoke("plate.weather", {"clip": str(work / "dry.mp4"), "out_path": str(work / "no.mp4"), "doc": {"zoom": [1.0, 1.1]}})


async def test_a_take_that_left_its_picture_is_refused_and_a_faithful_one_passes(plates, work):
    blocks = np.zeros((256, 144, 3), np.uint8)
    for y in range(0, 256, 32):
        for x in range(0, 144, 24):
            blocks[y:y + 32, x:x + 24] = 40 + (x * 3 + y * 5) % 170
    Image.fromarray(blocks).save(work / "scene.png")
    Image.new("L", (144, 256), 128).save(work / "scene_depth.png")
    Image.new("RGB", (144, 256), (230, 20, 20)).save(work / "red.png")
    Image.new("L", (144, 256), 128).save(work / "red_depth.png")
    for name in ("scene", "red"):
        await plates.invoke("plate.render", {"image": str(work / f"{name}.png"), "out_path": str(work / f"{name}.mp4"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256, "doc": {"zoom": [1.0, 1.01]}})
    good = await plates.invoke("plate.check_take", {"clip": str(work / "scene.mp4"), "image": str(work / "scene.png")})
    assert good["notes"] == [] and good["badness"] < 1.0 and good["frames"] >= 3
    bad = await plates.invoke("plate.check_take", {"clip": str(work / "red.mp4"), "image": str(work / "scene.png")})
    assert any("blew up" in n for n in bad["notes"]) and any("melted" in n for n in bad["notes"]) and bad["badness"] > 1.0


async def test_an_orb_that_floats_in_is_refused_but_surf_is_not(plates, work):
    """Roanoke's rowing boat passed every whole-picture check with two pale blue orbs over the trees."""
    import cv2

    rng = np.random.default_rng(3)
    trees = np.clip(rng.normal(0, 9, (256, 144, 3)) + (40, 70, 35), 0, 255).astype(np.uint8)  # dark green, RGB
    Image.fromarray(trees).save(work / "trees.png")
    orb = trees.copy()
    cv2.ellipse(orb, (50, 80), (16, 24), 0, 0, 360, (150, 205, 240), -1)
    foam = trees.copy()
    patch = rng.random((50, 60)) > 0.55
    foam[90:140, 40:100][patch] = (235, 235, 230)
    for name, img in (("orb", orb), ("foam", foam)):
        Image.fromarray(img).save(work / f"{name}.png")
        Image.new("L", (144, 256), 128).save(work / f"{name}_depth.png")
        await plates.invoke("plate.render", {"image": str(work / f"{name}.png"), "out_path": str(work / f"{name}.mp4"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256, "doc": {"zoom": [1.0, 1.01]}})
    seen = await plates.invoke("plate.check_take", {"clip": str(work / "orb.mp4"), "image": str(work / "trees.png")})
    assert any("smooth new shape" in n for n in seen["notes"]) and seen["badness"] > 1.0
    surf = await plates.invoke("plate.check_take", {"clip": str(work / "foam.mp4"), "image": str(work / "trees.png")})
    assert not any("smooth new shape" in n for n in surf["notes"])


async def test_a_generated_clip_is_brought_back_to_the_plates_colour_and_cut_exactly(plates, work):
    import cv2

    Image.new("RGB", (144, 256), (230, 230, 230)).save(work / "bright.png")
    Image.new("L", (144, 256), 128).save(work / "bright_depth.png")
    Image.new("RGB", (144, 256), (60, 60, 60)).save(work / "dark.png")
    await plates.invoke("plate.render", {"image": str(work / "bright.png"), "out_path": str(work / "clip.mp4"), "seconds": 1.0, "fps": 12, "width": 144, "height": 256, "doc": {"zoom": [1.0, 1.02]}})
    out = await plates.invoke("plate.finish_clip", {"clip": str(work / "clip.mp4"), "image": str(work / "dark.png"), "out_path": str(work / "done.mp4"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256})
    assert out["frames"] == 6
    cap = cv2.VideoCapture(str(work / "done.mp4"))
    frames = []
    while (grabbed := cap.read())[0]:
        frames.append(grabbed[1])
    cap.release()
    assert len(frames) == 6 and frames[0].shape[:2] == (256, 144) and 40 < float(np.mean(frames[3])) < 90
    wet = {"clip": str(work / "clip.mp4"), "image": str(work / "dark.png"), "seconds": 0.5, "fps": 12, "width": 144, "height": 256}
    await plates.invoke("plate.finish_clip", {**wet, "out_path": str(work / "wet.mp4"), "doc": {"fx": [{"kind": "rain", "amount": 1.0, "gain": 0.5}], "flash": [0.1]}})
    cap = cv2.VideoCapture(str(work / "wet.mp4"))
    rained = [cap.read()[1] for _ in range(6)]
    cap.release()
    assert float(np.mean(rained[2])) > float(np.mean(frames[2])) + 3  # the lightning lit it
    with pytest.raises(ProviderInvocationError, match="zoom"):
        await plates.invoke("plate.finish_clip", {**wet, "out_path": str(work / "no.mp4"), "doc": {"zoom": [1.0, 1.2]}})
