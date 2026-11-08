# Guide: kids' cartoons with our own toy characters

Read this after `GUIDE_SHORTS_1.md`. It covers what changed, why, and how to make your own episode. Everything here is
free and runs on the RTX 3050.

## 1. Make a film

```
.venv\Scripts\python.exe scripts\make_episode.py config\series\episodes\e01_the_red_ball.json
```

That one command starts its own copy of the app on port 8010, runs every step, and puts the MP4, a contact sheet and a
report in `ANIMATIONS_BUILDER/episodes/`. Give it several files to make a batch. Your own app on port 8000 isn't touched.

## 2. The characters are built, not downloaded

`forge_blender_runtime/toon.py` builds each character from rounded shapes, each one fixed to a single bone. This is
called **rigid skinning**, the way a real toy is made. Nothing can stretch or clip, and the whole body can squash and
stretch.

It uses the same 21-bone skeleton as before. That was the key decision: every walk, foot lock, hand contact and QC check
we'd already built still works, and only the body changed.

**The series bible** (`config/series/mimi_and_biscuit.json`) describes the cast: head shape, hairstyle, outfit, voice,
personality and catchphrase. Change a line and the character changes in every episode. A character with no design still
gets a sensible one from its age and gender.

To see the cast: `scripts\casting.py config\series\mimi_and_biscuit.json --out data\casting`

## 3. The face is a painting that swaps

A face isn't 3D geometry. It's five transparent image layers on the front of the head: eyes, brows, mouth, extras (blush,
tears, sweat) and decal (lashes, freckles). Each layer is an **atlas**, one big image holding many small drawings.

To change expression, the shader moves to a different drawing. Nothing morphs: the face snaps. Stop-motion and cut-out
cartoons work the same way, and the snap is what makes a feeling read instantly on a small screen.

`services/render/face_atlas.py` draws every face in code, so there's no licence to track and any face can be redrawn.
`forge_blender_runtime/toonface.py` holds the 35 expressions. Each one is a single row in a table, so adding one is easy.

## 4. Acting: pose to pose

Motion capture is good at walking and bad at comedy, because everything drifts. A cartoon hits a clear shape, holds it,
and snaps to the next one. `forge_blender_runtime/acting.py` does this with what animators learn first:

- **Anticipation:** a small move the opposite way first.
- **Overshoot and settle:** it goes a little too far and comes back.
- **Hold:** long enough to read, with breathing underneath so it never looks dead.
- **Squash and stretch:** on jumps and landings.
- **Face before body:** the face changes a frame early, so the thought seems to arrive first.

Walks still come from motion capture, so the feet stay planted. Arms holding something ignore poses, so a gag can't pull
the ball out of a hand. A storyboard with no acting still gets a sensible default performance.

## 5. Stickers stay with the character

Hearts, question marks, "+1 FRIEND!" and confetti are drawn after the render (`services/render/stickers.py`). That keeps
their colours exact, and changing one never re-renders a shot.

To make a heart follow a head, `services/render/overlays.py` works out where the head is on screen using the same motion
and camera the render used. It's plain maths, so it doesn't need Blender.

## 6. Made for ages 3 to 7

- **A narrator tells the story.** Most 3 to 5 year olds can't read, so captions alone won't do. The narrator is a voice
  with no body (`offscreen`).
- **Gentle pacing.** `"pace": "gentle"` cuts about every 3 to 5 seconds instead of every 2. This is a judgement call:
  check it against real children and real analytics.
- **It asks, then waits.** "What would YOU do?" followed by a real pause.
- **Softer sound.** Almost no whoosh on cuts, softer pops, and the voice comes first.

## 7. Any place a story needs, with no new code

A set is plain data. `config/sets/bedroom.json` lists a floor, walls and items, and `forge_blender_runtime/compose.py`
builds it. An item can be:

- **a prop** from the 235 CC0 KayKit models (`"prop": "bed_single_A"`);
- **a shape** in any colour (`"shape": "ball"`);
- **3D lettering** (`"text": "STAR SHOW"`);
- **a crowd** of toy spectators (`"crowd": {"rows": 3, "cols": 14}`), linked copies, so hundreds cost almost nothing;
- **a coloured light**, or one of the built-in builders (trees, clouds, a playground).

An episode names a set (`"set": "playground"`) and can add to it (`"add": [...]`). See them all without making a film:
`scripts\preview_sets.py`.

This is our answer to writing a new Blender script for every video. You keep that freedom, but as data that is checked
before Blender starts: a wrong prop name is a clear error with suggestions, and no item can touch a file. It's repeatable,
and each shot can be cached.

## 8. Big physical comedy

Beats can move the whole body: `"to": [x, y]` is a cartoon sprint, `"flip": 1` a somersault, `"spin": 2` two turns, and
`"tip": 86` topples over and stays down. Effects drawn after the render add the impact: `impact`, `dust`, `speed_lines`,
and three that move the whole picture: `punch` (a snap zoom), `shake`, and `whip` (a sideways smear at a change of place,
added automatically).

Characters can also talk to the child watching: `"look": "camera"`.

## 9. Listening to a film we can't hear

`scripts\hear.py film.mp4 --timeline timeline.json` transcribes the sound with whisper.cpp and checks every scripted line:
was it said, and did it start on time? It caught a real problem: "Mine, mine, mine!" came out as mush, so Mimi got a new
voice. It's a check only: nothing in a film comes from it.

## 10. Colour: what the tests taught us

Blender's usual film-like colour setting (AgX) gently washes out bright reds and blues. That's great for a film and wrong
for a toy. So toy films use the **Standard** setting with lower exposure, plus a brighter sky and clouds so they don't go
grey. We also tried several settings side by side and found that grain on the skin came from too few **shadow rays**.

## 11. Lessons from looking at real frames

Each of these came from looking at frames. Tests didn't catch any of them.

| What we saw | Cause | Fix |
|---|---|---|
| Only one body part visible | A mesh operation invalidated earlier parts | Build shapes vertex by vertex |
| Hair colour on the whole body | The cut operation clears the marker we used | Don't track at all: new geometry inherits its material |
| Puppy taller than the children | Creatures used the adult size | Pet-sized scale |
| Face invisible during a hand-over | Characters turned fully side-on | Toy characters never turn past 50 degrees |
| Giant flower blocking a close-up | Tall flowers between camera and actors | Flat daisies in front, tall flowers behind |
| Hands floating around the ball | The hold pose was measured for big boxes | A narrower hold: palms touch the ball |
| Grey sky | Lowering exposure dimmed everything | Brighten the sky and clouds to match |
| Captions lingering over the next shot | Joining shots by re-encoding lost a frame per shot (0.34 s by the end) | Join with a stream copy: every frame kept |
| Kitchen props failing to load | Their full path passed Windows' 260-character limit | Keep the models in a short folder |
| Empty lower half of the frame | The camera stood at adult height | A child's-eye view, aimed above the group |
| A spectator blocking the lens | The crowd stood between the camera and the stage | The crowd stands behind the performers |
| "Mimi's best ball!" with no ball | Nothing said she was holding it in the first shot | Give the object `business: hold` from the first shot it is talked about |
| A cookie cropped out of the frame | The hold was at belly height and the cookie was shrunk to suit short arms | One-handed holds come up beside the chin, and the object is cartoon-big |
| People talking with their eyes shut | The `smile` face has closed, contented eyes | Eyes open by themselves while a character speaks |
| A bowed head hidden under a cap | Sad poses tipped the head far forward | Chin up: the body tells the feeling, the face stays visible |
| An arm across the face | The pointing arm was raised past the head | It points at the other character, clear of the face |
| A flat lawn | The grass pattern ran over the whole 90 m ground, so one patch filled the frame | Measure it in metres, and add low tufts and flat flowers in the foreground |
| A bare wall above the kitchen | Decor was at adult height, behind the cabinets, but a vertical wide shot sees the wall up to about 5 m | Dress the wall from 3 to 5 m: a sign, windows, bunting, hanging lamps |

## 12. Voices that act

Each character's voice now comes from **Chatterbox** (MIT), which can act a line: its `exaggeration` setting moves from
flat to dramatic. It needs old versions of some Python packages, so it lives in its own Python under `tools/voice` and
forge-audio talks to it as a separate process. If it's missing or fails, Kokoro says the line and the film still gets made.

To rebuild the engine:

```
py -3.11 -m venv tools\voice\.venv
tools\voice\.venv\Scripts\python -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
tools\voice\.venv\Scripts\python -m pip install chatterbox-tts
```

The model (about 3 GB) is cached in `models/chatterbox`, and the first run downloads it. `HF_HOME` must point there for that
one run; after that the engine works offline. It needs 3.8 GB of the RTX 3050's 4 GB, so it can't run alongside Blender. The
worker exits a few seconds after its last line, and the render then has the memory.

- **How a line sounds** is a table in `services/audio/delivery.py`. Sad is slower, lower and quieter. Excited is faster, higher
  and louder. A line takes its feeling from its own `emotion`, else from the speaker's face at that moment.
- **Who sounds like whom:** `scripts/make_voice_refs.py` makes a reference clip from each character's Kokoro voice, so no real
  person's voice is cloned, and a child's reference clip gives a child's pitch without pitching the result.
- **Speed:** about 25 to 30 s per line on this PC, so a film with 20 lines spends about 10 minutes on voices. Results are cached.

## 13. Every place has its own sound

`services/audio/ambience.py` gives each set layers of real CC0 recordings (birds, waves, crickets, a street, a crowd) and
sounds synthesised in code (room tone, a fridge, a simmering pot, a clock, wind). A low-pass filter makes birds sound as if
they're outside the window. On top of that, a voice picks up the echo of the room it's in, the narrator stays dry, a run gets
footsteps for that floor (grass, wood, tile, stone, sand, snow), and music follows the story: a sad lead gets a tender pad.

## 14. A director's camera, props that change, and weather

`services/ir/camera_moves.py` turns `setups` into camera keys, one per frame, so stickers and QC read the same path as the render.
A follow camera can cross many metres, and the world rushes past. The body's dash and the camera use the same function, so
the character can't drift out of step with it.

`forge_blender_runtime/gagplan.py` works out where every piece of a gag is on every frame in pure Python, so it's tested without
Blender. Weather uses the same system. To add a gag, add a function there that returns tracks; `gags.py` draws them.

## 15. Real car models on a mountain pass

```
.venv\Scripts\python.exe scripts\make_car_clip.py ae86 --seconds 24
```

Put a downloaded model in `assets_library/cars/<name>/` (glTF, GLB, FBX or OBJ). `forge_blender_runtime/carfit.py` finds its wheels by
shape, and `carimport.py` puts it on the same rig as our built car, so the drift, smoke, skid marks and sound all work. If it
faces the wrong way or its lamps are misplaced, add a `car.json`: `{"title", "author", "license", "url", "length_m": 4.2, "forward": "-y",
"head": [x, y, z], "tail": [x, y, z]}`. The credit goes into the film's licence file.

**Check the rights before publishing.** A free licence on a model only covers the modeller's work. A real car's name and design,
and any show's characters, belong to their owners. This route is set up for private tests.

`forge_blender_runtime/touge.py` dresses the road as a pass: worn asphalt, a concrete retaining wall, a forest bank, and a blue-hour sky.

## 16. Limits

See the honest list in `docs/RESEARCH_TOOLS_AND_MCPS.md` and in the project's latest report. In short: the look is stylised
and doesn't aim for Pixar-level realism, child voices are modelled on pitched-up adult voices, and Claude can measure a voice
but can't judge it by ear.
