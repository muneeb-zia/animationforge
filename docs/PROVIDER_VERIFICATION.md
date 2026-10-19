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

## Pending (will be verified in the phase that introduces them — nothing below is wired in yet)

| project | phase | notes |
|---|---|---|
| Kokoro-82M, Piper, Rhubarb Lip Sync | 1 | The `forge-audio` server |
| Blender (LTS to pin), Rigify, `ahujasid/blender-mcp`, Quaternius / Kenney / Poly Haven packs | 2 | Needs Blender installed (user step) |
| ComfyUI + community ComfyUI MCP servers, SD 1.5, IP-Adapter, ControlNet | 3 | Needs ComfyUI installed (user step) |
| MediaPipe, MoMask/MDM, Quaternius animation packs | 4 | |
| Godot 4, `Coding-Solo/godot-mcp` | 5 | Needs Godot installed (user step) |
| Keycloak, Valkey/Redis, SeaweedFS/MinIO, OpenTelemetry stack | 6 | |
| k3s, Helm, KEDA, Locust | 7 | |
| Unity MCP, PINOC, three.ws | — | **Rejected by policy** (proprietary / freemium SaaS). The registry keeps disabled stubs that can never be enabled. Their existence was *not* re-verified. |

Existing HTTP adapters for `blender`, `comfyui`, `godot` were written against a hypothetical bridge and have
never run against a real server; they stay disabled until their phase.
