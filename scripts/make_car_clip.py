"""One command from an installed car model to a finished clip on the night mountain pass.

    python scripts/make_car_clip.py ae86 --seconds 24

The model lives in ``assets_library/cars/<name>/`` (glTF, GLB, FBX or OBJ), with an optional ``car.json``:
``{"title", "author", "license", "url", "length_m": 4.2, "forward": "-y", "head": [x, y, z], "tail": [x, y, z]}``. Its credit goes
in the film's licence file. A model you download is under its own licence, and a real car's name and design belong to its maker:
what you may do with the clip is your call, not this script's.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.update({"FORGE_SKELETON": "toon", "STORY_MODE": "director", "DATA_DIR": str(ROOT / "data" / "toon"), "PYTHONUTF8": "1",
                   "OBJECT_LIBRARY": "false"})
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("car")
    ap.add_argument("--seconds", type=float, default=24.0)
    ap.add_argument("--time", default="night", choices=("day", "evening", "night"))
    ap.add_argument("--corners", type=int, default=4)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--rival", default="", help="a second installed car: a chase with an overtake, the first car chasing it")
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes")
    a = ap.parse_args()
    from scripts.director import Api, files_dir
    from scripts.make_episode import contact_sheet, ensure_app

    started = ensure_app(a.port)
    t0 = time.time()
    try:
        api = Api(f"http://127.0.0.1:{a.port}")
        r = api.c.post(api.base, json={
            "name": f"{a.car} touge", "brief": "A car drifting down a mountain pass", "duration_seconds": a.seconds, "format": "16:9",
            "kind": "vehicle", "vehicle": {"car_model": a.car, "location": "touge", "camera": "touge", "time_of_day": a.time, "mode": "drift",
                                           "corners": a.corners, "slowmo": False, "seed": a.seed, "physics": True,
                                           **({"duel": True, "rival_model": a.rival} if a.rival else {})}})
        r.raise_for_status()
        pid = r.json()["id"]
        api.post(f"/{pid}/generate", {"quality": "final", "auto_approve": False})
        status = api.wait(pid)
        while status.get("awaiting"):
            api.post(f"/{pid}/artifacts/{status['awaiting']}/approve")
            status = api.wait(pid)
        if status.get("run_state") != "completed":
            raise SystemExit(f"it did not finish: {status.get('run_state')} {status.get('error')}")
        video = files_dir(pid) / status["final_output"]["video"]
        a.out.mkdir(parents=True, exist_ok=True)
        slug = f"{a.car}_vs_{a.rival}" if a.rival else a.car
        final = a.out / f"car_{slug}.mp4"
        shutil.copyfile(video, final)
        sheet = contact_sheet(final, a.out / f"car_{slug}_contact_sheet.jpg")
        print(json.dumps({"project": pid, "film": str(final), "sheet": str(sheet), "minutes": round((time.time() - t0) / 60, 1),
                          "warnings": status.get("warnings") or []}, indent=2), flush=True)
    finally:
        if started is not None:
            started.terminate()


if __name__ == "__main__":
    main()
