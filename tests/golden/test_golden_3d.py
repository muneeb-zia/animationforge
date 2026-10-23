"""Golden 3D regression (Phase 2 acceptance): a 2-shot IR rendered by the pinned Blender must keep its look.

Pixels are compared through perceptual hashes (64-bit difference hashes of sampled frames), not bytes: a
different GPU driver may shift a few pixels, but a broken rig, a missing character, a wrong camera or a
changed lighting preset moves the hash by far more than the tolerance.

Regenerate intentionally (after a deliberate look change) with:  python tests/golden/test_golden_3d.py --update
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.blender import find_blender  # noqa: E402
from services.render.ffmpeg import ffmpeg_exe  # noqa: E402
from tests.fixtures.story3d import demo_storyboard, specs, tiny  # noqa: E402

pytestmark = pytest.mark.golden
GOLD = Path(__file__).parent / "golden_3d.json"
SAMPLES = (0.25, 0.75, 1.25)  # seconds into each shot
TOLERANCE = 10  # max differing bits out of 64 per frame
needs_blender = pytest.mark.skipif(not find_blender().supported, reason="Blender 5.2 not installed")


def dhash(img: Image.Image) -> int:
    g = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(g.tobytes())  # 8-bit grayscale: one byte per pixel
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def frame_at(video: Path, t: float, out: Path) -> Image.Image:
    subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video),
                    "-frames:v", "1", str(out)], check=True)
    return Image.open(out)


async def produce() -> dict[str, list[str]]:
    from forge_gateway.manifest import default_variables, load_manifests
    from forge_gateway.mcp_provider import ManifestProvider

    out: dict[str, list[str]] = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "projects" / "golden"
        work.mkdir(parents=True)
        manifests = {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(tmp)})}
        p = ManifestProvider(manifests["forge-blender"])
        try:
            for spec in specs(demo_storyboard())[:2]:
                video = work / f"{spec['id']}.mp4"
                await p.invoke("render.shot", {"shot3d": tiny(spec, 1.5), "out_path": str(video), "fps": 12,
                                               "resolution": [320, 180], "quality": "preview"})
                out[spec["id"]] = [f"{dhash(frame_at(video, t, work / 'f.png')):016x}" for t in SAMPLES]
        finally:
            await p.aclose()
    return out


@needs_blender
def test_two_shot_render_matches_golden_perceptual_hashes():
    assert GOLD.exists(), "run: python tests/golden/test_golden_3d.py --update"
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    live = asyncio.run(produce())
    assert live.keys() == gold.keys()
    for shot, hashes in gold.items():
        for t, g, h in zip(SAMPLES, hashes, live[shot], strict=True):
            distance = bin(int(g, 16) ^ int(h, 16)).count("1")
            assert distance <= TOLERANCE, f"shot {shot} at {t}s drifted by {distance}/64 bits"


if __name__ == "__main__" and "--update" in sys.argv:
    GOLD.write_text(json.dumps(asyncio.run(produce()), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("updated", GOLD)
