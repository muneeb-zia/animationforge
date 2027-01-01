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
| `moon_in_the_pond` | The chick breaks the moon in the pond, and learns to leave it alone | A night pond: real ripples, reflections, a frog with a deep voice |
| `cats_eyes` | Percy Shaw, a Ford Model T and the cat behind the road stud, 1934 | 3D fog, a hill road, our own cat, close-ups of a mechanism |

## 1. Vehicles (`forge_blender_runtime/carstage.py`)

`config/models3d.json` lists each model with its address, SHA-256, licence, author and credit line, and how it stands:
which way it faces, its true size, where its wheels are, and what its paints should become. `load_vehicle` finds the wheel
parts from the hub positions and puts each wheel on its own axle; `drive` turns them by the distance travelled, steers the
front ones along the path and tips the body with the ground. A film never sets a wheel's turn by hand.

A shot can say what waits for a word: `"cues": {"iron": [8, "iron"]}` gives the world the moment that word is spoken, in the
shot's own seconds. In `cats_eyes` the rubber and the iron arrive on their names, and the eyes light up on "cat".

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

Words must not cover a face. `"captions_y"` sets their height for the film (0.63, or 0.745 in a story, just above the Shorts
title), and the same key on one line moves only that line. Check it on the finished film: a character who starts low or
far away may stand right behind the words.

The sound of a place (`"ambience": [{"place": "forest", "night": true, "level": 0.35, "until": ...}]`) has a `level`. If the log
says the music will not reach its distance under the voice however far it is turned down, the place is too loud, not the music.

The look (`fluff.py`, `snowstory.py`, `flystory.py`): Pom's down is 92,000 single strands shaded with his skin's normals, which is what
makes it look soft, and it lags behind his movements. The meadow is 110,000 blades made the same way. Fir trees are
pictures of scanned ones: real needles cost 4 GB.

**Water at night (`stillwater.py`).** The moon is a picture in the sky shader, and the pond is a mirror whose surface normal
comes from rings: each is `(x, y, when, how strong)` and runs outwards, slows and fades. Nobody animates the reflection. A touch
breaks the moon because the mirror is no longer flat, and it heals because the rings die down. `whole(rings, spot, t)` says how
unbroken it is, so the light on a face can follow. Lamps that are only there to light a character must not shine in the water:
set their `specular_factor` to 0.

**Soft skin from simple shapes (`plip._melted`).** A list of ellipsoids becomes one smooth body. The frog and the tabby in
`catseye.py` are made this way, so neither needs a downloaded model; the cat's coat is the same strand system as Pom's down.

## 4. Music written to the cuts (`services/audio/storyscore.py`)

`"score": {"piece": "snowflake", "sections": [{"style": "melt", "until": [8]}, ...]}` writes the film its own music.
The voices decide how long each section is; the composer fits whole bars to it by bending the tempo a little, so a change
of mood lands on a cut and on a bar line. Pieces: `snowflake` (a waltz in G), `first_flight` (C major: a strut, every try a
step higher, then the tune as wide as the sky), `moonlight` (a lullaby in F that falls apart and is left alone until it is
whole) and `open_road` (an engine note in D minor that turns major). It is played with VSCO 2 samples (CC0), so no film needs a music credit or risks a claim.

## 5. What a frame costs (RTX 3050, 4 GB)

Render time is pixels times samples. Raytracing is almost free outdoors and in the office; the dark garage, where the whole floor
reflects, costs four times as much.

| Size, samples | Seconds a frame |
|---|---|
| 1080x1920, 16 | 4.8 |
| 864x1536, 12 | 1.4 |
| 864x1536, 16, raytraced garage | 3.1 to 6.8 |

So a film is made at 864x1536 (`"resolution"` in the file) and the finishing step scales it up. The difference is hard to
see on a phone; the 3x is not. A second Blender beside a running film makes both about three times slower.

**Memory is the real limit (16 GB).** The voice model takes some 7 GB while it speaks. With a render beside it, fifteen lines took
sixteen minutes. So give the script several films at once and it records all the narration first, in one session:

```
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\one.json config\faceless\two.json
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\one.json --voices      # only the narration, to know the length
```

## 6. Lessons from looking at frames

- **An open car cannot drive itself.** The first drafts of the 1888 film had an empty bench. Three figures seen from
  behind (`riders.py`) fixed it, and leave the real people's faces alone.
- **Spring has to be a reward.** The first meadow was a photograph of leaf litter under a dark sky. Single blades, small
  invented flowers and the same forest behind as in winter made it the best scene in the film.
- **Look straight at the sun once.** Every sky photograph was turned half a circle away from the lamp that plays the sun,
  so sunsets were filmed facing the dark side of the sky. Four test frames per sky showed it; the numbers are in `SKY_SUN`.
- **A wall is not a floor.** A scan laid flat smears down a wall into stripes. Pass `upright=True` to `scanned`.
- **Numbers are spoken as several words.** Whisper writes "11.2" for "eleven point two", and a cut on "eleven" came 0.8 s
  early. `services/audio/align.py` now spells decimals, shares the time between their words, and reads a number the way the script
  does ("911's" is "nine eleven's").
- **Walk every path once.** Pom ran straight through a tree stump. Two frames of each shot, early and late, show it.
- **Whoever speaks shows their face.** Lying flat on his back he said his best line to the sky.
- **A story is bright to the corners.** The documentary finish leaves the corners a third of their light. `"grade": "soft"` (the
  default for a story, and right for a sunny day) hardly touches them. `"look": {"edges": "PI/6.5"}` gives a finished film its corners back.
- **Look at the finished film, not only the shots.** ffmpeg's `eq` rounds both colour channels down whenever it changes the
  saturation, so every film came out a little green. `services/render/grade.py` does it as a matrix now, resizes with exact
  rounding, and writes the HD colour standard (BT.709) into the file. A test passes a grey card through every finish.
- **Read what was heard, not only the score.** "Don't go!" was spoken as "Go, go, go!". Very short lines go wrong most often; give
  them a few more words. The script prints what a doubtful line sounded like.
- **Snow has to go from everything at once.** A time-lapse where the ground turned green and the stump stayed white looked
  like a mistake.
- **Shut eyes need lashes** or they read as blank balls; a worried brow is up at the *inner* end, and the other way round
  he looks cross.
