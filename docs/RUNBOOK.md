# Runbook

How to install, run, check and troubleshoot AnimationForge on one machine. (Multi-node operation is Phase 7.)

## 1. Install (Windows PowerShell; same commands elsewhere)

```powershell
cd animationforge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[audio,dev]"        # app + neural TTS + test tools
.\.venv\Scripts\python.exe scripts\fetch_models.py                  # Kokoro (326 MB + 28 MB) and Rhubarb (87 MB)
ollama pull qwen3:4b                                                # story model, Apache-2.0, 2.5 GB
.\.venv\Scripts\python.exe scripts\fetch_models.py --only blender-5.2.2-windows   # 3D renderer: 404 MB download, ~1.2 GB on disk
.\.venv\Scripts\python.exe scripts\fetch_assets.py                                # HDRIs (CC0, 11 MB); lists optional manual packs
```

```powershell
.\.venv\Scripts\python.exe scripts\fetch_models.py --list      # what THIS machine would get (tier + NVIDIA driver aware)
.\.venv\Scripts\python.exe scripts\fetch_models.py             # ComfyUI (1.9 GB) + Stable Diffusion 1.5 (4.3 GB) + the rest
```

**AI concept art (Phase 3)** needs a GPU worker (tier T1+, ≥ 4 GB) and ~6.2 GB of downloads: ComfyUI's portable build and the
SD 1.5 weights. ComfyUI bundles its own PyTorch, so the build must match your **NVIDIA driver**: CUDA 13 needs driver ≥ 580,
the CUDA 12.6 build ≥ 560.76. The installer picks for you (`--list` shows the choice). If the driver is too old for both it says
so; update it from https://www.nvidia.com/drivers (free). Without ComfyUI everything still works: the character gate shows the
generated options and one warning that says why.

`fetch_models.py` with no arguments installs what your platform, GPU tier and NVIDIA driver need, Blender included
(`--all` adds optional/T2+ entries; `--only comfyui` forces the group). Downloads resume
after a dropped connection (re-run the same command). Blender needs **no installer and no admin rights**: it is
unpacked under `models/blender/` and is separate from any Blender you installed yourself. On Linux use
`blender-5.2.2-linux`; on macOS install Blender 5.2 LTS from blender.org and set `BLENDER_BINARY`.

**Optional, better characters (manual, free):** download the *Standard* zips of Quaternius' *Universal Base
Characters* and *Universal Animation Library* (steps are printed by `fetch_assets.py`) into `assets/inbox/`, then
re-run `fetch_assets.py`. They are verified and installed, but no render uses them yet (see ARCHITECTURE.md, Phase 2).

`fetch_models.py` verifies every file's sha256 and refuses entries the licence policy forbids. It is safe to
re-run; `--list` shows what is installed, `--check` re-hashes it. Nothing downloads at runtime: a missing model is
reported as `ENGINE_UNAVAILABLE` with this command in the message, and the product falls back.

## 2. Run

`run.bat` (or `python -m apps.api.main`) → http://127.0.0.1:8000. The MCP servers (`forge-audio`,
`forge-assembly`) start by themselves the first time they are needed and stop when the API stops.

## 3. Is it healthy? (read-only checks)

| Command | Tells you |
|---|---|
| `python scripts/verify_providers.py` | Every provider: enabled?, reachable?, tier, licence class, version, why it is disabled |
| `python scripts/fetch_models.py --list` | Which models/binaries are installed |
| `python scripts/snapshot_tools.py --check` | Have any MCP server's tool schemas changed since the committed snapshot? |
| `python scripts/audit_deps.py --project ".[audio]"` | Age, licence and copyleft flags for every package an install would bring in |
| `GET /api/v1/providers` | Same as `verify_providers`, plus circuit-breaker state and per-provider counters |
| `GET /health` | Aggregate health for the UI |
| `python scripts/fetch_assets.py --list` | Which CC0 assets are installed / waiting for a manual download |

## 4. Watching a run live

`GET /api/v1/projects/{id}/events` is a Server-Sent-Events stream (`?api_key=…` if `API_KEY` is set):

```
curl -N "http://127.0.0.1:8000/api/v1/projects/<id>/events"
```

Events: `stage.started` / `stage.completed`, `job.progress` (per-provider, with message), `provider.fallback`
(who failed, who took over, the error code), `approval.required`, `animation.completed`, `pipeline.failed`.

## 5. Where things are

| What | Where |
|---|---|
| Project files, DB | `data/` (`DATA_DIR`) — `data/projects/<id>/…` |
| Result cache | `data/cache/` — safe to delete; refills as needed |
| Models and binaries | `models/` (`MODELS_DIR`), described by `config/models.yaml` + `config/models.lock.json` |
| MCP server definitions | `config/mcp_servers/*.yaml` |
| Tool-schema snapshots | `docs/provider_snapshots/*.json` |
| Deliverables per film | `data/projects/<id>/final/`: MP4, thumbnail, `*.srt`, `*.vtt`, `qc_report_vN.json`, `manifest_vN.json`, `LICENSES.json` |

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Voice is the Windows/OS voice, not Kokoro | `forge-audio` unavailable: models missing, `.[audio]` not installed, or its circuit is open | `verify_providers.py` NOTE column; `fetch_models.py`; `pip install -e ".[audio]"`; open circuits close by themselves after 30 s |
| `ENGINE_UNAVAILABLE … model files missing` | Models not downloaded | `python scripts/fetch_models.py` |
| Film has no lip-sync data (warning "Lip-sync data unavailable") | Rhubarb not installed | `fetch_models.py` (lip-sync is optional; the 2D renderer does not need it yet) |
| Warning "voice engine changed during synthesis" | The audio server died mid-run; the film was re-recorded with the surviving engine so every character keeps one voice | Look at `provider.fallback` events / server logs; no action needed |
| Warning "Quality check fail: audio track is silent" | The final mix has no audible audio | Check `qc_report_vN.json`; usually voice/music both disabled while audio was expected |
| `circuit open (retry in Ns)` in an error | A provider failed 3 times in a row; it is skipped while a fallback exists | Fix the cause; it is probed again after the cooldown (`BREAKER_COOLDOWN_SECONDS`). The *last* remaining provider is never skipped |
| A server will not start | Bad manifest (typo is fatal at API start) or missing dependency | API log `mcp.server_start_failed … reason`; run `python -m forge_servers.audio` by hand to see its stderr |
| Orphaned `python -m forge_servers.*` processes | A hard kill of the API skips cleanup | List them with `Get-CimInstance Win32_Process \| ? CommandLine -match forge_servers` and stop only those PIDs (never `taskkill /IM python.exe`: that kills every Python program). A normal exit reaps its children automatically |
| Film warning "3D render unavailable … 2D fallback" | Blender missing/wrong version, GPU tier below T1, or a shot failed twice | The warning carries the reason. `verify_providers.py` shows `forge-blender` health and why; `fetch_models.py --only blender-5.2.2-windows`; `WORKER_TIER=T1` forces the tier if auto-detection is wrong |
| `Blender X found … validated on 5.2 LTS only` | A different release line is installed/configured | Use the pinned build (`fetch_models.py`), or `FORGE_BLENDER_ANY_VERSION=1` to accept other lines at your own risk (renders may differ) |
| 3D shots are slow | ~1.4 s/frame at 720p/24 samples on an RTX 3050 | Lower the resolution or choose *draft* quality (15 fps, 8 samples); `BLENDER_MAX_PARALLEL` (default 2) raises throughput only if VRAM allows |
| A render takes far longer than the log says it should, or progress freezes then jumps | The laptop went to sleep (Windows Modern Standby pauses every process). Seen in Phase 2: 26 min of rendering took 83 min | Plug in, keep the screen on, and set *Sleep → Never* while rendering (Settings → System → Power). The server also asks Windows to stay awake during renders, but that is **unverified** against Modern Standby |
| Character gate says "AI concept art is not available (…)" | ComfyUI missing, weights missing, or the engine failed (the reason is in the warning) | `fetch_models.py --list`; `python scripts/verify_providers.py` (`forge-comfy` row); engine log: `data/comfy/comfyui.log` |
| ComfyUI exits at start ("no NVIDIA driver", "CUDA driver version is insufficient") | NVIDIA driver older than the build's CUDA | Update the driver, or `fetch_models.py --only comfyui-0.39.0-windows-cu126` (CUDA 12.6, driver ≥ 560.76) |
| First concept image takes minutes | ComfyUI starts (imports PyTorch, initialises CUDA) and loads the 4 GB checkpoint the first time | Normal once per session; later images are seconds. Set `COMFY_FREE_AFTER_JOB=false` on ≥ 8 GB cards to keep the weights loaded |
| Out-of-memory in a concept job | Another GPU program holds VRAM | Close it; or `COMFY_EXTRA_ARGS=--lowvram`; or lower `width`/`height` |
| Orphaned `blender.exe` after a hard kill | Same as the servers: a hard kill skips cleanup | Stop only the PIDs whose command line contains `forge_blender_runtime` |
| `COMMERCIAL_MODE` blocks something you need | Policy working as intended | `docs/LICENSING.md`; only set `COMMERCIAL_MODE=false` for private non-commercial use |

## 7. Tests

```powershell
.\.venv\Scripts\python.exe -m pytest                           # everything (~4 min): 330 tests
.\.venv\Scripts\python.exe -m pytest -m "not integration and not e2e"   # fast: unit + contract + golden
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_mcp_pipeline.py     # the Phase 1 acceptance tests
```

Tests that need Ollama, Kokoro, Rhubarb or an OS voice skip themselves when those are absent.

## 8c. Previs (Phase 5)

`python scripts/fetch_models.py` installs Godot 4.7.2 (86 MB, checksum-verified) on T1+ machines, like Blender. Set
`GODOT_BINARY` to use another Godot 4.7.x. The Previs gate's video is now a Godot animatic of the film's blocking,
camera and timing, rendered in seconds; the status API gains `previs` (engine, speed, overlaps) and `motion`.

| Symptom | Cause / fix |
|---|---|
| Warning "Previs animatic unavailable (… Godot not found …); showing the Blender playblast instead" | Godot is not installed: `python scripts/fetch_models.py --only godot-4.7.2-windows` |
| Warning "Previs found N overlaps: pip walks through crate (shot s3, 0:12)…" | Real blocking problem: a character's path crosses a prop or another character. Fix the blocking (positions, a set's props) or approve to keep it. The animatic shows it red. |
| `verify_providers.py` shows `forge-previs  unhealthy` | Godot missing or not 4.7.x (`reason` is in the health output) |
| A black or empty animatic | Run the engine by hand: `godot --path <throw-away project> --rendering-method gl_compatibility`; usually a GPU driver without OpenGL 3.3 |

## 8b. Motion (Phase 4)

| Command | What it does |
|---|---|
| `python scripts/fetch_assets.py` | Downloads the CC0 Quaternius packs (sha256-pinned) and builds the motion library (needs Blender) |
| `python scripts/build_motion_library.py [--force] [--list]` | Rebuild / list the retargeted clips (`ASSET_LIBRARY/motion/`); a no-op when nothing changed |
| `pip install -e ".[motion]"` then `python scripts/fetch_models.py --only mediapipe-pose-landmarker-full` | Optional: video-to-motion (MediaPipe, CPU) |

Symptoms: **"Motion library unavailable"** warning → forge-motion is disabled or the library is not built (`fetch_assets.py`).
**"Foot-sliding QC failed for shot_3 pip (walk_in)"** → open the manifest's `motion` report: `source: procedural` means the
library lacked the clip (or is missing) and the Phase-2 walk was used; a library clip failing is a bug worth a report.
No new settings: forge-motion reads `ASSET_LIBRARY` and `MODELS_DIR`.

## 8a. Settings added in Phase 3

| Variable | Default | Meaning |
|---|---|---|
| `COMFYUI_DIR` | *(auto)* | A ComfyUI folder (containing `main.py`, or a portable root with `ComfyUI/` and `python_embeded/`); otherwise the build in `models/comfyui/` |
| `COMFYUI_URL` | *(unset)* | Attach to a ComfyUI somebody else runs (e.g. `http://gpu-box:8188`) instead of managing one |
| `COMFY_EXTRA_ARGS` | *(empty)* | Extra ComfyUI flags for unusual hardware, e.g. `--lowvram` |
| `COMFY_FREE_AFTER_JOB` | `auto` | Unload the weights after each call (`auto` = on 4–6 GB GPUs, so Blender can use the card) |
| `GPU_BUDGET_MB` | `0` | VRAM the gateway lets servers lease at once: 0 = 90 % of the detected card, −1 = unlimited |

## 8. Settings added in Phase 2

| Variable | Default | Meaning |
|---|---|---|
| `BLENDER_BINARY` | *(auto)* | Explicit Blender path; otherwise the pinned build in `models/blender/`, then standard install locations, then `PATH` |
| `ASSET_LIBRARY` | `assets_library/` | Where `fetch_assets.py` installs and forge-blender reads CC0 assets |
| `BLENDER_MAX_PARALLEL` | `2` | Concurrent Blender processes per worker (each ~0.6–1 GB VRAM at 720p) |
| `FORGE_BLENDER_ANY_VERSION` | unset | `1` accepts a Blender outside the validated 5.2 line |

3D is chosen by the project's *style*: "pixar", "3D cartoon", "toon/anime", "clay" render in 3D; "storybook/2D/flat/
paper/watercolour" stay on the 2D renderer. Run the acceptance film: `python scripts/demo_story.py --auto --3d`.

## 9. Settings added in Phase 1

| Variable | Default | Meaning |
|---|---|---|
| `FORGE_SERVERS_ENABLED` | `true` | `false` = in-process Tier-0 providers only |
| `WORKER_TIER` | `auto` | `auto` probes `nvidia-smi`; or force `T0`–`T3`. Providers needing a higher tier are not offered |
| `MODELS_DIR`, `CONFIG_DIR` | `models/`, `config/` | Model store and manifests |
| `KOKORO_MODEL` | `kokoro-v1.0-fp32` | Model id from `config/models.yaml` |
| `RHUBARB_BINARY` | *(auto)* | Explicit path to Rhubarb |
| `BREAKER_FAILURES`, `BREAKER_COOLDOWN_SECONDS` | `3`, `30` | Circuit-breaker tuning |
| `RESULT_CACHE_ENABLED` | `true` | Disable to force recomputation |
