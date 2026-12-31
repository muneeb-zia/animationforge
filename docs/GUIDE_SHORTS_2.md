# Guide: Shorts phase 2, real cars, real footage and storybook cartoons

A documentary Short used to be painted pictures with a moving camera. It can now also be filmed: with a real car's 3D
model in a 3D place, with a real photograph or a piece of archive film, and with characters who act and speak. Everything
still goes through one file and one command:

```
.venv\Scripts\python.exe scripts\fetch_models3d.py          (once: the cars, checksums verified)
.venv\Scripts\python.exe scripts\fetch_archive.py           (once: NASA photographs, film and terrain)
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\moon_cars.json
```

| Film | What it shows | Kinds of shot |
|---|---|---|
| `moon_cars` | The three rovers left on the Moon | 3D scenes on real landing-site terrain, NASA photographs, 16 mm film |
| `line_911` | How one pen line kept the Porsche 911 alive | 3D garage, office, wall chart, x-ray and open road |
| `bertha_benz` | The first long drive by car, 1888 | 3D country roads, close-up repairs, period figures |
| `snowflake_who_stayed` | A chick, a snowflake, and a spring flower | A storybook cartoon with voices and moving mouths |
| `one_whole_second` | The same chick learns to fly, for one second | Physical comedy: jumps, falls, a somersault, a bee |

## 1. Vehicles (`forge_blender_runtime/carstage.py`)

`config/models3d.json` lists each model with its address, SHA-256, licence, author and credit line, and how it stands:
which way it faces, its true size, where its wheels are, and what its paints should become. `load_vehicle` finds the wheel
parts from the hub positions and puts each wheel on its own axle; `drive` turns them by the distance travelled, steers the
front ones along the path and tips the body with the ground. A film never sets a wheel's turn by hand.

A model from the internet is untrusted data. The installer checks the size and checksum, writes only into its own folder,
and nothing in the file is run.

## 2. Real photographs and film (`services/render/archive.py`)

- `"plates": {"repair": {"photo": "apollo/as17-137-20979.jpg", "centre": [0.5, 0.5], "zoom": 1.5}}` crops a photograph
  to 9:16 round a point. It then moves like any painted plate.
- `{"film": "apollo/a15_16mm_1110.mp4", "from": 30, "frame": [l, t, r, b], "speed": 1.0}` cuts a piece of film; `frame` is
  the part of the picture to keep, so that black borders and sprocket holes stay out.
- The upload text says which parts are real and which are made.

## 3. A storybook cartoon through the same pipeline

`"style": "story"` changes the defaults: a warmer narrator, rounder captions, sound effects and ambience allowed, and
"Made for kids" in the upload text. A line can belong to somebody: `"who": "lumi", "voice": {"pitch": 1.3, ...}`. The
finished voices are measured, and each speaker's mouth moves with their own words (`doc["speech"]`).

The look (`fluff.py`, `snowstory.py`, `flystory.py`): Pom's down is 92,000 single strands shaded with his skin's normals, which is what
makes it look soft, and it lags behind his movements. The meadow is 110,000 blades made the same way. Fir trees are
pictures of scanned ones: real needles cost 4 GB.

## 4. Music written to the cuts (`services/audio/storyscore.py`)

`"score": {"piece": "snowflake", "sections": [{"style": "melt", "until": [8]}, ...]}` writes the film its own music.
The voices decide how long each section is; the composer fits whole bars to it by bending the tempo a little, so a change
of mood lands on a cut and on a bar line. Pieces: `snowflake` (a waltz in G), `first_flight` (C major: a strut, every try a
step higher, then the tune as wide as the sky) and `open_road` (an engine note in D minor that turns major). It is played with VSCO 2 samples (CC0), so no film needs a music credit or risks a claim.

## 5. What a frame costs (RTX 3050, 4 GB)

Render time is pixels times samples; raytracing is almost free on these scenes.

| Size, samples | Seconds a frame |
|---|---|
| 1080x1920, 16 | 4.8 |
| 864x1536, 12 | 1.4 |

So a film is made at 864x1536 (`"resolution"` in the file) and the finishing step scales it up. The difference is hard to
see on a phone; the 3x is not. A second Blender beside a running film makes both about three times slower.

## 6. Lessons from looking at frames

- **An open car cannot drive itself.** The first drafts of the 1888 film had an empty bench. Three figures seen from
  behind (`riders.py`) fixed it, and leave the real people's faces alone.
- **Spring has to be a reward.** The first meadow was a photograph of leaf litter under a dark sky. Single blades, small
  invented flowers and the same forest behind as in winter made it the best scene in the film.
- **Look straight at the sun once.** Every sky photograph was turned half a circle away from the lamp that plays the sun,
  so sunsets were filmed facing the dark side of the sky. Four test frames per sky showed it; the numbers are in `SKY_SUN`.
- **A wall is not a floor.** A scan laid flat smears down a wall into stripes. Pass `upright=True` to `scanned`.
- **Numbers are spoken as several words.** Whisper writes "11.2" for "eleven point two", and a cut on "eleven" came 0.8 s
  early. `services/audio/align.py` now spells decimals and shares the time between their words.
- **Snow has to go from everything at once.** A time-lapse where the ground turned green and the stump stayed white looked
  like a mistake.
- **Shut eyes need lashes** or they read as blank balls; a worried brow is up at the *inner* end, and the other way round
  he looks cross.
