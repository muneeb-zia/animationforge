---
name: make-short
description: Make a faceless documentary YouTube Short (history, mysteries, true events) with AnimationForge, with Claude directing and the free forge-* MCP servers doing every step. Use when the user gives a true story, asks for a Short or a faceless video, or asks to change a Short already made here.
---

# Make a documentary Short

You are the director. You write one JSON file and look at what comes back. The tools paint, film, speak, mix, cut and check. Nothing costs money and no picture or sound is made by hand.

| Step | You do | Server and tool |
|---|---|---|
| Story | Research, write `config/faceless/<slug>.json`, run the review | `make_faceless.py --check` (`services/story/doc_short.py`) |
| Pictures | Look at the sheet, rewrite any bad prompt or change its seed | forge-comfy `paint_plates`, forge-plates `depth_maps`, `check_plates`, `plate_sheet` |
| Shots | Look at stills where a shot is doubtful, and at every moving shot | forge-plates `plate_still`, `render_plate`, `check_take`, `finish_clip`; forge-comfy `animate_plate` for real motion |
| Voice | Read the heard report | forge-audio `synthesize`, `align_words` |
| Music | Name the mood | forge-audio `pick_music`, `mix_shorts`, `voice_over_music` |
| Finish | Look at the contact sheet | forge-assembly `assemble`, `mux`, `grade`, `burn_captions`, `fit_for_upload`, `contact_sheet`, `qc` |

`scripts/make_faceless.py` speaks real MCP to all of these and does no media work itself. Everything already done is reused, and a changed prompt repaints only that picture. The filming is `services/story/doc_film.py`, which the product's API also runs as a `documentary` job with review gates (pictures, takes, finished cut; docs/PRODUCTION_LINES.md): `--api` makes the film that way, on an app it starts on port 8010.

## Make one

```
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\<slug>.json --check
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\<slug>.json --voices
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\<slug>.json --plates
.venv\Scripts\python.exe scripts\make_faceless.py config\faceless\<slug>.json
```

`--plates` takes about two minutes a picture on the 4 GB card, so run it in the background. Open `data/projects/faceless-<slug>/plates_sheet.jpg` and judge every picture. `check_plates` only finds the extremes. A film takes a further 10 to 15 minutes.

## The file

```json
{
  "slug": "flannan", "title": "...", "description": "...", "tags": ["#history", "#shorts"],
  "sources": ["https://...", "https://..."], "pinned": "A question for the comments",
  "era": "1900",
  "music": {"mood": "mysterious"},
  "look": {"gamma": 1.0, "contrast": 1.03, "saturation": 0.95, "shadows": [-0.02, 0.0, 0.03]},
  "plates": {"door": {"prompt": "A heavy weathered door...", "seed": 100}},
  "lines": [{"text": "Spoken words.", "caption": "Spoken *words.*", "lead": 0.15}],
  "shots": [{"picture": "door", "until": [0, "and"], "move": "crash_in", "weather": ["rain"]}]
}
```

- **lines**: `text` is what the narrator says, with numbers written as words. `caption` is what the screen shows, `*word*` in red, one or two a line at most.
- **until**: `[line, word]`, `[line]` for the end of that line, `null` for the end of the film.
- **move**: `crash_in`, `push_in`, `slow_push`, `pull_out`, `drift_left`, `drift_right`, `rise`, `sink`, `vertigo`, `hold`. Leave it out and the tools choose. `amount` scales it.
- **weather**: `rain`, `light_rain`, `snow`, `mist`, `sea_spray`, `haze`, `dust`, `embers`.
- **motion**: `"motion": "Long slow swells move gently. The light does not change. The camera holds still."` replaces the camera move with real video made from the picture (Wan 2.2, forge-comfy `animate_plate`, then forge-plates `finish_clip`). It costs about three minutes of machine time per second of shot, so use it where things naturally move: sea, ships, flags, rope, smoke, fog. Keep depth camera moves for rooms and objects. Say what moves gently and what stays the same. Words like spray, burst, flash or flicker make the model invent sudden foam and light, and the review flags them. `seed` tries another take. `check_take` refuses a take that blew up or melted, and the script then tries the next seed by itself, up to three takes; the run's report lists in `look_at_takes` any shot with no clean take, and any kept take the check *doubts* (stripes or smeared colours too faint to refuse on: a Wan take once broke an island into blocks and streaks that every refusal passed). It passes smaller faults, such as a sail that appears or a ship that comes closer when it should go away, so look at the start, middle and end of every moving shot. Shots over about 2.8 seconds went wrong most often, and dim interiors melted, so use a depth move for those.
  Ask only for motion the picture already allows: Roanoke's rowing boat lay on the sand while the motion said it rowed in,
  and every take melted or grew pale blue orbs. `check_take` now also refuses a smooth new shape the picture never had
  (an orb or a ghost object), but it still cannot see a wrong kind of plane or a ship going the wrong way: look.
  A take that passes `check_take` is also shown to the picture critic (forge-plates `look_for_people`, Qwen3-VL-2B on the
  CPU, about a minute): if a person walked into a plate that has none, the take is refused (Wan walked a man into Flight
  19's empty ocean). The critic is trusted with that one question only: in R&D it missed modern headphones, a modern bed,
  garbled dials and ships on dry land. Its verdict is kept beside the clip as `<clip>.people.json`.
- **engine** on a plate: `"engine": "flux2_klein"` paints it with FLUX.2 [klein] 4B (Apache 2.0, 4 steps, about 30 s)
  instead of Z-Image Turbo (about 75 s). Head to head on the plates that went wrong (2026-11-15): Z-Image drew the better
  aircraft (formation, parked planes, flying boat); klein drew the better period ships and the one single-engine plane
  Z-Image kept doubling into a twin. Both put wheels down in flight and paint a year from the prompt as text on a fuselage:
  try 3-4 seeds of each on a hard plate and choose by eye. Say the insignia outright ("a white star on a dark blue circle
  with white bars, no red") or 1945 planes get 1941 markings. klein repaints a chosen seed exactly; Z-Image (int8, offloaded
  on 4 GB) did not, so install a chosen Z-Image candidate with forge-comfy `upscale_plate` instead of trusting its seed.
- **empty scenes**: give an empty sea or sky a camera move and `water`, never `motion`. Asked to keep the sea empty, Wan
  walked a man in, then raised an island on the horizon with a hard band across the sky.
- **sound**: the Shorts mix as a documentary (`mix_shorts(style="documentary")`): the music dips 7 dB under the narrator,
  breaths under 1.2 s are bridged so it never surges between phrases, no saturation, 20 dB under the voice. The narrator is
  calmer than before (exaggeration 0.35, natural speed). The old mix, 13 dB of pumping, sounded "too much".
  `pick_music` starts a track at its steadiest stretch (`score.steady_start`): from 0:00, Long Note Four burst into
  high strings 10 s in, 20 dB louder, and the user heard "a sudden high violin". `documentary_bed` holds any swell to
  3 dB and cuts the highs 6 dB above 3 kHz. A saved `music.json` without `"start_rule": "steady"` is picked again.
- **sky** (clouds drift), **lightning** `[0.2]` (fractions of the shot), **lamp** (flicker), **shake**, **dim**, **focus**.
- **people** on a plate (`"people": true`) allows a figure in that one picture. Ask for him seen from behind or far off and say "His face is not visible": the model draws faces badly.
- **3D version**: a shot can be `{"view": "hero", "until": [0, "and"], "weather": ["rain"], "lightning": [0.2]}` instead of a picture. It is filmed in Blender in the 3D world (`world`, default `isle`: the Flannan Isles), with rain and mist laid on by forge-plates `lay_weather`. Views are listed by `forge_blender_runtime.docisle.views()`; `"room:beds"` is one of its rooms. `config/faceless/flannan_3d.json` shows them all. A 3D film needs no plates: the same script, music and cuts work for both looks.
- **real cars and places in 3D**: `{"world": "moon"|"porsche"|"benz"|"catseye"|"snowstory"|"flystory"|"pondstory", "view": "...", "until": [...]}`. Each world's `views()` lists its views. Look at stills before filming; a changed view needs a new `"take"` number, or the old clip is reused.
- **real photographs and film**: a plate can be `{"photo": "apollo/...jpg", "centre": [x, y], "zoom": n}`, and a shot `{"film": "apollo/...mp4", "from": s, "frame": [l, t, r, b]}`. Install them with `scripts/fetch_archive.py` and `scripts/fetch_models3d.py`; add a new one to `config/archive.json` or `config/models3d.json` with its licence and credit.
- **score**: `{"piece": "open_road"|"snowflake"|"first_flight"|"moonlight", "sections": [{"style": ..., "until": [...]}]}` writes music to the film's own cuts (forge-audio `write_score`). Use it in place of `music`.
- **`"style": "story"`**: a storybook cartoon: characters with their own voices (`"who"`, `"voice"`), moving mouths, `sfx` and `ambience`. See docs/GUIDE_SHORTS_2.md.
- **resolution**: `[864, 1536]` films three times faster than 1080x1920; the finish scales it up.
- **water** `{"from": 0.7, "left": 0.4, "amount": 4}` ripples only that part of the painted picture (fractions of it, read off the plate sheet). Never put it over a hull, railing or anything solid, because it melts.
- **music** moods: `mysterious`, `tense`, `ambient`, `sad`, `tragic`, `wonder`, `calm`, `curious`. `avoid` lists piece ids the last films used.

## What keeps people watching

- The question in the first line, on screen within three seconds. A new picture every two or three seconds.
- Clues in order, each short. The last line turns back to the first, so it loops.
- Stories with places and objects and no people on screen. The model draws people badly.

## Rules

- Check every claim against good sources and leave out anything disputed.
- Keep the film under a minute. YouTube blocks worldwide any Short over a minute that gets a Content ID claim, even a false one on CC music. The review estimates the length at the calm narrator's 2.85 words a second. The script also stops right after the voices if the real length is over 60 s, before any filming. Cut lines after the last moving shot: changing an earlier line's length changes every later moving shot by a frame and pays for new takes.
- One piece of human-composed music from start to finish. No whooshes, booms, drones or dropouts. The review refuses them.
- CC-BY music needs its credit in the description. The upload text includes it.
- Tell the user to set AI use to Yes in Studio. Never upload for them.
- You cannot hear the film. Say so, and report the measured levels and what whisper heard.
- Look at the plates and the contact sheet before calling it good. Tests never found what real frames found.
