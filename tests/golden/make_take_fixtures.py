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
# Takes kept outside a Short's project: (clip, plate, stored as, why), relative to the repository.
LOOSE = [
    ("data/golden/pending/island_striped_melt.mp4", "data/golden/pending/island_striped_melt_plate.png", "island_striped_melt",
     "the island broke into 16 px blocks and sideways streaks (2026-11-19); every refusal passed it, so it must stay doubted"),
    ("data/projects/wan-check/island_script.mp4", "data/projects/wan-check/island.png", "island_faint_stripes",
     "the same island, faint vertical streaks in the sky and a darkened forest: a milder break, doubted"),
]
KINDS = ("smooth new shape", "blew up", "melted", "no longer looks like")
DOUBTS = ("stripes", "colours spread")


def kinds(notes: list[str], names: tuple[str, ...] = KINDS) -> list[str]:
    """The verdict without its numbers: which checks refused (or doubted) the take."""
    return sorted({k for n in notes for k in names if k in n})


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    rows = []
    sources = [(ROOT / "data" / "projects" / p / "clips" / f"{s}.mp4", ROOT / "data" / "projects" / p / "plates" / f"{s.rsplit('_', 1)[0]}.png", s, why)
               for p, s, why in TAKES] + [(ROOT / c, ROOT / pl, s, why) for c, pl, s, why in LOOSE]
    for clip, plate, stem, why in sources:
        if not clip.is_file() or not plate.is_file():
            print("missing", clip)
            continue
        kept_clip, kept_plate = STORE / f"{stem}.mp4", STORE / f"{stem}.png"
        shutil.copyfile(clip, kept_clip)
        shutil.copyfile(plate, kept_plate)
        measured = measure_take(kept_clip, kept_plate)
        verdict, doubted = kinds(measured["notes"]), kinds(measured["doubts"], DOUBTS)
        rows.append({"clip": kept_clip.name, "plate": kept_plate.name, "clip_sha256": sha256(kept_clip),
                     "plate_sha256": sha256(kept_plate), "refused_by": verdict, "doubted_by": doubted, "why": why})
        print(f"kept {stem}: {verdict or 'passes'}{' but doubted: ' + ', '.join(doubted) if doubted else ''}")
    MANIFEST.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
