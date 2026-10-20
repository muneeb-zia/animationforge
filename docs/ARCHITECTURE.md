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

## Deviations (v2)

| Architecture document | Implemented | Why |
|---|---|---|
| Servers built "FastMCP style" (§10) | `mcp.server.mcpserver.MCPServer` on `mcp==2.3.0` | The current SDK is 2.x, where `FastMCP` was removed/renamed. A stdio server↔client round trip was run on this machine to confirm it works (`PROVIDER_VERIFICATION.md`). |
| Six licence classes (§3) | Added `proprietary` (and `unknown`) | Unity fits none of the six; undeclared licences must be blocked, not guessed. `proprietary` is gated like `non-commercial`. |
| IR `accessories` / env `props` are asset URIs (§7) | Also allow an unresolved semantic `tag` (`accessory_tags`, `Prop.tag`) | The storyboard only has words ("apron", "lamp"); `forge-assets` resolves them to assets in Phase 2. A prop must have an `asset` or a `tag`. |
| IR shot (§7) has no caption | Added optional `Shot.caption` | The MVP storyboard carries one; dropping it would make the migration lossy. |
| `jsonpatch` (any version) | Pinned `jsonpatch==1.33`, `jsonpointer==3.0.0` | Newer releases were hours old after years of silence and unvetted. See `PROVIDER_VERIFICATION.md`. |
| Default LLM `qwen3:4b/8b` (§6.1) | `qwen3:4b` default **but not yet pulled** here; chain falls back to `phi4-mini` → `mistral:7b` | Both fallbacks are installed and licence-verified; the architecture text names Mistral 7B / Llama 3.1 as fallbacks, `phi4-mini` (MIT, 3.8B) was added because it fits a 4 GB GPU. |
| Phase 0 acceptance: existing tests untouched | One fixture line added to `tests/unit/test_registry_router.py` (`Fake.license = …`) | An undeclared licence is blocked by design; the test double needed a declaration. No assertion changed. |
| API v2 path `/api/v2/projects/{id}/events` (§13) | SSE at `/api/v1/projects/{id}/events` | v1 is the only API today; the route moves with the rest of API v2 in Phase 6. Same payloads. |
| Redis pub/sub for progress (§9.3) | In-process thread-safe event hub | Correct for one machine; the `publish`/`subscribe` surface is what Redis will sit behind (Phase 6/7). |
| `forge-audio.search_sfx` (§10) | Not implemented | No CC0 SFX library exists yet (Phase 2 asset library). Listing a tool that returns nothing would be a stub dressed as a feature. |
| `forge-assembly.encode(frames → video)` (§10) | Not implemented | Needs Blender frame sequences (Phase 2). |
| `assemble(shots, transitions, …)` with per-shot transitions (§10) | One uniform transition (`cut`, `dissolve:d`, `fade:d`, `wipe:d`) | Per-shot transitions arrive with the Phase 2 compositor. |
| Server `transport: stdio \| streamable_http \| sse` (§9.2) | stdio implemented and tested; the others are accepted by the manifest but raise "not wired yet" | Remote workers are Phase 7; claiming untested transports would be dishonest. |
| TTS chain "Kokoro → Piper → OS voices" (§6.8) | Kokoro → OS voice (Piper only via the MVP's optional `PIPER_BINARY`) | The Piper project is archived (successor is GPL); Kokoro covers the need. |
| Kokoro weights int8/fp16 for speed on small machines | fp32 only | Measured: int8 was ~10× *slower* here. |
| Circuit breaker always applies (§9.3) | Never skips the last remaining provider | Skipping it blocks recovery after the user fixes the engine (found by the resilience test). |
| Test fixture `client` uses MCP servers | `client` uses in-process providers only; `mcp_client` enables servers | Keeps the 52 MVP tests hermetic (they now double as the "all MCP down" suite); new e2e tests use `mcp_client`. |
| Servers in `forge_servers/` standalone | They import `core.*` / `services.audio` / `services.render.ffmpeg` | Shared Tier-0 libraries, same distribution; "standalone" means independently runnable, not dependency-free. |

## Verification status
Tested locally (Windows, Python 3.13), 330 tests: unit, contract (real MCP server subprocesses), golden, full
E2E through the API (failure → resume, reject → regenerate, restart recovery, **Kokoro voice through MCP,
audio server killed mid-run → OS-voice fallback → run completes, cache hits on a second identical run**), live
SSE over HTTP, real Ollama story (`phi4-mini`), real Kokoro + Rhubarb + EBU R128 mix + QC + captions.
**Not verified**: Postgres/Celery/MinIO mode, Docker build, macOS/Linux (every Phase 1 path is exercised on
Windows only), `qwen3:4b` (not pulled), any external MCP engine, `streamable_http`/`sse` transports, GPU use.
