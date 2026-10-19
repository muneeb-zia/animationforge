# Architecture

```
Web UI (apps/web/index.html) ── REST ──► FastAPI (apps/api)
                                            │
                              services/orchestrator  (runner + stage table)
                                            │  capabilities only, never engines
                                   mcp/router ─► mcp/registry (scored providers, fallback chain, audit log)
                 ┌───────────┬───────────┬───────────┬────────────┐
              ollama    procedural2d  local_audio   ffmpeg   (blender, comfyui, godot, unity, pinoc, threews: opt-in)
```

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

## Verification status
Tested locally (Windows, Python 3.13): unit, contract, golden, full E2E through the API (including
failure → resume, reject → regenerate, restart recovery), real Ollama story, real SAPI voice-over, real MP4.
**Not verified**: Postgres/Celery/MinIO mode, Docker build, macOS/Linux TTS paths, Piper.
