# Provider verification log

Every external project is checked before it is wired in (architecture §16): exists and is maintained,
code licence **and** weights licence read separately, real tool/endpoint list captured, version pinned.
`UNVERIFIED` means exactly that: it was not run on this machine.

Dev machine: Windows 11, RTX 3050 Laptop (4 GB), Python 3.13.7, Ollama 0.40.5.

## Verified (Phase 0)

| name | url | version | code licence | weights licence | class | tier | verified | status | date |
|---|---|---|---|---|---|---|---|---|---|
| **mcp** (official Python SDK) | https://github.com/modelcontextprotocol/python-sdk | `2.3.0` (PyPI, released 2026-10-02) | MIT | n/a | permissive | T0 | Ran a stdio server (`MCPServer` + `@tool`) and client (`stdio_client` + `ClientSession`: `initialize`, `list_tools`, `call_tool`) on this machine → tool `add(2,3)` returned `5`, `isError=False`. `FastMCP` no longer exists (see *Findings*). | **adopted**, pinned `==2.3.0` | 2026-10-19 |
| **Ollama** runtime | https://github.com/ollama/ollama | `0.40.5` (`ollama --version`) | MIT (GitHub licence panel) | n/a | permissive | T0 | `GET /api/tags`; `POST /api/show` (returns a `license` text field); `POST /api/chat` with `format:"json"` and `think:false` (accepted by a non-thinking model). | **adopted** | 2026-10-19 |
| **qwen3:4b** = Qwen3-4B-Instruct-2507 | https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507 · https://ollama.com/library/qwen3 | Ollama tag `qwen3:4b` (2.5 GB, 256K ctx). Digest not captured: **not pulled yet** | Apache-2.0 | Apache-2.0 (HF card: `License: apache-2.0`) | permissive | T1 | Licence read from the model card only. **UNVERIFIED locally**: not pulled, not run, VRAM not measured. I did not confirm that Ollama's `qwen3:4b` is the 2507 *instruct* build rather than the original hybrid-thinking 4B (the 256K context suggests 2507). `think:false` is sent either way. | **adopted as default** (owner must run `ollama pull qwen3:4b`; until then the chain serves `phi4-mini`) | 2026-10-19 |
| Qwen3-8B (family check) | https://huggingface.co/Qwen/Qwen3-8B | n/a | Apache-2.0 | Apache-2.0 (HF card) | permissive | T2 | Licence read from the card; not pulled. Covers the `qwen3` entry in the model table. | adopted (table only) | 2026-10-19 |
| **phi4-mini** (fallback 1) | https://ollama.com/library/phi4-mini | `phi4-mini:latest`, digest `78fad5d182a7`, 2.5 GB (`ollama list`) | MIT | MIT (`ollama show --license`: "Microsoft … MIT License") | permissive | T1 | Real run: wrote the storyboard for a 12 s film that rendered to MP4 end to end (35 s total incl. voice + render). VRAM not measured. | **adopted (fallback 1)** | 2026-10-19 |
| **mistral:7b** (fallback 2) | https://ollama.com/library/mistral | digest `6577803aa9a0`, 4.4 GB, Q4_K_M, 7.2B | Apache-2.0 | Apache-2.0 (`ollama show --license`) | permissive | T1 (partial CPU offload on 4 GB) | Licence + health only. **UNVERIFIED**: story quality/latency not exercised. | **adopted (fallback 2)** | 2026-10-19 |
| qwen2.5:3b | https://huggingface.co/Qwen/Qwen2.5-3B-Instruct | digest `357c53fb659c` | n/a | **Qwen Research Licence** (HF `license: qwen-research`; local text "Qwen RESEARCH LICENSE AGREEMENT, Release Date: September 19, 2024") | non-commercial | T1 | Confirms the architecture document's warning. | **rejected as default**; blocked by the gate while `COMMERCIAL_MODE=true` | 2026-10-19 |
| llama3.1:8b, llama3.2:3b | https://ollama.com/library/llama3.1 | digests `46e0c10c039e`, `a80c4f17acd5` | n/a | Llama 3.1 / 3.2 Community Licence (local text) | community | T1 | Licence text only. | allowed with notice; not in the default chain | 2026-10-19 |
| **FFmpeg** (bundled by imageio-ffmpeg 0.6.0) | https://www.gyan.dev/ffmpeg/builds/ | `7.1-essentials_build-www.gyan.dev` | **GPL-3.0-or-later** (`ffmpeg -version` shows `--enable-gpl --enable-version3`, libx264/x265) | n/a | copyleft (external process only) | T0 | Ran as a subprocess: mux, thumbnail, render pipe; `ffmpeg -i`/`volumedetect` used to inspect outputs. | **adopted** | 2026-10-19 |
| **jsonpatch** | https://github.com/stefankoegl/python-json-patch | pinned `1.33` (2023-06) | BSD-3-Clause (LICENSE text + `License-Expression` metadata of 1.36) | n/a | permissive | T0 | RFC 6902 `replace` round trip; full unit suite. | **adopted**, pinned `==1.33` (see *Findings*) | 2026-10-19 |
| **jsonpointer** (jsonpatch dep) | https://github.com/stefankoegl/python-json-pointer | pinned `3.0.0` | BSD-3-Clause ("Modified BSD") | n/a | permissive | T0 | Exercised through jsonpatch. | **adopted**, pinned `==3.0.0` | 2026-10-19 |

### Classified from licence text only (installed locally, not adopted)

The licence classifier was run on the real `/api/show` text of every installed model; it agreed with the
static table wherever the table has an entry (`tests/integration/test_ollama_models.py`).

| model | text says | class |
|---|---|---|
| qwen2.5:1.5b, qwen2.5-coder:7b, gemma4:e4b | Apache License 2.0 | permissive |
| deepseek-r1:1.5b / 7b | MIT License (DeepSeek) | permissive — but see *Limitations* in `LICENSING.md`: distilled models can carry base-model terms |
| delcargo-ava | Llama 3.1 Community License (a local custom model) | community |

## Verified (Phase 1)

Dates 2026-10-19/20. Machine: i7-12650H (16 threads), RTX 3050 4 GB (not used by anything in Phase 1).

| name | url | version | code licence | weights licence | class | tier | verified | status |
|---|---|---|---|---|---|---|---|---|
| **kokoro-onnx** | https://github.com/thewh1teagle/kokoro-onnx | `0.6.1` (PyPI 2026-08-19; repo README: "kokoro-onnx: MIT") | MIT | n/a | permissive | T0 | Installs on Python 3.13 without PyTorch. Real synthesis on this CPU. | **adopted**, pinned `==0.6.1` |
| **Kokoro-82M** weights, ONNX build | https://huggingface.co/hexgrad/Kokoro-82M · release `model-files-v1.1` | `kokoro-v1.0.onnx` fp32, 325,505,369 B, sha256 `beb0d184…df3a` (GitHub release digest) | Apache-2.0 | Apache-2.0 (HF card; trained on "permissive/non-copyrighted audio", no extra restrictions stated) | permissive | T0 | **Measured RTF 0.22** (1.2 s to speak 5.6 s) and 0.28 on 49-char lines; 54 voices (`voices-v1.0.bin`, sha256 `bca610b8…bf7d`). | **adopted** |
| Kokoro int8 ONNX | same release | `kokoro-v1.0.int8.onnx`, 114 MB | Apache-2.0 | Apache-2.0 | permissive | — | **RTF 2.4, ~10× slower than fp32 on this CPU** (thread count made no difference). | **rejected** (removed from the manifest) |
| **Rhubarb Lip Sync** | https://github.com/DanielSWolf/rhubarb-lip-sync | `v1.14.0` (2025-04-03; repo pushed 2026-06-16) | MIT (`LICENSE.md`) | n/a (bundled PocketSphinx/CMU models and 14 other components: BSD/MIT/Boost/WTFPL/Unicode — none non-commercial) | permissive | T0 | Windows zip 87,374,842 B. **sha256 `62fa416a…` computed on first fetch** (upstream publishes none: trust-on-first-use, recorded in `config/models.lock.json`). Ran on Kokoro audio: 17 cues in 1.8 s for 2.9 s of speech; JSON + `--machineReadable` progress verified. | **adopted** |
| **onnxruntime** | https://github.com/microsoft/onnxruntime | pinned `1.30.0` (2026-09-10, 39 days old) | MIT | n/a | permissive | T0 | CPU provider only. `1.31.0` (11 days old at audit) deliberately not used. | **adopted** |
| **phonemizer** | https://github.com/bootphon/phonemizer | `3.4.0` (2026-07-31) | **GPL-3.0-or-later** (metadata + classifier) | n/a | **copyleft** | T0 | Hard dependency of kokoro-onnx; runs inside the forge-audio server process only. | **adopted with conditions** (see `LICENSING.md`) |
| **espeakng-loader** | https://pypi.org/project/espeakng-loader/ | `0.2.4` (2025-01-17) | **no licence file, no licence metadata, no repository URL** | bundles `espeak-ng.dll` (419 KB) + language data; upstream espeak-ng is **GPL-3.0-or-later** (README; with BSD-2/Apache/UCD parts) | **copyleft, provenance unverified** | T0 | Hard dependency of kokoro-onnx. | **adopted with conditions** (see *Findings* 7) |
| **Piper** (`rhasspy/piper`) | https://github.com/rhasspy/piper | archived 2025-10-06; successor `OHF-Voice/piper1-gpl` | MIT (archived repo) / successor GPL (name + README notice; licence text not read) | per voice, **not checked** | — | T0 | Not run. The MVP's optional Piper hook (`PIPER_BINARY`) is unchanged. | **not adopted** (Kokoro is primary; revisit only for languages Kokoro lacks) |
| **MCP SDK behaviours** (`mcp==2.3.0`) | — | — | MIT | — | permissive | T0 | Spiked and then covered by tests: progress callbacks (`Context.report_progress` ↔ `progress_callback`); `ToolError("[CODE] …")` reaches the client as text, any other exception is reduced to `Error executing tool X`; bad arguments produce a pydantic validation text; a **print inside a tool call is safe** (the SDK claims fd 1) but a **print at import time before `run()` corrupts the stream**; `MCPError.code == -32000` means "connection closed". | **adopted** |

## Verified (Phase 2)

Date 2026-10-23. Machine: i7-12650H, RTX 3050 Laptop 4 GB (driver 566.07), Windows 11. Blender runs on the GPU
through OpenGL (`gpu.platform` reports `OPENGL / NVIDIA GeForce RTX 3050 Laptop GPU`).

| name | url | version | code licence | weights / asset licence | class | tier | verified | status |
|---|---|---|---|---|---|---|---|---|
| **Blender** | https://www.blender.org/download/lts/ · https://download.blender.org/release/Blender5.2/ | **5.2.2 LTS** (2026-09-15). LTS page lists 5.2 LTS (5.2.3) and 4.5 LTS (4.5.15). 5.2.3 was 1 day old at pin time, so 5.2.2 per the fresh-release rule. Portable zip 404,453,484 B, sha256 `3849d17a…b535` from blender.org's own `blender-5.2.2.sha256` | GPL-2.0-or-later | n/a | copyleft, **external process only** | T1 | Installed by `fetch_models.py` (resumable, hash-verified). `--version` = `Blender 5.2.2 LTS`. Probed the live Python API before coding: bundled Python 3.13.13; render engine id is `BLENDER_EEVEE` (the 4.x `BLENDER_EEVEE_NEXT` is gone); `Action.fcurves` **removed** (layered actions; we use `fcurve_ensure_for_datablock`); colour looks are named `AgX - Punchy` etc.; Eevee settings `taa_render_samples`, `use_raytracing`, `use_fast_gi`, `shadow_ray_count` exist; `export_scene.gltf` present. Measured: process start ~4 s, 0.14 s/frame for a trivial scene at 640×360; real 2-character café shot at 720p: **3.4 s/frame at 64 samples, 1.9 at 32, 1.0 at 16** (linear in samples; 16 is visually indistinguishable here) → final preset = 24 samples. | **adopted** (forge-blender) |
| **Poly Haven HDRIs** ×7 | https://polyhaven.com · API https://api.polyhaven.com (repo `Poly-Haven/Public-API`) | 1k `.hdr`: studio_small_09, lebombo, brown_photostudio_02, kloofendal_48d_partly_cloudy_puresky, kiara_1_dawn, venice_sunset, moonless_golf (1.2–1.9 MB each) | API: "free to use for any purpose, personal or commercial" (live-API use asks for a "Powered by Poly Haven" credit — we do not call it at runtime) | **CC0** ("the assets themselves are CC0 and never require attribution") | permissive | T1 | Each file's existence, size and md5 read from `api.polyhaven.com/files/<id>`; installed by `fetch_assets.py`, which checks size + md5 and pins sha256 on first install (`config/assets.lock.json`). Lighting only — the camera sees our own stylised sky. | **adopted** |
| **Quaternius Universal Base Characters** | https://quaternius.itch.io/universal-base-characters | Standard (free) zip, 122 MB | n/a | **CC0** ("free to use in personal, educational and commercial projects"); Source tier ($19.99, .blend) **not used** | permissive | T1 | Page read: 6 humanoids, "rigged with a Humanoid rig", compatible with the Universal Animation Library. Download is an interactive itch.io "name your price" flow → `source: manual` in `config/assets.yaml` (user downloads to `assets/inbox/`; we verify, pin, unpack). **Contents/format UNVERIFIED** until the zip is ingested. | **pending user download** — code path built, not yet used by renders |
| **Quaternius Universal Animation Library** | https://quaternius.itch.io/universal-animation-library | Standard (free) | n/a | **CC0** | permissive | T1 | Page read: 120+ clips on a universal humanoid rig; free Standard tier ≈45 clips (per OpenGameArt listing). Same manual ingest path. **Contents UNVERIFIED.** | **pending user download** |
| Kenney Animated Characters | https://kenney-assets.itch.io/animated-characters-3 | — | n/a | CC0 | permissive | — | One rig, 4 skins, **3 animations** (idle/jump/run): too little motion for storytelling. | **rejected** (insufficient) |
| `ahujasid/blender-mcp` | https://github.com/ahujasid/blender-mcp | no tagged releases (250 commits) | MIT | — | permissive | T1 | README read: 9 tools (`execute_blender_code`, `look`, `get_scene_info`, `generate_3d`, `search_assets`, `import_asset`, `get_addon_status`, `disable_telemetry`, `record_trajectory_feedback`); needs a **GUI Blender with the add-on socket**; **anonymous telemetry on by default** (`DISABLE_TELEMETRY=true` to stop); integrations include paid/freemium services (Meshy, Hyper3D Rodin, Hunyuan3D cloud, Sketchfab). Not run. | **deferred** to the optional studio mode (architecture §6.2); when adopted it must run with `DISABLE_TELEMETRY=true` and the freemium integrations off |
| Rigify | in Blender | — | GPL (in-Blender) | — | — | — | Not needed: our characters are generated with a rig (rigid skinning on a 21-bone canonical skeleton). Revisit for kit characters if their rig needs controls. | **not used** |
| `6xvl/blender-mcp`, StraySpark | — | — | — | — | — | — | Not evaluated: nothing in Phase 2 needs them (see architecture §6.2: "adopt only if they beat the above on a concrete feature"). | **not evaluated** |

## Verified (Phase 3)

Date 2026-10-25. Machine: RTX 3050 Laptop 4 GB, **NVIDIA driver 566.07** (CUDA 12.6-capable, not 12.8+), Windows 11.
Sources: GitHub/HF/NVIDIA APIs and the project's own source files, fetched on the date above. Every pinned size and
sha256 was re-checked programmatically against the publishers' APIs (a hand-transcribed hash is not evidence).

| name | url | version | code licence | weights licence | class | tier | verified | status |
|---|---|---|---|---|---|---|---|---|
| **ComfyUI** | https://github.com/Comfy-Org/ComfyUI | **v0.39.0** (2026-10-05, 20 days old when pinned; v0.40–0.42 were 4–12 days old: weekly release cadence). Portable builds, sha256 = GitHub's asset digest: `…nvidia.7z` 2,003,629,308 B (PyTorch **CUDA 13**, Python 3.13 per the README) and `…nvidia_cu126.7z` 1,895,335,518 B | GPL-3.0 | n/a | copyleft, **external process only** | T1 | HTTP routes read from `server.py`: `/prompt` (POST; optional `prompt_id`, `client_id`), `/history/{id}`, `/view`, `/ws`, `/queue`, `/interrupt`, `/free`, `/upload/image`, `/object_info`, `/system_stats`. Flags read from `comfy/cli_args.py`: `--listen --port --disable-auto-launch --disable-all-custom-nodes --offline --disable-partner-nodes --disable-metadata --extra-model-paths-config --input/output/temp/user-directory --database-url --lowvram --reserve-vram`. Flags first read from `master`; **re-checked 2026-10-28 against the installed v0.39.0 `--help`: all 12 flags we launch with are accepted** (`tests/integration/test_comfy_real.py`). | **adopted**; **installed and run on the dev machine** |
| NVIDIA driver vs CUDA | https://docs.nvidia.com/cuda/cuda-toolkit-release-notes/ | CUDA 13.x needs driver **≥ 580**; 12.9 ≥ 576.02; 12.8 ≥ 570.65; **12.6 ≥ 560.76** | — | — | — | T1 | The dev driver (566.07) cannot run the default (CUDA 13) portable build. `fetch_models.py` therefore chooses the build by detected driver: here it picks `cu126`. The README labels the cu126 build "10 series and older" — **VERIFIED 2026-10-28: the cu126 build runs on the RTX 3050 Laptop** (PyTorch 2.14.0+cu126, `cuda.is_available()` true, fp16 matmul ok, `/system_stats` reports the card with 4095 MiB; the README label is conservative) | **handled in the installer; verified** |
| **Stable Diffusion 1.5** | https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5 | `v1-5-pruned-emaonly.safetensors`, 4,265,146,304 B, sha256 `6ce01616…a2fa` (HF LFS oid; equals the long-published hash of this checkpoint). Community-maintained repo: the publisher (runwayml) removed the original in 2024 | n/a | **CreativeML OpenRAIL-M** (HF tag `creativeml-openrail-m`), not gated | open-rail | T1 | Licence read from the HF API. Allowed commercially; its use-based restrictions (Attachment A) must be passed on to users — see `LICENSING.md`. **Run 2026-10-28** on the RTX 3050: 12.6 s/image (first call, includes weight load) and 7.0 s/image warm for a 512×512 concept image; the pictures were looked at (see *Real-engine results* below) | **adopted**; verified |
| ControlNet 1.1 Canny (SD 1.5) | https://huggingface.co/lllyasviel/control_v11p_sd15_canny | `diffusion_pytorch_model.fp16.safetensors`, 722,598,642 B, sha256 `9ed3a7f8…c0bc` | n/a | openrail (HF tag), not gated | open-rail | T2 | Used only by the `restyle_controlnet_sd15` workflow (optional; off by default: frame-to-frame flicker). Node names `Canny`, `ControlNetApplyAdvanced` **verified against the real `/object_info`** (every node/input of all 6 workflows exists); the ControlNet *weights* are not installed and the workflow has **not been run** | **optional**, node names verified; not run |
| FLUX.1-dev | https://huggingface.co/black-forest-labs/FLUX.1-dev | `flux1-dev.safetensors`, 23,802,932,552 B; the publisher masks the sha256 | n/a | **`flux-1-dev-non-commercial-license`**, gated (`auto`) | non-commercial | T3 | Catalogued **only so the licence gate refuses it** (architecture §3, Phase 3 acceptance). Never downloaded by the script (gated), never runnable while `COMMERCIAL_MODE=true`. The workflow graph's nodes/inputs exist in the real `/object_info`; it has **never been run** (no FLUX weights here, by policy) | **refused by policy** |
| `joenorton/comfyui-mcp-server` | https://github.com/joenorton/comfyui-mcp-server | no releases, 41 commits, 410 stars (README read; no code run) | Apache-2.0 | n/a | permissive | T1 | Tools: `generate_image`, `run_workflow`, `list_workflows`, `get_job`, `cancel_job`, `publish_asset` … Workflows are auto-discovered files, **no explicit versioning, seed handling or step-level progress**, no per-workflow licence gate, no GPU budget | **not adopted** (design reference); we need those four properties |
| `lalanikarim/comfy-mcp-server` | https://github.com/lalanikarim/comfy-mcp-server | no releases, 18 commits, 46 stars | MIT | n/a | permissive | T1 | Two tools (`generate_image`, `generate_prompt`); one workflow file chosen by environment variable; polls for completion | **not adopted** |
| IP-Adapter, Depth-Anything preprocessors | — | — | — | not read | — | — | Both need **third-party custom nodes**, which we run ComfyUI without (`--disable-all-custom-nodes`: arbitrary code); depth-model licences differ per size (some non-commercial). Cross-view consistency stays with the Blender turnaround | **not adopted** in Phase 3 |

## Verified (Phase 4)

Date 2026-10-28. Machine: RTX 3050 Laptop 4 GB, Windows 11, Blender 5.2.2. Every pack below was downloaded, its licence
file read from inside the archive, and imported into Blender to list its real actions and bones.

| name | url | version/commit | code licence | weights / data licence | class | tier | verified | status | date |
|---|---|---|---|---|---|---|---|---|---|
| **Quaternius Universal Animation Library** (Standard) | https://opengameart.org/content/universal-animation-library (posted by Quaternius' own account; same pack as quaternius.com / itch.io) | `universal_animation_librarystandard.zip`, 14,541,205 B, sha256 `18ff1a72…3ac2` (OpenGameArt publishes no checksum: ours is the pin) | n/a | **CC0-1.0** (`License.txt` inside the zip) | permissive | T0 | 46 actions on a 53-bone Rigify rig (`DEF-*`), 24 fps; in-place loops; Walk_Loop's planted foot moves 1.08 m/s backwards (in place), Jog_Fwd_Loop is 22.4 frames long (not a whole number) | **adopted** (script download) | 2026-10-28 |
| **Quaternius Universal Animation Library 2** (Standard) | https://opengameart.org/content/universal-animation-library-2 | `universal_animation_library_2standard.zip`, 10,257,419 B, sha256 `ec0e40d6…9217` | n/a | **CC0-1.0** (`License.txt`) | permissive | T0 | 43 actions on a 65-bone UE-mannequin-named rig (`pelvis`, `thigh_l` …) with the *same rest geometry* as UAL 1 | **adopted** | 2026-10-28 |
| **MediaPipe** (Python) | https://pypi.org/project/mediapipe/ | **1.1.0** (2026-10-06, 21 days; 1.2.0 was 1 day old), `py3-none-win_amd64` wheel (Python 3.13 OK) | Apache-2.0 | — | permissive | T0 (CPU) | `mediapipe.tasks.python.vision.PoseLandmarker` in VIDEO mode, 33 world landmarks; audited deps all permissive (opencv-contrib-python 5.0.0.93 Apache-2.0, matplotlib PSF, sounddevice MIT, certifi MPL-2.0 …); four transitive releases younger than 30 days were pinned to aged ones (`.[motion]` extra) | **adopted** (optional extra) | 2026-10-28 |
| **Pose Landmarker (full, fp16)** = BlazePose GHUM 3D | https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/**1**/pose_landmarker_full.task | 9,398,198 B, sha256 `5134a3aa…11b1`; md5 equals the `x-goog-hash` Google Cloud Storage publishes | — | **Apache-2.0** (official model card PDF on storage.googleapis.com, read 2026-10-28) | permissive | T0 | single person, < ~4 m from the camera (out-of-scope per the card); `/latest/` currently serves a *different* file of the same size, so we pin `/1/` | **adopted** (optional) | 2026-10-28 |
| MoMask / MDM (text-to-motion) | github.com/EricGuo5513/momask-codes, MDM | code MIT | trained on HumanML3D, derived from **AMASS**: "prohibits the use of the Dataset to train methods/algorithms/neural networks/etc. for commercial use of any kind" (amass.is.tue.mpg.de/license.html) | — | non-commercial | T2 | licence text read; nothing installed | **rejected** | 2026-10-28 |
| HY-Motion 1.0 (Tencent, text-to-motion) | huggingface.co/tencent/HY-Motion-1.0 | 1.0 / Lite, ~6 GB | Tencent HY-Motion 1.0 **Community** License | same | community + territorial | T3 | LICENSE.txt read: Territory "excluding the European Union, United Kingdom and South Korea", licence needed above 1 M monthly active users, outputs may not train other models | **rejected** (a product sold globally cannot exclude the EU/UK) | 2026-10-28 |

Text-to-motion therefore has **no adoptable generative model**; `forge-motion` answers `text_to_motion` from the library
(vocabulary, then tags) and says so in every response (`generator: "library-search"`). Revisit when a model trained on
commercially licensed motion appears.

## Verified (Phase 5)

Date 2026-10-29. Machine: RTX 3050 Laptop 4 GB (driver 566.07), Windows 11, Blender 5.2.2. Godot was installed by the
checksum-verified script, started on this GPU, and the engine's own output read; godot-mcp was installed into a scratch
directory with `--ignore-scripts` and driven through the official Python MCP client.

| name | url | version/commit | code licence | weights / data licence | class | tier | verified | status | date |
|---|---|---|---|---|---|---|---|---|---|
| **Godot Engine** | https://github.com/godotengine/godot | **4.7.2-stable** (2026-08-18, 72 days old; 4.7.1 is the previous patch). Windows `Godot_v4.7.2-stable_win64.exe.zip` 86,013,866 B sha256 `73198…1e953`, Linux `…linux.x86_64.zip` 77,860,424 B sha256 `cadd3…329e4` (GitHub's asset digests); macOS ships a `.app`: install normally + `GODOT_BINARY` | MIT (`LICENSE.txt`) | n/a | permissive | T1 | `--version` = `4.7.2.stable.official.ed1daf0bf`; starts on the RTX 3050 with the **Compatibility** renderer (`OpenGL 3.3.0 NVIDIA 566.07`); `--write-movie f.png --fixed-fps 24` writes a PNG sequence not tied to real time; **peak VRAM 118 MiB** at 854×480; no runtime dependencies | **adopted** (script download, as Blender) | 2026-10-29 |
| **godot-mcp** (`Coding-Solo/godot-mcp`, npm `@coding-solo/godot-mcp`) | https://github.com/Coding-Solo/godot-mcp | npm **0.1.1** (2026-02-03; self-reports server 0.1.0), repo last pushed 2026-04-16, 6.4 k stars, not archived; MCP SDK 0.6.0, protocol 2024-11-05 | MIT | n/a | permissive | T1 | Ran it against our Godot: **14 tools** — `launch_editor, run_project, get_debug_output, stop_project, get_godot_version, list_projects, get_project_info, create_scene, add_node, load_sprite, export_mesh_library, save_scene, get_uid, update_project_uids` (snapshot: `docs/provider_snapshots/godot-mcp.json`). Read its source: **every scene operation starts a fresh `godot --headless --script …` process** (`execFileAsync`, build/index.js:410), and there is **no tool that renders a movie or reads node positions/overlaps** | **not adopted for previs** (see Deviations); kept as the optional studio-mode adapter slot | 2026-10-29 |

## Verified (open-vocabulary story objects, 2026-10-30)

| name | url | version/commit | code licence | weights / data licence | class | tier | verified | status | date |
|---|---|---|---|---|---|---|---|---|---|
| **Poly Haven public API** (3D models) | https://api.polyhaven.com (docs: `/api-docs/swagger.json`; terms: github.com/Poly-Haven/Public-API/blob/master/ToS.md; agent guide polyhaven.com/llms.txt) | live API, no version; `GET /assets?t=models` returned **521 models** (id, name, tags, categories, description, `dimensions` in mm, `polycount`, `files_hash`); `GET /files/{id}` -> `gltf.1k.gltf` = `{url, size, md5, include: {relpath: {url, size, md5}}}`; `GET /info/{id}` | n/a (HTTP API) | **every asset CC0**; API terms: free for any use incl. commercial and revenue-generating products (§2.1-2.3), no key; calls **must** carry an identifying User-Agent or Referer (§2.4); attribution only when surfacing content live through the API (§2.5) — we install files, and credit Poly Haven in LICENSES.json anyway | permissive | T0 (network at plan time only) | Real run on this machine: 12 objects resolved and installed in 25 s (md5 + size checked per file, then sha256-pinned); glTF imported by Blender 5.2.2 `import_scene.gltf`; sets rendered with them (kitchen, home, park) | **adopted** (`services/assets/objects.py`) | 2026-10-30 |

Findings: (1) a 4B local LLM cannot model geometry — asked for a guitar, a treasure chest and a fire hydrant as primitive
parts, qwen3:4b put every part at the origin at a few centimetres; it *does* pick well among named candidates, which is
the job it now has. (2) Some library files hold several variants side by side (the fire hydrant ships clean + aged): the
importer keeps one copy (`environments._one_variant`). (3) A model can be over our 4 GB budget: entries over 300 k
polygons or 4 m are never offered.

## Findings that changed the plan

1. **`mcp` 2.x is a different API from 1.x.** `mcp.server.fastmcp` now raises `ModuleNotFoundError`;
   `FastMCP` became `mcp.server.mcpserver.MCPServer`; there is a new unified `mcp.client.Client`; the
   top-level `mcp` namespace is nearly empty (`ClientSession`, `stdio_client` still import fine). The
   architecture document's "FastMCP style" is stale. We build the `forge-*` servers on `MCPServer`
   (Phase 1) and pin `mcp==2.3.0`. Community servers written for 1.x should still interoperate over the
   protocol (2.x has a `legacy` handshake mode) — **UNVERIFIED until a real third-party server is run**.
2. **Fresh releases of `jsonpatch` / `jsonpointer`.** After ~3 years of silence, `jsonpatch` 1.34 / 1.35 /
   1.36 were published on 2026-10-09 / 10-10 / **10-19** and `jsonpointer` 3.3 / 3.4 on 10-18 / **10-19** —
   the latest within hours of being installed here. They may well be a legitimate maintainer revival, but
   that cannot be verified from here. I read the installed `jsonpatch.py` 1.36 (stdlib + `jsonpointer`
   imports only, no network/exec/`.pth` hooks) and then pinned the long-vetted `1.33` / `3.0.0` anyway.
   Revisit (re-audit, then bump) once the new releases have aged.
3. **`qwen2.5:3b` is non-commercial** — confirmed from both the model card and the licence text shipped in
   the locally installed weights. It was the MVP default and is still named in the developer's `.env`.

### Phase 1 findings

4. **Smaller is not faster: int8 Kokoro is ~10× slower than fp32** on this CPU (RTF 2.4 vs 0.22). The quantised
   kernels fall off the fast path; threads did not help. Benchmark before assuming — the manifest now lists only fp32.
5. **`scripts/audit_deps.py` shows the whole dependency tree is "young".** A fresh resolve today pulls packages
   released 0–11 days ago (pydantic-settings *today*, starlette 2 days, SQLAlchemy 3 days …). The MVP's own
   dependencies are unpinned (`>=`). Pinned and audited so far: `mcp`, `jsonpatch`, `jsonpointer`, `pyyaml`,
   `kokoro-onnx`, `onnxruntime`. `requirements.lock.txt` snapshots the known-good set (73 packages, passes 330
   tests) but is **not hash-pinned**: a hash-locked install is required before the first customer release.
6. **Output files must not depend on the OS.** `Path.write_text` turned `\n` into `\r\n` on Windows, so identical
   captions hashed differently per platform (constraint C6). Servers now write bytes.
7. **`espeakng-loader` is an opaque native binary.** It loads an unlicensed-looking `espeak-ng.dll` from a package
   with no repo link. Mitigations in place: it only ever loads inside the forge-audio process (own process, scrubbed
   environment, sandboxed paths, no `.env`). **Before a commercial launch** replace it with a system-installed
   espeak-ng of known provenance or, better, drop `phonemizer`/espeak entirely via `misaki` (Apache-2.0 G2P) and
   `kokoro.create(..., is_phonemes=True)` — recorded in `PRODUCT_ROADMAP.md`.
8. **MCP progress callbacks run in a different task context** than the call that asked for them (the SDK's
   receive-loop task copied its context when the *session* started). Per-call data must be captured in the calling
   task. A unit test had passed by accident until a test that warms the session first was added.
9. **A circuit breaker must never skip the last remaining provider**: it only converts a slow failure into an instant
   one and blocks recovery after the engine is repaired (found by the existing resilience test).

### Phase 2 findings

10. **First-render shader compilation is a one-off, not a per-process cost.** The very first Eevee render on this
    machine took 18 s for a sphere; afterwards ~2.5 s for the first frame of a new process (the NVIDIA driver caches
    compiled shaders on disk). This decided the design: **one Blender process per shot** (simple, crash-isolated,
    parallel) instead of a long-lived Blender worker. A persistent worker remains an optimisation for later.
11. **Render time is linear in Eevee samples and 16 ≈ 64 visually for stylised looks** (cropped side-by-side at
    720p). 64 samples would put a 60 s film at ~85 min on the RTX 3050; 24 samples (~1.4 s/frame) meets the
    architecture's "< 45 min for 60 s at 720p" target with margin for DOF.
12. **Blender 5 removed `Action.fcurves`** (layered actions). Code written for 4.x tutorials fails with
    `AttributeError`. We bake keys through `Action.fcurve_ensure_for_datablock` + `keyframe_points.foreach_set`,
    which is also ~100× faster than per-frame `keyframe_insert`.
13. **A quietly closed HTTP connection is a short read, not an exception.** The first Blender download stalled at
    ~290 MB; the fetcher would have reported success on a truncated file had the size check not caught it.
    `fetch_models.py` now treats `bytes < Content-Length` as an error and resumes with HTTP Range (tested with a
    server that drops the connection mid-file).
14. **IR camera positions assume ~1.7 m humans.** Our modelled characters are 1.56 m, which framed them small and
    below eye level; the rig is scaled ×1.12 at object level instead of changing the IR (the IR stays the single
    source of truth for every renderer).
15. **`acos` makes linear crouches snap.** Knee angle ≈ √(crouch depth) near zero, so any crouch that starts
    linearly produces a one-frame "pop"; crouch curves start quadratically. Caught by the motion continuity test
    (no joint may rotate > 25° between frames at 24 fps).


16. **Phase 2 acceptance run (the 12-shot demo story, 3D, 1280×720, 24 fps, final quality).** Result: 65.9 s film,
    h264 + AAC, all 12 shots rendered by `forge-blender` (0 cache hits, no 2D fallback), QC all ten checks pass,
    mean volume −13.4 dB, SRT/VTT + `LICENSES.json` delivered. Wall-clock **83 min — not a valid benchmark**: Windows
    entered Modern Standby repeatedly from 13:27 and paused every render (event log: Kernel-Power 506/507). The
    uninterrupted stretch (five shots, 652 frames, 10.5 min) gives **~62 frames/min → ≈ 26 min of rendering for the whole
    1,584-frame film** (target < 45 min). The extrapolation, not an end-to-end uninterrupted run, is what is recorded.
    Preview cut (360p/12 fps/8 samples): 2.4 min. **Not re-run end-to-end after the fixes below.**
17. **A first full look at real output found what unit tests could not.** In the demo film the "dark city, blackout"
    scenes rendered bright beige with facades like 1 m tiles. Fixed (still-verified, not re-rendered as a film): 0.4 m window
    panes with ~1/3 lit and the rest dark, paving/key/fill/rim and world light lowered for night, daytime street re-checked.
    Lesson: judge frames, not just exit codes.
18. **The progress bar did not move during a 3D render** (only the 2D renderer wrote the progress file). Fixed with a
    duration-weighted tracker fed by the per-frame `job.progress` events; unit-tested, and the e2e test now asserts the bar
    shows more distinct values than the 13 pipeline steps alone.
19. **Long renders and laptop sleep.** `forge-blender` now holds a reference-counted `SetThreadExecutionState`
    request while any job runs (`forge_servers/common/keepawake.py`; round-trip with the OS tested). **UNVERIFIED** that it
    prevents *Modern Standby* (documented for classic sleep); until verified, users should keep the screen on / set sleep to
    "never" for long renders (RUNBOOK).

### Phase 3 findings

20. **The default ComfyUI download would not have started on this machine.** Its portable build bundles PyTorch for
    CUDA 13, which needs an NVIDIA driver ≥ 580; this laptop has 566.07. A product that is sold cannot assume customer
    drivers, so the installer reads the driver (`nvidia-smi`) and picks among alternatives (`group: comfyui`): the CUDA 13 build,
    the CUDA 12.6 build (driver ≥ 560.76), or — if the driver is older than both — prints which driver to install.
21. **Pin releases that have aged.** ComfyUI publishes weekly; the 3 newest releases were 4–12 days old. v0.39.0 (20 days)
    is pinned; bump deliberately after re-running the tests.
22. **PATH order can hide the right tool.** On a machine with Git, `tar` resolves to Git's GNU tar, which cannot read `.7z`;
    Windows' own `bsdtar` (libarchive) can. The extractor looks in `System32` first. (Caught only because the 7z tests
    run real archives instead of mocks.)
23. **Tests found two silent input changes in my own code**: an explicit empty `seeds: []` was replaced by the default
    three, and an over-long prompt was truncated without telling the caller. Both are now `INVALID_INPUT`.
24. **A single 2-D cross-fade does not make a texture truly seamless.** It looked fine after one pass (edge mismatch 90 → 13
    on a gradient test image), but the rolled copy's own seam showed through where the two ramps overlap: a 29-level step
    down the middle of the picture, and a second application made the edges *worse* (13 → 39). Blending one axis at a time
    fixes both: 90 → 12, still 12 after a second pass, centre step 0.2 (12 is the test image's own noise floor).
25. **Refusals must outrank "wrong machine".** Asking a T1 worker for the FLUX workflow used to answer "needs tier T3";
    the licence check now runs first so the answer is the real one ("non-commercial licence, blocked while COMMERCIAL_MODE=true").

26. **A server in a scrubbed environment cannot probe the GPU, so it silently became tier T0.** The gateway passed the
    setting `WORKER_TIER=auto` down and each server detected the hardware itself with `nvidia-smi`; inside the
    scrubbed environment that probe failed, the server reported T0, and `forge-comfy` refused every workflow on a
    machine that can run them (health: `tier: T0`, "needs tier T1 (this worker is T0)"). The fake engine could not show
    this because the tests pin the tier. The gateway now passes the tier **it resolved** (`T1`), so a child never guesses
    (`tests/contract/test_mcp_sessions.py::test_servers_are_told_the_tier_the_gateway_resolved_not_auto`).
27. **Download fetchers must outlast a flaky connection.** On the dev machine DNS lookups failed intermittently (`getaddrinfo`),
    the 7-tries-in-2-minutes limit ended a 1.9 GB download at 662 MB, and the user had to restart it. The fetcher now keeps
    retrying with growing pauses while bytes keep arriving and gives up only after 20 minutes without progress, with a
    plain "run the same command again" message. Resuming never re-downloads what is on disk.
28. **Real pictures showed what the fake could not: two figures and a magenta wall.** In the first real run through the API the
    hero's description was the whole brief ("… and a rushed customer …", from the offline template story), so SD 1.5 drew
    two characters, and one picture had a magenta backdrop whose colour became the 3D robot's body colour. The prompt now
    asks for `(solo:1.3), (single character:1.2)` and forbids `(two people:1.4)`, groups and coloured/gradient backdrops
    (`test_a_description_that_mentions_a_second_person_…`). Re-run on the same description: all six backdrops plain grey.
    **Still true (not fixed here):** a second figure appears in some options when the description names one; the cure is
    character-specific descriptions from the LLM story path (Ollama was not running in this test), not more prompt tuning.

### Real-engine results (Phase 3, 2026-10-28, RTX 3050 Laptop 4 GB, driver 566.07)

| Check | Result |
|---|---|
| Launch flags vs v0.39.0 `--help` | all 12 accepted |
| Every node + input of the 6 workflows vs `/object_info` | none missing |
| Engine start (cold, first launch) | ≈ 65 s to `comfy.ready` |
| 3 concept images (first call, incl. weight load) | 47 s; 12.6–15.5 s/image |
| 3 concept images (warm) | 21 s, **7.0 s/image** |
| 512×512 tileable texture | 9.8 s; seam metric 7.9 (limit 25; a visible seam is > 40) |
| 768×432 background | 14.1 s |
| GPU memory after a call (weights handed back) | 145 MiB (limit asserted: 1500) |
| Same seed again | (nearly) same picture (mean difference < 6) |
| ComfyUI and Blender requested at the same moment | the budget never leased more than 3000 MB at once (they would add up to 3900 > 3686 allowed): they took turns; no out-of-memory; peak 2.9 GB of 4 GB |
| Picture quality (looked at) | three clearly different options per character; the extracted palette matches the picture. Known SD 1.5 weaknesses: some options are close-ups or cropped, hands are poor, and colour words in the prompt (a "blue raincoat") are not always obeyed — the palette step makes the *picture* decide the colours, not the prompt |

### Phase 4 findings (motion)

29. **Retargeting needs two rules, not one.** Quaternius rests in a T-pose, our toy skeleton hangs its arms; copying bone
    rotations would put our arms horizontal at rest. Torso and head copy rotations *relative to rest* (`rot`), limbs
    *point where the source segment points* (`dir`), applied on top of the parent so a limb never flips its roll.
    Proved by round trip: random poses retargeted onto the same skeleton land every joint within 1e-6.
30. **Loops are not a whole number of frames.** Quaternius' jog is 22.4 frames; sampling whole frames gave it the wrong
    period and a pop at the wrap. Clips are sampled at their exact length with Blender sub-frames.
31. **"Drop the duplicated end frame" dropped a real one.** The slow idle loop's last two frames differ by < 0.5°. With
    exact-period sampling there is no duplicate; the rule is gone (regression test).
32. **A rigid foot must follow the source's toe *tip*.** Aimed at the ball, our one-piece shoe poked through the floor
    whenever the source rolled onto its toes and dragged its tip at the start of every swing (1 m/s, 4 frames a step).
33. **The source floor estimate can read below zero.** Ankle/toe heights relative to rest dip a few cm while a foot rolls;
    unclamped, the retargeted walk sank 5.7 cm into the floor every step. A real foot is never under the floor: clamped.
34. **The Phase-2 procedural walk skates — the Phase-2 report said it did not.** Nothing measured it then. The new foot QC
    does: planted-foot slide p95 ≈ 0.66 m/s, pivot slip 7 m/s, soles 7.5 cm below the floor. With the motion library
    installed (now the default install) walk-ins use mocap clips that pass; the procedural walk remains the T0 / no-library
    fallback and the QC reports it on every shot that uses it (roadmap item).
35. **A blend of ground-locked poses is not ground-locked.** Walk-to-stand and run-to-walk cross-fades dipped toes 5 cm and
    slid them at 3 m/s. Fixes, in order of how much they helped: the body moves at the *blended speed of the clips* (a game
    locomotion "blend space"); hand-overs happen at the cycle phase whose feet best match the next clip *with both feet
    down*; a run brakes through walking steps; and a **foot lock** (floor clamp + two-bone IK) pins planted feet. Three
    lock designs failed first and each is now a test: pinning the sole midpoint cancelled the heel-to-toe roll (15 cm of
    false correction); treating every near-floor toe as a step pinned swinging toes; and a straight leg's IK bent its knee
    *backwards* (the bend plane must come from the current leg, and a straight leg bends the way the body faces).
36. **The foot QC had to be calibrated against controls, not tuned until things passed.** Each candidate rule was checked
    on correct motion *and* on the same motion with the body 25 % / 100 % too fast. A flat-foot slide limit alone cannot
    see a runner (runners land on the ball of the foot); "how much the lock corrected" cannot tell a turn (legitimate) from
    skating; "frames whose leg could not reach the locked foot" can. Final rule: planted slide p95 < 0.15 m/s, pivot slip
    p95 < 3.0 m/s, unreachable frames ≤ max(3, 3 %), sinking < 3 cm. Result: 24/24 correct walk/run-ins and 16/16 library
    actions pass; 4/4 broken controls fail; our FK matches Blender's bone positions to 0.1 mm, so the QC measures what renders.
37. **Looking at the render found what no test did: a walk-in through a co-star.** "Enter from the nearer frame edge" sent a
    centre-marked character in from the right, through the character standing there. The planner now picks a side with
    nobody in the way (else walks towards the character faced). It also turned a 100° end-turn into a 36° one.
38. **YAML's "Norway problem" broke search.** Unquoted `no` and `yes` tags became booleans and crashed clip search; the
    library config is now validated (every tag must be text), which immediately found the second one.
39. **Contract tests caught a crash real renders would have hit:** re-serialising a shot through the render schema turned
    an unset segment fade into `null`, and playback called `float(None)`.
40. **`fetch_models.py --only <id>` crashed** (a Phase-3 latent bug: model specs are not hashable); found by the first real
    `--only` use, now a regression test.
41. **A model URL that says `latest` is not a pin.** MediaPipe's `/latest/` and `/1/` pose models are the same size and
    different files. We pin `/1/` and verified it against the publisher's md5.
42. **Fresh transitive dependencies.** MediaPipe's resolver picked fonttools (1 day old) and tzdata (0 days) among eight
    releases younger than our 30-day window; aged versions are pinned in the `.[motion]` extra.

### Real results (Phase 4, 2026-10-28, RTX 3050 Laptop 4 GB)

| Check | Result |
|---|---|
| Library build (download 2 packs + Blender ingest + retarget) | 36 clips; ingest ≈ 2 s per pack once downloaded; `fetch_assets.py` rebuilds automatically when a pack, the config or the retargeting code changes |
| Our FK vs Blender's armature (random poses, 2 seeds) | every bone head and sole point within 1e-4 m |
| Foot QC calibration on real clips | walk-in / run-in: 24/24 pass (2 marks × 3 lengths × 2 seeds); 16 library actions pass; body 25 % / 100 % too fast: 4/4 fail; Phase-2 procedural walk: fails |
| Two real 3D shots rendered (854×480, Eevee preview, 5 s, 2 characters) | 28–47 s each; looked at: walk-in enters from free space, turns towards its partner, settles; run brakes into a walk; phone call, dance read clearly; feet planted |
| Video-to-motion vs ground truth (mannequin filmed in Blender, tracked by MediaPipe through forge-motion) | person found in 100 % of frames; mean limb-direction error 14.7° (walk), 15.4° (dance); output trails by 1–2 frames |

### Phase 5 findings (previs)

43. **godot-mcp is an editor-automation server, not a renderer.** Building the animatic scene through it would mean one
    Godot start per node (every call spawns `godot --headless --script`) and it cannot render a movie or report
    overlaps at all. The documented fallback applies: our own `forge-previs` server drives Godot's command line
    (`--write-movie`), and godot-mcp stays a verified, optional studio-mode adapter.
44. **Godot's movie mode ignores `--resolution`.** The recording size is the project's viewport size
    (`display/window/size/viewport_*`), found by a probe that produced 1152×648 instead of 854×480. Each render now
    generates its own throw-away `project.godot` with the animatic's size.
45. **The first render was overexposed**, found by looking: a light blue-grey floor came out white. The Compatibility
    renderer applies sun and ambient light additively; ambient 0.32 and sun × 0.6 read like the real lighting.
46. **Collision analysis needs the *real* set, so the layout comes from Blender**, not from a hand-copied table that
    would drift: a job runs the very template and prop code a render uses and returns every object's world box
    (`environment_layout`, 0.03–0.25 s per set).
47. **The Phase-2 promise "nothing is placed in the acting area" is true — now measured.** For all 9 templates, with
    all 8 feature-prop kinds, no object that a body could touch stands in x ∈ [-2.3, 2.3], y ∈ [-1.5, 1.0].
    (`tests/integration/test_previs_real.py::test_no_set_puts_anything_in_the_acting_area`.)
48. **Set-dressing defect found in the layout numbers (not fixed here):** feature props are placed in fixed slots
    without checking what is already there, so they can intersect template props — the cafe's table at x ∈ [-4.0, -3.2]
    and a feature table at [-3.68, -2.92]; two cars at (3.55, 2.76) and (3.57, 3.06); two street lamps 10 cm apart.
    They sit outside the acting area, so no character is affected, but a close shot can show a clipped table.
    Roadmap: skip occupied slots.
49. **The walk-in's arrival is a diagonal**, from about (1.9, 1.0) to the mark, because the character walks along the
    travel heading (68° off the camera axis) and then turns. My first overlap test put its obstacle on the x-axis and the
    detector — correctly — found nothing; the previs shows the walk as it will render.
50. **The previs and the render share their code on purpose.** `cast.make_actor` (actors from a shot spec),
    `footlock.track` (the baked motion), `framing` (field of view, fit, camera path) are one implementation used by
    Blender's job, the QC, the previs compiler and the overlap analysis; a unit test pins the actor construction.
    Without that, an approved animatic could show motion the render does not do.
51. **Explicit blockers.** An IR prop with a tag *and* a transform is now an obstacle (drawn by Blender as a plain box,
    flagged by the previs); untransformed tags still go to the feature-prop slots. Shots without obstacles keep their
    exact previous spec, so existing render cache keys are unchanged.

### Real results (Phase 5, 2026-10-29, RTX 3050 Laptop 4 GB)

| Check | Result |
|---|---|
| Demo film (66.9 s, 12 shots, 803 frames @ 12 fps, 854×480) end to end | **27.2 s** total (acceptance: < 120 s): Blender set layouts 3.5 s, compile 1.8 s, Godot 19.4 s (41 frames/s), encode and file I/O ≈ 2.5 s |
| Godot start-up + 192 frames @ 854×480 | ≈ 5 s; first-ever run of a project ≈ 10 s (shader/driver warm-up) |
| Godot peak VRAM | 118 MiB (manifest lease 250 MB) |
| Deliberately placed crate on a walker's path | caught: `pip walks through crate`, depth > 0.2 m; the rendered frame shows the crate glowing red, the warning line and the caption (looked at) |
| Every previs-ready set template keeps the acting area clear | 9/9 |
| Full pipeline to the Previs gate through the API (8 s film, real engines) | Godot animatic is the gate's video; motion report + overlap report in the status; the document is downloadable |
| Without Godot | `ENGINE_UNAVAILABLE` with the install command; the gate falls back to the Blender playblast with a visible warning |

## Pending (will be verified in the phase that introduces them — nothing below is wired in yet)

| project | phase | notes |
|---|---|---|
| `ahujasid/blender-mcp` (studio mode) | 6 | Verified on paper in Phase 2 (see above); run it only with telemetry disabled |
| Keycloak, Valkey/Redis, SeaweedFS/MinIO, OpenTelemetry stack | 6 | |
| k3s, Helm, KEDA, Locust | 7 | |
| Unity MCP, PINOC, three.ws | — | **Rejected by policy** (proprietary / freemium SaaS). The registry keeps disabled stubs that can never be enabled. Their existence was *not* re-verified. |

Existing HTTP adapters for `blender`, `comfyui`, `godot` were written against a hypothetical bridge and have
never run against a real server; they stay disabled. The 3D path is `forge-blender` (MCP, stdio); the `blender`
HTTP stub is kept only as the slot for blender-mcp studio mode.
