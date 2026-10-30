# Guide: the demo-quality sprint (story fidelity and vehicle shots)

Read this after `GUIDE_PHASE_5.md`. It explains two things: why the first chef film did not match its story and how we fixed
that, and how a car drifting through a mountain pass is made from one sentence, for free.

---

## 1. What went wrong with the chef film, and why

We ran a real brief ("a shy robot chef rushes to finish an order, burns the soup, gets startled by the boss, then fixes it")
and **looked at the result**. It showed a living room, no pot, two characters standing on the same spot, and "talk" in almost
every shot. Every one of those had a specific cause in the files the run left behind:

| What you saw | The cause | The fix |
|---|---|---|
| Living room | The AI wrote a scene called "Kitchen Chaos" but could only choose from nine sets. None was a kitchen, so it picked "home". | A kitchen set; and a place named in the scene's own words now wins over the model's pick. |
| No pot, no spoon | The prop builder knew 13 words. The rest were **silently dropped**. | A 27-kind prop vocabulary (food, kitchenware, boxes), whole-word matching, and a visible warning for anything still not shown. |
| Two characters merged | The story said "center" for both, and both renderers put both on the same spot. | Positions are spread at the story stage **and** again in the IR (the safety net for edited storyboards). |
| Everyone just talks | Small models write good beats ("Bolt stirs the soup") but give the action "talk". | The beat is read: "stirs" becomes *interact*, "drops" becomes *flinch*. A specific choice by the model is never overridden. |
| One accent for all | Voices were chosen by male/female only. | Each character has an accent (american/british), mapped to Kokoro's British voices. |

**The lesson:** unit tests passed all along, because they tested the parts. Only running the whole product on a *real*
story and looking at the frames found these. We keep that story as a test fixture
(`tests/fixtures/stories/chef_soup_llm.json`), so the same failures cannot come back.

A second find while re-running: the planner crashed on the `repair` clip in a 4-second shot (the clip is longer than the shot,
so the "go back to idle" segment would start after the shot ended). It had never triggered before because the AI rarely chose
`repair`. Now a test plans **every** one-shot action at **every** shot length.

## 2. A car shot from one sentence

```
"a Toyota AE86 drifting through a mountain road at dusk"
        |  services/vehicle/brief.py      plain words -> a spec (body, colour, time, camera, length, corners...)
        v
   VehicleSpec  ---->  forge_blender_runtime/vehicle_motion.py   the PLAN: road, drift, smoke, cameras (pure Python)
                                |
                                v
                forge_blender_runtime/vehicles.py   the SCENE in Blender: car, road, hills, trees, smoke, lights
                                |
                                v   frames -> MP4 (+ engine/tyre sound made from the same plan)
```

**Why a plan separate from Blender?** The plan (where the car is at each frame, how far it slides, where each camera stands)
is pure maths. Keeping it out of Blender means it is unit-tested in a fraction of a second, and the *sound* can be computed
from the very same numbers, so picture and audio can never drift apart.

**How the drift is made** (not a physics simulation; a cinematic model, which is what a film needs):

1. The car's centre follows the road, with a small line change (wide on entry, tight at the apex).
2. Its *body* turns further than the road does: the **slip angle**, nose pointing into the corner. That is what a drift looks like.
3. The front wheels **counter-steer** (point the other way), the body leans outwards, and the rear wheels spin faster than the front.
4. Before each corner there is a short **flick** the other way, the way real drivers load the car.
5. While sliding, the rear tyres emit smoke puffs and leave skid marks that appear as the car passes.

**How the camera makes it feel like a film.** Four rigs in sequence: a roadside fly-by (the camera stands still, the car
sweeps past), a chase view, a side-on tracking shot and a low front finish. Each cut uses its own Blender camera,
switched by timeline markers, so motion blur never smears across a cut. Only the camera's *position* lags behind the car;
its *aim* is exact, so the car stays framed.

**Brands.** "Toyota AE86" or "Initial D" in a brief are understood ("a small 80s hatchback") but never reproduced: the car is a
generic design with no badges, and the response tells the user so. That keeps the product clear of trademark problems.

## 3. Things you can run

| Try this | You will see |
|---|---|
| `python -m pytest tests/unit/test_vehicle_motion.py -v` | the drift rules as examples (signs of slip, steer and roll; the car stays on the road) |
| `python -m pytest tests/unit/test_vehicle_brief.py -v` | which words choose which option |
| `python -m pytest tests/integration/test_vehicle_real.py -v -s` | a real render's timing on your GPU |
| In the UI: **+ New animation**, type *"a red coupe drifting at night"*, press Create | the whole pipeline |
| Ask for a change at the preview: *"make it dusk"* | only the time of day changes, with a fresh road |

Experiments: in `vehicle_motion.py` change `DriftSpec.drift_angle_deg` (or pass `drift_angle_deg` in the API) from 34 to 50 and
watch the car go sideways; raise `carry[wheel] += 0.85 * f.drift` to make more smoke.

## 4. Where to read the code (in this order)

1. `forge_blender_runtime/vehicle_motion.py` — the plan
2. `services/vehicle/brief.py` — words to spec
3. `forge_blender_runtime/vehicles.py` — the car and the world
4. `services/orchestrator/vehicle_steps.py` — how it plugs into the pipeline
5. `services/audio/vehicle_sfx.py` — the sound

---

## 5. The second pass: why the first films looked flat, and what made them feel like films

The first drift film was correct and boring. Nothing was *wrong*; nothing had *intent*. What changed:

| Technique | What it adds |
|---|---|
| **Speed ramp (slow motion)** | The car is simulated in its own time at 240 Hz; the film samples it. Slowing the film through the corner's apex stretches the best second of the shot to about three, and smoke, skid marks and sound follow because they are all timed in car time. |
| **A cut sequence with a purpose** | Fly-by (the camera is still, the car sweeps past) -> orbit around the slide in slow motion -> a low wheel-level insert -> a chase from *beside* the smoke -> a low head-on finish. Each cut is its own Blender camera so motion blur never smears across a cut. |
| **Film look in the compositor** | Bloom on lights and bright smoke, a colour grade per time of day (teal shadows, warm highlights at dusk), a hint of lens dispersion. It costs almost nothing and changes the mood completely. |
| **Sound that follows the picture** | Pitch and screech drop with the slow motion. |

For story films the problem was the opposite: the objects and the movement did not come from the story.
Props now come from what the beats and dialogue *say*, stand on a table where the camera sees them, and are **held**
(a spoon to stir, a bowl to serve). A character walks in the first time they appear; mostly-static films get camera moves.

### A bug worth remembering
Making "walk in on first appearance" the default exposed something no test had ever checked: **in every one of the ten
sets, furniture stood on the diagonal path a character walks in along.** The acting area had been proven clear, but not the
way *into* it. The previs overlap report caught it on a real film ("customer walks through table"), and a real-engine test
now measures every set, from three marks, walking and running. The fix was a rule: side dressing stays at y >= 2.0.

**Lesson:** when you change a default, ask what else silently relied on the old one.

### Try it
`python -m pytest tests/integration/test_previs_real.py -k walk_in_from_either -v` (about 80 s) shows the entrance check
over every set. In `vehicle_motion.py` change `SLOWMO_RATE` from 0.3 to 0.15 for a more extreme ramp.
