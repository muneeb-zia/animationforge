"""Record the golden episodes' sets as Blender lays them out (true footprints, band by band), and the walk-throughs
they allow today, for test_golden_films.py.

    python tests/golden/make_set_fixtures.py               needs forge-blender (a few seconds a set)

Each fixture holds the layouts keyed by each shot's environment and the walk-throughs found against them: the allowed
list, a ratchet like the episode faults. Look at every one it prints before keeping it.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
HERE = Path(__file__).parent
EPISODES = ("e07_oops_biscuit", "e08_tidy_up_time", "e09_fetch")


async def record(name: str) -> None:
    from scripts.make_faceless import Mcp
    from services.review import rehearsal

    episode = ROOT / "config" / "series" / "episodes" / f"{name}.json"
    envs = rehearsal.environments(episode)
    async with Mcp(["forge-blender"]) as mcp:
        layouts = {key: (await mcp.call("forge-blender", "environment_layout", scene=env))["objects"] for key, env in envs.items()}
    fixture = HERE / "sets" / f"{name}.json"
    fixture.write_text(json.dumps({"episode": name, "note": "forge-blender's environment_layout of each shot's set, keyed by its "
                                   "environment; record again when a set changes", "layouts": layouts, "allowed": []}, indent=1), encoding="utf-8")
    found = rehearsal.walkthroughs(episode, fixture)
    allowed = sorted({(o["shot"], o["a"], o["b"]) for o in found})
    data = json.loads(fixture.read_text(encoding="utf-8"))
    data["allowed"] = [{"shot": s, "a": a, "b": b} for s, a, b in allowed]
    fixture.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"{name}: {len(layouts)} set(s); walk-throughs: " + ("; ".join(f"{o['shot']} {o['text']} {o['depth']} m" for o in found) or "none"), flush=True)


if __name__ == "__main__":
    for e in EPISODES:
        asyncio.run(record(e))
