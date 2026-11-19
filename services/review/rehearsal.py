"""The dress rehearsal of a kids' episode: every frame of its motion measured before a render is spent on it.

Bodies through bodies, hands through heads, feet off the floor, a jump across a cut, a body held bent over. It runs in a
process of its own (scripts/episode_faults.py) with the toon cast, whatever cast the calling process imported.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHILD = ROOT / "scripts" / "episode_faults.py"
TIMEOUT_S = 900


class RehearsalError(RuntimeError):
    """The rehearsal itself did not finish (not a fault in the episode)."""


def faults(episode: Path, timeout: float = TIMEOUT_S) -> list[str]:
    """Every contact and continuity fault the rehearsal finds in *episode* (a series episode JSON file)."""
    env = {**os.environ, "FORGE_SKELETON": "toon", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(CHILD), str(episode)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env, cwd=ROOT, stdin=subprocess.DEVNULL, timeout=timeout, check=False)
    line = next((ln for ln in done.stdout.splitlines() if ln.startswith("FAULTS ")), None)
    if line is None:
        raise RehearsalError(f"the rehearsal of {episode.name} did not finish: {(done.stderr or done.stdout)[-800:]}")
    return [str(f) for f in json.loads(line[len("FAULTS "):])]
