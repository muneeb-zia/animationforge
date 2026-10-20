# AnimationForge AI

Turn a text brief into a finished animated MP4 — storyboard, characters, scenes, voice-over, music and
final render — **entirely on your own machine, with no paid APIs**.

`Brief → Storyboard → Characters → Scenes → Shots → Voice + Music → Final MP4`

You stay in control: the pipeline pauses at four approval gates (storyboard, characters, scenes,
preview cut) so nothing is rendered at full quality until you are happy.

## Quick start (Windows)

1. Install **Python 3.11+** (https://www.python.org/downloads/ — tick "Add to PATH").
2. *(Recommended)* Install **Ollama** (https://ollama.com) and run once: `ollama pull qwen3:4b`
   (Apache-2.0, ~2.5 GB). Until it is pulled, a licence-compatible model you already have (`phi4-mini`,
   `mistral:7b`) is used automatically.
3. Double-click **`run.bat`**. First launch installs dependencies (~1–2 min), then your browser opens
   at **http://127.0.0.1:8000**.

macOS / Linux: `./run.sh`

That's it — no Docker, database, Redis or Blender needed. For the **neural voice, lip-sync, loudness-normalised
audio, captions and quality control** (the forge-* MCP servers) run once, in the project folder:

```
.venv\Scripts\python.exe -m pip install -e ".[audio]"
.venv\Scripts\python.exe scripts\fetch_models.py      # ~440 MB, checksum-verified, licence-gated
```

Without them everything still works using the OS voice and the built-in mixer. See `docs/RUNBOOK.md`.
The status chips at the top-left of the UI show what is active:

| Chip | Meaning |
|---|---|
| **AI story: Ollama** (green) | A local LLM writes your story. |
| **AI story: template** (yellow) | Ollama isn't running; a built-in template story is used. Start Ollama for custom stories. |
| **Voice: sapi / say / espeak** | Local text-to-speech engine in use. |
| **Renderer / FFmpeg** | Must be green. (FFmpeg is bundled automatically.) |

## Using it

1. **New animation** → describe your idea. Set length (5–120 s), format (16:9 / 9:16 / 1:1), style,
   optional brand colours, voice-over and music.
2. **Create & generate.** The AI drafts a storyboard (≈15–30 s).
3. **Review the storyboard** — edit dialogue and shot lengths inline, *Save edits*, then
   **Approve**. Or **Request changes** with a note ("make it funnier") to regenerate.
4. **Characters** — pick one of three concept options per character, then **Lock characters**.
   The chosen look is frozen and reused in every shot (consistent by construction).
5. **Scenes** — review the environment concepts, **Approve**.
6. **Preview** — a low-res cut with voice and music renders in ~10–40 s. Watch it, then
   **Approve → render final MP4** (or request changes).
7. **Download MP4.** Files live in `data/projects/<id>/final/`.

Tips
- Tick **Auto-approve everything** for a one-click run with no review stops.
- A failed step shows the reason and a **Resume** button (it retries from the failed step).
  Steps also retry automatically 3× with backoff.
- Closing the server mid-run is safe: the project becomes *Interrupted*; press **Resume**.
- Describe **two characters** and a clear setting for best results (e.g. "a barista robot and a
  rushed customer in a coffee shop"). Settings the renderer knows: cafe, office, street, home, park,
  space, lab, city (anything else gets an abstract backdrop).
- Characters can be a **robot**, **human** or **creature**; mention accessories (apron, hat, glasses,
  tie, scarf) and they are drawn.

## What it renders (and what it doesn't — yet)

The built-in renderer produces **stylised 2D "cut-out" animation**: procedural characters with lip-flap,
blinks, gestures, walk-ins and jumps, parallax camera moves, captions, fades. It is fast, fully
offline and perfectly consistent. It is **not** Pixar-grade 3D. 3D output (Blender) is being added as the
next tier on top of this renderer, which stays as the always-available fallback — see
`docs/MCP_PROVIDERS.md` and `docs/PRODUCT_ROADMAP.md`.

## Configuration

Everything is optional; edit `.env` (created from `.env.example` on first run).

| Setting | Purpose |
|---|---|
| `OLLAMA_MODEL` | Preferred story model. Default `qwen3:4b` (Apache-2.0, fits 4 GB GPUs). |
| `OLLAMA_FALLBACK_MODELS` | Tried in order if the preferred model isn't pulled. Default `phi4-mini,mistral:7b`. |
| `COMMERCIAL_MODE` | Default `true`: refuses non-commercial / proprietary / unknown-licence models and providers (e.g. `qwen2.5:3b`). See `docs/LICENSING.md`. |
| `API_KEY` | When set, all `/api` calls need `X-API-Key` (the UI prompts for it). Set this before exposing the server beyond localhost. |
| `MAX_CONCURRENT_JOBS` | Simultaneous renders (default 1). |
| `PIPER_*` | Use Piper for nicer voices instead of the OS voice. |
| `DATABASE_URL`, `JOB_RUNNER=celery`, `STORAGE_BACKEND=minio` | Scale-out stack (see below). |

## API

Interactive docs at **http://127.0.0.1:8000/docs**. Main endpoints:

```
POST /api/v1/projects                              create (name, brief, duration_seconds, format, style, brand, voice, music)
POST /api/v1/projects/{id}/generate                {quality: preview|final, resolution: "1280x720", auto_approve}
GET  /api/v1/projects/{id}/status                  progress, story, characters, scenes, shots, artifacts
PUT  /api/v1/projects/{id}/storyboard              edit the storyboard (while awaiting approval)
POST /api/v1/projects/{id}/artifacts/{gate}/approve   gate = story | characters | scenes | preview
POST /api/v1/projects/{id}/artifacts/{gate}/reject    {feedback} -> regenerate that stage (new version)
POST /api/v1/projects/{id}/characters/{cid}/select    {variant: 0..2}
POST /api/v1/projects/{id}/resume                  continue after failure / restart
GET  /api/v1/projects/{id}/export                  download the final MP4
GET  /api/v1/projects/{id}/events                  live progress (Server-Sent Events)
GET  /api/v1/providers  ·  /api/v1/providers/metrics  ·  /health
```

## Development

```bash
pip install -e ".[dev]"
python -m pytest                       # 330 tests: unit, contract, e2e, golden, integration (~4 min)
python -m pytest -m "not integration"  # skip tests needing live Ollama/TTS
python tests/golden/test_golden.py --update   # intentionally refresh golden outputs
python scripts/verify_providers.py     # what is wired up here: enabled? reachable? licence? version?
python scripts/fetch_models.py --list  # which models/binaries are installed
python scripts/snapshot_tools.py --check      # have MCP tool schemas drifted?
python scripts/audit_deps.py --project ".[audio]"   # supply-chain check of what an install would bring in
```

Layout: `apps/api` (FastAPI + web UI in `apps/web`), `apps/worker` (Celery), `services/` (story, shot,
render, audio, orchestrator, `ir`), `forge_gateway/` (MCP host: registry, router, sessions, cache, circuit
breaker, licence gate), `forge_servers/` (our MCP servers: `audio`, `assembly`), `config/` (server manifests,
model manifest), `core/` (config, db, storage, security, sandbox, events, hardware), `scripts/`, `infra/`
(Docker), `docs/`. New to the codebase? Start with `docs/GUIDE_PHASE_0_1.md`.

`forge_gateway/` was called `mcp/` in v0.2; it was renamed so the official MCP SDK (`import mcp`) can be
used. `services/ir` is the AnimationIR layer (hashing, JSON-Patch, storyboard converter) the 3D pipeline
will compile from; see `docs/ARCHITECTURE.md`.

## Scale-out (Postgres + Redis/Celery + MinIO)

`pip install -e ".[full]"`, set the variables in `.env.example` ("scale-out stack"), or use
`docker compose -f infra/docker-compose.yml up --build`. See `docs/ARCHITECTURE.md` for what is and
isn't verified in that mode.

## Troubleshooting

- **"AI story: template"** — start Ollama (`ollama serve`) and `ollama pull qwen3:4b`. If Ollama is
  running but the chip stays on "template", run `python scripts/verify_providers.py`: the NOTE column says
  which models were skipped and why (not pulled, or licence-blocked).
- **No voice** — the status chip shows `Voice: none`. On Linux install `espeak-ng`; on Windows/macOS the OS voice is used.
- **Port in use** — change `API_PORT` in `.env`.
- **Slow render** — choose *Draft (faster)* quality or 480p; renders are CPU-bound.
