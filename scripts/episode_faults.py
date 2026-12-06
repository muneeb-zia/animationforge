"""Print one episode's dress-rehearsal faults as JSON, in a process of its own (services/review/rehearsal.py starts it).

    python scripts/episode_faults.py config/series/episodes/e08_tidy_up_time.json
    python scripts/episode_faults.py <episode> --layouts tests/golden/sets/e08_tidy_up_time.json    and its walk-throughs

The rig reads FORGE_SKELETON once, when it is first imported: a process that had already imported it for another cast
(tests/conftest.py sets "toy"; an API server may run any cast) would judge the toon episodes on the wrong bodies.
A fresh process with FORGE_SKELETON=toon cannot inherit that.

With ``--layouts`` (a file of set layouts as forge-blender's environment_layout gives them, keyed by ``layout_key`` of
each shot's environment), it also prints the walk-throughs: the previs compiler's own overlap report, with every
character at its own size against each prop's true footprint.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

os.environ["FORGE_SKELETON"] = "toon"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def layout_key(environment: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(environment, sort_keys=True).encode()).hexdigest()[:16]


def walkthroughs(specs: list[dict[str, Any]], layouts: dict[str, Any], seconds: list[float]) -> list[dict[str, Any]]:
    from services.previs.compile import ShotInput, compile_previs

    shots, start = [], 0.0
    for spec, length in zip(specs, seconds, strict=True):
        key = layout_key(spec["environment"])
        if key not in layouts:
            raise SystemExit(f"no layout for shot {spec['id']}'s set ({key}): record the layouts again")
        shots.append(ShotInput(spec, start, layouts[key]))
        start += length
    return [o.as_dict() for o in compile_previs(shots, fps=12, size=(270, 480)).overlaps]


def main() -> None:
    import rehearse

    episode = Path(sys.argv[1])
    specs, extra = rehearse.specs_of(episode)
    refusals = [r for r in map(rehearse.refused, specs) if r]  # a shot the renderer would refuse is a fault too
    specs = [rehearse.plan_motion(s) for s in specs]
    scenes = {s["id"]: sh.get("scene_id") for s, sh in zip(specs, extra["storyboard"]["shots"], strict=False)}
    bad, _ = rehearse.check(specs, scenes)
    bad = refusals + bad
    print("FAULTS " + json.dumps(bad))
    if "--layouts" in sys.argv:
        layouts = json.loads(Path(sys.argv[sys.argv.index("--layouts") + 1]).read_text(encoding="utf-8"))["layouts"]
        seconds = [float(sh["duration"]) for sh in extra["timeline"]["shots"]]
        print("WALKTHROUGHS " + json.dumps(walkthroughs(specs, layouts, seconds)))
    if "--environments" in sys.argv:  # what the recorder asks forge-blender to lay out
        print("ENVIRONMENTS " + json.dumps({layout_key(s["environment"]): s["environment"] for s in specs}))


if __name__ == "__main__":
    main()
