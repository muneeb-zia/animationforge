"""Paint several candidates for the plates a director doubts, side by side, without touching the film's own plates.

    python scripts/plate_candidates.py config/faceless/franklin.json candidates.json

``candidates.json`` maps a plate name to a list of tries, each ``{"seed": 1, "engine": "flux2_klein", "prompt": "..."}``
(a missing prompt or engine is the plate's own). Each try is painted by forge-comfy ``paint_plates`` into
``data/projects/faceless-<slug>/candidates/<plate>__<n>.png`` and all of them are laid on ``candidates/sheet.jpg``.
To keep one: copy its seed, engine and prompt into the film's file. FLUX.2 [klein] repaints a seed exactly; Z-Image on the
4 GB card does not, so a chosen Z-Image try is installed with forge-comfy ``upscale_plate`` instead (see the make-short skill).
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from make_faceless import Mcp  # noqa: E402


def tries(cfg: dict, wanted: dict) -> list[dict]:
    """Every candidate as a paint_plates entry, named ``<plate>__<n>``."""
    out = []
    for name, options in wanted.items():
        base = cfg["plates"][name]
        for n, opt in enumerate(options):
            entry = {"name": f"{name}__{n}", "prompt": opt.get("prompt", base["prompt"]), "seed": int(opt["seed"])}
            engine = opt.get("engine", base.get("engine"))
            if engine:
                entry["engine"] = engine
            if "people" in opt or "people" in base:
                entry["people"] = bool(opt.get("people", base.get("people")))
            out.append(entry)
    return out


async def main(film: Path, wanted_file: Path) -> None:
    cfg = json.loads(film.read_text(encoding="utf-8"))
    wanted = json.loads(wanted_file.read_text(encoding="utf-8"))
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}" / "candidates"
    plates = tries(cfg, wanted)
    async with Mcp(["forge-comfy", "forge-plates"]) as mcp:
        done = await mcp.call("forge-comfy", "paint_plates", plates=plates, folder=str(folder), era=cfg.get("era", ""), people=bool(cfg.get("people")))
        images = [str(folder / f"{p['name']}.png") for p in plates]
        sheet = await mcp.call("forge-plates", "plate_sheet", images=images, out_path=str(folder / "sheet.jpg"))
    print(json.dumps({"painted": done["painted"], "kept": done["kept"], "sheet": sheet["path"]}, indent=1), flush=True)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2])))
