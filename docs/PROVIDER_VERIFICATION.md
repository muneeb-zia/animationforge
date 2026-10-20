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

## Pending (will be verified in the phase that introduces them — nothing below is wired in yet)

| project | phase | notes |
|---|---|---|
| Blender (LTS to pin), Rigify, `ahujasid/blender-mcp`, Quaternius / Kenney / Poly Haven packs | 2 | Needs Blender installed (user step) |
| ComfyUI + community ComfyUI MCP servers, SD 1.5, IP-Adapter, ControlNet | 3 | Needs ComfyUI installed (user step) |
| MediaPipe, MoMask/MDM, Quaternius animation packs | 4 | |
| Godot 4, `Coding-Solo/godot-mcp` | 5 | Needs Godot installed (user step) |
| Keycloak, Valkey/Redis, SeaweedFS/MinIO, OpenTelemetry stack | 6 | |
| k3s, Helm, KEDA, Locust | 7 | |
| Unity MCP, PINOC, three.ws | — | **Rejected by policy** (proprietary / freemium SaaS). The registry keeps disabled stubs that can never be enabled. Their existence was *not* re-verified. |

Existing HTTP adapters for `blender`, `comfyui`, `godot` were written against a hypothetical bridge and have
never run against a real server; they stay disabled until their phase.
