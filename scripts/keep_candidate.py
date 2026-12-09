"""Keep painted candidates (scripts/plate_candidates.py) as a film's own plates, without painting them again.

    python scripts/keep_candidate.py config/faceless/franklin.json candidates.json cairn=cairn__1 ice_ships=ice_ships__1

Each ``plate=candidate`` copies the candidate's picture over the plate, writes its prompt, seed and engine into the film's
file, and carries its paint stamp across, so the next ``make_faceless.py --plates`` keeps it and only redoes the depth map,
the measures and the sheet. A candidate may be kept under another plate's name (``wave_street=wave_wharf__2``).
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def keep(film: Path, wanted: dict, pairs: list[str]) -> list[str]:
    cfg = json.loads(film.read_text(encoding="utf-8"))
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}"
    plates, cands = folder / "plates", folder / "candidates"
    log_path, cand_log = plates / "paint_log.json", json.loads((cands / "paint_log.json").read_text(encoding="utf-8"))
    log = json.loads(log_path.read_text(encoding="utf-8"))
    done = []
    for pair in pairs:
        name, cand = pair.split("=", 1)
        source, n = cand.rsplit("__", 1)
        opt = wanted[source][int(n)]
        base = cfg["plates"].get(source, {})
        entry = {"seed": int(opt["seed"]), "prompt": opt.get("prompt", base.get("prompt"))}
        engine = opt.get("engine", base.get("engine"))
        if engine and engine != "z_image":
            entry["engine"] = engine
        if "people" in opt or "people" in base:
            entry["people"] = bool(opt.get("people", base.get("people")))
        cfg["plates"][name] = entry
        shutil.copyfile(cands / f"{cand}.png", plates / f"{name}.png")
        for stale in plates.glob(f"{name}_depth*"):
            stale.unlink()
        log[name] = cand_log[cand]
        done.append(f"{name} <- {cand} (seed {entry['seed']}, {engine or 'z_image'})")
    film.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log_path.write_text(json.dumps(log, indent=1, sort_keys=True), encoding="utf-8")
    return done


if __name__ == "__main__":
    for line in keep(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), sys.argv[3:]):
        print(line)
