# Architecture

```
Web UI (apps/web/index.html) ── REST ──► FastAPI (apps/api)
                                            │
                              services/orchestrator  (runner + stage table)
                                            │  capabilities only, never engines
                          forge_gateway/router ─► forge_gateway/registry
                          (scored providers, licence gate, fallback chain, audit log)
                 ┌───────────┬───────────┬───────────┬────────────┐
              ollama    procedural2d  local_audio   ffmpeg   (blender, comfyui, godot: opt-in stubs;
                                                              unity, pinoc, threews: licence-blocked)

services/ir  — AnimationIR (models, canonical hashing, JSON-Patch, Storyboard→IR). Not yet consumed by the
               pipeline; it is the contract the Phase 2 Blender compiler and partial re-render build on.
```

> **v2 status.** The project is being upgraded to the multi-MCP, 3D-first design in
> `ANIMATIONFORGE_ENTERPRISE_ARCHITECTURE.md` in phases. Everything below describes the running system;
> *v2 foundation* (Phase 0) and *Deviations (v2)* at the end record what has changed so far. This renderer
> remains the Tier-0 fallback for every later phase.

## Pipeline (spec §6, §9)

`services/orchestrator/graph.py` holds the stage table; `runner.py` executes it.

| Stage | Handler | Notes |
|---|---|---|
| BRIEF_VALIDATED | `validate_brief` | length, duration 5–120 s, format |
| STORY_DRAFTED | `draft_story` | `story.generate` → Pydantic-validated `Storyboard` |
| STORY_APPROVED | gate `story` | human can edit/reject |
| CHARACTERS_GENERATED / APPROVED | gate `characters` | 3 concept options each; selected identity frozen (`identity_vN.json`) |
| SCENES_GENERATED / APPROVED | gate `scenes` | scene concepts |
| SHOTS_PLANNED | `plan_shots` | TTS first → real speech timing stretches shots; music; per-shot stills |
| PREVIEWS_RENDERED | `render_previews` | low-res cut with mixed audio |
| FINAL_RENDERING | gate `preview` → `final_render` | |
| AUDIO_MIXED / EXPORTED / COMPLETED | mix, mux, thumbnail, manifest | MP4 + `manifest_vN.json` (checksum, versions, providers) |

Properties:
- **Durable & resumable** — full `PipelineState` JSON is persisted on the project row after every step.
  Gates pause the run (`run_state=awaiting_approval`); a server restart marks live runs `interrupted`.
- **Retries** — each step retries `MAX_RETRIES` times with exponential backoff for transient errors;
  validation/pipeline errors fail fast. Final failure → `PERMANENT_FAILURE` with the readable cause;
  `resume` re-runs the failed step.
- **Immutable versions** — every (re)generation writes `*_vN.*`; nothing is overwritten. Assets are
  recorded with SHA-256 checksums.
- **Audit** — every provider call writes a `provider_metrics` row (input/output hash, latency, status,
  cost 0). `GET /api/v1/providers/metrics` aggregates it (basis for a benchmark dashboard).

### Deviations from the spec (deliberate)

| Spec | Implemented | Why |
|---|---|---|
| LangGraph state machine | Table-driven runner with the same states/gates | Needs persistence + human gates + resume; a plain table over the DB-persisted state is simpler and fully tested. Nodes map 1:1 to graph nodes if LangGraph is wanted later. |
| Postgres/Redis/MinIO required | Optional (SQLite + disk + in-process jobs by default) | "Free, local-first": runs with zero infrastructure. Postgres/Celery/MinIO supported via env. |
| Next.js UI | Single-file vanilla UI served by the API | No Node toolchain needed for end users. |
| Blender as primary renderer | `procedural2d` built-in renderer | Blender MCP/Blender isn't guaranteed installed. Blender plugs in via the same capability names. |
| Godot/Unity/PINOC/three.ws | Adapters registered but **disabled** by default | Their servers do not exist in this repo; adapters are unverified stubs (see `MCP_PROVIDERS.md`). |
| Prometheus/Grafana | Not implemented | `provider_metrics` + `/health` exist as the data source. |
| Webhooks/WebSocket events | UI polls `/status` every 1.5 s | Adequate for single-user; see roadmap. |

## Data model
`projects` (adds `run_state`, `awaiting`, `state` JSON), `assets` (+`version`), `jobs`, `provider_metrics`
(+`project_id`, hashes, `error`). Tables are created at startup; use Alembic for managed migrations.

## Security
- Optional `API_KEY` (`X-API-Key` header or `?api_key=` for media tags), constant-time compare.
- File serving is sandboxed to the project directory (`safe_join`; traversal → 403). Tested.
- Inputs bounded (brief ≤ 4000 chars, duration ≤ `MAX_DURATION_SECONDS`, concurrency limit).
- LLM output is never trusted: `coerce_storyboard` repairs/validates everything; all text is rendered
  with `textContent` in the UI (no HTML injection).
- **Not yet done**: per-user auth/quotas, malware scanning, rate limiting (needed before multi-tenant
  hosting — see roadmap).

## v2 foundation (Phase 0)

**Gateway rename.** `mcp/` → `forge_gateway/`, because the official MCP Python SDK is also imported as
`mcp`. The class names (`MCPProvider`, `MCPRegistry`, `MCPRouter`) are unchanged to keep the diff reviewable.

**Licence gate** (`forge_gateway/licensing.py`, policy in `docs/LICENSING.md`). Providers declare a
`LicenseInfo`; the registry refuses to enable anything the policy forbids under `COMMERCIAL_MODE`, and
`/api/v1/providers` reports `license`, `version` and `disabled_reason`. Every export writes
`final/LICENSES.json`. The Ollama provider picks its model per call from a chain (`OLLAMA_MODEL`, then
`OLLAMA_FALLBACK_MODELS`), judging each pulled model by the licence text it ships with.

**AnimationIR** (`services/ir/`).
* `models.py` — strict Pydantic v2 schema (`ir_version: "2.0"`), unique ids, resolved references.
* `hashing.py` — canonical JSON; `shot_hash` = the render-cache key: the shot + the characters in it + its
  environment + global render settings (fps, resolution, style, format) + referenced asset hashes +
  provider versions. It deliberately ignores `start_s`, so lengthening shot 3 does not invalidate shot 4.
* `patching.py` — RFC 6902 patches applied atomically and re-validated; `dirty_shots(old, new)` is the
  planner for "edit one line → re-render one shot". Proven at the IR layer by
  `tests/unit/test_ir_from_storyboard.py::test_editing_one_storyboard_line_dirties_exactly_one_shot`
  on the 12-shot demo story; **not yet wired into the pipeline or the render cache** (Phase 2).
* `from_storyboard.py` — deterministic MVP-`Storyboard` → IR bridge.

**Tooling.** `scripts/verify_providers.py` prints one row per provider (enabled, health, licence class, SPDX,
version, note); `--json` and `--strict` (exit 1 if an enabled provider is unreachable).

## v2 gateway and MCP servers (Phase 1)

```
 pipeline stage ──► ctx.invoke("voice.synthesize", payload)
                          │
                    MCPRouter.invoke  ── ranked providers (score), pinning (only/exclude), tier filter
                          │   per provider:  circuit breaker → result cache → provider.invoke → audit + events
        ┌─────────────────┴──────────────────┐
  ManifestProvider (forge-audio)        in-process provider (local_audio)   ← Tier-0 fallback
        │  sandbox check (core/sandbox)
        │  ServerSession: owner task, supervised stdio connection, timeout→kill, backoff, orphan reaping
        ▼  MCP over stdio (official SDK, mcp==2.3.0)
  python -m forge_servers.audio      Kokoro · Rhubarb · music · EBU R128 mixer   (own process, scrubbed env)
  python -m forge_servers.assembly   mux · thumbnails · captions · concat · QC
```

**Gateway** (`forge_gateway/`): `manifest.py` (YAML → validated model, `${VARS}` expanded, unknown fields are
errors), `sessions.py` (supervised connection), `mcp_provider.py` (manifest ↔ provider adapter, output
validation), `artifacts.py` (hash/size/MIME of everything a server claims it wrote), `circuit.py`, `cache.py`,
`router.py`, `loader.py` (build the registry), `providers/legacy_inprocess.py` (the MVP providers as fallback).

**Servers** (`forge_servers/`): each tool is `async`, wrapped in `guard` (every failure becomes
`[CODE] message` with a stable code: `INVALID_INPUT`, `ENGINE_UNAVAILABLE`, `TIMEOUT`, `ENGINE_ERROR`), validates
its own paths against the sandbox the gateway hands it (`FORGE_ALLOWED_PATHS`), and returns the standard
envelope `{outputs, metrics, provider_version}` plus the MVP's flat keys so it is a drop-in for its fallback.

**Failure semantics** (all covered by tests against real subprocesses):

| Situation | Behaviour |
|---|---|
| Server not installed / models missing | `ENGINE_UNAVAILABLE` → router falls back; start retried with 1 s, 2 s, 4 s … 30 s backoff, never in a tight loop |
| Call exceeds its manifest `timeout_s` | Process killed (tree), `TIMEOUT`, fresh process on the next call |
| Server dies mid-call | `ENGINE_UNAVAILABLE`, respawn on next call |
| 3 consecutive failures | Circuit opens: provider skipped instantly while a fallback exists; one probe after 30 s. The **last** provider is never skipped |
| Caller mistake (`INVALID_INPUT`) | Never counts against the provider |
| Voice engine changes part-way through a film | All lines re-recorded with the surviving engine: one narrator per film |
| Server writes an empty/oversized file or outside its sandbox | Rejected at the boundary |

**Security posture of a server process:** its environment is the SDK's minimal default plus a short list of
*non-secret* settings; `FORGE_NO_DOTENV=1` stops it reading the repo's `.env`; path arguments are checked twice
(gateway and server) against `${DATA_DIR}/projects`; stdout is the protocol channel and is verified clean at
start-up by a test. OS-level network isolation is declared in the manifest but not enforced until containers (Phase 7).

**Result cache** (`data/cache`): key = `sha256(capability, server version tag, inputs minus output paths, input
file *contents* for declared content args, namespace)`. A hit copies the stored file to the caller's output path.
Entries are hash-verified on read, written atomically, and pruned least-recently-used to a byte budget. Repeated
identical TTS requests are byte-stable *because of* this cache (ONNX inference itself is not bit-reproducible).

**Live events:** `core/events.py` has a thread-safe per-project hub (bounded queues, drop-oldest) feeding
`GET /api/v1/projects/{id}/events` (SSE). Providers publish `job.progress`, the router `provider.fallback`, the
runner `stage.started/completed`.

## 3D production path (Phase 2)

```
 storyboard ──► ir/compile3d.build_ir(story, voice-timed timeline)   AnimationIR with MEASURED shot lengths
                     │  shot_specs(): one self-contained spec per shot (identities, set, camera, actors,
                     │                dialogue + lip-sync cues inlined; no paths, no timeline position)
                     ▼
 render.shot ─► MCPRouter ─► forge-blender (MCP, stdio) ─► ONE headless Blender per shot
                     │  result cache keyed by the spec        blender --background --factory-startup
                     │                                          --python forge_blender_runtime/run.py -- job.json
                     ▼                                          stdout protocol: FORGE_PROGRESS / RESULT / ERROR
 assemble.film (forge-assembly): per-join transitions, total length preserved ─► mux with the mixed audio
```

**Why a spec per shot.** The result cache hashes the spec, so "change one line of dialogue" changes exactly one
spec and re-renders exactly one shot (`tests/integration/test_blender_render.py`: `[False,False,False]` then
`[True,False,True]`). Anything that must *not* invalidate a render (project folder, timeline position) is
excluded from the spec by construction and by test.

**The runtime** (`forge_blender_runtime/`, runs inside Blender's Python): pure modules `rig`, `motion`, `face`,
`colors` are unit-tested without Blender; `build`, `characters`, `environments`, `styles`, `animate`, `camera`,
`jobs` need `bpy` and are covered by the integration tests.

| Part | What it does |
|---|---|
| Characters | Generated from the locked 2D identity (colours, kind, hair, accessories) so a character keeps its look from concept sheet to final shot. Human / robot / creature body plans on one 21-bone skeleton, rigid skinning, mouth mesh with 5 shape keys, 12 accessories (hat, cap, glasses, tie, bow, scarf, apron, backpack, headphones, crown, helmet, badge). Unknown accessories are reported (`accessories_unmapped`), not faked. |
| Motion | Layered and procedural, deterministic per character seed: action (walk-in with gait phase from distance travelled and hip drop so feet stay planted; wave; jump with anticipation, ballistic arc and landing; celebrate; think), idle life (breathing, weight shift, head drift), speech gestures, listening nods, gaze (head 60 % / eyes the rest), blinks. A test asserts no joint rotates > 25° between frames. |
| Face | Rhubarb shapes A–H,X → mouth shape keys, ~1 frame **ahead** of the audio, smoothed; text-timed flap when no visemes exist; 8 emotions set resting mouth and brows. |
| Sets | 9 templates (café, office, home, street, city, park, space, lab, studio) × 4 times of day, three-point lighting + rim, stylised sky (stars at night), Poly Haven CC0 HDRI for reflections/GI when installed; storyboard props matched by keyword into free slots (nothing placed in the acting area). |
| Looks | `pixar_like` (Principled, subsurface skin, AgX Punchy, soft DOF), `toon` (cel ramp + inverted-hull outlines, Standard view transform), `clay`. `storybook` stays on the 2D renderer. |
| Camera | IR keys with Bezier easing, look-at tracking; pulled back automatically when the actors do not fit the frame (9:16 has a third of the horizontal field of view); 1 cm "breathing" on static shots, handheld shake. |

**Routing and fallback.** The orchestrator picks the renderer from the look: 3D looks send `style` to every visual
capability and prefer `forge-blender`; storybook looks exclude it. If Blender is missing, the GPU tier is
below T1, or a shot fails twice, `_render_3d` raises `Render3DUnavailable` and the stage falls back to
`procedural2d` (the Tier-0 renderer) **with a warning in the run, the manifest and the UI** — a film is always
delivered. The fallback is tested both ways (`tests/e2e/test_blender_pipeline.py`).

**Performance (RTX 3050 4 GB, 720p Eevee, measured):** Blender start ~4 s (shaders cached by the driver after the
first ever render); 24 samples ≈ 1.4 s/frame for a two-character shot; two Blender processes run in parallel
(`BLENDER_MAX_PARALLEL`) for **~62 frames/min overall**. The 12-shot, 66 s demo film is 1,584 frames ≈ **26 min of
rendering** (extrapolated from an uninterrupted 10.5-minute stretch: the full run was paused by laptop sleep, see
`PROVIDER_VERIFICATION.md` finding 16). Previews use 8 samples at 360p/12 fps (~0.2 s/frame, 2.4 min for the demo).
The status bar follows frames (`_Render3DProgress`), and a keep-awake request is held while Blender runs.

**Assets** (`config/assets.yaml`, `scripts/fetch_assets.py`, `assets_library/manifest.json`): 7 Poly Haven HDRIs
(CC0) installed and pinned. Quaternius kits are `source: manual` (itch.io has no scripted download): drop the zips
in `assets/inbox/`. The library fingerprint is part of the server version, so installing an asset invalidates
exactly the renders that could use it. **The Quaternius characters/clips are not used by any render yet** (their
contents are unverified until ingested); every render today uses the generated characters.

## AI images path (Phase 3)

```
 character gate ─► concept.character ─► MCPRouter ─► forge-comfy (MCP, stdio) ─► ComfyUI (child process, loopback)
                       │  cache: prompt+seeds+style+size+workflow fingerprint     ▲ locked down, weights from OUR store
                       │  GPU lease: 3000 MB (Blender renders lease 900 MB each)  │
                       ▼                                                          │ /prompt  /ws (progress)  /history  /view
 3 options: image + palette(primary, secondary, accent) each ─────────────────────┘
        │  palette -> identity colours (apply_palette, readability repaired)
        ▼
 character.concept_sheet (Blender 3D or 2D) renders those exact colours  ─►  one stacked image at the gate
        │  user picks option k  ─►  lock_characters freezes identity k  ─►  every shot is built from it
```

**Workflows are data** (`forge_servers/comfy/workflows/*.json`): a ComfyUI API-format graph plus a version, the models it
loads, the minimum tier, and typed, bounded parameters that name the node input each one drives. Callers can only turn
those knobs; they cannot send a graph, swap a checkpoint or add a node. Shipped: `concept_art_sd15`, `turnaround_sd15`
(experimental), `texture_tileable_sd15`, `background_sd15`, `restyle_controlnet_sd15` (T2, experimental),
`concept_art_flux_dev` (T3, **refused in commercial mode**). The catalogue fingerprint is part of the server version, so
editing a template invalidates exactly the cached images that used it.

**The licence gate runs before anything else.** `check_licenses` → tier → weights present → parameters. A request for FLUX
in commercial mode is answered with the licence, whatever the machine; a missing file names the command that fixes it.

**Engine hardening** (`process.launch_args`): loopback only on a free port; `--disable-all-custom-nodes` (third-party code
never runs); `--offline` (no partner/paid API nodes, no calls home); `--disable-metadata`; weights from
`models/comfy-models` through a generated `extra_model_paths.yaml` (upgrading ComfyUI cannot lose them); scratch folders
and an in-memory database under `DATA_DIR`; a scrubbed environment (no parent secrets) with offline Hugging Face flags.
`COMFYUI_URL` instead attaches to an engine somebody else runs (a GPU box on the LAN; the tests use a fake).

**The GPU is a shared, leased resource** (`forge_gateway/gpu.py`). Each manifest declares what one call needs
(`gpu_mb`); the gateway admits calls only while the sum fits 90 % of the card, strict FIFO, cancellation-safe, clamped
to the whole card so an oversized request cannot deadlock. On a 4 GB laptop Stable Diffusion (3000) and two Blender
renders (900 each) therefore never overlap, and after each image call on small GPUs ComfyUI unloads its weights
(`/free`) so Blender can have the card.

**Failure semantics** (tested with a fake engine that speaks the real protocol):

| Situation | Code | Behaviour |
|---|---|---|
| ComfyUI not installed / not reachable / did not start in 4 min | `ENGINE_UNAVAILABLE` | the gate shows generated options and one warning with the reason |
| Weights missing, or ComfyUI cannot see them | `ENGINE_UNAVAILABLE` | message names `fetch_models.py --only …` |
| Licence forbids the workflow's model | `INVALID_INPUT` | never counts against the provider; nothing reaches the engine |
| Wrong tier (restyle on T1) | `ENGINE_UNAVAILABLE` | before any upload |
| Out-of-memory / error while sampling | `ENGINE_ERROR` | the engine's own message (+ hint to lower the resolution); the next call works |
| Job exceeds its timeout, or the caller is cancelled | `TIMEOUT` / cancel | the engine is **interrupted** so it stops burning the GPU |
| Engine returns bytes that are not an image | `ENGINE_ERROR` | rejected here, not three stages later |

**Palette extraction** (`forge_servers/comfy/imaging.py`): the backdrop colour is the median of the image border; the
subject's colours are median-cut clusters, merged when close, weighted by area × (0.35 + saturation), with near-black
(outlines) and **skin-like hues down-weighted** so a human character's shirt does not become skin-coloured; secondary
and accent must be distinguishable from what is already chosen, and are derived when the picture has fewer colours.

## Motion path (Phase 4)

```
 config/assets.yaml ── fetch_assets.py ──► Quaternius UAL 1 + 2 (CC0, sha256-pinned zips)
                                              │  build_motion_library.py: one headless Blender per pack
                                              ▼  (forge_blender_runtime.ingest samples every action at its exact length)
                      forge_blender_runtime.retarget (pure Python): rot/dir mapping + ground lock + stride speed
                                              ▼
                ASSET_LIBRARY/motion/{library.json, clips/<id>.json}   (36 clips, each sha256-checked on load)

 IR shot ─► compile3d: action word + procedural stand-in ─► motion.plan (forge-motion, MCP) ─► shot spec + motion blocks
              (services.motion.vocabulary: 22 words)          services.motion.planner           │  + foot QC per actor
                                                                                                 ▼
                                   forge-blender: clips.evaluate + procedural layers (gaze, blink, speech, light idle)
                                                  -> footlock.track (floor clamp + two-bone IK) -> baked F-curves
```

* **Vocabulary** (`services/motion/vocabulary.py`) is the single source of truth for what the Director may say: the story
  schema, its prompt, the IR, the render schema, the 2D renderer and the planner all read it. Each word names a library
  clip (or `None` when our procedural performance is better: wave, jump, celebrate, think), a timing (`loop`, `once`,
  `travel`), a procedural fallback (so the film renders without the library and in 2D) and synonyms ("sips her coffee" →
  `drink`). Phase-2 IR clip URIs are unchanged, so stored projects keep their cache keys.
* **Clips** are `animationforge.clip/1`: per frame, Euler angles of 16 joints in armature axes + a hips offset; loops play
  from a per-character phase so two characters never move in lockstep.
* **Motion blocks** (inlined in the shot spec, so the render cache key covers the exact animation): segments that
  cross-fade (idle → pick up → idle; run → walk → stand), each travelling segment with its speed. The body moves at the
  blended speed of the clips along its own forward axis, turns to its final facing during the last steps, and enters from
  a side with nobody in the way.
* **Foot lock + foot QC** (`footlock.py`, `footqc.py`) run on the *same* motion track the baker uses. The QC is reported
  per actor in `PipelineState.motion` and the film manifest, and failures become warnings (QC informs the gate; it does
  not discard a render).
* **forge-motion** (MCP, T0, CPU): `plan_shot`, `analyze_shot`, `search_clips`, `get_clip`, `text_to_motion` (library
  search — no licensed generative model exists), `video_to_motion` (MediaPipe, optional extra). Its version includes the
  library fingerprint, so rebuilding the library invalidates cached plans.
* **Degradation:** no forge-motion or no library → every actor keeps its procedural stand-in, one warning, the film renders.

## Previs path (Phase 5)

```
 timeline of 3D shot specs ─► motion.plan (forge-motion)        mocap clips + foot QC per shot
        │                    scene.layout (forge-blender)       the set's real world-space boxes (+ director obstacles)
        ▼
 services/previs/compile.py ── actors: cast.make_actor ─► footlock.track   (the SAME motion the render bakes)
        │                     ── camera: framing.fit_marks / camera_at / life (the SAME framing)
        │                     ── overlaps: collisions.analyze_shot @ 24 fps  (character×prop, character×character)
        ├─► previs.json   (animationforge.previs/1: mannequin parts, per-shot set, captions, overlap flags; Godot axes)
        └─► tracks.bin    (float32: per frame camera + 7 floats per mannequin part per character)
        ▼
 forge-previs (MCP, T1) ─► validates the document, copies it into a throw-away Godot project ─► godot --write-movie
        │                  (Compatibility renderer, fixed fps, off-screen window)  forge_godot_runtime/main.gd only DRAWS
        ▼
 PNG sequence ─► ffmpeg ─► assemble.film (+ the preview audio mix) ─► the Previs gate's video
```

* **Why Godot draws and Python decides.** Everything that moves is computed by code that also drives the final render
  (one implementation of actor construction, motion baking and framing), so what the director approves is what will
  render. Godot's job is only to play a float array fast — 41 frames/s on a 4 GB laptop GPU, 118 MiB of VRAM — and to
  draw captions, shot labels and the overlap warning. The collision analysis is plain Python, testable without an engine.
* **The mannequin** (`services/previs/rigparts.py`): 16 boxes/capsules/spheres on the canonical skeleton in the
  character's own colours, with a nose to show which way it faces; its shoe is exactly the box the foot lock and QC measure.
* **Collisions**: bodies are upright cylinders (r 0.30 m, h 1.75 m); props are the set's boxes (Blender's own layout, so
  they cannot drift from the render). Character-prop overlaps over 5 cm and character-character overlaps over 15 cm are
  reported with film time, shot and depth; the animatic shows the prop glowing red and an `OVERLAP …` line while it happens.
* **Obstacles**: an IR `Prop` with a tag and a transform becomes `environment.obstacles` — a plain box Blender draws and
  the layout reports.
* **Fallbacks**: no Godot (or a T0 worker) → the Blender playblast, then the 2D renderer; one warning says why.
* **Cache**: `forge-previs`'s version includes the player script's hash; the compiled document is content-addressed
  by the gateway cache like every other render.

## Story fidelity (demo-quality sprint, between Phases 5 and 6)

A real run ("a shy robot chef … burns the soup … startled by the boss") showed the film did not match its story. The
causes and fixes, each pinned by a test on that run's own storyboard (`tests/fixtures/stories/chef_soup_llm.json`):

| Found | Fix |
|---|---|
| Scene "Kitchen Chaos" rendered as a living room: no kitchen set existed | New `kitchen` template (cabinets, cooker with a pot on a lit burner, sink, fridge, hood; worktops 2 m behind the marks) in 3D, 2D and previs; a place the scene names itself ("kitchen", "café", "lab") beats the model's pick (`scene_environment`) |
| "soup pot", "burnt spoon" silently dropped | `forge_blender_runtime/propwords.py`: whole-word prop vocabulary (27 kinds incl. food and kitchenware); small props stand on worktops; floor props skip spots the dressing occupies; anything not shown becomes a user-visible warning |
| Two characters at "center" overlapped | `spread_positions` at the story stage and a fan-out in the IR (marks never coincide) |
| 5 of 7 shots "talk" while the beats said stir, panic, fix, serve | `acts_from_beat`: a generic talk/idle takes the action the shot's beat describes for that character; vocabulary gained cooking/serving/panic words and verb forms ("waves") |
| Robot and customer spoke in arbitrary accents | `accent` (american/british) per character → Kokoro's British voices (`male:british`) |
| The brief's "boss" never appeared | The prompt now requires every person the brief mentions; no automatic check yet (roadmap) |

## Open-vocabulary story objects (2026-10-30)

A product that makes *any* story cannot ship a hand-made builder for every object a story names. Story props now resolve
through a CC0 model library (`services/assets/objects.py`), with the built-in builders as the offline fallback:

    story prop "treasure chest" -> lexical search of the Poly Haven catalogue (head noun must match)
        -> clear exact match? take it : the local LLM picks among <= 6 named candidates, or says none
        -> none? the LLM proposes up to 3 other names for the same object -> search again
        -> download glTF 1k, check md5 + size per file, pin sha256 in objects/index.json, remember the decision
    plan_shots -> shot3d.environment.models = {prop: asset id}
    forge-blender maps ids to files ONLY through objects/index.json (never paths from the request), Blender imports
    the glTF, keeps one variant, grounds it, scales tiny objects up to a readable size (hero props), and places it on
    the hero table (small) or a free floor spot (large); the previs layout uses the same code, so collisions see it.

Renders still never download: resolution and install happen in the orchestrator before the first still. Every model is
listed in LICENSES.json (`polyhaven-model-<id>`, CC0-1.0). `OBJECT_LIBRARY=false` turns it off (tests, air-gapped).

## Blocking, business and body plans (2026-10-31, runtime 0.7.0)

Films read only through their dialogue: every character had one action per shot on a fixed spot, story objects
never changed hands, and every human had one body. Three layers fix that, all deterministic and all data-driven:

    storyboard: each placement may carry business {do: grab|give|drop|place|throw|use|hold, object, to}
        <- the LLM's own fields, else read from the beat (services/story/business.py: clauses attributed to the
           character they name, verb -> do, the direct object after the verb, "puts them in Sami's hand" = give)
        -> run_inventory: who holds what as each shot starts; repairs contradictions (taking from a holder = them
           giving; giving something you never had = you had it); handled objects join the scene's props (models)
    IR: Actor.start (blocking) + PropTrack {object, do, to, holding}
        from_storyboard._block: characters keep their place between shots of a scene and walk to the new one; a giver
        walks up to the receiver (0.95 m, facing squarely), a fetcher walks towards the middle, a carrier crosses
    compile3d: shot.objects [{name, holder, two_hands, liquid}], actor.business/start/face/seat
    planner (pure Python): receivers walk first; walk -> business clip -> loop; contact time + working hand measured
        from the clip (forge_blender_runtime/business.reach_of); events timed to contact; arm holds; rest point = palm
    renderer: stagecraft builds each object (CC0 model > built-in prop > stand-in: coins, letter, gift, flower), bakes
        business.object_frames (in hand / handed over / ballistic drop with tumble and bounce / placed / thrown) from the
        very poses it bakes; a small table under an object waiting at hand height; puddle + droplets for a spill

Body plans: `services/story/people.py` reads age/build/gender (strong cues such as a stated age, "grandmother", "mom"
beat weak ones such as "man"); `rig.body_scale` makes a child 0.66 of an adult on the same skeleton with a 1.22 head,
and travel speed, foot lock and foot QC use each actor's own scale, so feet stay planted. Hair styles (long, bob,
balding), skirts, beards, coats, an elder's stoop (`motion.posture_for`), grey hair and glasses for elders.

Lessons from real frames: the library's pick-up / use / eat clips act with the LEFT hand (props had hung in the idle
right hand: "there was no bowl in the chef's hands"); the carry-walk clip leans 34 degrees and strides at half speed,
so carried objects use the normal walk with an arm hold; a gait can only stop on a matching foot phase, so a walk
that would overrun its time budget stops one good step earlier. City vehicle shots: the ground mesh sat 12 cm ABOVE
the asphalt (`drop=-0.12`) and buried the wheels ("the car was drowning in the road"); ground now stays under the road
and the sidewalk is a raised kerb with faces. Car bodies: bevelled shoulders, weighted normals, rounded tyres.

## Claude as the Director, and shot grammar (2026-11-01)

The local 4B model could fill the storyboard schema but not direct a film: flat framing, nobody reacting, objects that
never change hands, plots carried by dialogue. The story step can now use Claude (opt-in, paid), and the storyboard
gained the one creative lever the engine had no words for — the camera's framing.

    brief ─► ClaudeStoryProvider (forge_gateway/providers/claude.py; registered above Ollama, OFF unless CLAUDE_ENABLED)
               system: services/story/director.system_prompt — a senior animator's brief: the silent-film test, a hero
                       object with an arc, acting = reacting, shot grammar, and EXACTLY what this engine can render
                       (actions with what each looks like, business verbs, accessories, places), + one rendered example.
                       Cached (cache_control), byte-identical per duration.
               output: structured outputs (director.storyboard_schema): every enum is the engine's vocabulary
               thinking: adaptive at CLAUDE_EFFORT (default high); fallbacks: "default" (server-side refusal fallback)
             ─► coerce_storyboard (unchanged: the same repairs every model gets)
             ─► services/story/craft.review: deterministic head-of-story notes (lost business, hand-over to someone absent,
                close-up of someone absent, nothing changes hands, everyone only talks, one framing throughout, opens close,
                repeated framing, no close-up, flat emotion, long lines, too much talk incl. lines the engine would cut)
             ─► notes? one revision in the same conversation (append-only: the assistant turn goes back with its thinking
                blocks; CLAUDE_REVIEW_PASSES), keep the version with fewer notes ─► story gate (human approval, as before)
    failure (no key / offline / refusal / bad answer) ─► ProviderInvocationError ─► router: Ollama ─► template

    storyboard shot: + shot (wide|two_shot|medium|close_up|over_shoulder), subject, angle (eye|low|high); "" = classic
    from_storyboard._framed_camera: lens + distance from the subject's own eye height (a child's close-up at a child's
        eye level), over-the-shoulder behind the listener on the camera side (180-degree rule), moves scaled to distance
    IR / render spec camera: + frame [ids] — framing.fit_marks fits only those (a close-up no longer pulls back to fit
        everyone); the Blender camera and the Godot previs both use framing.framed, so the animatic frames like the render

Kept deliberately: a storyboard that names no framing compiles to the byte-identical classic camera (35 mm, 5.5 m, no
`frame` key), so the goldens, the render cache and every Ollama storyboard are unchanged; the Ollama prompt is not
changed. The storyboard's emotions now include the 3D face's full set (angry, afraid, thinking were unreachable).

Cost and safety: the only paid component; `cost_tier="paid"`, licence class `paid-api` (allowed with a notice, listed in
LICENSES.json), estimated cost per story recorded in `models_used` and `story/story_vN_review.json`. The key lives in
the API process only: MCP servers get an allow-listed environment (`mcp_provider.server_environment`). Tests force
`CLAUDE_ENABLED=false` (tests/conftest.py) and use a fake client; switched off, the provider never opens a socket.

## MVP 2: kit characters and director mode (2026-11-02)

Plain-language walkthrough: `docs/GUIDE_MVP2.md`.

    STORY_MODE=director   story step = template placeholder; the director's storyboard comes in at the story gate
                          (scripts/director.py); object models matched by name; Ollama not enabled; ComfyUI off-path
    FORGE_SKELETON=kit    rig.PROFILE: our 21 bones with the Quaternius kit's proportions (rig.KIT_SKELETON); the
                          kinematics, foot contacts, clip library (assets_library/motion_kit) and framing follow it;
                          the gateway forwards the resolved profile to every MCP server (and Blender inherits it)
    jobs._cast (kit)      driver armature (invisible, ours) + kit body (kit.py: Quaternius base + outfit + hair,
                          tinted, our accessories, face shape keys) baked by kitdrive.py from the same foot-locked
                          poses; kitdrive.bake_face plays the lip-sync / emotion / blink tracks on the kit face

## Vehicle locations (2026-10-30)

The road plan is location-independent; `forge_blender_runtime/locations.py` dresses it from data (`LOOKS`): `city`
(towers with window grids, neon on the facades facing the street, lamps), `desert` (sand, red rock, cacti, mesas),
`snow` (white slopes, snow-capped pines, white peaks), `coast` (low ground floods into a sea plane; palms). The brief's
words choose it ("neon city streets", "desert canyon", "snowy alpine pass", "coast road"); the UI and API (`vehicle.
location`) can force it. The mountain pass stays the default and its spec has no `location` key, so its cached renders
stay valid. Lesson: `PartMesh` tracks new vertices per primitive in O(mesh size), so a few hundred smooth capsules in
one mesh took 25+ min; scattered plants are now low-poly and built in batches (desert: 7.5 s).

## Vehicle shots (demo sprint)

A brief that is about a car and has no characters ("a white 80s hatchback drifting through a mountain road at dusk") is
routed to a second pipeline in the same state machine (`services/orchestrator/vehicle_steps.py`; `brief.kind ==
"vehicle"`, chosen automatically by `services/vehicle/brief.looks_like_vehicle_brief` or forced with `kind`):

    validate -> plan the shot (spec + soundtrack) -> preview -> [approve] -> final render -> mix -> export

Everything after planning reuses the story pipeline's mixing, export, captions, QC and licence report, so a vehicle project
has the same status, download, resume and approval behaviour as a story project.

| Part | Where | Notes |
|---|---|---|
| Brief -> spec | `services/vehicle/brief.py` | Deterministic keyword rules (body, colour, time of day, drive mode, camera, length, corners, style); `found` records what the words chose, so a revision note ("make it night") changes only that. Brand and franchise names are recognised as a *body shape* and never reproduced; the response carries a note. |
| Motion plan | `forge_blender_runtime/vehicle_motion.py` | Pure Python, unit-tested: road from integrated curvature (corners sized to the car's run), drift model (flick, held slip angle, counter-steer, roll, pitch, line change, spinning rear wheels), tyre smoke, skid marks, 6 camera rigs and the cinematic cut sequence. Deterministic per seed. |
| Scene | `forge_blender_runtime/vehicles.py` | Procedural car from side-profile prisms and primitives (4 body types, wheel arches, lights, spoiler, stripe), road with markings, guard rails, height-field hillside, pines, distant mountains, smoke puffs, per-cut cameras switched by timeline markers (so motion blur never smears across a cut), headlights. No downloaded model, so no licence. |
| Tool | `forge_servers/blender/server.py` `render_vehicle_shot`, capability `vehicle.shot` | `VehicleSpec` validates everything before Blender starts. Frames are encoded like `render_shot`. |
| Sound | `services/audio/vehicle_sfx.py` | Engine, tyre screech and wind synthesised from the same plan (pitch follows speed and slip, screech follows the slide), mixed with the procedural music. |
| API / UI | `ProjectCreate.kind`, `ProjectCreate.vehicle`; `apps/web/index.html` | `kind`: auto / story / vehicle; optional overrides for time of day, camera, driving mode, body, colour, corners. |

Measured on the RTX 3050 laptop: 0.9 s per final-quality 720p frame (a 6 s film renders in about 2.5 minutes), 0.25 s per
preview frame.

Cinematography (second pass, after the first films looked flat): a **speed ramp** drops playback to 30 % through the first
corner's apex (the car is simulated in *car time* at 240 Hz and sampled for the film, so smoke, skid marks and sound follow
the ramp); the cut sequence is roadside fly-by -> slow-motion **orbit** around the sliding car -> a wheel-level insert -> a
low chase from beside the smoke trail -> a low front finish; a **film look** in the compositor (bloom, a time-of-day colour
grade, a touch of lens dispersion); engine pitch and tyre screech drop with the slow motion. All of it is deterministic and
unit-tested (`tests/unit/test_vehicle_motion.py`), including that the ramp is centred on the apex and that no camera sits
inside the car.

Story films, second pass: objects a scene's beats and dialogue name are added to its props (`derive_scene_props`; a sparse
scene gets sensible defaults for its set); the story's tabletop objects stand on a **hero prep table** between the
characters, where the camera sees them; characters **hold** the prop their action calls for (spoon to stir, bowl to serve,
cup to drink, phone to call: parented to the right-hand bone); a character **walks in** the first time they appear; and a
film whose shots are mostly static gets camera movement (`vary_cameras`).

Limits (deliberate for now): one car, one generated road type (mountain pass), no people; lengths 3-20 s. Held props are
not shown in the Godot previs (it draws mannequins).

## Deviations (v2)

| Architecture document | Implemented | Why |
|---|---|---|
| forge-motion tools `search_clips`, `text_to_motion`, `video_to_motion`, `blend_clips` (§10) | `plan_shot` / `analyze_shot` added; no `blend_clips` tool; `text_to_motion` answers from the library | Blending is done by the planner inside a motion block (the renderer needs the whole shot's plan, not a blended BVH). No text-to-motion model is commercially licensed (MoMask/MDM: AMASS licence; HY-Motion: territorial community licence). |
| `forge-blender.retarget_motion(bvh)` per call (§10) | Retargeting happens once, when the library is built (`ingest` job + pure-Python `retarget`) | Clips are reused across every project; retargeting per render would redo identical work. Video clips are retargeted by forge-motion with the same code. |
| Motion clips as BVH (§6.6) | Our own `animationforge.clip/1` JSON (Euler per joint + hips offset) | The renderer needs our 16-joint skeleton, not the source's; JSON is diffable, hashable and small enough to inline in a shot spec. |
| Video-to-motion produces full root motion | In place, lowest foot planted every frame | MediaPipe world landmarks are hip-relative: absolute height and travel are not observable from them. |
| Previs via the `godot-mcp` integration (§6.4, §15 Phase 5) | Own `forge-previs` MCP server driving Godot's CLI (`--write-movie`); godot-mcp verified but not used | godot-mcp starts one Godot process per scene operation and has no movie-render or position/overlap tool (`PROVIDER_VERIFICATION.md`, finding 43) |
| IR → Godot scene compiler producing `.tscn` (§15 Phase 5) | IR → `previs.json` + `tracks.bin`, played by one generic script | Godot only has to draw; baking the motion in Python guarantees it is the render's motion, and a 12-shot film is a 3 MB float file instead of thousands of scene nodes |
| Overlap report from the Godot scene (§15 Phase 5) | Computed in Python from the foot-locked tracks and Blender's real set layout | Testable without an engine, on a finer clock (24 fps) than the animatic's (12 fps) |
| "Later: interactive web export of scenes" (§6.4) | Not built | Phase 6 (web studio) |
| Servers built "FastMCP style" (§10) | `mcp.server.mcpserver.MCPServer` on `mcp==2.3.0` | The current SDK is 2.x, where `FastMCP` was removed/renamed. A stdio server↔client round trip was run on this machine to confirm it works (`PROVIDER_VERIFICATION.md`). |
| Six licence classes (§3) | Added `proprietary` (and `unknown`) | Unity fits none of the six; undeclared licences must be blocked, not guessed. `proprietary` is gated like `non-commercial`. |
| IR `accessories` / env `props` are asset URIs (§7) | Also allow an unresolved semantic `tag` (`accessory_tags`, `Prop.tag`) | The storyboard only has words ("apron", "lamp"); `forge-assets` resolves them to assets in Phase 2. A prop must have an `asset` or a `tag`. |
| IR shot (§7) has no caption | Added optional `Shot.caption` | The MVP storyboard carries one; dropping it would make the migration lossy. |
| `jsonpatch` (any version) | Pinned `jsonpatch==1.33`, `jsonpointer==3.0.0` | Newer releases were hours old after years of silence and unvetted. See `PROVIDER_VERIFICATION.md`. |
| Default LLM `qwen3:4b/8b` (§6.1) | `qwen3:4b` default **but not yet pulled** here; chain falls back to `phi4-mini` → `mistral:7b` | Both fallbacks are installed and licence-verified; the architecture text names Mistral 7B / Llama 3.1 as fallbacks, `phi4-mini` (MIT, 3.8B) was added because it fits a 4 GB GPU. |
| Phase 0 acceptance: existing tests untouched | One fixture line added to `tests/unit/test_registry_router.py` (`Fake.license = …`) | An undeclared licence is blocked by design; the test double needed a declaration. No assertion changed. |
| API v2 path `/api/v2/projects/{id}/events` (§13) | SSE at `/api/v1/projects/{id}/events` | v1 is the only API today; the route moves with the rest of API v2 in Phase 6. Same payloads. |
| Redis pub/sub for progress (§9.3) | In-process thread-safe event hub | Correct for one machine; the `publish`/`subscribe` surface is what Redis will sit behind (Phase 6/7). |
| `forge-audio.search_sfx` (§10) | Not implemented | No CC0 SFX library is installed (Phase 2 only added HDRIs). Listing a tool that returns nothing would be a stub dressed as a feature. |
| `forge-assembly.encode(frames → video)` (§10) | Not implemented as a tool | forge-blender encodes its own frame sequences (needs the frames on its own disk); a separate encode tool would only add a hop. |
| `assemble(shots, transitions, …)` with per-shot transitions (§10) | **Done in Phase 2**: `transitions` = one entry per join, duration-preserving (the outgoing shot's last frame is held through the dissolve); the uniform `transition` argument keeps its overlapping behaviour | Overlapping transitions shorten the film and would desynchronise the separately mixed soundtrack. |
| Server `transport: stdio \| streamable_http \| sse` (§9.2) | stdio implemented and tested; the others are accepted by the manifest but raise "not wired yet" | Remote workers are Phase 7; claiming untested transports would be dishonest. |
| TTS chain "Kokoro → Piper → OS voices" (§6.8) | Kokoro → OS voice (Piper only via the MVP's optional `PIPER_BINARY`) | The Piper project is archived (successor is GPL); Kokoro covers the need. |
| Kokoro weights int8/fp16 for speed on small machines | fp32 only | Measured: int8 was ~10× *slower* here. |
| Circuit breaker always applies (§9.3) | Never skips the last remaining provider | Skipping it blocks recovery after the user fixes the engine (found by the resilience test). |
| Test fixture `client` uses MCP servers | `client` uses in-process providers only; `mcp_client` enables servers | Keeps the 52 MVP tests hermetic (they now double as the "all MCP down" suite); new e2e tests use `mcp_client`. |
| Characters from CC0 kits (Quaternius/Kenney) customised procedurally (§6.7, §8) | **Generated** characters are the default; the Quaternius import path exists but is not used by renders yet | The kits are only downloadable through an interactive itch.io page, and their contents/rig are unverified until the user supplies the zips. The generated characters ship now, at zero manual steps, and are driven by the same identity the 2D gate locks. |
| Character rigs via Rigify + auto weights (§6.7) | A fixed 21-bone skeleton with rigid skinning, generated in code | Deterministic, glTF-exportable, no automatic-weight artefacts; Rigify adds controls we do not need for procedural animation. |
| Toon outlines with the Line Art modifier (§8) | Inverted-hull outlines (Solidify + back-face-culled material) | Renderer-agnostic and unaffected by the Grease Pencil API changes in Blender 4.3+/5. |
| Blender 4.2 LTS (§6.2) | **5.2.2 LTS** | 4.2 is no longer an LTS line; the page lists 5.2 and 4.5. 5.2.3 was a day old, so 5.2.2 was pinned. Eevee in 5.x is the "Next" renderer (id `BLENDER_EEVEE`). |
| Eevee final quality (§8: "samples 64") | 24 samples (preview 8) | Measured: render time is linear in samples and 16 ≈ 64 visually; 64 would put a 60 s film at ~85 min, the target is < 45 min. |
| Render per shot "in parallel" across frame chunks (§8) | Parallel across shots (max 2 Blender processes), one process per shot | Simpler and crash-isolated; frame-chunk splitting matters for single long shots and is a Phase 7 optimisation. |
| Blender "worker image" (§15 Phase 2) | A pinned portable Blender fetched by `fetch_models.py`; no container image | Containers are Phase 7. |
| Motion library clips + retargeting (§6.6) | Procedural motion (T0 layer from §6.6) only | Retargeting the Quaternius clips needs them ingested and inspected; text-to-motion/mocap are Phase 4. |
| Fixture `mcp_client` enables every server | Pinned to tier T0 (no Blender); `blender_client` runs the 3D path | Keeps the Phase 1 e2e tests fast and deterministic. |
| Concept options from forge-comfy via `concept.character` (§11 stage 3: "`concept.character` ×3 options") | One tool call renders all 3 seeds and returns ONE labelled sheet + a palette per option | One cache entry per request; the palette is read from each option's own image and travels in the cached result; the pipeline needs only the colours (the 3D character is built from the identity, not from the image) |
| `background(prompt, depth?)` / `background_depth` (§10, §15 Phase 3) | `background_sd15` **without a depth map** | A depth map needs a depth-estimation model (licences differ by model size, some non-commercial) or a custom node (we run ComfyUI without any). Nothing in the pipeline consumes depth yet. |
| IP-Adapter for character consistency (§6.3) | **Not adopted** | Requires custom nodes (third-party code in the engine) — contrary to `--disable-all-custom-nodes`. Cross-view consistency comes from Blender; `turnaround_sd15` is flagged experimental. |
| "chosen concept drives material colours/texture" (§15 Phase 3) | **Colours: done. Texture: generated (`image.texture`, seamless) but not yet applied to the 3D materials** | Applying an image to a material changes the shot spec's cache key (content, not path) and the Blender runtime; scheduled as a follow-up rather than half-done. |
| Community ComfyUI MCP server wrapped (§6.3) | Own `forge-comfy` | The two community servers lack versioned workflows, bounded parameters, step progress and a licence gate (see `PROVIDER_VERIFICATION.md`). |
| `restyle_frames(frames_uri, control=depth\|lineart)` | `restyle_frames(image_path)` with a **Canny** ControlNet, one frame per call, T2+ | Canny works from any frame; depth/lineart need Blender passes the runtime does not render yet. Node names verified against the real `/object_info`; the ControlNet weights are optional and **the workflow has not been run**. |
| SD 1.5 single-file fp16 weights | The official 4.27 GB checkpoint (ComfyUI casts to fp16 on the GPU) | No ungated single-file fp16 build from a publisher whose licence we have read. |
| `forge-llm` MCP server (§10) | Still not built | Phase 3 is images; the story model still runs through the in-process Ollama provider. |
| Zero-cost providers only (rule C1) | One opt-in paid provider: Claude for `story.generate` (`CLAUDE_ENABLED=false` by default) | The owner asked for it (2026-11-01): the 4B local model is the quality ceiling of the films. Every MCP server stays free/local; the free install is unchanged and still works with no key. |
| Story model via an MCP server (`forge-llm`, §10) | Claude runs in-process like Ollama (`forge_gateway/providers/claude.py`) | It is one HTTPS call per pass and needs the API key, which MCP servers must never receive. |
| Characters from CC0 kits (Quaternius/Kenney) (§6.7, §8) | MVP 2: Quaternius Universal Base Characters + Modular Outfits (free Standard tiers, CC0, manual inbox download) driven from our skeleton; the toy humanoid stays the default profile and the fallback | Driving the kit from our skeleton kept clips, foot lock, business and QC; only the body changed. The free tiers limit variety (2 bodies, 2 outfits). |
| Characters retarget per render | Two clip libraries, one per skeleton profile, each retargeted once | A clip retargeted for the toy's 0.53 m legs would slide on the kit's 0.885 m legs. |
| "Train" the story model on our films | In-context: a Director prompt written from our engine's limits + one rendered example + an automatic review/revision loop | Fine-tuning is not something we can do for Claude; the prompt, schema and review are versioned code and can be improved per film. |
| anthropic SDK 2.3.0 (latest) | `anthropic==1.11.0`, `jiter==0.17.0` | The dependency rule: no release younger than 30 days (2.3.0 and jiter 0.18.0 were 9 days old). 1.11.0 has structured outputs, adaptive thinking, effort and `fallbacks: "default"` (checked in the installed package). |
| Servers in `forge_servers/` standalone | They import `core.*` / `services.audio` / `services.render.ffmpeg` | Shared Tier-0 libraries, same distribution; "standalone" means independently runnable, not dependency-free. |

## Verification status
**Phase 5 additions:** unit tests (rotation → quaternion maths and the Godot axis change; mannequin parts on the real
skeleton; collision analysis incl. the Phase-4 walk-through-a-co-star regression; the previs compiler: float-count
integrity, timeline alignment, camera = the render's camera, nose direction for every facing, captions, flagged props;
the shared actor construction; obstacles; the runner's protocol and generated project; document validation rejecting
malformed input before the engine starts), contract tests (the real forge-previs subprocess driving the real Godot: right
size/length/frame count, non-blank and cut where compiled, **a flagged overlap visibly red in the pixels**, cache hit with
the file restored, every bad input = INVALID_INPUT without starting the engine, `ENGINE_UNAVAILABLE` with the install
command when Godot is missing), integration tests on the real engines (layout = the real set and exact obstacles; the
acting area is clear in all 9 templates; a deliberately overlapping prop caught and flagged in the rendered animatic; the
66.9 s demo film's animatic in 27 s), and e2e through the API (the Previs gate shows the Godot animatic with motion and
overlap reports; no Godot → playblast fallback with a warning). **Looked at:** the first render (found the
overexposure) and the overlap frame. **Not verified:** the window never being visible on screen (frames are correct with
`--position -30000,-30000`, but I did not watch for a taskbar flash); Linux (needs a display: xvfb, Phase 7); macOS;
interactive/web export of scenes.

**Phase 4 additions:** unit tests (rotation maths and FK; retargeting round trip, T-pose sources, ground lock, exact-period
sampling; clip playback, wraps, cross-fades, null fades; vocabulary agreement across story schema / IR / render schema /
2D renderer, synonyms; planning of loops, one-shots, walk- and run-ins, entry sides, determinism, schema rejection of
malformed motion; two-bone IK, floor clamp, foot lock; foot QC on idle, the procedural walk and a too-fast body), contract
tests (the real forge-motion server through the gateway, on a synthetic library: plan + QC, text-to-motion labelled as
library search, every bad input = INVALID_INPUT, degraded without a library, tools/list snapshot) and integration tests on
the real thing (library intact and covering the vocabulary; our FK = Blender's armature to 0.1 mm; QC calibration on
real clips; video-to-motion of a filmed mannequin against ground truth). **Looked at:** two rendered 5 s shots.
**Not verified:** a full film end to end with an LLM-written story using the new words (the e2e 3D test uses the template
story); video-to-motion on real camera footage of a person (only a filmed mannequin); the 2D renderer's look for the new
words beyond "renders and differs from idle".

**Phase 3 additions:** unit tests (GPU budget; workflow catalogue incl. the licence gate; palette extraction and tiling;
prompt composition; client against a protocol-faithful fake ComfyUI: progress, validation errors, execution errors, timeout and
cancellation both interrupt the engine, corrupt outputs; installer selection by driver/tier/gating; real `.7z` extraction),
contract tests (the real forge-comfy server subprocess through the gateway: cache, VRAM release, every error code, bad
arguments never reach the engine) and e2e through the API (3 AI options per character with palettes, the chosen option becomes the
locked colours, "request changes" gives new pictures, graceful fallback with one warning, silent on CPU-only workers).
**Verified on the dev machine (2026-10-28, RTX 3050 4 GB, driver 566.07):** ComfyUI v0.39.0 (cu126 build) starts; all 12 launch
flags are accepted by that tag; every node and input of the 6 workflows exists in the real `/object_info`; SD 1.5 makes concept
images in ≈ 7 s each warm (12–15 s cold), GPU memory returns to ≈ 145 MiB after a call; a tileable texture measures seam 7.9;
ComfyUI and Blender requested together never held more than 3000 MB of the budget at once (they took turns, no out-of-memory);
and `tests/e2e/test_comfy_real_pipeline.py` runs the whole feature through the API with both real engines (AI options →
chosen colours on the 3D characters → finished film, 157 s). Numbers: `PROVIDER_VERIFICATION.md` → *Real-engine results*.
**Still not verified:** the ControlNet (`restyle_controlnet_sd15`) and FLUX workflows have never been *run*; Linux/macOS (no
portable build exists; `COMFYUI_DIR` / `COMFYUI_URL`); behaviour with an LLM-written story (Ollama was off in the real run).

**Phase 2 additions** (Windows, RTX 3050, Blender 5.2.2): contract tests of forge-blender against a real server
process, integration tests against real Blender (sheets, rigged GLB with 21 joints, shot MP4 of the right length,
one-line edit = one shot re-rendered, missing Blender = clean `ENGINE_UNAVAILABLE`), a perceptual-hash golden test
on a 2-shot IR, and e2e through the API: a 3D film (3D review images, 3D shots, assembled with per-join
transitions, bill of materials) and the no-Blender 2D fallback with its warning. **Not verified:** other
GPUs/OSes (Linux Blender path is untested), `BLENDER_MAX_PARALLEL` > 2, the Quaternius kits, 9:16 and 1:1 3D films
beyond camera-fit unit logic, `toon`/`clay` full films (frames inspected, not full runs).

Kids' cartoons (November 2026): the `toon` profile keeps the toy skeleton under new toy bodies with painted faces
(`toon`, `toonplan`, `toonface`), and adds cartoon acting (`acting`), screen-space stickers (`services/render/stickers`,
`overlays`), a narrator with no body (`Character.offscreen`) and gentle pacing. `docs/GUIDE_KIDS_CARTOONS.md` explains it.

Phase 1 (Windows, Python 3.13), 330 tests: unit, contract (real MCP server subprocesses), golden, full
E2E through the API (failure → resume, reject → regenerate, restart recovery, **Kokoro voice through MCP,
audio server killed mid-run → OS-voice fallback → run completes, cache hits on a second identical run**), live
SSE over HTTP, real Ollama story (`phi4-mini`), real Kokoro + Rhubarb + EBU R128 mix + QC + captions.
**Not verified**: Postgres/Celery/MinIO mode, Docker build, macOS/Linux (every Phase 1 path is exercised on
Windows only), `qwen3:4b` (not pulled), any external MCP engine, `streamable_http`/`sse` transports, GPU use.
