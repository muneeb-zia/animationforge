# Product roadmap

## Done (v0.2 — local MVP)
Brief → storyboard (local LLM) → characters (3 options, locked identity) → scenes → shot planning with
real speech timing → preview → final MP4 with voice + music; 4 approval gates, edit/reject loops, retries,
resume, versioned checksummed artifacts, provider audit log, API-key auth, web UI, 50+ tests.

## Next (to be market-ready)
1. **Visual quality** — biggest gap vs. the spec's "Pixar-like 3D". Options: Blender provider for
   `render.timeline`; ComfyUI backgrounds/character art; richer 2D rig (more poses, props, visemes).
2. **Voices** — bundle a Piper voice pack + installer step; per-character voice assignment UI.
3. **Packaging** — signed Windows installer / Electron or Tauri wrapper so users never see Python.
4. **Multi-tenant SaaS** — user accounts (OIDC), per-user quotas & concurrent-job limits, Postgres +
   Celery + MinIO verified under load, S3 pre-signed downloads, Alembic migrations, rate limiting,
   usage metering/billing, malware/MIME scanning of uploads (logo upload is not implemented yet).
5. **Observability** — Prometheus `/metrics`, Grafana dashboards, Sentry; provider benchmark dashboard
   on top of `/api/v1/providers/metrics`.
6. **Realtime UX** — WebSocket/SSE progress instead of polling; timeline editor; re-render a single shot.
7. **Content** — logo/brand-asset upload, captions export (SRT), WebM/GIF export, more environments & props.
8. **Safety/compliance** — prompt-injection hardening review, content moderation hook, licence audit
   of any bundled voices/music/fonts.

## Hardening backlog (found while building v2; must precede a commercial launch)

| Item | Why | Found in |
|---|---|---|
| **Hash-locked, reproducible dependency install** (`pip-compile --generate-hashes` or `uv lock`, `--require-hashes`) | `scripts/audit_deps.py` shows a fresh install pulls packages released 0–11 days ago; `requirements.lock.txt` is only a known-good snapshot | Phase 1 |
| **Remove the GPL/opaque-binary TTS dependency**: swap `phonemizer` + `espeakng-loader` for `misaki` G2P (Apache-2.0) with `kokoro.create(..., is_phonemes=True)`, or a system espeak-ng of known provenance | GPL-3.0 combined work in the audio server; unlicensed-looking DLL | Phase 1 |
| **Legal review**: FFmpeg GPL-3 build + H.264 patent licensing; GPL source offer for shipped forge-audio images | See `LICENSING.md` | Phase 0/1 |
| **Music variety**: the MVP composer only consumes its seed for low-density moods, so most films with the same mood and tempo get the *same* backing track; add stems, mood→key, per-scene cues (architecture §6.8) | `tests/contract/test_forge_servers.py::test_music_is_deterministic_for_a_seed` | Phase 1 |
| ~~Per-shot transitions~~ | Done in Phase 2 (`transitions` argument, duration-preserving) | Phase 1 → 2 |
| `search_sfx` tool | Needs a CC0 SFX library (none installed yet) | Phase 1 |
| **Use the Quaternius kits** once the user downloads them: inspect the rig, map bones to `rig.SKELETON`, retarget the clips; pick generated vs kit characters per project | Highest-impact visual upgrade still available at zero cost; contents unverified until ingested | Phase 2 |
| **Persistent Blender worker** (one process, many shots) and frame-chunk parallelism for single long shots | Process start is ~4 s and 24 samples ≈ 1.4 s/frame; fine now, matters at scale | Phase 2 |
| Cycles final renders (T2+), EXR passes for ComfyUI restyle | The IR already carries `engine`/`passes`; the runtime renders Eevee beauty only | Phase 2 |
| 3D character viewer in the Characters gate (GLB export exists via `character.build`, the UI still shows PNG sheets) | Phase 6 UI | Phase 2 |
| Facial/body variety: more hair styles, body shapes (proportion shape keys from IR `proportions`), outfit meshes | Characters are pleasant but share one body plan per kind | Phase 2 |
| Redis/Valkey pub/sub behind the event hub; `streamable_http` server transport | In-process hub and stdio transport are correct for one machine; remote workers need both (Phase 6/7) | Phase 1 |
| Per-organisation cache namespace | `ResultCache.key(namespace=…)` exists; the API must pass the tenant id (Phase 6) | Phase 1 |

### From Phase 3 (AI images)

| Item | Why |
|---|---|
| **Image-safety filter** on generated images (NSFW/violence classifier, or SD's safety checker) | SD 1.5's OpenRAIL-M Attachment A makes the operator responsible for misuse; a product that accepts free-text briefs needs this before launch. The single-file checkpoint does not include the safety checker |
| Apply `image.texture` output to 3D materials (content hash into the shot spec, image texture in `characters.py`) | "Chosen concept drives colours **and texture**": colours are done, texture is generated but not yet applied |
| Cross-view consistency (IP-Adapter / ControlNet) | Needs vetted custom nodes or a non-custom-node route; today the turnaround is experimental |
| AI backdrops for the 2D storybook look; depth-aware backgrounds | `image.background` exists and is cached; nothing in the pipeline calls it yet |
| SDXL / FLUX.1-schnell workflows for T2/T3 | Same catalogue, new models.yaml rows (check each licence) |
| Keep ComfyUI warm between projects + idle shutdown | First call of a session pays the engine start and weight load |
| Linux/macOS ComfyUI install story | No portable build: container image in Phase 7 |

### From Phase 4 (motion)

| Item | Why |
|---|---|
| Fix (or foot-lock) the **procedural walk-in** | It skates (QC: ~0.66 m/s planted slide, 7.5 cm sinking); it is only used without the motion library (T0 / fresh installs), and the QC flags it |
| A **toe bone** in the character rig | Our one-piece shoe cannot bend at the ball: heel strike and toe-off "brush" the floor (pivot slip ≤ 2.5 m/s, tolerated by the QC) |
| **Sitting, props in hands** (chairs, cups, phones) | The library has sit/carry clips, but there are no seats or hand-held props to match yet; `sit` is deliberately not in the vocabulary |
| Video upload in the studio UI (Phase 6) + consent/retention policy | `motion.video` exists as an API capability; customers' videos are personal data |
| Root motion and jumps from video (2-D hip trajectory from image landmarks) | World landmarks are hip-relative: today's video clips are in place |
| Text-to-motion model | When a model trained on commercially licensed motion appears; the adapter seam is `text_to_motion` |
| Facial mocap / lip-sync from video | Out of Phase 4 scope (lip-sync stays Rhubarb) |

### From Phase 5 (previs)

| Item | Why |
|---|---|
| ~~Skip occupied slots when placing feature props~~ | Done in the demo-quality sprint: a slot whose footprint touches the template's dressing is skipped |
| Interactive previs in the studio: scrub the timeline, per-shot notes, drag marks | Phase 6; the previs document (`previs.json` + `tracks.bin`) is already what a web viewer needs |
| Previs on Linux workers | Godot needs a display for `--write-movie`: run under xvfb in the worker image (Phase 7) |
| A first-class way to place props in the storyboard (UI / story text → positions) | Today only IR edits (`Prop.transform`) create obstacles |
| Move the render's own camera easing to the shared `framing` module | Blender keys use Bezier easing, the previs a smoothstep: close, not identical |
| Check that the Godot window never flashes on the user's screen (taskbar) | Rendered off-screen; not observed on a real desktop |

### From the demo-quality sprint (story fidelity)

| Item | Why |
|---|---|
| More sets: restaurant kitchen, classroom, shop, hospital, garage, beach, mountain road | Today 10 templates; a story set elsewhere gets the nearest one (or "generic") |
| ~~Vehicle shots~~ | First version done (see ARCHITECTURE, "Vehicle shots"). Next: more roads (coastal, city streets, desert, snow), a second car for tandem drifts, a driver, better car models (a CC0 pack through the asset gate), rain and night lights, speed lines, crash/jump, audio doppler on fly-bys |
| Characters hold and use props (spoon in hand, pot carried) | Props stand on worktops; hands do not grip anything yet |
| Robot voice effect (light vocoder/ring-mod on Kokoro output) | Robots speak with a human voice |
| A story critic pass (LLM checks the draft against the brief: every character and event present) | Small models still drop brief details; the prompt asks, nothing checks |
| 2D renderer: draw the new food/kitchen props | The 2D fallback has the kitchen set but draws only the old prop list |
| Toon look at night: wall lighting blooms into white patches | Existing in every interior set (seen in cafe and kitchen) |

### From the kids' cartoons pass

| Item | Why |
|---|---|
| Better child voices: try Chatterbox or F5-TTS (MIT) on 4 GB | Today they are pitched-up adult voices |
| More sets as data (classroom, beach, shop, zoo) | Seven exist; each new one is a JSON file |
| Custom story props as data: an egg that hatches, a score card that flips | Sets can be composed, but objects that change during a shot still need code. This is the last big gap against a hand-written script |
| Camera that follows a running character, over-the-shoulder with a real foreground | Today wide shots hold the whole move |
| Kenney CC0 prop packs (fetched by hand: the site refuses automated downloads) | Would widen the prop choice further |
| A persistent spill or mess between shots | A puddle disappears after the shot it falls in, which limits slapstick |
| Re-voice and re-caption into other languages without a re-render | Captions and stickers are already separate from the render |
| Reference-video analysis as a pipeline step | OpenMontage's best idea; we did this by hand |
| Test `gentle` pacing with real children and real analytics | The pace is a judgement call, not a measured result |

## Known limitations
- 2D "storybook" looks are stylised cut-outs; 3D looks (default for "pixar/3D cartoon/toon/clay") are rendered in Blender
  with generated characters. They are clean and consistent, not film-studio quality: faces are simple, there is no cloth
  or hair simulation. Body motion comes from a CC0 mocap library (36 clips) layered with procedural gaze, blinks and speech
  gestures; without the library it is procedural.
- Duration is a target: shots stretch to fit speech (a 5 s brief may run ~7 s).
- Small LLMs (3B) can write generic stories; the template fallback is intentionally plain.
- Celery/Postgres/MinIO mode and Docker images are provided but unverified.
