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

## Verification status
Tested locally (Windows, Python 3.13): unit, contract, golden, full E2E through the API (including
failure → resume, reject → regenerate, restart recovery), real Ollama story (`phi4-mini`), real SAPI
voice-over, real MP4 with `LICENSES.json`.
**Not verified**: Postgres/Celery/MinIO mode, Docker build, macOS/Linux TTS paths, Piper, `qwen3:4b` (not
pulled), any external MCP engine.
