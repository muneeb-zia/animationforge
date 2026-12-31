# MCP providers

Agents only request **capabilities** through `MCPRouter.invoke(capability, payload)`. The registry ranks
enabled providers by score (spec §5); on failure the router tries the next one and records every attempt.

## Built-in (enabled, zero install)

| Provider | Capabilities | Notes |
|---|---|---|
| `ollama` | `story.generate` | Local LLM; validates + retries. Model chain `qwen3:4b` → `phi4-mini` → `mistral:7b`; each must be pulled **and** licence-compatible (`docs/LICENSING.md`) |
| `template_story` | `story.generate` | Deterministic fallback (lower score → used only if Ollama fails) |
| `procedural2d` | `character.concept_sheet`, `character.expression_sheet`, `scene.concept`, `shot.still`, `render.timeline` | Pillow + NumPy; pipes frames to FFmpeg |
| `local_audio` | `voice.synthesize`, `music.generate`, `audio.mix` | SAPI / say / espeak / Piper; procedural music; ducking mixer |
| `ffmpeg` | `video.mux`, `video.thumbnail` | Bundled via imageio-ffmpeg |

## MCP servers (Phase 1) — real, tested, enabled by default

Real MCP servers over stdio, declared in `config/mcp_servers/*.yaml` and started lazily by the gateway. Each
outranks the in-process provider for the same capability; the router falls back to the in-process one if the
server is missing, crashed, or timing out (`FORGE_SERVERS_ENABLED=false` turns them all off).

| Server | Capabilities | Tools | Fallback |
|---|---|---|---|
| `forge-audio` | `voice.synthesize` (Kokoro-82M), `lipsync.visemes` (Rhubarb), `music.generate`, `audio.mix` (EBU R128 −14/−23 LUFS) | `health`, `list_voices`, `synthesize`, `lipsync`, `compose_music`, `mix` | `local_audio` (OS voice, MVP mixer); no fallback for lip-sync (optional) |
| `forge-assembly` | `video.mux`, `video.thumbnail`, `captions.generate` (SRT/VTT), `assemble.film` (concat + dissolve/fade/wipe), `qc.check` | `health`, `mux`, `thumbnail`, `build_captions`, `assemble`, `qc` | `ffmpeg` for mux/thumbnail; captions and QC are skipped with a warning |

| `forge-blender` (T1+) | `character.concept_sheet`, `character.expression_sheet`, `character.build` (turnaround + GLB), `scene.concept`, `scene.build`, `shot.still`, `render.playblast`, `render.shot`, `scene.layout`, `vehicle.shot` | `health`, `concept_sheet`, `expression_sheet`, `build_character`, `build_environment`, `shot_still`, `render_playblast`, `render_shot`, `environment_layout`, `render_vehicle_shot` | `procedural2d` (the whole 2D look); the pipeline warns when it falls back |

`forge-blender` (Phase 2) runs Blender 5.2 LTS headless, one process per job. It needs a T1+ GPU; on a T0 worker it is
not offered and the 2D renderer serves everything. `render.shot` / `render.playblast` have no 2D twin (the 2D
renderer renders the whole timeline in one call), so the orchestrator handles that fallback itself.

| `forge-comfy` (T1+) | `concept.character` (3 AI options + palettes), `image.texture` (seamless), `image.background`, `image.turnaround` (experimental), `image.restyle` (T2), `workflow.run`, `workflow.list` | `health`, `concept_art`, `texture`, `background`, `turnaround`, `restyle_frames`, `run_workflow`, `list_workflows` | none needed: the character gate shows the generated options and a warning |

`forge-comfy` (Phase 3) runs ComfyUI (GPL-3.0) as a locked-down child process with versioned workflow templates; the
licence gate refuses a workflow whose weights forbid commercial use (FLUX.1-dev). It leases 3000 MB of the shared GPU budget.

| `forge-plates` (T0) | `plate.depth`, `plate.render`, `plate.finish_clip`, `plate.weather`, `plate.still`, `plate.check`, `plate.check_take`, `plate.sheet` | `health`, `depth_maps`, `render_plate`, `finish_clip`, `lay_weather`, `plate_still`, `check_plates`, `check_take`, `plate_sheet` | none: a documentary Short needs it |

`forge-plates` turns a painted plate into a filmed shot: Depth Anything V2 Small (Apache-2.0; the larger sizes are non-commercial) in its own process, then camera moves on depth, weather and light in OpenCV. The plates come from `forge-comfy`'s `image.plates` (Z-Image Turbo, then Real-ESRGAN x4plus). Shots that need real motion go through `forge-comfy`'s `video.animate_plate` (Wan 2.2 TI2V 5B, Apache-2.0, measured at about three minutes per second of video on a 4 GB card at 544x960) and `plate.finish_clip`, which holds the plate's colour and matches the grain. `plate.check_take` compares each generated take with its plate and refuses one that blew up or melted, so the script tries another seed (up to three takes); it cannot see small changes such as a sail that appears, so the director still looks. `plate.weather` lays the same rain, mist and lightning over any finished clip, which is how a 3D shot from `forge-blender` gets them. The 3D version of a Short is filmed in a world built by `forge_blender_runtime/docisle.py` (the Flannan Isles: Blender's ocean simulation, Poly Haven CC0 textures and models, Quaternius CC0 characters playing Animation Library clips), chosen by named views through `render_doc_shot`; its geography is pure Python in `isleplan.py`. `plate.photo` crops a real photograph into a plate and `plate.film_clip` frames a piece of real archive film (`config/archive.json`). `music.write_score` on `forge-audio` writes a film its own score, its sections cut to the film's cuts. A documentary Short also uses `forge-audio`'s `audio.align`, `music.pick` and `audio.measure_voice`, and `forge-assembly`'s `video.grade`, `video.fit_for_upload` and `video.contact_sheet`. `scripts/make_faceless.py` only calls these tools in order; the `make-short` skill is how to direct one.

| `forge-motion` (T0) | `motion.plan` (attach library motion + foot QC to a shot), `motion.qc`, `motion.search`, `motion.clip`, `motion.text` (library search), `motion.video` (MediaPipe, optional) | `health`, `plan_shot`, `analyze_shot`, `search_clips`, `get_clip`, `text_to_motion`, `video_to_motion` | none needed: actors keep their procedural stand-in and the run warns once |

`forge-motion` (Phase 4) serves the CC0 motion library retargeted onto our skeleton; it is pure CPU and runs on every tier.

| `forge-previs` (T1) | `previs.render` (compiled previs → MP4 animatic) | `health`, `render_previs` | the Blender playblast, then the 2D renderer |

`forge-previs` (Phase 5) runs Godot 4.7.2 (MIT) with the Compatibility renderer; the compiler (`services/previs`) decides
everything that moves, Godot draws. `forge-blender` also serves `scene.layout` (the world-space boxes of a set, used by
the overlap report). `godot-mcp` (Coding-Solo, MIT) was verified — 14 editor-automation tools, one Godot process per
operation, no render tool — and is **not** used; its snapshot is `docs/provider_snapshots/godot-mcp.json`.

Tool schemas are snapshotted in `docs/provider_snapshots/` and checked by the contract tests
(`python scripts/snapshot_tools.py --check`). Operational detail: `docs/RUNBOOK.md`.

## External engines (disabled; `ENABLE_EXTERNAL_PROVIDERS=true` to register as active)

`blender`, `comfyui`, `godot`, `unity`, `pinoc`, `threews` — HTTP adapters (`POST {url}/invoke`,
`GET {url}/health`) written against a **hypothetical** bridge contract. They have never been run
against a real server, so treat them as scaffolding. Their capability names (`render.frame`,
`image.generate`, …) are not yet called by the pipeline. They are replaced by real MCP servers
(`forge-blender`, `forge-comfy`, godot-mcp, …) phase by phase.

`unity` (proprietary), `pinoc` and `threews` (freemium SaaS) are **licence-blocked**: the registry will not
enable them even with `ENABLE_EXTERNAL_PROVIDERS=true`. `python scripts/verify_providers.py` shows the
reason for each.

### How to add a better renderer (e.g. Blender)
1. Implement an `MCPProvider` whose `capabilities` include `render.timeline` (same payload as
   `procedural2d`: `timeline`, `out_path`, `audio_path`, …, returns `{"path": ...}`). Declare its
   `license` and `version` — an undeclared licence is blocked.
2. Register it in `apps/api/main.py::build_registry` with a higher `quality` score.
3. The router automatically prefers it and falls back to `procedural2d` if it fails — no pipeline change.

## Contract tests
`tests/contract/test_providers.py` runs against **every** registered provider: health never raises,
declared capabilities are supported, unknown capabilities raise `ProviderInvocationError`, no provider
is `paid`, and built-in outputs exist on disk.
