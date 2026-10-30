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

---

## 6. Third pass: from hand-written lists to a product that finds what it needs

The feedback was right: a product meant for *any* story cannot depend on a list of 27 object builders someone typed in.
Three changes move the decisions from code to data and to the AI:

| Before | Now | Where |
|---|---|---|
| 27 hand-built prop kinds; anything else was "not shown" | Any object the story names is searched in a free CC0 library of real 3D models (Poly Haven, 521 models), checked, installed once and reused | `services/assets/objects.py` |
| The car always drove the same mountain pass | Five locations described as data: mountain, neon city, desert, snowy pass, coast | `forge_blender_runtime/locations.py` |
| The AI concept image's colours replaced the story's | The story's colours are art direction; no two characters may wear the same main colour | `services/orchestrator/concepts.py` |

### Why not let the AI build the objects?
We tried first. Asked for a guitar, a treasure chest and a fire hydrant as boxes and cylinders, the local 4-billion-parameter
model put every part at the same point, a few centimetres big. Small language models are poor at *geometry* but good at
*judging names*. So the AI now does the part it is good at: when the search finds several candidates ("chest": treasure
chest or tool chest?), it picks the one a viewer would recognise, or says none. **Lesson: give each tool the job it is
actually good at.**

### How an object goes from a word to the screen
1. Search the catalogue. The *head noun* must match ("soup pot" must be a pot, never a soup can).
2. Clear winner? Take it. Close call? Ask the AI to choose. Nothing? Ask the AI for other names ("couch" -> "sofa").
3. Download the glTF, check every file against the publisher's checksum, pin it, remember the decision.
4. Blender imports it, keeps one copy when the file holds variants (the hydrant ships clean *and* worn), puts it on the
   ground, enlarges tiny objects to a readable size, and places the story's main object between the characters.

### Bugs found by looking at real frames
* The park had no free spot for anything: the scattered flowers were one object whose bounding box covered the lawn.
* Both characters wore brown: the colour picked from a painted concept image was the *shading*, not the costume.
* A living room at night was lit like a moonlit street (dark and blue; the grandfather clock vanished). A room at night
  is lit by its lamps: warm key and fill, a lamp over the story's objects, and the cool night only in the rim light.
* One library book set had no glTF download: the next book in the catalogue is used instead, and remembered.
* Two projects created at once: the second answered 404 to "generate" because its row was committed only after the
  response. It is committed before answering now.
* A desert test render ran for 25 minutes: one mesh built from hundreds of smooth parts gets slower with every part
  (the cost grows with the square of the count). Built in small batches it takes 7.5 seconds.

### Try it
`python -m pytest tests/unit/test_object_library.py -v` (search rules, checksum refusal, offline behaviour), then type
*"a red coupe drifting through neon city streets at night"* or a story with unusual objects in the UI.

## 7. Fourth pass: characters who do what the story says

**The problem, in one sentence:** you could follow the films by listening to the dialogue, but not by watching
them. Three causes, each found by looking at real frames:

1. **Everyone stood on one spot.** A character got one action per shot, played on a fixed mark. Real animators
   *block* a scene first: where each person starts, where they walk to, and why.
2. **Objects never changed hands.** The chef never held the soup. The surprising reason: the motion-capture clips
   for picking up, using and eating reach with the **left** hand, but we had attached props to the **right** hand,
   which just hung at the side. Lesson: measure your data, don't assume it. `business.reach_of` now finds the
   working hand and the exact moment of contact from each clip.
3. **Everyone had the same body.** A grandmother and her grandson were the same height and shape.

**What was built (read in this order):**

| File | What it teaches |
|---|---|
| `services/story/people.py` | Reading age, build and gender from plain words. Strong clues ("8-year-old", "grandmother") beat weak ones ("man"). |
| `services/story/business.py` | Turning "Mom takes coins from her bag and puts them in Sami's hand" into `{give, coins, to: sami}`, plus an *inventory* that remembers who holds what from shot to shot. |
| `services/ir/from_storyboard.py` (`_block`) | Blocking: characters keep their place between shots and walk to the next spot; a giver walks up to the receiver. |
| `services/motion/planner.py` (`_plan_business`, `plan_objects`) | Timing: walk, then the action, with the object's events at the exact contact moment. The receiver arrives before the hand-over. |
| `forge_blender_runtime/business.py` | Pure maths for where an object is on every frame: in a palm, handed over, falling under gravity (it tumbles, bounces once and lies still), placed or thrown. |
| `forge_blender_runtime/stagecraft.py` | Building the object (a real CC0 model if we have one, else a built-in or a recognisable stand-in like coins), plus the spill puddle and droplets. |

**Two ideas worth keeping:**
- *Physics is cheap when you write it down:* a drop is `z = z0 + vz*t - 9.81*t*t/2` until it reaches the floor.
  Ten lines make it believable.
- *One source of truth:* the object follows the very poses that are rendered (the same foot-locked track). So the
  hand and the coin can never drift apart.

**The car "drowning in the road":** in the city location the ground mesh sat 12 cm *above* the asphalt and hid the
wheels. A one-number bug that only showed up in pictures. The ground now stays below the road, and the sidewalk is a
real kerb.

### Try it
Write a beat with an object that changes hands, for example "Mia picks up the ball and throws it to Rex", or
"Grandma gives the cake to Leo". Look at the storyboard gate: each character now shows `business`, `object` and `to`.
