# Guide: MVP 2 (real characters, and Claude directing every step, for free)

Read this after `GUIDE_CLAUDE_DIRECTOR.md`. MVP 2 changes the two things that limited every film so far:
- **who directs:** the small local model is replaced by Claude, working in the chat at every step;
- **who acts:** the toy characters are replaced by real, rigged characters.

Nothing in MVP 2 costs money. Here is what changed and why.

---

## 1. The workflow

You give the brief. Claude (in a Claude Code session, on your normal subscription) does the rest:

| Step | What Claude does | Which free MCP server does the work |
|---|---|---|
| Story | Writes the storyboard: hero object, actions and reactions, camera shots, dialogue. Runs the story review and fixes it. | (none: no model is called) |
| Casting | Reviews each character's body, hair, outfit, colours and accessories. | forge-blender |
| Sets and objects | Picks the location and the 3D models for story objects. | forge-blender (+ free Poly Haven models) |
| Shot planning | Clips, walks, hand contacts, foot-slide check. | forge-motion |
| Shot checks | Stills of each shot at its key moments; fixes what reads wrong. | forge-blender |
| Preview | Full-length animatic; pacing and collisions. | forge-previs |
| Voices and sound | Voices, lip-sync shapes, music, loudness mix. | forge-audio |
| Final | Render, captions, QC report, licence list; final frames reviewed. | forge-blender, forge-assembly |

Switches (in `.env`, or as environment variables for `run.bat`):
- `STORY_MODE=director`: no story model is called and Ollama is not used anywhere.
- `FORGE_SKELETON=kit`: the new characters.

`scripts/director.py` is the director's console:
- `new`, `check`, `story`: start a project, check a storyboard, put it in;
- `look`: contact sheets of any step;
- `stills`: plan single shots and render stills of them;
- `select`, `approve`, `reject`: decide at each gate.

`scripts/write_mcp_json.py` writes `.mcp.json`, so the five servers also show up as tools in the chat. They get the same cleaned environment the app gives them, and no keys.

ComfyUI is off the main path: its 2D concept images did not match the 3D characters, and it was the slowest step.

## 2. The characters

They come from **Quaternius' free kits**. All three were downloaded by hand from itch.io: click "Download Now", choose "No thanks, just take me to the downloads", take the **Standard** zip, and put it in `assets/inbox/`. The licence file inside each zip says CC0, so they are free for commercial use.

| Pack (free tier) | What we use |
|---|---|
| Universal Base Characters | 2 bodies (male, female), 6 hairstyles, beard, eyebrows, eyes |
| Modular Character Outfits - Fantasy | Peasant and Ranger outfits, male and female |
| Universal Animation Library (current) | the kit's own clips (finger poses) |

All of them share one 65-bone skeleton **with fingers**.

`forge_blender_runtime/kitplan.py` decides each character from the story's description:
- **body** by gender;
- **hairstyle** by gender and age (a grandmother gets a bun);
- **outfit** (a ranger only for hoods, cloaks and hunters);
- **colours:** the outfit is recoloured towards the character's colour, and hair and skin are tinted;
- **body plan:** height by age, a child's larger head, a heavier or slimmer torso;
- **accessories** we model ourselves (chef's hat, apron, glasses, hat, cap, scarf).

`kit.py` builds the character in Blender:
- It cuts the base body down to the head under an outfit; the kit's own advice is that a full body clips through clothes.
- It binds every part to one skeleton.
- It adds the **face**. The free faces are painted and cannot move, so we added mouth shapes (open, wide, round, smile, frown) that stretch the painted lips. A dark mouth interior opens with them (the face is one closed skin), and there are eyebrow raise, eyebrow tilt and a blink. They play the same lip-sync, emotion and blink tracks as before.

## 3. How the new characters move

Everything we built for motion is kept: clips, blocking, foot locking, handing objects over, dropping and spilling, the gaze, the camera's shot sizes. It all runs on **our** 21-bone skeleton. MVP 2 gives that skeleton two **profiles**:
- `toy`: the MVP's big head and short legs;
- `kit`: the new characters' human proportions, measured from the kit itself.

The clip library is retargeted once per profile (`assets_library/motion_kit`). With the longer legs, a walk is 1.04 m/s instead of 0.68 m/s, so the feet still stay planted.

`kitdrive.py` then makes the 65-bone kit body follow our skeleton every frame:
- Each kit bone copies our bone's rotation, after a one-off alignment, because the kit stands in a T-pose and ours hangs its arms.
- Our single spine bone is spread over the kit's three.
- The hips are moved exactly as ours move.
- The fingers hold a relaxed pose taken from the kit's own idle clip.

Because the proportions match, a planted foot is planted on both skeletons, and a hand that reaches an object reaches it on both.

**Why not drop our skeleton and play the kit's clips directly?** Then foot locking, hand contact timing, object physics and the foot-slide QC would all have to be rebuilt for a second skeleton. Driving the kit from our skeleton kept all of that, tested, and only the body changed.

## 4. What is still limited (free tiers)

- Only two adult bodies. Age comes from hair, glasses, height, posture and a larger head for children, so a child still reads partly as a small adult.
- The outfits are fantasy-style. Recolouring makes them everyday, but not modern.
- The mouth shapes are simple. They read in medium shots and close-ups, but they are not the full facial rig of a studio film.
- Robots and creatures use the human kit body in the kit profile.
