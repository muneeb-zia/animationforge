"""Record the golden takes: real Wan takes whose verdicts are known, kept full size outside git.

    python tests/golden/make_take_fixtures.py        (needs the Shorts' projects under data/projects)

The take check measures fine detail, which shrinking or re-encoding changes: on 270 x 480 copies six of nine verdicts
moved, so a small copy would test the shrinking, not the check. The files are copied unchanged to ``data/golden/takes``
(outside git, like any heavy test media: an artifact store such as the MinIO in infra/ is where CI fetches them) and
``takes.json`` here records each file's SHA-256 and the verdict the check must keep giving.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.render.plates import measure_take  # noqa: E402

STORE = ROOT / "data" / "golden" / "takes"
MANIFEST = Path(__file__).parent / "takes.json"
# (project, clip stem, why it is here)
TAKES = [
    ("faceless-roanoke", "return_boat_e1d9de1efa59", "pale blue orbs over the trees: passed every whole-picture check before the shape check"),
    ("faceless-roanoke", "return_boat_5f2d590d7200", "a soft, smeared boat: about half its detail gone"),
    ("faceless-flight19", "searchlight_ba3bea2d04c6", "two pale blue orbs in the night sky"),
    ("faceless-mary_celeste", "open_sea_69789fc7a995", "blew up: the colours left the picture"),
    ("faceless-roanoke", "storm_ship_15ce3a6d95c3", "good: big waves and spray, which the shape check must leave alone"),
    ("faceless-roanoke", "sail_away_64e821b0cabd", "good: a ship sailing off"),
    ("faceless-roanoke", "island_38f60e78ae66", "good: an aerial island"),
    ("faceless-mary_celeste", "atlantic_461e2363aecd", "good: open sea"),
    ("faceless-flight19", "sunset_24e757ce0e59", "good: a sunset with a plane"),
]
KINDS = ("smooth new shape", "blew up", "melted", "no longer looks like")


def kinds(notes: list[str]) -> list[str]:
    """The verdict without its numbers: which checks refused the take."""
    return sorted({k for n in notes for k in KINDS if k in n})


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    rows = []
    for project, stem, why in TAKES:
        folder = ROOT / "data" / "projects" / project
        clip, plate = folder / "clips" / f"{stem}.mp4", folder / "plates" / f"{stem.rsplit('_', 1)[0]}.png"
        if not clip.is_file() or not plate.is_file():
            print("missing", clip)
            continue
        kept_clip, kept_plate = STORE / clip.name, STORE / f"{stem}.png"
        shutil.copyfile(clip, kept_clip)
        shutil.copyfile(plate, kept_plate)
        verdict = kinds(measure_take(kept_clip, kept_plate)["notes"])
        rows.append({"clip": kept_clip.name, "plate": kept_plate.name, "clip_sha256": sha256(kept_clip),
                     "plate_sha256": sha256(kept_plate), "refused_by": verdict, "why": why})
        print(f"kept {stem}: {verdict or 'passes'}")
    MANIFEST.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
