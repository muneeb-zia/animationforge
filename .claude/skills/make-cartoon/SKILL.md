---
name: make-cartoon
description: Make an animated kids' cartoon from a brief with AnimationForge, with Claude directing every step and calling the free forge-* MCP servers. Use when the user gives a story idea or asks for a cartoon, animation, episode or kids' Short, or asks to change a film already made here.
---

# Make a cartoon

You are the director. Nothing in this workflow costs money: no API keys, no paid assets, no cloud GPU.

## The pipeline, and which server does each step

| Step | You do | Server |
|---|---|---|
| Story | Write the episode JSON. Run the story review | none |
| Casting | Use the series bible; check the casting sheet for anyone new | forge-blender (`scripts/casting.py`) |
| Blocking and motion | Marks, walks, hand contacts, foot-slide check | forge-motion (`plan_shot`) |
| Animatic | Pacing and overlap check | forge-previs (`render_previs`) |
| Voices | Narrator and characters, lip-sync shapes | forge-audio (`synthesize`, `lipsync`) |
| Stills | Look at each shot before the final render | forge-blender (`shot_still`) |
| Final | Render, sound mix, captions and stickers, QC | forge-blender (`render_shot`), forge-audio (`mix_shorts`), forge-assembly (`assemble`, `burn_captions`, `qc`) |

`scripts/director.py` and `scripts/make_episode.py` speak real MCP to all of these. If the forge-* tools are also loaded
in this session, you can call them directly to test a single step. If they are not, run
`.venv\Scripts\python.exe scripts\write_mcp_json.py`, then start a new session.

## Make an episode

1. Write `config/series/episodes/eNN_slug.json`. Copy `e01_the_red_ball.json`: it uses every feature below.
2. Check it: `.venv\Scripts\python.exe scripts\director.py check <file> --seconds N`
3. Make it: `.venv\Scripts\python.exe scripts\make_episode.py <file>`
   Output goes to `ANIMATIONS_BUILDER/episodes/`: the MP4, a contact sheet, the rehearsal report and a report. A 36 s film
   takes about 15 minutes. It runs as an `episode` job of the product's API (docs/PRODUCTION_LINES.md), on an app it starts
   on port 8010; the same job can be made and reviewed gate by gate in the web app.
4. **Look at the contact sheet before saying it is good.** Then list what is wrong and fix it. Tests never found the flaws
   that real frames found.

To fix one shot cheaply, render stills instead of a whole film: `director.py stills <project> 3,4 --at 0.25,0.6`.
Run it with `DATA_DIR` set to the absolute path of `data/toon` and `FORGE_SKELETON=toon`.

**Rehearse before you render.** `scripts\rehearse.py <episode> --stills "3:0.5,1.2;7:2" --out data/rehearse/x --width 300 --cols 8`
checks every frame for heads, hands and bodies going through each other and renders stills with no voices or app.
The episode job runs the same check before its storyboard gate and refuses the job on a problem (`--force` overrides).
After the preview it also checks walk-throughs: each character at its own size against each prop's real outline. A
character through a prop refuses the job before the final render. Move the mark, or, for a deliberate gag, allow it in
the episode with its reason: `"allow_walkthrough": [{"who": "biscuit", "prop": "lamp", "shots": ["s05"], "why": "..."}]`.
Every finished film carries a quality report (`final/film_report_v<n>.html`): read its verdict with the contact sheet.

**Touching things.** A beat can place a hand: `"reach": {"R": "mimi.hand.L", "L": "mouth"}, "reach_dur": 0.3` (a part such as
`tummy`, `side.R`, `back_low`; `other.part`; `prop:name`; `[x, y, z]`; `{"rel": [x, y, z], "shape": "grip"}`), `"look": "papa"`,
`"hand": {"R": "grip"}`. A hand on a child's shoulder enters the head: use `side`, `back` or `waist`.

**The quality checklist (since 2026-11-14), all enforced by the tools:**
- **Bodies.** Arms and legs are one soft tube each (`PartMesh.soft_limb`), skinned across the elbow, knee, shoulder and hip with
  dual-quaternion skinning, so a limb bends instead of showing two parts. Bump `RUNTIME_VERSION` after any body change.
- **Walking.** Walks and runs are keyed cycles (`gaits.py`: contact, down, passing, up, heel strike, toe-off, pelvis twist,
  arms swinging clear of the body), phased by the ground really covered, settled onto the floor and foot-locked. A walk-in
  never outpaces a walk. Keep dashes short: a toy runs about 3 m/s.
- **Feet on the floor.** Every frame on which a body stands, walks or squats is lowered until its lowest sole touches the
  floor (`footlock.settle`); the clamp stops it sinking; the toon shoe's real heel and toe are the contact points.
  `rehearse.py` measures it on every frame and fails a film whose feet float more than 1.5 cm or sink more than 0.8 cm.
  Hops, rises, tumbles and a library clip's real leap (over 8 cm) stay in the air.
- **Continuity.** `rehearse.py` fails a film when someone jumps more than 0.35 m between two shots of a scene, or two people
  swap sides of the screen across a cut. Start every shot where the last one ended; move people inside a shot, on screen.
- **Props in front of faces.** The renderer hides any set piece that crosses the line from the camera to a face in that
  shot (`sightlines.py`), as a crew would. It reports what it moved (`cleared_from_shot`).
- **Picking up and putting down.** Use the hand nearer the target. Put the toy 0.12 m to that hand's side and 0.18 m in
  front of the feet; `squat`, reach `prop:name` with `"off": [0, 0, 0.04]` (from the top), key the prop into the hand only
  when the reach arrives and let it rise with the hand over 0.2 s. The chest leans in by itself when the arm alone cannot
  reach (`touch.lean_to_reach`). A held prop sits in the fist against the palm (`business.grip_world`), not through the hand.
  `config/series/episodes/e08_tidy_up_time.json` (written by a small generator) does all of this.
- **Faces.** A change of expression happens behind a blink, and the brows lift as a line starts and on a surprise.
- **Cameras for pick-ups.** A `medium` that follows someone who squats becomes a close-up of the top of their head: use a
  `wide` follow or a `two_shot`. A plain `wide` frames every mark in the shot: keep the walks short or the people go tiny.
  A set-up frames everyone wherever they go during it (the far end of an errand too, `marks_during`), so split a long
  errand into a follow and then a two-shot at the cut. A `wide` follow never comes closer than the wide (`amount` under 1
  is ignored there): it shows the feet. Drift slides at most 0.5 m.
- **Walk-throughs.** The animatic's "walks through" warning is a fault, never noise: move the toy or the mark until the
  report has none. The depth of each overlap is in the project's `previs/previs_v1.json` under `overlaps`.

**What full viewings have found.** Look for these in the frames:
- A free camera (`{"at", "pos", "to_pos", "aim", "to_aim", "lens", "to_lens"}`) can stand behind a fence or under a tree. Check its first frame.
- `size`/`subject` set-ups choose their own side and height. For an important face, place the camera by hand on the side the light comes from.
- Say `"caption_at"` and `"caption_dur"`: a caption that fills its shot gives the line away before it is said.
- `"look"` at someone beside you is a profile. Cheat the eyeline towards the lens to keep the face.
- A fast `hop` in a close-up is a smear. Keep it under 0.12.
- The focus follows the aim. Close up, aim at the depth of the eyes, not the middle of the body: 18 cm of miss is 10 px of blur under a metre. `scripts\rehearse.py` prints any camera that misses a face. Lenses under 40 mm get a deeper focus (f/5.6), so use one when a face hops.
- A glowing prop a hand's width from a face burns out the mouth. In a close-up keep its `light` near 0.5 and let its `glow` do the work.
- Frame a wide for its widest moment: a reaching hand, a held string or a fifth person at the edge. A 9:16 frame at lens 26 sees 0.78 m of width for each metre of distance.
- End on a last picture and `{"at": 4.5, "kind": "fade", "dur": 1.5}` in `fx`, not on a cut.

## Who the film is for: ages 3 to 7

- **The voice tells the story.** Most 3 to 5 year olds cannot read. Captions are for parents and sound-off viewing.
- One small problem, one feeling named out loud, one kind idea a child can try today.
- Show the lesson, then say it once in plain words. No preaching, no scolding.
- Ask the child something and leave a real pause ("What would YOU do?"), then show the answer.
- Give it a shape a child can follow and a laugh: imagination vs reality, try, fail, try again, a twist at the end.
- `"pace": "gentle"` (the series default): cuts of about 3 to 5 s. Nothing scary, no flashing, no loud shocks.
- End with an invitation ("Can you share something today?"), not a moral.

## Storyboard vocabulary

Per shot: `scene_id, duration, shot (wide|two_shot|medium|close_up|over_shoulder), angle (low|high|eye),
camera (static|push_in|pull_out|pan_left|pan_right), one_take, caption, beat, characters, dialogue, fx, sfx`.

Per character in a shot: `character_id, mark [x, y], action, emotion, business, object, to, acting`.
- Stand children about 0.5 m either side of the middle. The frame is narrow, so keep it to three people.
- `business` = grab | give | drop | place | throw | use | hold, with `object`. Keep arms free of poses while holding.
- If a line or caption talks about an object, someone must hold it in that shot, starting from the first one.

**Acting:** `{"t": 1.2, "pose": "shock", "face": "shocked", "speed": "snappy", "hop": 0.3, "squash": 0.8, "loop": "tremble", "turn": 20, "mirror": true}`.
Every key but `t` is optional. Change the face at every story beat: that is where the emotion reads.

Poses, faces and loops are defined in `forge_blender_runtime/acting.py` (`POSES`, `LOOPS`) and
`forge_blender_runtime/toonface.py` (`EXPRESSIONS`). A wrong name is rejected with the valid list.

**Stickers (`fx`):** `{"at": 1.0, "kind": "heart", "on": "mimi", "dx": 0.1, "dy": -0.04, "dur": 1.3, "text": "+1", "icon": "ball"}`, or
`"x"`, `"y"` instead of `on`. Kinds are in `services/render/stickers.py` (`KINDS`).

**Sound (`sfx`):** `{"at": 0.3, "tag": "boing", "gain": 0.5}`. Tags are in `services/audio/shorts_audio.py`.

**Sets:** a scene says `"set": "bedroom"` (see `config/sets/`), and can add items with `"add": [...]`. A set is a floor,
walls and items: `prop` (KayKit models, listed in `assets_library/props/index.json`), `shape`, `text`, `crowd`, `light`,
`kit`. Check new ones with `scripts\preview_sets.py <name>`. Use several places in an episode: a change of place gets a
whip pan by itself. A vertical wide shot sees the back wall up to about 5 m, so dress it from 3 to 5 m (`toy_kitchen` shows
how): decor at adult height hides behind the furniture.

**Big comedy:** beats take `"to": [x, y]` (a sprint), `"flip": 1`, `"spin": 2`, `"tip": 86` (topple and stay down).
`"look": "camera"` on a character makes them talk to the child. Add `impact`, `dust`, `speed_lines`, `punch` and `shake`
to `fx` where something lands. Keep a sprint inside the frame: wide shots show about 3 m across.

**The director's camera (`setups`):** a shot lists camera set-ups over one continuous action, so the cut lands mid-run:
`{"at": 2.1, "size": "medium", "subject": "biscuit", "angle": "low", "move": "follow", "follow": "biscuit", "amount": 1.0}`.
Moves (`services/ir/camera_moves.py`): `follow` (runs with a dash; use it for chases, and the dash can then cross many metres),
`crash` (the "wait, WHAT?" zoom), `zolly` (the world warps round a shocked face), `orbit`, `drift`, `crane_down` (opening a place),
`crane_up`, `tilt_up`, `whip`, `push`, `pull`. Vary them: never hold one static wide for a whole shot.

**Gag props (`gags`):** props that change during a gag (`forge_blender_runtime/gagplan.py`): `tower`, `balloon`, `pie`, `jelly`,
`rain_cloud`, `drop_on`, `poof`, `burst`, `bubbles`, and `prop`, the free form: `{"kind": "prop", "shape": "balloon", "on": "mimi",
"keys": [{"t": 0, "pos": [0.2, 0, 0.4], "scale": 0.3}, {"t": 1, "scale": 1, "ease": "snap"}]}`. Each gag makes its own sound on cue.
A `tower` that crashes in one shot is still down in the next: repeat it with the same `at`, plus `"fallen": true, "silent": true`. One that stays up: `"at": 999, "silent": true`.
A running gag pays off better than a new one: Papa keeps the cream on his face for the rest of the film.
**Weather:** `"weather": "snow"` (rain, snow, leaves, petals, fireflies, bubbles).

**Acting voices:** a line can say how it is said: `{"character_id": "mimi", "text": "No!", "emotion": "shout", "at": 1.75}`. Feelings
are in `services/audio/delivery.py`. With no `emotion` it follows the speaker's face at that moment, and the narrator tells it
more gently. `at` lands a gasp on the gag. `scripts\make_voice_refs.py` makes a new character's reference clip.

**The sound of a place:** a named set brings its ambience, its floor's footsteps and its room's echo by itself
(`services/audio/ambience.py`). A scene may set `"ambience"`; a shot may add `"ambience": ["rain"]`. Music follows the story: a sad
lead gets a tender pad automatically, and a shot can say `"music": {"mood": "tender", "level": 0.6}`. Level 0 is a real silence.

**A sung song:** make takes with `tools/music/make_song.py` (ACE-Step 1.5), let a person choose by ear, copy the chosen one under
`assets_library/audio/songs/`. The episode names it once (`"song": {"file": "audio/songs/x.wav", "air_left": 0.35, "fx_left": 0.55, "asset": "...", "license": {...}}`)
and a shot sings part of it: `"sing": [{"src": [10.0, 19.6], "at": 7.6, "fade_in": 0.3, "fade_out": 0.6, "gain": 0.9}]`. Sing only where nobody speaks.
`"sung": false` is an instrumental bar; `"music_back": false` keeps the film's own music away after it. The AI song must be disclosed when the film is shared.

**A faceless documentary Short** (history, science, mysteries, no presenter) is a different format: write `config/faceless/<slug>.json` (copy `krakatoa.json`), look at
`scripts\make_faceless.py <file> --stills --quick`, then run it without flags. Every cut and blast is tied to a spoken word (`"until": {"line": 1, "word": "exploded"}`). Check every
fact against a good source and leave out the famous numbers the sources dispute. Worlds are in `forge_blender_runtime/docshots.py` and `docworlds.py`: `sea` (island, eruption, ship, tsunami), `globe` (NASA maps, travelling `rings`, `route`, `pins`, `cme`), `barograph`, `sun`, `aurora`, `telegraph`, `strata`, `capsite`, `gears` (bronze, corroded, xray), `seabed`.
In a shot's `doc` anything named `x_u` is a fraction of the shot and `blast_word`, `flare_word` name a spoken word. In a caption, `*word*` stays red. `cards` put numbers on the screen (`"count": [0, 4800]` runs them up). `look` gives each film its own colour, so a channel does not look templated. End on a line that runs into the first one, so the Short loops.

**Check the sound:** `scripts\hear.py film.mp4 --timeline <project>/timeline_v1.json`. You can't hear the film: this is
how you know each line was said, and on time. A one-word pet noise may read as wrong; that's fine.

## Rules

- Zero cost. CC0, MIT, Apache or OFL only. No AGPL or GPL code copied into the product, including OpenMontage.
- Original characters only. Never copy a reference video's characters, names or gags.
- Do not stop or restart an app you did not start. The user's own app runs on port 8000.
- Report honestly: what you looked at, what is still weak, and anything not verified.
