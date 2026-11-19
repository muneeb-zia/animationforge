"""The films' golden gates: every fault this month's real films had, refused before anyone renders.

    pytest -m golden tests/golden/test_golden_films.py          the gates (about 8 minutes, CPU only)
    python tests/golden/test_golden_films.py --update            accept today's episode faults as the baseline

Each test reruns code a real fault went through:

* every episode through the dress rehearsal (bodies through bodies, feet off the floor, jumps across a cut, a body
  held bent over). Episodes 1, 7, 8 and 9 are clean and must stay so; 2-6 were made before these gates and carry known
  faults in ``films_baseline.json``, a ratchet: a new fault fails, a fixed one is taken out of the baseline.
* walk-throughs against each episode's set as its animatic measured it (``sets/``).
* real Wan takes against the take check (``takes.json``; the files are kept full size outside git, see
  ``make_take_fixtures.py``): the orbs, the soft boat and the blown-up sea must stay refused, the good takes accepted.
* the picture critic on the man Wan walked into an empty ocean, when the critic is installed.
* the music start: Long Note Four's string burst at 10 s must stay out of a Short.

Missing heavy inputs (motion library, golden takes, the critic, the music) skip with the reason, never pass silently.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("FORGE_SKELETON", "toon")

pytestmark = pytest.mark.golden
EPISODES = sorted((ROOT / "config" / "series" / "episodes").glob("e*.json"))
BASELINE = HERE / "films_baseline.json"
TAKES = HERE / "takes.json"
STORE = ROOT / "data" / "golden"
LIBRARY = ROOT / "assets_library" / "motion" / "library.json"


def normalise(fault: str) -> str:
    """A fault without its measurements: '20 cm deep at 7.79 s' and '19 cm deep at 7.81 s' are the same fault."""
    return re.sub(r"-?\d+(?:\.\d+)?", "#", fault)


def episode_faults(episode: Path) -> list[str]:
    """The rehearsal's faults, from a process of its own (see episode_faults.py: the rig must be the toon one)."""
    import subprocess

    env = {**os.environ, "FORGE_SKELETON": "toon", "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(HERE / "episode_faults.py"), str(episode)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL, timeout=900, check=False)
    line = next((ln for ln in done.stdout.splitlines() if ln.startswith("FAULTS ")), None)
    if line is None:
        raise AssertionError(f"the rehearsal of {episode.stem} did not finish: {(done.stderr or done.stdout)[-800:]}")
    return list(json.loads(line[len("FAULTS "):]))


@pytest.mark.skipif(not LIBRARY.is_file(), reason="needs the motion library (assets_library/motion)")
@pytest.mark.parametrize("episode", EPISODES, ids=[e.stem for e in EPISODES])
def test_an_episode_gains_no_new_fault(episode: Path) -> None:
    known = set(json.loads(BASELINE.read_text(encoding="utf-8")).get(episode.stem, []))
    new = [f for f in episode_faults(episode) if normalise(f) not in known]
    assert not new, f"{episode.stem}: {len(new)} new fault(s): {new[:5]}"


def _walk_throughs(episode: Path, boxes: list[dict]) -> set[tuple[str, str, str]]:
    from services.ir.camera_moves import path_of
    from services.previs.collisions import analyze_shot

    ep = json.loads(episode.read_text(encoding="utf-8"))
    found: set[tuple[str, str, str]] = set()
    for i, shot in enumerate(ep["shots"]):
        marks = {c["character_id"]: c["mark"] for c in shot["characters"]}
        beats = {c["character_id"]: c.get("acting", []) for c in shot["characters"]}
        n = int(float(shot["duration"]) * 24)
        tracks = {c: [path_of(c, marks, beats, j / 24)[:2] for j in range(n)] for c in marks}
        found |= {(o.shot, o.a, o.b) for o in analyze_shot(tracks, 1 / 24, boxes, shot=f"s{i + 1:02d}")}
    return found


SETS = sorted((HERE / "sets").glob("*.json"))


@pytest.mark.parametrize("fixture", SETS, ids=[s.stem for s in SETS])
def test_nobody_walks_through_furniture_that_was_not_already_allowed(fixture: Path) -> None:
    """E8 and E9 have none; E7's three are Biscuit hiding behind the thin lamp, the gag (he stands 0.37 m behind it)."""
    data = json.loads(fixture.read_text(encoding="utf-8"))
    allowed = {(o["shot"], o["a"], o["b"]) for o in data["overlaps_then"]}
    got = _walk_throughs(ROOT / "config" / "series" / "episodes" / f"{data['episode']}.json", data["boxes"])
    assert got <= allowed, f"new walk-throughs: {sorted(got - allowed)}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


ROWS = json.loads(TAKES.read_text(encoding="utf-8")) if TAKES.is_file() else []


@pytest.mark.parametrize("row", ROWS, ids=[r["clip"] for r in ROWS])
def test_a_real_take_keeps_its_verdict(row: dict) -> None:
    from services.render.plates import measure_take
    from tests.golden.make_take_fixtures import kinds

    clip, plate = STORE / "takes" / row["clip"], STORE / "takes" / row["plate"]
    if not clip.is_file() or not plate.is_file():
        pytest.skip(f"golden take not fetched: {clip} (python tests/golden/make_take_fixtures.py, or the artifact store)")
    assert _sha256(clip) == row["clip_sha256"] and _sha256(plate) == row["plate_sha256"], "the golden take changed on disk"
    assert kinds(measure_take(clip, plate)["notes"]) == row["refused_by"], row["why"]


def test_the_critic_sees_the_man_wan_walked_into_an_empty_ocean() -> None:
    from services.review import critic

    man = STORE / "frames" / "empty_ocean_man.png"
    calm = STORE / "takes" / "island_38f60e78ae66.png"
    if not critic.available() or not man.is_file() or not calm.is_file():
        pytest.skip("needs the picture critic (models/critic) and the golden frames (data/golden)")
    assert critic.people_in([man, calm]) == [True, False]


def test_a_shorts_music_never_starts_into_a_burst_of_strings() -> None:
    track = ROOT / "assets_library" / "audio" / "songs" / "long_note_four.mp3"
    if not track.is_file():
        pytest.skip("needs the music library (assets_library/audio)")
    import subprocess

    import imageio_ffmpeg
    import numpy as np

    from services.audio import score

    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(track), "-ac", "1", "-ar", "44100", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    for seconds in (45.0, 54.0, 60.0):
        start = score.steady_start(x, 44100, seconds)
        assert start >= 17.0 or start + seconds + 1.0 <= 10.0, f"a {seconds:.0f} s Short starts at {start} s, into the 10-16 s strings"


if __name__ == "__main__" and "--update" in sys.argv:
    base = {e.stem: sorted({normalise(f) for f in episode_faults(e)}) for e in EPISODES}
    BASELINE.write_text(json.dumps(base, indent=1) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in base.items()})
