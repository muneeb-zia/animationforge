"""Look at the composed sets without a film: one 9:16 still of each, with the cast standing where they would act.

    python scripts/preview_sets.py [bedroom playground ...] --out data/sets_preview

Runs each set through forge-blender's own validation and prop lookup, so a wrong prop name fails here, not mid-render.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["FORGE_SKELETON"] = "toon"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sets", nargs="*")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "sets_preview")
    ap.add_argument("--quality", default="still", choices=("still", "final"))
    ap.add_argument("--width", type=int, default=450)
    a = ap.parse_args()
    from PIL import Image

    from core.blender import find_blender
    from core.config import get_settings
    from forge_blender_runtime.toonplan import plan_toon  # noqa: F401
    from forge_servers.blender import assets
    from forge_servers.blender.schemas import SetSpec
    from services.render.characters import make_identity
    from services.render.face_atlas import ensure_atlases
    from services.story.series import SETS, load_series, load_set

    names = a.sets or sorted(p.stem for p in SETS.glob("*.json"))
    library = Path(get_settings().asset_library)
    ensure_atlases(library)
    os.environ["ASSET_LIBRARY"] = str(library)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    bible = {c["id"]: c for c in load_series("mimi_and_biscuit")["characters"]}
    cast = {}
    for cid in ("mimi", "leo"):
        ident = make_identity(bible[cid]).to_dict()
        ident["design"] = bible[cid]["design"]
        cast[cid] = ident
    env = {**os.environ, "FORGE_SKELETON": "toon"}
    stills = []
    for name in names:
        spec = SetSpec.model_validate(load_set(name)).model_dump(mode="json")
        spec["items"] = [{k: v for k, v in i.items() if v is not None} for i in spec["items"]]
        assets.resolve_set(spec)
        shot = {"id": name, "duration_s": 1.0, "style": "vinyl_toy",
                "environment": {"id": name, "template": "custom", "time_of_day": "day", "props": [], "accent": "#FFD166",
                                "set": spec},
                "characters": cast,
                "camera": {"lens_mm": 28, "rig": "static",
                           "keys": [{"t": 0, "pos": [0.0, -3.4, 0.5], "look_at": "set.high"}]},
                "actors": [{"character": "mimi", "mark": [-0.5, 0.0, 0.0], "facing": "camera", "action": "idle",
                            "emotion": "happy", "gaze": "camera"},
                           {"character": "leo", "mark": [0.5, 0.0, 0.0], "facing": "camera", "action": "idle",
                            "emotion": "excited", "gaze": "camera"}],
                "dialogue": []}
        job = {"kind": "shot", "shot": shot, "fps": 24, "resolution": [a.width, a.width * 16 // 9], "quality": a.quality,
               "t": 0.5, "still_path": str(out / f"{name}.png")}
        hdri = assets.pick_hdri("home" if spec.get("walls") else "park", "day")
        if hdri:
            job["hdri"] = hdri["abs_path"]
        job_file = out / f"{name}.json"
        job_file.write_text(json.dumps(job), encoding="utf-8")
        cmd = [str(find_blender().path), "--background", "--factory-startup", "-noaudio", "--python-exit-code", "3", "--python",
               str(ROOT / "forge_blender_runtime" / "run.py"), "--", str(job_file)]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if "FORGE_RESULT" not in proc.stdout:
            print(name, "FAILED\n", proc.stdout[-1800:], proc.stderr[-800:])
            continue
        for line in proc.stdout.splitlines():
            if line.startswith("[forge]"):
                print(name, line[:200])
        print(name, "ok")
        stills.append(out / f"{name}.png")
    if stills:
        tiles = [Image.open(p).convert("RGB") for p in stills]
        w, h = tiles[0].size
        sheet = Image.new("RGB", (w * len(tiles), h))
        for i, t in enumerate(tiles):
            sheet.paste(t, (i * w, 0))
        sheet.save(out / "sheet.png")
        print(out / "sheet.png")


if __name__ == "__main__":
    main()
