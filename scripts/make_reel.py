"""The fixed test reel: short clips cut from proven episodes, rendered the same way at every update so a fix is judged on
the same action before and after.

    python scripts/make_reel.py                         build config/testreel/r*.json from config/testreel/reel.json
    python scripts/make_reel.py --render --out DIR      ...and render every clip through the app (scripts/make_episode.py)
    python scripts/make_reel.py --render --only r1_pickup,r3_fetch --out DIR

Each clip is an ordinary episode: the source episode's series, cast, music and scenes, and only the listed shots.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REEL = ROOT / "config" / "testreel" / "reel.json"
EPISODES = ROOT / "config" / "series" / "episodes"


def clip_episode(clip: dict[str, Any]) -> dict[str, Any]:
    """One clip of the reel as an episode document made of its source episode's shots."""
    src = json.loads((EPISODES / f"{clip['from']}.json").read_text(encoding="utf-8"))
    shots = [src["shots"][i] for i in clip["shots"]]
    used = {s["scene_id"] for s in shots}
    doc = {k: v for k, v in src.items() if k not in ("shots", "scenes", "title")}
    doc["title"] = f"Test reel: {clip['title']}"
    doc["scenes"] = [s for s in src["scenes"] if s["id"] in used]
    doc["shots"] = shots
    # a deliberate walk-through (a gag) stays allowed in the shots that carry it, renumbered: shot ids are s01, s02... by position
    renumber = {f"s{old + 1:02d}": f"s{new + 1:02d}" for new, old in enumerate(clip["shots"])}
    allowed = []
    for a in src.get("allow_walkthrough") or []:
        kept = [renumber[s] for s in a.get("shots", []) if s in renumber]
        if kept:
            allowed.append({**a, "shots": kept})
    if allowed:
        doc["allow_walkthrough"] = allowed
    else:
        doc.pop("allow_walkthrough", None)
    return doc


def build(only: set[str] | None = None) -> list[Path]:
    reel = json.loads(REEL.read_text(encoding="utf-8"))
    out = []
    for clip in reel["clips"]:
        if only and clip["id"] not in only:
            continue
        path = REEL.parent / f"{clip['id']}.json"
        path.write_text(json.dumps(clip_episode(clip), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        seconds = sum(s["duration"] for s in clip_episode(clip)["shots"])
        print(f"{clip['id']}: {len(clip['shots'])} shots, {seconds:.1f} s -> {path.relative_to(ROOT)}")
        out.append(path)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "testreel")
    ap.add_argument("--port", type=int, default=8010)
    a = ap.parse_args()
    paths = build({x for x in a.only.split(",") if x} or None)
    if a.render:
        cmd = [sys.executable, str(ROOT / "scripts" / "make_episode.py"), *map(str, paths), "--out", str(a.out),
               "--port", str(a.port)]
        sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
