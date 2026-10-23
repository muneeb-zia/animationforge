# Phase 2 guide — how the 3D film gets made

Read this after `GUIDE_PHASE_0_1.md`. It explains Phase 2 from first principles: what a 3D renderer actually does,
why we built it the way we did, and how to poke at every part yourself.

---

## 1. The big picture in one minute

Phase 1 gave us a *gateway* that can call engines through MCP. Phase 2 plugs the biggest engine into it: **Blender**.

```
story ─► AnimationIR (what happens, in numbers) ─► one "shot spec" per shot
                                                         │
                         forge-blender (MCP server) ◄────┘
                              │ starts ONE Blender process per shot
                              ▼
         Blender builds the scene in memory ─► animates it ─► renders PNG frames ─► MP4 per shot
                              │
        forge-assembly joins the shot MP4s (with transitions) ─► + mixed audio ─► final film
```

Nothing in the pipeline "knows" Blender exists. It asks for the capability `render.shot`; the router finds
`forge-blender`. If Blender is missing, the pipeline notices and uses the old 2D renderer, and tells you.

## 2. Concepts you should know

**Mesh, rig, skin.** A 3D character is three things: a *mesh* (the surface, a net of triangles), a *skeleton*
(bones with parent/child joints), and a *skin* (which vertices follow which bone). Move a bone and its vertices
follow. Our characters use *rigid skinning*: each body part follows exactly one bone, like a wooden toy with joints.
It is simple, predictable and exports cleanly (`.glb`); the cost is that elbows are balls rather than smooth bends,
which we hide with a sphere at each joint.

**Keyframes and F-curves.** Animation is a table: "at frame 12, the left arm is rotated 40°". Blender interpolates
between keys. We compute **every frame ourselves** (24 per second) in Python and write them all as keys ("baking").
That is why the motion is deterministic: same inputs, same numbers, same pixels.

**Procedural animation.** We do not have hand-made walk cycles. The *motion model* (`forge_blender_runtime/motion.py`)
is maths: a walk is legs swinging as a sine wave whose phase is tied to **distance travelled**, so feet don't
"skate" on the floor. When a leg swings, the hips must dip slightly or the planted foot would float — we compute
that dip exactly (`L·(1−cos θ)`). Layers add up: action + breathing + speech gestures + gaze.

**Lip-sync.** Mouths have ~9 shapes (Preston Blair set: A "closed" … D "wide open" … X "rest"). Rhubarb listens to
the audio and outputs which shape is active when. We map each shape to blends of five *shape keys* (open, wide,
round, smile, frown) and start moving the mouth ~1 frame **before** the sound — humans perceive audio that arrives
before the lips as natural and the reverse as a bad dub.

**Eevee vs Cycles.** Two Blender renderers. *Cycles* simulates light physically (beautiful, minutes per frame).
*Eevee* is a real-time rasteriser, like a video game (seconds per frame). On a 4 GB laptop GPU Eevee is the only
practical choice. Render time grows with **samples** (how many times each pixel is estimated): we measured
64 samples = 3.4 s/frame, 16 = 1.0 s/frame, and they look the same for our stylised art. Always measure before
believing "more is better".

**Colour management.** The renderer works in *linear light*; screens expect sRGB-ish values. The **view transform**
(AgX) squeezes bright highlights gracefully instead of clipping to white. Toon style uses "Standard" so flat colours
come out exactly as chosen.

**Three-point lighting.** Key light (main, warm), fill light (soft, cool, shadows not too black), rim/back light
(outlines the character against the background). Every film you have ever liked uses it.

**HDRI.** A 360° photo that stores real light intensities. Used as the world's light, it gives believable reflections
on a shiny robot. We only use it to *light* the scene; the camera sees our own painted sky, so backgrounds stay
art-directed. Ours come from Poly Haven under **CC0** (public domain).

**Why one Blender process per shot?** Isolation and simplicity: a crash loses one shot, not the film; two shots
render in parallel; no state leaks between shots. The price is ~4 s of start-up per shot. (We measured: the
first render ever on a machine compiles GPU shaders for ~18 s, but the driver caches them, so later starts are fast.)

## 3. The cleverest idea: the shot spec is the cache key

Open `services/ir/compile3d.py`. A **shot spec** is a JSON document containing *everything that affects the pixels of
one shot* — characters' colours, the set, camera keys, each actor's action, dialogue timings, lip-sync cues — and
*nothing else* (no file paths, no position in the film).

The gateway's result cache hashes the spec. So:

* edit one line of dialogue → one spec changes → one shot re-renders, the other eleven are instant cache hits;
* move the project folder → no spec changes → everything is still cached.

That is the whole mechanism behind "change a line, wait 30 s instead of 30 minutes". Test it yourself in
`tests/integration/test_blender_render.py::test_changing_one_dialogue_line_rerenders_exactly_one_shot`.

## 4. Things you can run

All commands from `animationforge/` (Windows: `.\.venv\Scripts\python.exe`).

| Try this | You will see |
|---|---|
| `python scripts/verify_providers.py` | `forge-blender` with tier T1, health, Blender version |
| `python scripts/fetch_assets.py --list` | 7 HDRIs installed; 2 Quaternius packs "missing" (optional) |
| `python scripts/demo_story.py --auto --3d` (server running) | The 12-shot demo film rendered in 3D; the log prints total time |
| `models\blender\blender-5.2.2-windows-x64\blender.exe --background --factory-startup --python forge_blender_runtime\run.py -- job.json` | Blender rendering one job by hand (see `tests/fixtures/story3d.py` for how a spec looks) |
| `python -m pytest tests/unit/test_blender_motion.py -v` | The animation model tested with no Blender at all |
| `python -m pytest tests/integration/test_blender_render.py -v` | Real Blender: sheets, GLB export, shot MP4, cache behaviour |

**Experiments worth doing**

1. Open a project's `ir/ir_v1.json` after a 3D run. This is the film as data. Change a line of dialogue in the story and
   re-run: compare which `shots3d/*.mp4` files get new timestamps.
2. In `motion.py` change `WALK_SPEED` or `STRIDE`, run `test_blender_motion.py`, and watch which guarantees break
   (the "no foot skate" and continuity tests exist exactly to catch sloppy tuning).
3. In `forge_blender_runtime/styles.py` change `QUALITY["final"]["samples"]` from 24 to 4 and re-render a still:
   you will see where noise starts to show.
4. Set `BLENDER_BINARY=C:\nope.exe` and run the pipeline: it still finishes, in 2D, with a warning in the manifest.

## 5. How a failure is handled (so you can reason about it)

| What goes wrong | What happens |
|---|---|
| Blender not installed / wrong version | `forge-blender` reports `ENGINE_UNAVAILABLE` with the fix command; 2D fallback + warning |
| GPU tier below T1 | The router never offers `forge-blender`; same fallback |
| One shot crashes | That shot is retried once; if it fails again the whole film falls back to 2D (a half-3D film would look broken) |
| Blender hangs | The gateway's timeout kills the process tree; nothing keeps rendering in the background |
| Bad input from upstream | Rejected by the schema *before* Blender starts (bounds on duration, characters, dialogue) |

## 6. What is honestly not there yet

* **Characters are generated, not modelled by an artist.** They are consistent and charming, not Pixar-grade. The
  Quaternius kits (free, CC0) are the next step: you download two zips, we inspect their rig, retarget their
  animation clips. Until then they are *not used*, and the docs say so.
* Motion is procedural: believable, but a walk has no personality of a hand-animated one. A clip library and
  text-to-motion are Phase 4.
* Only Eevee. Cycles final renders (and AI restyling from depth passes) are later.
* Tested on one machine (Windows, RTX 3050). Linux/macOS Blender paths are written but unverified.

## 7. Where to read the code (in this order)

1. `services/ir/compile3d.py` — IR → shot spec
2. `forge_servers/blender/server.py` and `runner.py` — the MCP tools and how Blender is launched
3. `forge_blender_runtime/jobs.py` — what runs inside Blender
4. `forge_blender_runtime/motion.py`, `face.py` — the animation maths (no Blender needed to read or test)
5. `forge_blender_runtime/characters.py`, `environments.py`, `styles.py` — how things look
6. `services/orchestrator/graph.py` (`_render_3d`, `_fallback_2d`) — routing and fallback
