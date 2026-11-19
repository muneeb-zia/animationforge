# Continuous integration

Every change goes through the same gates on a laptop and on a CI server: `python scripts/ci.py`.

| Gate | What it refuses | Time | Where |
|---|---|---|---|
| `lint` | Any ruff finding (`E F I UP B`) | seconds | every change |
| `types` | A **new** mypy error (ratchet, see below) | under a minute | every change |
| `tests` | A failing unit or contract test (1,300+), or a production line that no longer runs through the API | about 10 min | every change |
| `e2e` | Any pipeline that no longer finishes through the API, with real engines where installed (30 tests) | about 20 min | `--golden`, nightly |
| `golden` | A film fault the pipeline once shipped or nearly shipped (see below) | about 8 min | `--golden`, nightly |
| `renders` | A real frame that no longer matches its reference | about 20 min, GPU | `--renders`, nightly |

`.github/workflows/ci.yml` runs `lint types tests` on every push and pull request, and `--golden` on a self-hosted GPU
runner every night. The repository has no remote yet, so it has not run on GitHub; until then, run the script.

## Ratchets

Two gates hold old debt without letting it grow:

* **Types.** CI began (2026-11-19) with 216 mypy errors in 57 files. `config/ci/mypy_baseline.json` lists them
  without line numbers. A new error fails; a fixed one passes. After fixing some, `python scripts/ci.py --update-types`
  lowers the baseline. Never raise it to make a build pass.
* **Episode faults.** `tests/golden/films_baseline.json` lists the faults Episodes 2–6 still have under today's gates
  (they were made before them): jumps across cuts, heads through bodies, a body held bent over. Episodes 1, 7, 8 and 9
  have none and must keep none. A fixed fault is taken out with `python tests/golden/test_golden_films.py --update`
  after checking that only removals changed.

## The golden gates (`tests/golden/test_golden_films.py`)

Each rerun one real fault through the code that now catches it:

* every episode through the dress rehearsal: bodies through bodies, feet off the floor, jumps across a cut, a body
  held bent over 45 degrees for 1.5 s (the reach bug that folded Mimi in half). This is the same rehearsal an episode
  job runs before its storyboard gate (`services/review/rehearsal.py`). Each runs in a process of
  its own (`scripts/episode_faults.py`): the rig reads `FORGE_SKELETON` once, at its first import, and
  `tests/conftest.py` sets it to `toy` for the older tests, so a rehearsal inside the shared pytest process was judged
  on the wrong bodies (CI's first run caught this as nine false failures);
* walk-throughs: the previs compiler's own report for each episode, every character at its size, against its set as
  Blender lays it out with each prop's true footprint (`tests/golden/sets/`, recorded by `make_set_fixtures.py`;
  E7's three are its allowed hiding gag);
* eleven real Wan takes against the take check (`tests/golden/takes.json`): the orbs, the soft boat and the blown-up sea
  stay refused, the good takes stay accepted and undoubted, and the two striped islands stay doubted;
* the picture critic on the man Wan walked into an empty ocean. This gate found that the one-word question the critic
  was first given missed him; it now describes the picture first;
* the music picker never starting a Short into Long Note Four's string burst.

## Golden media

Takes, frames and reference renders are kept full size in `data/golden/` (outside git): shrinking a take changes the
detail the take check measures. The manifests in `tests/golden/` hold each file's SHA-256 and expected result, so a
changed file fails loudly. For a CI server, store `data/golden/` in the artifact store (MinIO in `infra/`) and fetch it
before the golden job. Missing media make a gate skip with its reason; they never pass silently.

* `python tests/golden/make_take_fixtures.py` records the takes from the Shorts' projects.
* `python scripts/golden_render.py --record` renders the reference frames twice; each pass mark is the SSIM two renders
  of the same frame agree to, minus 0.02.
