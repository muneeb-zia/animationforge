"""Phase 5 acceptance on the real engines (skips itself without Blender 5.2 + Godot 4.7).

* a previs animatic of the repo's 66 s, 12-shot demo film renders in under 2 minutes on this T1 laptop, end to end
  (motion planning, Blender set layouts, compile, Godot, encode);
* a deliberately placed prop in a character's path is caught by the collision report and is visibly flagged in the
  rendered animatic;
* the layout job returns the real set dressing, including director-placed obstacles at their exact spots;
* every set template keeps the acting area clear, as ``environments.py`` promises.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from core.blender import find_blender
from core.godot import find_godot
from forge_gateway.manifest import default_variables, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from services.motion.library import get_library
from services.motion.planner import plan_shot
from services.previs import compile as pc
from services.previs.collisions import BODY_HEIGHT
from services.render.ffmpeg import ffmpeg_exe, probe_duration
from tests.fixtures.story3d import demo_storyboard, specs, timeline

pytestmark = pytest.mark.integration
needs_both = pytest.mark.skipif(not find_blender().supported or not find_godot().supported,
                                reason="needs Blender 5.2 and Godot 4.7 (python scripts/fetch_models.py)")
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")
TEMPLATES = ["cafe", "office", "home", "kitchen", "street", "city", "park", "space", "lab", "generic"]
ACTING_AREA = (-2.3, 2.3, -1.5, 1.0)  # x0, x1, y0, y1 (environments.py)


def providers(tmp_path):
    variables = {**default_variables(), "DATA_DIR": str(tmp_path / "data")}
    ms = {m.name: m for m in load_manifests(variables=variables)}
    return ManifestProvider(ms["forge-blender"]), ManifestProvider(ms["forge-previs"])


async def layouts_for(blender, shot_specs):
    cache: dict[str, list] = {}
    out = []
    for s in shot_specs:
        key = json.dumps(s["environment"], sort_keys=True)
        if key not in cache:
            cache[key] = (await blender.invoke("scene.layout", {"scene": s["environment"]}))["objects"]
        out.append(cache[key])
    return out


@needs_blender
async def test_the_layout_job_returns_the_real_set_and_director_placed_obstacles_at_their_exact_spots(tmp_path):
    blender, _ = providers(tmp_path)
    try:
        env = {"id": "e", "template": "cafe", "time_of_day": "day", "props": ["plant"], "accent": "#FFD166",
               "obstacles": [{"name": "crate", "loc": [2.6, 0.2, 0.0], "size": [0.8, 0.6, 1.0]}]}
        out = await blender.invoke("scene.layout", {"scene": env})
    finally:
        await blender.aclose()
    names = {o["name"] for o in out["objects"]}
    assert {"counter", "table", "chair", "plant", "crate"} <= names
    crate = next(o for o in out["objects"] if o["name"] == "crate")
    assert crate["min"] == pytest.approx([2.2, -0.1, 0.0], abs=0.01) and crate["max"] == pytest.approx([3.0, 0.5, 1.0], abs=0.01)
    assert all(o["min"][i] <= o["max"][i] for o in out["objects"] for i in range(3))


@needs_blender
@pytest.mark.parametrize("template", TEMPLATES)
async def test_no_set_puts_anything_in_the_acting_area(template, tmp_path):
    """The Phase-2 promise: 'nothing is placed in x in [-2.3, 2.3], y in [-1.5, 1.0]' — now measured, with every
    feature-prop slot filled."""
    blender, _ = providers(tmp_path)
    props = ["plant", "table", "chair", "lamp", "desk", "sofa", "tree", "bench"]
    try:
        out = await blender.invoke("scene.layout", {"scene": {"id": "t", "template": template, "time_of_day": "day",
                                                              "props": props, "accent": "#FFD166"}})
    finally:
        await blender.aclose()
    x0, x1, y0, y1 = ACTING_AREA
    intruders = [o["name"] for o in out["objects"]
                 if o["max"][2] > 0.15 and o["min"][2] < BODY_HEIGHT
                 and o["min"][0] < x1 and o["max"][0] > x0 and o["min"][1] < y1 and o["max"][1] > y0]
    assert not intruders, f"{template}: {intruders} stand in the acting area"


def frame_at(video: Path, t: float, out: Path):
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", str(out)],
                   check=True)
    from PIL import Image

    return Image.open(out).convert("RGB")


@needs_both
async def test_a_deliberately_overlapping_prop_is_caught_and_flagged_in_the_rendered_animatic(tmp_path):
    work = tmp_path / "data" / "projects" / "p1"
    work.mkdir(parents=True)
    shot = specs(demo_storyboard())[0]
    shot["duration_s"] = 5.0
    shot["camera"]["keys"] = shot["camera"]["keys"][:1]
    walker = shot["actors"][0]
    walker.update(action="walk_in", mark=[0.0, 0.0, 0.0], facing="camera", gaze="camera")
    shot["actors"][1]["mark"] = [-1.5, 0.0, 0.0]
    # a crate on her way in: a library walk-in arrives on a diagonal, from about (1.9, 1.0) to her mark, and
    # this one stands right on that line
    shot["environment"]["obstacles"] = [{"name": "crate", "loc": [1.0, 0.6, 0.0], "size": [0.8, 0.8, 1.0]}]
    planned, _ = plan_shot(shot, get_library())
    blender, previs = providers(tmp_path)
    try:
        (layout,) = await layouts_for(blender, [planned])
        c = pc.compile_previs([pc.ShotInput(planned, 0.0, layout)], fps=12, size=(640, 360))
        hits = [o for o in c.overlaps if o.kind == "character-prop"]
        assert [(o.a, o.b) for o in hits] == [(walker["character"], "crate")] and hits[0].depth > 0.2
        (work / "previs.json").write_text(json.dumps(c.document))
        (work / "tracks.bin").write_bytes(c.tracks)
        await previs.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                              "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
    finally:
        await blender.aclose()
        await previs.aclose()
    t = (hits[0].t0 + hits[0].t1) / 2
    img = frame_at(work / "p.mp4", t, tmp_path / "hit.png")
    red = sum(1 for r, g, b in img.getdata() if r > 200 and g < 110 and b < 110)
    assert red > 60, f"no red warning visible at t={t:.2f}"
    img.save(tmp_path / "overlap_frame.png")


@needs_both
async def test_the_demo_film_previs_renders_in_under_two_minutes(tmp_path):
    """Architecture §15 Phase 5 acceptance: 'previs animatic for a 60 s film renders in < 2 min on T1'."""
    work = tmp_path / "data" / "projects" / "p1"
    work.mkdir(parents=True)
    sb = demo_storyboard()
    tl = timeline(sb)
    all_specs = specs(sb)
    assert tl["duration"] >= 60 and len(all_specs) == 12
    t0 = time.perf_counter()
    lib = get_library()
    planned = [plan_shot(s, lib)[0] for s in all_specs]
    blender, previs = providers(tmp_path)
    try:
        layouts = await layouts_for(blender, planned)
        t_layout = time.perf_counter() - t0
        c = pc.compile_previs([pc.ShotInput(s, float(sh["start"]), lay) for s, sh, lay in
                               zip(planned, tl["shots"], layouts, strict=True)], fps=12, size=(854, 480))
        t_compile = time.perf_counter() - t0 - t_layout
        (work / "previs.json").write_text(json.dumps(c.document))
        (work / "tracks.bin").write_bytes(c.tracks)
        out = await previs.invoke("previs.render", {"previs_path": str(work / "previs.json"),
                                                   "tracks_path": str(work / "tracks.bin"), "out_path": str(work / "p.mp4")})
    finally:
        await blender.aclose()
        await previs.aclose()
    total = time.perf_counter() - t0
    print(f"\n{c.document['duration']} s film, {c.document['frames']} frames: layouts {t_layout:.1f} s, compile "
          f"{t_compile:.1f} s, Godot {out['metrics']['render_seconds']} s ({out['metrics']['frames_per_second']} "
          f"frames/s), total {total:.1f} s; overlaps {len(c.overlaps)}: {[o.as_dict()['text'] for o in c.overlaps][:5]}")
    assert total < 120, f"previs took {total:.0f} s"
    assert abs(probe_duration(str(work / "p.mp4")) - c.document["duration"]) < 0.2


ENTRY_PROPS = ["plant", "table", "chair", "lamp", "desk", "sofa", "tree", "bench", "bowl", "cake", "box", "sign"]


@needs_blender
@pytest.mark.parametrize("template", TEMPLATES)
async def test_a_character_can_walk_in_from_either_side_without_touching_the_set(template, tmp_path):
    """Every story's first appearance is now a walk-in, so the entrance path (not just the acting area) has to be clear:
    the cafe's side table once sat exactly on the right-hand diagonal. Real Blender layout, real library motion, every
    feature-prop slot filled, entrances from the left, the centre and the right, walking and running."""
    lib = get_library()
    blender, _ = providers(tmp_path)
    try:
        failures = []
        for mark in (-1.5, 0.0, 1.5):
            for action in ("walk_in", "run_in"):
                shot = specs(demo_storyboard())[0]
                shot["duration_s"] = 5.0
                shot["camera"]["keys"] = shot["camera"]["keys"][:1]
                shot["environment"] = {**shot["environment"], "template": template, "props": ENTRY_PROPS}
                walker, other = shot["actors"][0], shot["actors"][1]
                walker.update(action=action, mark=[mark, 0.0, 0.0], procedural="walk_in")
                other["mark"] = [-mark if mark else 1.5, 0.0, 0.0]
                planned, _ = plan_shot(shot, lib)
                (layout,) = await layouts_for(blender, [planned])
                c = pc.compile_previs([pc.ShotInput(planned, 0.0, layout)], fps=12, size=(320, 180))
                failures += [f"{action} to x={mark}: {o.a} through {o.b} ({o.depth:.2f} m)"
                             for o in c.overlaps if o.kind == "character-prop" and o.a == walker["character"]]
    finally:
        await blender.aclose()
    assert not failures, f"{template}: {sorted(set(failures))}"


@needs_blender
@pytest.mark.parametrize(("template", "props", "shown"), [
    ("cafe", ["menu", "plant"], ["menu", "plant"]), ("office", ["plant", "laptop"], ["plant", "laptop"]),
    ("home", ["sofa", "lamp", "book"], ["sofa", "lamp", "book"]), ("kitchen", ["soup pot", "bowl"], ["soup pot", "bowl"]),
])
async def test_what_a_set_already_has_is_not_reported_as_missing(template, props, shown, tmp_path):
    blender, _ = providers(tmp_path)
    try:
        out = await blender.invoke("scene.layout", {"scene": {"id": "t", "template": template, "time_of_day": "day",
                                                              "props": props, "accent": "#FFD166"}})
    finally:
        await blender.aclose()
    assert out["props_unmapped"] == [], f"{template}: {out['props_unmapped']} reported as not shown"
