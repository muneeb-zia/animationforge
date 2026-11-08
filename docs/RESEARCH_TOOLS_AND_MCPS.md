# Research: OpenMontage, similar repos, and the best free MCP for each step

Done on 2 November 2026. Star counts and licences were read from the GitHub API that day. Other claims are marked with
where they came from. **Vendor blog** means the writer sells a competing product, so treat it as a lead and not a fact.

## The short answer

More MCP servers would not have made our films better. The gap was in characters, faces, motion and sets. MCP is only
the wire between Claude and a tool: it doesn't add quality by itself. So the plan became:

- keep our own forge-* servers for production;
- add nothing that doesn't change the pixels or the sound;
- fix the real weaknesses in code.

Claude Code ignores `cwd` in `.mcp.json`, so `scripts/write_mcp_json.py` sets `PYTHONPATH` too. Without it the servers fail
with "Connection closed" when a session starts from the workspace root.

## OpenMontage compared with AnimationForge

[calesthio/OpenMontage](https://github.com/calesthio/OpenMontage) has about 74,000 stars and is licensed **AGPL-3.0**.

| | OpenMontage | AnimationForge |
|---|---|---|
| What it makes | Explainers, stock-footage films, generated clips, motion graphics | Character-animated 3D stories |
| Where characters come from | Paid video models (Kling, Veo), or local SVG/Canvas rigs in the browser | Our own 3D rigs, rendered in Blender |
| Same character in every shot | Depends on the video model, for generated clips | Guaranteed: it is the same model |
| Blender use | 3D worlds and physics showcases, driven by a camera path. I found no rigged-character path in Blender | Rigged characters, acting, lip-sync |
| Cost | A free path exists (stock footage and Piper voice). Its Pixar-style demo used paid Kling clips ($1.33, per its README) | Zero |
| Licence risk for a product you sell | **High.** AGPL obliges you to share your source, even for a hosted service | None from this |

**Its AI-generated route and ours are different products.** Its free route uses real footage, which doesn't suit cartoons,
and its best cartoon demo used a paid video model. Our route keeps a character identical from shot to shot, and that
matters for a series.

**What I took from it: ideas only, and no code, because of the AGPL.**
- The agent follows written instructions for each stage. That is our new `make-cartoon` skill.
- The approval gate shows a contact sheet. We already had gates, and now the sheet is part of the output.
- Start from a video you love and analyse it: worth building later as a `reference` step. We did this by hand with seven
  reference videos.
- The cost and health check before starting: worth copying later.

## Other "faceless video" repos

| Repo | Stars | Licence | Verdict |
|---|---|---|---|
| [harry0703/MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | 137,000 | MIT | Stock footage plus voice. Not character animation |
| [FujiwaraChoki/MoneyPrinterV2](https://github.com/FujiwaraChoki/MoneyPrinterV2) | 32,000 | AGPL-3.0 | Same kind of tool, and the licence is a problem |

## The best free tool for each step

| Step | Candidate | Licence | Decision | Why |
|---|---|---|---|---|
| 3D render | **forge-blender** (ours) | ours | **Keep** | Headless, repeatable, cached per shot, sandboxed |
| 3D, interactive | [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) (33,000 stars) | MIT | Skip for production | Needs a Blender window open and runs any Python. A vendor blog reports four CVEs in 2026 |
| 3D, interactive | Official Blender Lab MCP | GPL-3.0 (vendor blog) | Maybe later, for look development | Same blog says it needs Blender 5.1+ and runs code "without any guards". Blender's site blocked my automated read, so this is **unverified** |
| Motion | **forge-motion** (ours) | CC0 clips | **Keep** | Text-to-motion models were ruled out earlier on licence grounds |
| Animatic | **forge-previs** (ours, Godot) | MIT | **Keep** | [Coding-Solo/godot-mcp](https://github.com/Coding-Solo/godot-mcp) has no render tool (checked in Phase 5) |
| Voice, acting | [resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox) (27,000 stars) | MIT, code and weights | **Installed** in its own Python (`tools/voice`) | Has an `exaggeration` control, so a line can be sad or excited. Its output carries Resemble's inaudible PerTh watermark |
| Voice, fallback | **Kokoro** through forge-audio | Apache-2.0 | **Keep** | Fast and reliable. It also makes each character's reference clip, so no real person's voice is copied |
| Voice | [F5-TTS](https://github.com/SWivid/F5-TTS) | Code MIT, weights **CC-BY-NC** | **Skip** | Its README says the pre-trained models are non-commercial. An earlier version of this table wrongly listed it as MIT |
| Voice | [Orpheus](https://huggingface.co/canopylabs/orpheus-3b-0.1-ft) | Sources conflict: Hugging Face says Apache-2.0, a vendor page says Llama terms | Skip for now | Emotion tags look good, but settle the licence first |
| Voice | [ChatTTS](https://github.com/2noise/ChatTTS) | AGPL-3.0 | Skip | Licence |
| Music | CC0 and CC-BY tracks through forge-audio | see LICENSING.md | **Keep** | Real music, recorded credits |
| Scene sound | [abetusk/noixer](https://github.com/abetusk/noixer) recordings, originally from Freesound | CC0-1.0 | **Installed**, 9 recordings pinned to one commit | Real birds, waves, crickets, a street, a crowd, rain. Room sounds are synthesised in `services/audio/ambience.py` |
| Scene sound | [BigSoundBank](https://bigsoundbank.com/licenses.html) | CC0 | Optional manual step | Excellent, with kitchen and school recordings. Its `robots.txt` and `/ai.txt` bar automated tools from the audio folder, so a person must download them. I sent 3 header-only requests before reading that and downloaded nothing |
| Music, generated | [ACE-Step](https://github.com/ace-step/ACE-Step) | Apache-2.0 | Maybe later | Not tried on 4 GB |
| Edit and captions | **forge-assembly** (ours) | ours | **Keep** | The FFmpeg MCP servers I found are small ([video-audio-mcp](https://github.com/misbahsy/video-audio-mcp), 89 stars) and do less |
| AI video | [Wan 2.2](https://github.com/Wan-Video/Wan2.2), [LTX-Video](https://github.com/Lightricks/LTX-Video) | Apache-2.0 | Skip | Characters change between clips, and I expect 4 GB to be too small (not tested) |
| AI 3D models | [TripoSR](https://github.com/VAST-AI-Research/TripoSR) | MIT | Maybe later, for props | Rough results, and our toy style is easy to build in code |
| 2D engines | [Manim](https://github.com/ManimCommunity/manim) (MIT), [Remotion](https://github.com/remotion-dev/remotion) (own licence) | mixed | Skip | Not 3D characters. Check Remotion's licence before any commercial use |
| Props | [KayKit](https://github.com/KayKit-Game-Assets) Furniture, Restaurant and City Builder Bits (235 models) | CC0, licence file read | **Installed** | Official GitHub repos, pinned to a commit, through the licence gate. The chunky toy style matches our characters and fills the biggest gap: rich worlds |
| Props, more | [Kenney](https://kenney.nl/assets) packs | CC0 | Optional manual step | The site refused automated download (HTTP 403), so someone must fetch them by hand. I did not try to get around that |
| Checking speech | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (55,000 stars) | MIT | **Installed** | A standalone program, chosen over faster-whisper because it adds no Python packages to the project. It lets Claude check every spoken line and its timing, which Claude can't do by ear |

## Kids' content: what I found, and how sure I am

Sources here were weak, so check them before relying on any of this.

- **Most 3 to 5 year olds can't read.** This is my own judgement, not from a source, and it's why our films are led by a
  narrator instead of captions.
- **Pace:** a [2024 systematic review](https://pmc.ncbi.nlm.nih.gov/articles/PMC11044375) of 15 experiments with children aged
  2 to 7 found that pacing affects attention, though the direction of the effect is still disputed. A study it covers found
  4 year olds' executive function was worse straight after 9 minutes of a fast-paced show than after a slower educational
  one. That supports slowing down the cutting, but it isn't settled science, and those were full shows rather than 40 s
  Shorts. The [American Academy of Pediatrics](https://aap.org/en/patient-care/media-and-children/center-of-excellence-on-social-media-and-youth-mental-health/qa-portal/qa-portal-library/qa-portal-library-questions/screening-and-selecting-appropriate-content)
  lists the speed of content as a concern for ages 3 to 5. I found no solid benchmark for Shorts, so the `gentle` pace
  (cuts of about 3 to 5 s) is a judgement call. **Test it on real children and real analytics.**
- **YouTube:** films for children must be marked "made for kids", and [YouTube says](https://yt.be/help/W6om)
  that turns off some features. A vendor blog claims revenue can fall by more than 95%, and I could not confirm that.
  **Read YouTube's current policy before planning income.**
- **Before selling:** have a lawyer look at COPPA and do a trademark search on the series name. I checked neither.

## Our films compared with seven reference videos

Measured on 2 November 2026 with `analyze_refs` (the same code on all films). The videos are the seven he shared. Six carry a
"blender magic" watermark, so it's worth asking whose they are.

| Measure | His 7 videos | Our 3 final films | What it means |
|---|---|---|---|
| Size | 720x1280, 30 fps | 720x1280, 24 fps | Same frame, 24 fps is the cartoon standard |
| Length | 15-53 s | 36-44 s | Similar |
| Seconds per cut | 1.3-3.1 (one is a single take) | 4.7-5.6, by design | His is faster. Ours follows the research on young children |
| Picture motion | 7.3-11.4 (one-take: 2.1) | 4.9-5.3 | His are clearly busier, partly because they cut more often |
| Picture detail | 2.0-3.2 (one-take: 1.5) | 2.3-2.8 | About equal |
| Colour variety | 850-1249 (one-take: 478) | 921-1327 | About equal |
| Loudness | -6 to -12 LUFS | -14 LUFS | His are louder, but YouTube turns loud videos down to about -14 anyway |
| Spoken words | **None.** 4 have no speech, 3 have songs with vocals | Narrator and dialogue in every episode | Ours can reach children who can't read |

The song vocals come from speech recognition, which can mishear singing. If they are commercial songs, using them is a
licensing risk for a product: worth asking him.

**Where his are still better:** energy and pace, many places in one video, props that change during a gag, and camera
variety. **Where ours are better:** faces and emotion, lessons, voices, automatic checks and repeatability. Sets, crowds and
physical comedy narrowed the gap but are not yet ahead. These are judgements from contact sheets and sample frames: neither
film set has been tested on children, and Claude can't hear either one.

We can't measure his cost per film or how repeatable his process is: nothing we were given says. That he writes a new
Blender script per video is an assumption from what you told me, so don't quote it as fact.

## Licensing of what was added

Our faces, stickers, characters, poses and playground are drawn or modelled in our own code. The KayKit props are CC0 (the
licence file was read) and recorded in `config/assets.yaml` and each film's `LICENSES.json`. whisper.cpp and its model are
MIT and are only used for checking. OpenMontage was read but nothing was copied from it.
