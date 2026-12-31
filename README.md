# AnimationForge AI

Turn a text brief into a finished animated MP4 — storyboard, characters, scenes, voice-over, music and
final render — **entirely on your own machine, with no paid APIs**.

`Brief → Storyboard → Characters → Scenes → Shots → Voice + Music → Final MP4` (2D storybook or 3D via Blender)

![Four finished films, playing side by side](docs/media/films.gif)

*Where's the Ball?, Splat!, Shh! Hiccups! and the Franklin expedition. Each was made from a one-page script on a laptop
with a 4 GB GPU. **[Watch the films with sound](https://github.com/muneeb-zia/animationforge/releases/tag/films).***

## At a glance

- **Seven MCP servers, 65 tools.** Blender, Godot, ComfyUI, speech, motion, painted plates and final assembly each sit
  behind their own [Model Context Protocol](https://modelcontextprotocol.io) server, with a gateway that handles
  routing, caching, circuit breaking and GPU memory.
- **Two production lines.** 3D kids' cartoons with original characters, and Shorts: painted pictures with AI motion,
  famous vehicles as real 3D models, public-domain archive film, or a furry storybook world. Each new Short gets an
  original score, written by the engine to its cuts ([how](docs/GUIDE_SHORTS_2.md)).
- **Films are checked, not just rendered.** Speech is transcribed back and compared with the script, music hits are
  timed against the action, feet are checked for sliding, and loudness is measured.
- **Licences are enforced in code.** A model or asset that forbids commercial use is refused, and each film ships with a
  list of what went into it.
- **About 1,750 automated tests**, plus lint and a type-error ratchet.

Read more: [architecture](docs/ARCHITECTURE.md) · [kids' cartoons](docs/GUIDE_KIDS_CARTOONS.md) ·
[production lines](docs/PRODUCTION_LINES.md) · [licensing](docs/LICENSING.md)

## How it runs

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

For **3D animation** (Blender, GPU with ≥4 GB VRAM) add:

```
.venv\Scripts\python.exe scripts\fetch_models.py --only blender-5.2.2-windows   # 404 MB, portable, no installer
.venv\Scripts\python.exe scripts\fetch_assets.py                                # CC0 HDRIs for lighting
```

For **AI concept art** at the character gate (three AI options per character; the one you choose sets the 3D colours)
add ComfyUI + Stable Diffusion 1.5 (≈ 6 GB; the installer picks the ComfyUI build that matches your NVIDIA driver):

```
.venv\Scripts\python.exe scripts\fetch_models.py --list      # see what this machine will get
.venv\Scripts\python.exe scripts\fetch_models.py             # download + verify it
```

Then write a style like "friendly 3D cartoon" or "Pixar-like" in the brief (or `toon`, `clay`). A "storybook/2D" style
uses the 2D renderer. If Blender or the GPU is unavailable the film is still delivered in 2D, with a visible warning.
The status chips at the top-left of the UI show what is active:

| Chip | Meaning |
|---|---|
| **AI story: Claude** (green) | Claude writes your story (optional, paid per story: see `docs/GUIDE_CLAUDE_DIRECTOR.md`). |
| **AI story: Ollama** (green) | A local LLM writes your story. |
| **AI story: template** (yellow) | Ollama isn't running; a built-in template story is used. Start Ollama for custom stories. |
| **Voice: sapi / say / espeak** | Local text-to-speech engine in use. |
| **Renderer / FFmpeg** | Must be green. (FFmpeg is bundled automatically.) |

## Kids' cartoons with our own characters

The newest way to work: Claude directs in a Claude Code session and the film comes out in one command.

```
.venv\Scripts\python.exe scripts\make_episode.py config\series\episodes\e01_the_red_ball.json
```

You get a vertical cartoon for ages 3 to 7, with our own toy characters, a painted face that changes with every feeling,
pose-to-pose acting, a narrator, stickers and music. The film, a contact sheet and a report go to `../episodes/`. Your
app on port 8000 is not touched. Learn how it works in `docs/GUIDE_KIDS_CARTOONS.md`. The research behind the tool
choices is in `docs/RESEARCH_TOOLS_AND_MCPS.md`. In a Claude Code session, the `make-cartoon` skill runs it all from a
brief.

Episodes and documentary Shorts are jobs of the API, like every other film: in the web app choose Type "Kids' series
episode" or "Documentary Short" and give it the document, then review it gate by gate (a documentary has a picture
review, a takes review and a finished-cut review). See `docs/PRODUCTION_LINES.md`.

## Any object a story names

Story objects are real 3D models: the planner searches the free CC0 library of Poly Haven (521 models: furniture,
food, tools, instruments, toys, street props...), lets the local AI pick the right one when names are ambiguous,
downloads and verifies it once, and places it in the set. A ukulele, a treasure chest, a fire hydrant or a chess set
shows up without anyone writing code for it. Offline, the built-in props are used. Set `OBJECT_LIBRARY=false` to disable.

## Vehicle shots

Describe a car instead of a story and you get a cinematic car shot: *"a white 80s hatchback drifting through a mountain
road at dusk"*, *"a red coupe drifting through neon city streets at night"*, *"a jeep racing across the desert at
sunset"*, *"a blue coupe on a snowy alpine pass"*, *"a sports car cruising the coast road"*. Five locations: mountain
pass, neon city, desert, snowy pass, coast road.
The type is detected automatically (or pick **Vehicle shot** in the form). You get a preview with engine, tyre and music
sound, approve it (or ask for a change such as "make it night" or "red car"), and the final MP4 renders in about 2.5
minutes for 6 seconds on a 4 GB laptop GPU. Everything is generated locally and free; the car is a generic design with
no brand marks (brand and franchise names in your brief are understood as a body shape only).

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

**3D (Blender 5.2 LTS, Eevee):** rigged characters (human, robot, creature) generated from the locked identity, nine
dressed sets with three-point lighting, walk-ins / waves / jumps / gestures, blinks, gaze, lip-sync from Rhubarb,
eight emotions, easing camera moves, `pixar_like` / `toon` / `clay` looks, per-shot transitions. Editing one line of
dialogue re-renders only that shot. Measured on an RTX 3050 4 GB at 720p: ~1.4 s per frame (see `docs/ARCHITECTURE.md`).
It is clean, consistent and fully offline — it is **not** film-studio quality (simple faces, no cloth/hair simulation,
procedural motion; Quaternius kits and a motion library are the next upgrade, see `docs/PRODUCT_ROADMAP.md`).

**2D storybook:** the original procedural cut-out renderer — fast, offline, perfectly consistent, and the
always-available fallback.

### Previs (Phase 5)

The **Previs gate** now shows a quick animatic made with Godot (free, MIT): simple coloured figures acting out the real
motion, with the real camera, the dialogue as captions, and a warning where a character walks through a prop or another
character. A 66-second, 12-shot film takes about 30 seconds on a laptop GPU. `fetch_models.py` installs Godot.
Without it the gate falls back to the slower Blender preview, with a note.

### Motion (Phase 4)

Characters move with **motion-captured clips** (CC0 Quaternius libraries, retargeted onto our characters) instead of only
procedural animation: walking and running in at the clip's real stride speed, talking, nodding, dancing, phone calls,
picking things up, drinking, throwing … 22 action words the story writer can use, each with a fallback so a film always
renders. `fetch_assets.py` installs and builds the library. Every shot gets a **foot-sliding check** in its QC report.
Optional: turn a video of a person into a motion clip (`pip install -e ".[motion]"`; see `docs/RUNBOOK.md`).

## Configuration

Everything is optional; edit `.env` (created from `.env.example` on first run).

| Setting | Purpose |
|---|---|
| `OLLAMA_MODEL` | Preferred story model. Default `qwen3:4b` (Apache-2.0, fits 4 GB GPUs). |
| `OLLAMA_FALLBACK_MODELS` | Tried in order if the preferred model isn't pulled. Default `phi4-mini,mistral:7b`. |
| `CLAUDE_ENABLED`, `ANTHROPIC_API_KEY` | Optional, paid: Claude writes the storyboards (Ollama and the template stay as fallbacks). Off by default; install with `pip install -e .[claude]`. See `docs/GUIDE_CLAUDE_DIRECTOR.md`. |
| `COMMERCIAL_MODE` | Default `true`: refuses non-commercial / proprietary / unknown-licence models and providers (e.g. `qwen2.5:3b`). See `docs/LICENSING.md`. |
| `API_KEY` | When set, all `/api` calls need `X-API-Key` (the UI prompts for it). Set this before exposing the server beyond localhost. |
| `MAX_CONCURRENT_JOBS` | Simultaneous renders (default 1). |
| `PIPER_*` | Use Piper for nicer voices instead of the OS voice. |
| `COMFYUI_DIR` / `COMFYUI_URL` | Use your own ComfyUI folder, or attach to one running elsewhere (see `docs/RUNBOOK.md`). |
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
python -m pytest                       # unit, contract, e2e, golden, integration (Blender tests skip without Blender)
python -m pytest -m "not integration"  # skip tests needing live Ollama/TTS
python tests/golden/test_golden.py --update   # intentionally refresh golden outputs
python scripts/verify_providers.py     # what is wired up here: enabled? reachable? licence? version?
python scripts/fetch_models.py --list  # which models/binaries (incl. Blender) are installed
python scripts/fetch_assets.py --list  # CC0 assets: installed / waiting for a manual download
python scripts/snapshot_tools.py --check      # have MCP tool schemas drifted?
python scripts/audit_deps.py --project ".[audio]"   # supply-chain check of what an install would bring in
```

Layout: `apps/api` (FastAPI + web UI in `apps/web`), `apps/worker` (Celery), `services/` (story, shot,
render, audio, orchestrator, `ir`), `forge_gateway/` (MCP host: registry, router, sessions, cache, circuit
breaker, licence gate), `forge_servers/` (our MCP servers: `audio`, `assembly`, `blender`, `comfy`),
`forge_blender_runtime/` (the compiler that runs inside Blender), `config/` (server manifests,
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

## Licence

The code is [MIT](LICENSE). Engines, model weights and asset packs are not in this repository: the fetch scripts download
them, and each keeps its own licence (see [docs/LICENSING.md](docs/LICENSING.md)). The characters and stories are original.
