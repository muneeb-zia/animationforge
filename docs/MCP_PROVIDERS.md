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
