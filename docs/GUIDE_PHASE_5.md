# Phase 5 guide — the quick preview (previs) and the overlap check

Read this after `GUIDE_PHASE_4.md`. Phase 5 adds a second kind of preview: a rough, fast, honest *animatic* of the film,
made with a game engine (Godot), plus a check that nobody walks through furniture. The ideas here are how professional
studios save money: **find the problems cheaply, before the expensive render**.

---

## 1. What the user sees

At the **Previs gate** the video is now a quick animatic: simple coloured figures (each in its character's own colours,
with a nose that shows where it faces) acting out the *real* motion, with the *real* camera, in a box version of the
set, with the dialogue as captions and a shot/timecode label. If a character walks through a prop or another
character, the prop glows red and a line says `OVERLAP pip walks through crate`. A 66-second, 12-shot film takes
about **30 seconds**; the real render takes tens of minutes.

## 2. Concepts

**Previs (previsualisation).** A cheap preview used to decide timing, camera and blocking ("who stands where, who moves
when") before spending hours on final frames. A bad idea costs seconds to find here, not an hour of rendering.

**Game engine as a tool.** Godot (free, MIT) draws thousands of simple frames per minute because it was built for
games. We use it as a *player*: it reads a file of positions and draws them. It decides nothing.

**One source of truth.** The previs must show what the final render will do — otherwise an approved animatic is a lie.
So there is **one** implementation of: how a shot's actors are built (`forge_blender_runtime/cast.py`), how their motion
is baked, feet planted (`footlock.py`), and how the camera is framed (`framing.py`). Blender's render job, the foot QC,
the previs compiler and the collision check all call the same functions. A unit test pins the shared part.

**Compile, then play.** Python computes everything that moves and writes two files:
`previs.json` (what exists: parts, sets, captions, warnings) and `tracks.bin` (numbers: the camera and every body part's
position and rotation, frame after frame, as raw 32-bit floats). Godot loads them and replays them. This "bake" design
makes the engine part tiny (one ~250-line script) and makes the hard part testable without any engine.

**Coordinate systems.** Godot is Y-up and looks down −Z; we are Z-up and our characters face −Y. The conversion
(x, y, z) → (x, z, −y) must be a *rotation*, not a mirror, or every character would swap left and right. Tested by the
determinant (+1) and by checking that rotating-then-converting equals converting-then-rotating.

**Collision detection, simply.** A body is an upright cylinder (30 cm radius, 1.75 m tall); props are boxes. Overlap =
the circle on the floor reaches into the box's footprint *and* the box is at body height (a ceiling lamp or a rug does not
count). Small touches (< 5 cm) are tolerated; events closer than a quarter second merge into one. Sample fast enough
(24 per second) that a runner cannot step over a body between samples.

**Where do the boxes come from?** Not from a hand-typed table (which would drift from what is on screen) but from Blender
itself: a tiny job builds the set with the very same code a render uses and reports every object's box. And when we
checked, the Phase-2 promise "nothing stands in the acting area" turned out to be **true for all 9 set templates** — good
news, now proven by a test.

**Why not the ready-made `godot-mcp`?** We ran it. It is made for editing Godot projects: every operation starts a fresh
Godot process (a 60-node scene = 60 engine starts) and it has no way to render a movie or report positions. Choosing the
right tool means trying it, not trusting the name. We use Godot's own command line instead.

## 3. What looking found

* The first animatic was **overexposed** (floors white). Visible in one glance, invisible to every test.
* Godot ignored the requested video size; the size had to be written into the project file each render.
* My own first "overlap" test put the crate where a walker never goes — the detector was right. A walk-in arrives on a
  *diagonal* from the back, not along the floor line.
* In the numbers: set dressing can **overlap itself** (two tables, two cars) — noted in the roadmap.

## 4. Things you can run

| Try this | You will see |
|---|---|
| `python -m pytest tests/integration/test_previs_real.py -v -s` | the 66.9 s film's animatic timing (layouts, compile, Godot, total) |
| `python -m pytest tests/unit/test_previs_collisions.py -v` | the overlap rules as examples |
| `python scripts/verify_providers.py` | `forge-previs` healthy with the Godot version |
| (after a run) `data/projects/<id>/previs/previs_v1.json` | the whole animatic as readable data |

Experiments: in `forge_godot_runtime/main.gd` change `sun.light_energy * 0.6` to `* 1.0` and re-render — you will see the
overexposure we fixed. In `services/previs/collisions.py` raise `BODY_RADIUS` to 0.6 and run the tests: which ones notice?

## 5. Where to read the code (in this order)

1. `services/previs/rigparts.py` — the mannequin
2. `services/previs/compile.py` — from shot specs to `previs.json` + `tracks.bin`
3. `services/previs/collisions.py` — the overlap rules
4. `forge_godot_runtime/main.gd` — the whole Godot side
5. `forge_servers/previs/` — the MCP server (validation, the engine process, encoding)
6. `_render_previs` and `_set_layouts` in `services/orchestrator/graph.py` — the gate
