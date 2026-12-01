"""The dress rehearsal of a kids' episode: every frame of its motion measured before a render is spent on it.

Bodies through bodies, hands through heads, feet off the floor, a jump across a cut, a body held bent over; and, given
the sets' layouts, characters walking through the furniture. It runs in a process of its own (scripts/episode_faults.py)
with the toon cast, whatever cast the calling process imported.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CHILD = ROOT / "scripts" / "episode_faults.py"
TIMEOUT_S = 900


class RehearsalError(RuntimeError):
    """The rehearsal itself did not finish (not a fault in the episode)."""


def _run(episode: Path, *extra: str, timeout: float = TIMEOUT_S) -> dict[str, Any]:
    env = {**os.environ, "FORGE_SKELETON": "toon", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(CHILD), str(episode), *extra], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=ROOT, stdin=subprocess.DEVNULL, timeout=timeout, check=False)
    out: dict[str, Any] = {}
    for line in done.stdout.splitlines():
        label, _, rest = line.partition(" ")
        if label in ("FAULTS", "WALKTHROUGHS", "ENVIRONMENTS"):
            out[label] = json.loads(rest)
    if "FAULTS" not in out:
        said = (done.stderr or done.stdout).strip()[-800:]
        if not said:  # died before it printed a word, e.g. started by a server whose console has gone (Windows)
            said = f"its process exited with code {done.returncode} ({done.returncode & 0xFFFFFFFF:#x}) before printing anything"
        raise RehearsalError(f"the rehearsal of {episode.name} did not finish: {said}")
    return out


def faults(episode: Path, timeout: float = TIMEOUT_S) -> list[str]:
    """Every contact and continuity fault the rehearsal finds in *episode* (a series episode JSON file)."""
    return [str(f) for f in _run(episode, timeout=timeout)["FAULTS"]]


def walkthroughs(episode: Path, layouts: Path, timeout: float = TIMEOUT_S) -> list[dict[str, Any]]:
    """The previs overlap report of *episode* against recorded set layouts (``{"layouts": {key: objects}}``)."""
    return list(_run(episode, "--layouts", str(layouts), timeout=timeout)["WALKTHROUGHS"])


def environments(episode: Path, timeout: float = TIMEOUT_S) -> dict[str, Any]:
    """Each shot's set as the 3D compiler describes it, keyed as the layouts are."""
    return dict(_run(episode, "--environments", timeout=timeout)["ENVIRONMENTS"])
