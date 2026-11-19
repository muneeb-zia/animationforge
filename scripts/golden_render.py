"""The nightly golden render: real frames from the real renderers, compared with references (needs the GPU machine).

    python scripts/golden_render.py --record     render the references to data/golden/stills, manifest to tests/golden
    python scripts/golden_render.py              render again and compare (exit 1 on a regression)

The CPU gates check the motion that goes into Blender; this checks what comes out of it: skinning, materials, faces,
the floor, a plate's camera move. Each case is a frame this month's fixes are about: Mimi's walk-in with her feet on
the floor (E8), her red-block pick-up (E8), Biscuit's fetch (E9), Mimi standing in E7's shot 10 (where the reach bug
folded her in half), and a painted plate's slow push (the Shorts).

A frame passes when its structural similarity (SSIM, grey, 270 px wide) to the reference stays over the case's mark.
The marks come from rendering the references twice: EEVEE's sampling moves SSIM by a little; a broken rig moves it a lot.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("FORGE_SKELETON", "toon")

STORE = ROOT / "data" / "golden" / "stills"
MANIFEST = ROOT / "tests" / "golden" / "stills.json"
EPISODES = ROOT / "config" / "series" / "episodes"
CASES = [  # (name, episode, shot number, second)
    ("e08_walk_in", "e08_tidy_up_time", 1, 0.9),
    ("e08_red_block", "e08_tidy_up_time", 3, 1.6),
    ("e09_fetch", "e09_fetch", 4, 1.7),
    ("e07_mimi_upright", "e07_oops_biscuit", 10, 3.0),
]
PLATE = ROOT / "data" / "golden" / "takes" / "island_38f60e78ae66.png"
WIDTH = 360
MARGIN = 0.02  # below the lowest SSIM two renders of the same frame gave


def read(path: Path) -> np.ndarray:
    image = cv2.imread(str(path))
    if image is None:
        raise SystemExit(f"cannot read {path}")
    return image


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    """Mean structural similarity of two images, in grey at 270 px wide (Wang et al. 2004, 7 px Gaussian windows)."""
    def grey(img: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float64)
        return cv2.resize(g, (270, int(270 * g.shape[0] / g.shape[1])), interpolation=cv2.INTER_AREA)

    x, y = grey(a), grey(b)
    if x.shape != y.shape:
        y = cv2.resize(y, (x.shape[1], x.shape[0]), interpolation=cv2.INTER_AREA)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda m: cv2.GaussianBlur(m, (7, 7), 1.5)  # noqa: E731
    mx, my = blur(x), blur(y)
    sx, sy, sxy = blur(x * x) - mx * mx, blur(y * y) - my * my, blur(x * y) - mx * my
    return float((((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sx + sy + c2))).mean())


def render_cartoons(out: Path) -> dict[str, Path]:
    import rehearse

    done: dict[str, Path] = {}
    for episode in sorted({c[1] for c in CASES}):
        specs, _ = rehearse.specs_of(EPISODES / f"{episode}.json")
        mine = [c for c in CASES if c[1] == episode]
        for _, _, shot, _ in mine:
            specs[shot - 1] = rehearse.plan_motion(specs[shot - 1])
        wanted = ";".join(f"{shot}:{t}" for _, _, shot, t in mine)
        folder = out / episode
        rehearse.stills(specs, wanted, folder, WIDTH, "final")
        for name, _, shot, t in mine:
            done[name] = folder / f"s{shot:02d}_{t:05.2f}.png"
    return done


async def render_plate(out: Path) -> Path:
    from scripts.make_faceless import Mcp

    work = ROOT / "data" / "projects" / "golden-render"  # the forge tools may only touch data/projects
    work.mkdir(parents=True, exist_ok=True)
    plate, clip = work / PLATE.name, work / "plate_push.mp4"
    plate.write_bytes(PLATE.read_bytes())
    async with Mcp(["forge-plates"]) as mcp:
        await mcp.call("forge-plates", "depth_maps", images=[str(plate)])
        await mcp.call("forge-plates", "render_plate", image=str(plate), out_path=str(clip), seconds=2.0,
                       doc={"kind": "plate", "image": plate.stem, "zoom": [1.04, 1.12], "parallax": 0.025}, fps=24, width=540, height=960)
    cap = cv2.VideoCapture(str(clip))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 24)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise SystemExit("the plate render made no frame 24")
    path = out / "plate_push.png"
    cv2.imwrite(str(path), frame)
    return path


def render_all(out: Path) -> dict[str, Path]:
    frames = render_cartoons(out)
    if PLATE.is_file():
        frames["plate_push"] = asyncio.run(render_plate(out))
    return frames


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--record", action="store_true", help="render the references (twice, to set each pass mark)")
    a = ap.parse_args()
    if a.record:
        STORE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            first, second = render_all(Path(t1)), render_all(Path(t2))
            rows = []
            for name, path in first.items():
                ref = STORE / f"{name}.png"
                ref.write_bytes(path.read_bytes())
                same = ssim(read(path), read(second[name]))
                rows.append({"name": name, "file": ref.name, "sha256": hashlib.sha256(ref.read_bytes()).hexdigest(),
                             "repeat_ssim": round(same, 4), "pass_mark": round(min(0.99, same) - MARGIN, 4)})
                print(f"recorded {name}: two renders agree to SSIM {same:.4f}")
        MANIFEST.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
        return
    rows = json.loads(MANIFEST.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        frames = render_all(Path(tmp))
        failed = []
        for row in rows:
            ref = STORE / row["file"]
            if not ref.is_file() or row["name"] not in frames:
                print(f"SKIP {row['name']}: reference or render missing")
                continue
            score = ssim(read(ref), read(frames[row["name"]]))
            ok = score >= row["pass_mark"]
            failed += [] if ok else [row["name"]]
            print(f"{'PASS' if ok else 'FAIL'} {row['name']}: SSIM {score:.4f} (mark {row['pass_mark']})")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
