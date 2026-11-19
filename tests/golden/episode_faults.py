"""Print one episode's rehearsal faults as JSON, in a process of its own.

The rig reads FORGE_SKELETON once, when it is first imported, and tests/conftest.py sets it to "toy" for the MVP tests:
rehearsed inside a pytest process that had already imported the rig, the toon episodes were judged on the wrong bodies.
A fresh process with FORGE_SKELETON=toon cannot inherit that.

    python tests/golden/episode_faults.py config/series/episodes/e08_tidy_up_time.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["FORGE_SKELETON"] = "toon"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def main() -> None:
    import rehearse

    episode = Path(sys.argv[1])
    specs, extra = rehearse.specs_of(episode)
    specs = [rehearse.plan_motion(s) for s in specs]
    scenes = {s["id"]: sh.get("scene_id") for s, sh in zip(specs, extra["storyboard"]["shots"], strict=False)}
    bad, _ = rehearse.check(specs, scenes)
    print("FAULTS " + json.dumps(bad))


if __name__ == "__main__":
    main()
