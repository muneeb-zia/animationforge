# Runbook

How to install, run, check and troubleshoot AnimationForge on one machine. (Multi-node operation is Phase 7.)

## 1. Install (Windows PowerShell; same commands elsewhere)

```powershell
cd animationforge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[audio,dev]"        # app + neural TTS + test tools
.\.venv\Scripts\python.exe scripts\fetch_models.py                  # Kokoro (326 MB + 28 MB) and Rhubarb (87 MB)
ollama pull qwen3:4b                                                # story model, Apache-2.0, 2.5 GB
```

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
| `COMMERCIAL_MODE` blocks something you need | Policy working as intended | `docs/LICENSING.md`; only set `COMMERCIAL_MODE=false` for private non-commercial use |

## 7. Tests

```powershell
.\.venv\Scripts\python.exe -m pytest                           # everything (~4 min): 330 tests
.\.venv\Scripts\python.exe -m pytest -m "not integration and not e2e"   # fast: unit + contract + golden
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_mcp_pipeline.py     # the Phase 1 acceptance tests
```

Tests that need Ollama, Kokoro, Rhubarb or an OS voice skip themselves when those are absent.

## 8. Settings added in Phase 1

| Variable | Default | Meaning |
|---|---|---|
| `FORGE_SERVERS_ENABLED` | `true` | `false` = in-process Tier-0 providers only |
| `WORKER_TIER` | `auto` | `auto` probes `nvidia-smi`; or force `T0`–`T3`. Providers needing a higher tier are not offered |
| `MODELS_DIR`, `CONFIG_DIR` | `models/`, `config/` | Model store and manifests |
| `KOKORO_MODEL` | `kokoro-v1.0-fp32` | Model id from `config/models.yaml` |
| `RHUBARB_BINARY` | *(auto)* | Explicit path to Rhubarb |
| `BREAKER_FAILURES`, `BREAKER_COOLDOWN_SECONDS` | `3`, `30` | Circuit-breaker tuning |
| `RESULT_CACHE_ENABLED` | `true` | Disable to force recomputation |
