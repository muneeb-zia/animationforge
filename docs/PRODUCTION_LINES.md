# Production lines

Every film AnimationForge makes is a **job** of its API: a project that walks a line of steps, is saved after each one,
pauses at review gates, retries failed steps, survives a restart and stores every file it makes as a versioned asset.
A project's `kind` picks its line (`services/orchestrator/lines.py`):

| Kind | Made from | Gates (in order) | Line |
|---|---|---|---|
| `story` | a brief, written into a storyboard by a story model | story, characters, scenes, preview | `graph.STEPS` |
| `vehicle` | a brief about a car | preview | `vehicle_steps.py` |
| `episode` | a series episode document (`config/series/episodes/*.json`) | story, characters, scenes, preview | `episode_steps.py` |
| `documentary` | a Short's document (`config/faceless/*.json`) | scenes, takes, preview | `documentary_steps.py` |

The web app makes all four (Type: "Kids' series episode" or "Documentary Short", then paste or choose the document).
The scripts are clients of the same jobs: `scripts/make_episode.py` and `scripts/make_faceless.py --api` start an app on
port 8010 if none is running there, approve each gate as it comes and copy the results out.

## API

```
POST /api/v1/projects                      {"name", "kind": "episode", "episode": {...}, "force": false}
                                           {"name", "kind": "documentary", "documentary": {...}}
POST /api/v1/projects/{id}/generate        start
GET  /api/v1/projects/{id}/status          stage, gate, warnings, story, scenes (plates), shots (takes), artifacts
POST /api/v1/projects/{id}/artifacts/{gate}/approve
POST /api/v1/projects/{id}/artifacts/{gate}/reject   {"feedback": "..."}
POST /api/v1/projects/{id}/takes/{shot}/select       {"take": 2}      (documentary, at the takes gate)
PUT  /api/v1/projects/{id}/source          a corrected document; the run starts again (work that still fits is reused)
GET  /api/v1/projects/{id}/export          the MP4
```

`kind` may be left out: a body with `episode` or `documentary` names its own line. A document over 512 kB is refused.

## Episode

1. **Checking the episode.** The server must animate the toon cast (`FORGE_SKELETON=toon`): the cast is chosen once per
   server and handed to every forge server. The length, title and look come from the episode.
2. **Storyboard and dress rehearsal.** The storyboard is the episode's own. The dress rehearsal measures every frame of
   its motion in a process of its own (`services/review/rehearsal.py`, the same check as the golden gate). A body through
   a body, a hand through a head, feet off the floor or a body held bent over refuses the job before anything renders;
   the report is stored as `qc/contact_v<n>.json`. `force: true` renders anyway, with the faults as warnings. The
   storyboard cannot be edited at the story gate (an edit would skip the rehearsal): send a corrected episode instead.
3. Then the story line: characters, scenes, shots and voices, preview, final render, mix, export. The export adds a
   contact sheet. Episodes never fetch realistic object models: toy sets use their built-in props.
4. **Walk-throughs.** The preview's animatic measures every character, at its own size (a child is two thirds of an
   adult, a pet smaller), against every prop's true footprint: the outline of its mesh in 0.2 m slices of height, so a
   lamp is a thin pole under a wide shade and nobody bumps into the space under a table (`forge_blender_runtime/footprint.py`,
   `services/previs/collisions.py`). A character walking through a prop refuses the job before the final render. A
   deliberate one is allowed in the episode, with its reason:
   `"allow_walkthrough": [{"who": "biscuit", "prop": "lamp", "shots": ["s05"], "why": "the hiding gag"}]` (`prop` may
   be part of the set's name for it; `shots` is optional). The report is stored as `qc/walkthroughs_v<n>.json`.

## Documentary Short

1. **Reviewing the script.** `doc_short.review`: a "must fix" refuses the job before a voice is recorded.
2. **Recording the narration.** Every line spoken and its words timed; each shot cuts on the word its `until` names.
3. **Painting the pictures**, then the **scenes** gate (the picture review). Rejecting repaints the plates the note names
   ("ships", "word post"); "all" repaints every plate; a note naming none repaints the plates the picture check flagged.
4. **Filming the shots.** A moving shot gets takes until one passes the take check and the people check. A shot with no
   clean take stops the job at the **takes** gate: the reviewer watches the candidates and chooses one, or rejects to get
   three more takes (of the shots the note names, or of every doubtful one). So does a take the check kept but
   *doubts*: stripes or smeared colours too faint to refuse a take on (a Wan take once broke an island into blocks and
   sideways streaks that every refusal passed; `services/render/plates.py`, `DOUBT_*`). When every take passed
   undoubted, the gate passes by itself.
5. **Cutting, scoring and captioning**, then the **preview** gate: the whole Short at full quality with its contact
   sheet. Rejecting with shots named ("s04") refuses their takes and films new ones.
6. **Delivering:** the MP4, thumbnail, contact sheet, upload text (with the music's credit), QC report, manifest and
   `LICENSES.json`.

The filming code is `services/story/doc_film.py`, shared with the director's script; through the API each tool call goes
through the router (`documentary_steps.RouterTools`), so it is logged, retried and cached like every other call.

## The quality report

Every finished film, of every line, carries `final/film_report_v<n>.json` and a page for people beside it
(`services/review/film_report.py`, linked from the web app's finished film as "Quality report"). It lists each check the
film went through with `pass`, `warn` (someone should know; the film went out), `fail` (made with `force`, or the
finished file failed its QC) or `skipped` (the check could not run here: said, never hidden): the story review, the
dress rehearsal, the walk-throughs, foot contact, the pictures, the takes and their doubts, the narration, the sound
level, the video's own QC and the licences; then who approved each gate and the notes sent back. Its `verdict` is the
worst of them, and is also in the job's `final_output`.

## Tests

`tests/unit/test_production_lines.py` walks a whole Short (the real Roanoke document) through a fake forge that writes
real files through the real manifests (`tests/fixtures/fake_forge.py`), and the episode's checks.
`tests/e2e/test_production_lines_api.py` does the same through the API: every gate, a rejected picture, a chosen take,
the export, a corrected document.
