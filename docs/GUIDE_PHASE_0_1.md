# AnimationForge — Phases 0 and 1, explained

A guide for the person who owns this product and wants to understand it, not just run it. It explains what was
built, why each piece exists, how the pieces fit together, what went wrong along the way, and how to poke at it
yourself. Read it top to bottom once; use the later sections as a reference.

**How to read the code references:** `path/file.py` is relative to the `animationforge/` folder.

---

## 1. The big picture

AnimationForge turns a text brief into a finished animated film. The MVP did this with a simple built-in
2D renderer. The **v2 plan** (the architecture document) replaces "one program does everything" with a
**team of specialist programs**, each doing what it is best at (Blender for 3D, a speech engine for voices,
FFmpeg for video …), coordinated by a **director** (our API and orchestrator).

```
        You                                      "Brief → film"
         │
   ┌─────▼──────────────────────────────────────────────────────┐
   │  AnimationForge API + orchestrator   (the director)        │  ← apps/api, services/orchestrator
   │   decides WHAT must happen, in which order, with approvals │
   └─────┬──────────────────────────────────────────────────────┘
         │  "I need a voice line"   (a *capability* name, never an engine name)
   ┌─────▼──────────────────────────────────────────────────────┐
   │  Gateway (the stage manager)                               │  ← forge_gateway/
   │   picks the best specialist, watches it, falls back        │
   └─────┬──────────────┬───────────────┬───────────────────────┘
         ▼              ▼               ▼
   forge-audio    forge-assembly    in-process fallbacks (the MVP code)
   (speech, lips,  (mux, captions,   ← always there, always works,
    music, mixing)  concat, QC)         just simpler
```

Two rules shape everything:

1. **The product must never fail because an engine is missing.** Every specialist has a simpler fallback.
2. **The product must be sellable.** So licences are checked *by code*, every engine is isolated, and
   everything that can go wrong is tested against the real thing.

Phases 0 and 1 built the **foundation** (Phase 0) and the **first two real specialists plus all the machinery
to run specialists safely** (Phase 1). Blender (3D) is Phase 2.

---

## 2. Phase 0 — the foundation

### 2.1 Renaming `mcp/` to `forge_gateway/`

**Concept: Python imports.** When you write `import mcp`, Python looks for a package called `mcp`. The MVP had
its own folder called `mcp/`. But the *official MCP library* (the standard everyone uses for connecting AI tools
to programs) is also installed as `mcp`. Two things with one name: whichever Python finds first wins, and the
other becomes invisible. Renaming ours to `forge_gateway` removed the clash. A boring change, but it is the kind
of thing that silently breaks a project if you ignore it.

### 2.2 The licence gate (`forge_gateway/licensing.py`)

**Why:** you are selling this globally. If you ship a model whose licence says "research only", you may be
selling something you have no right to sell. People get sued for this. The fix is not "be careful", it is to make
the *code* refuse.

**How it works.** Every provider declares what it is licensed under, in eight classes:

| Class | Meaning | Allowed by default? |
|---|---|---|
| `permissive` | MIT, Apache, BSD — do almost anything | yes |
| `copyleft` | GPL family — fine if it runs as a *separate program*, never mixed into ours | yes (as external process) |
| `open-rail`, `community` | usable with conditions/notice | yes (with notice) |
| `non-commercial` | e.g. the Qwen *research* licence | **no** |
| `proprietary` | e.g. Unity | **no** |
| `freemium-saas` | hosted services with free tiers | **never** |
| `unknown` | nobody declared anything | **never** (we don't guess in our favour) |

The **registry** (`forge_gateway/registry.py`) applies this when a provider is added. A forbidden provider is
registered *disabled* and cannot be turned on (`set_enabled` raises). The setting `COMMERCIAL_MODE=true` (default)
is the strict mode.

**Trust the text, not the name.** For AI models, a name like `qwen3:4b` is just a label. The provider
(`OllamaStoryProvider`) asks Ollama for the *actual licence text shipped with the downloaded weights* and
classifies that. If the name looks safe but the text says "non-commercial", the text wins. We tested this against
all 11 models on your machine.

**The paper trail.** Every finished film gets a `LICENSES.json` listing every provider and model used and its
licence. That is what you hand to a customer's lawyer.

> *Real finding:* `qwen2.5:3b`, the MVP's default model, is under a non-commercial licence. The default is now
> `qwen3:4b` (Apache-2.0), with `phi4-mini` and `mistral:7b` as fallbacks. **You still need to run
> `ollama pull qwen3:4b`.**

### 2.3 AnimationIR (`services/ir/`)

**Concept: intermediate representation (IR).** Compilers do not translate C straight into every CPU's machine
code; they translate C into one neutral form, then from that form into each CPU's code. AnimationIR is the same
idea for films: *one neutral description of the whole film* (characters, sets, shots, camera, dialogue), from
which each engine (2D renderer now, Blender next, Godot later) produces its own output.

Why bother? Three superpowers:

1. **Editable:** change one line of dialogue by editing the description; nothing else needs to be redone.
2. **Cacheable:** hash the description of one shot → if the hash is unchanged, the old render is still valid.
3. **Engine-independent:** swap Blender for another engine without touching the story logic.

The pieces:

- `models.py` — the schema (Pydantic models). Strict: a misspelt field is an *error*, not silently ignored.
- `hashing.py` — **canonical JSON** (sorted keys, no whitespace, `1.0` = `1`) so equal data always hashes equal,
  and `shot_hash`, the cache key for one shot. A shot's hash includes *only what changes its pixels*: the shot,
  the characters in it, its environment, global render settings. It deliberately **excludes `start_s`** (where the
  shot sits on the timeline) — otherwise making shot 3 two seconds longer would shift every later shot and
  invalidate their renders for no reason.
- `patching.py` — **JSON Patch (RFC 6902)**: a standard way to describe edits ("replace `/shots/4/dialogue/0/text`
  with …"). Applied *atomically*: either the whole edit is valid or nothing changes. `dirty_shots(old, new)` lists
  exactly which shots need re-rendering. A test on the 12-shot demo story proves one edited line → one dirty shot.
- `from_storyboard.py` — converts the MVP's storyboard into IR so the existing story stage keeps working.

*Not wired into the pipeline yet* — that is Phase 2 (Blender). Phase 0 built and tested the foundation.

### 2.4 Tools

`scripts/verify_providers.py` answers "what is actually wired up on this machine, is it reachable, and is it
licence-clean?" in one table. Try it first.

---

## 3. Phase 1 — real MCP servers and the machinery to run them safely

### 3.1 What MCP is (plain language)

**MCP (Model Context Protocol)** is a standard way for a *host* program to talk to *server* programs that offer
**tools**. Think of USB: any device that speaks USB works with any computer. Here, our gateway is the computer
(host) and `forge-audio` is a device (server) that offers tools like `synthesize(text, voice)`.

Messages are small JSON documents. We use the **stdio transport**: the gateway starts the server as a child
process and they exchange messages through the process's stdin/stdout pipes.

**Why separate processes instead of just calling Python functions?** Isolation:

- if the speech engine crashes, leaks memory or hangs, the API survives (we kill and restart *that process*);
- GPL-licensed code inside `forge-audio` cannot "infect" the rest of the product (§3.8);
- later, the same server can run on another machine (a GPU worker) with no code changes.

### 3.2 One voice line's journey (follow this to understand everything)

Say the story has the line *"Hi there! Let me show you something great."* spoken by the robot.

1. **Pipeline** (`services/orchestrator/graph.py → plan_shots`): asks for `voice.synthesize` with the text, the
   voice class (`male`), the speaker (`hero`), and an output file path inside the project folder.
2. **Router** (`forge_gateway/router.py`) lists providers for `voice.synthesize`, best first:
   `forge-audio` (score 0.905) then `local_audio` (0.815, the OS voice).
3. For `forge-audio` the router checks the **circuit breaker** (is it currently failing? skip it) and the
   **cache** (did we already synthesise exactly this? then copy the saved file and finish).
4. **Provider adapter** (`forge_gateway/mcp_provider.py`): the **sandbox** checks the output path is inside
   `data/projects/`; the payload is trimmed to the arguments the tool declares.
5. **Session** (`forge_gateway/sessions.py`): makes sure the server process is running (starting it if this is
   the first use), sends the MCP request, waits with a **timeout**, forwards **progress** messages.
6. **forge-audio** (`forge_servers/audio/server.py`): validates the path again (defence in depth), picks the
   concrete Kokoro voice for "male, character slot 0" (`voices.py`), runs the neural network (~1 s for 3 s of
   speech), trims silence, writes a 44.1 kHz WAV, returns `{path, duration, engine, …}`.
7. **Back in the gateway:** the adapter checks the file really exists, isn't empty, is inside the sandbox, and
   records its sha256 and type. The router records an audit row, resets the breaker, **stores the result in the
   cache**, and returns it.
8. **Pipeline:** records the duration, which fixes the real timing of the shot, and carries on to lip-sync
   (`lipsync.visemes` → Rhubarb → mouth-shape timeline), music, mixing, rendering, muxing, captions, QC.

If step 5 fails (server crashed): the session reports `ENGINE_UNAVAILABLE`; the router records the failure and
**falls back** to `local_audio`, and publishes a `provider.fallback` event the UI can show.

### 3.3 The two servers

**forge-audio** (`forge_servers/audio/`)

| Tool | What it does | Engine |
|---|---|---|
| `synthesize` | text → speech WAV; stable voice per character | **Kokoro-82M** neural TTS (Apache-2.0), CPU, ~4× faster than real time |
| `lipsync` | speech WAV (+ text) → timed mouth shapes A–H, X | **Rhubarb Lip Sync** (MIT) |
| `compose_music` | procedural royalty-free music | our MVP composer |
| `mix` | speech + music → one track, music ducked under speech, **normalised to −14 LUFS** (web) or −23 (broadcast) | our mixer + FFmpeg `loudnorm`, two passes |
| `list_voices`, `health` | introspection | |

*LUFS in one sentence:* a unit of perceived loudness; streaming platforms turn down anything much louder than
−14 LUFS and ignore anything quieter, so you normalise to it. We measured −23.2 in → −14.3 out.

**forge-assembly** (`forge_servers/assembly/`)

| Tool | What it does |
|---|---|
| `mux`, `thumbnail` | attach audio to video; grab a frame |
| `build_captions` | SRT/WebVTT subtitle files, ≤ 2 rows × 42 characters, no overlaps |
| `assemble` | join shot videos (cut / dissolve / fade / wipe), normalising sizes and frame rates |
| `qc` | **quality control**: decodable? right duration? audio and video in sync? black frames? frozen picture? silent audio? loudness? clipping? Verdict `pass / warn / fail` + every number |

### 3.4 The reliability toolkit — what makes this "enterprise"

A demo works when everything works. A product works when things break. Each mechanism below was tested against a
*real* misbehaving server (`tests/fixtures/flaky_server.py`: slow, crashing, chatty, secret-snooping).

| Mechanism | Problem it solves | Where |
|---|---|---|
| **Supervised session** | One shared connection; if it dies, restart on next use | `sessions.py` |
| **Timeout + kill** | An engine that hangs forever would hang the film. Past `timeout_s` the whole process tree is killed and replaced | `sessions.py` |
| **Start-up backoff** | A server that cannot start must not be re-launched 100×/s: wait 1 s, 2 s, 4 s … 30 s | `sessions.py` |
| **Circuit breaker** | After 3 consecutive failures stop sending traffic (each call would cost a timeout); probe once after 30 s | `circuit.py` |
| **Last-resort rule** | …but never skip the *only* remaining provider: that blocks recovery after you fix the engine (a real bug the tests found) | `router.py` |
| **Fallback chain** | Server down → in-process provider takes over; the film still gets made | `router.py` + `providers/legacy_inprocess.py` |
| **One narrator** | If the voice engine changes mid-film, re-record *all* lines with the survivor so no character changes voice | `graph.py → _speak_all` |
| **Result cache** | Same sentence, same voice → reuse the file. Keyed on inputs + server version (a new model invalidates it); hash-verified on read | `cache.py` |
| **Sandbox** | A tool argument may only name files inside `data/projects/`. Blocks `..`, symlink escapes, Windows `\\server\share`, device names, `file:stream` | `core/sandbox.py` |
| **Scrubbed environment** | The server never sees `API_KEY`, `DATABASE_URL` etc., and is told not to read `.env` | `mcp_provider.py`, `core/config.py` |
| **Output validation** | "I wrote the file" is verified: exists, non-empty, inside sandbox, hashed | `artifacts.py` |
| **Coded errors** | Every failure is `[INVALID_INPUT]` / `[ENGINE_UNAVAILABLE]` / `[TIMEOUT]` / `[ENGINE_ERROR]`; caller mistakes never count against a provider | `forge_servers/common/errors.py` |
| **Live events (SSE)** | Watch progress as it happens instead of polling | `core/events.py`, `apps/api/routers/events.py` |
| **Hardware tiers** | A provider that needs a big GPU is not offered to a laptop | `core/hardware.py` |

### 3.5 Manifests: adding a server is a YAML file

`config/mcp_servers/forge-audio.yaml` says how to start the server, its licence, scores, which tool serves which
capability, timeouts, which arguments are paths (sandbox) and outputs (cache). `forge_gateway/manifest.py`
validates it strictly at start-up — a typo stops the API with a clear message instead of misbehaving later.

### 3.6 The model store

Weights and engine binaries are **not in git** and are never downloaded at runtime.
`config/models.yaml` lists each artifact with URL, size, **sha256** and licence. `scripts/fetch_models.py`
downloads to a temp file, verifies size and hash, enforces the licence gate, extracts archives safely (zip-slip and
zip-bomb protection), then moves the file into place. A tampered or corrupt download is never installed.

### 3.7 The supply-chain tool

`scripts/audit_deps.py` asks pip what an install *would* bring in, then asks PyPI how old each release is and what
its licence is, flagging: **YOUNG** (released < 21 days ago — a hijacked package looks exactly like a brand-new
release), **COPYLEFT**, **NC**, **UNKNOWN**. Run it before adding any dependency.

### 3.8 GPL, plainly

`forge-audio` loads two GPL-3.0 components (`phonemizer`, espeak-ng) *inside its own process*. GPL's rule: if you
combine GPL code into a program and **distribute** it, the combined program must be offered under the GPL. Because
`forge-audio` is a separate process that talks to the rest of the product over a pipe, only `forge-audio` is in
that position — and it is our own small server plus unmodified upstream packages, so complying is easy. But when
you ship it to customers you must include the GPL text and a source offer. This is a *launch checklist item*, and
`docs/PRODUCT_ROADMAP.md` lists how to remove the GPL dependency altogether.

---

## 4. Glossary

| Term | Plain meaning |
|---|---|
| **Capability** | A job name the pipeline asks for (`voice.synthesize`), independent of which engine does it |
| **Provider** | Something that can do capabilities: an MCP server or an in-process Python class |
| **MCP host / server / tool** | The program that calls (gateway) / the program that offers (forge-audio) / one function offered |
| **Manifest** | YAML description of a server |
| **Fallback chain** | The ranked list of providers tried in order |
| **Circuit breaker** | Switch that stops calling something that keeps failing, then tests it again later |
| **Sandbox** | Rule limiting which files a tool may touch |
| **Idempotent / deterministic** | Same input → same result (what makes caching safe) |
| **IR** | Neutral intermediate description a compiler/engine reads |
| **SSE** | Server-Sent Events: a long-lived HTTP response the server keeps writing to |
| **RTF** | Real-time factor: compute time ÷ audio length (0.22 = 4.5× faster than real time) |
| **LUFS / dBTP** | Perceived loudness / true-peak level (clipping risk) |
| **Viseme** | The mouth shape for a sound (Rhubarb: A–H and X for rest) |
| **GPL / copyleft** | Licence that requires derivative *distributed* works to be open-sourced too |
| **TOFU** | Trust on first use: accept a hash the first time, enforce it forever after |

---

## 5. What went wrong (and what each bug taught)

Real engineering is mostly this. Each item was found by a test or a measurement, not by luck.

1. **The "faster" model was 10× slower.** The int8 (smaller) Kokoro model ran at 2.4× *slower* than real time on
   your CPU; fp32 runs at 0.22. *Lesson: benchmark; never assume smaller = faster.*
2. **Stray `print` corrupted the protocol.** The stdout of an MCP server *is* the message channel. A library
   printing at import time breaks it. The SDK protects tool calls but not start-up. *Fix:* check availability
   without importing heavy libraries, plus a test that every server prints nothing on start.
3. **Progress events silently never fired.** MCP progress messages arrive in a different asynchronous *task* whose
   context was frozen when the session started, so per-call information (which project?) was lost. My own test
   passed by accident because of call order. *Fix:* capture per-call data in the calling task; a new test warms
   the session first. *Lesson: a test that passes for the wrong reason is worse than no test.*
4. **The circuit breaker blocked recovery.** The existing resilience test kills the only renderer 3 times; the
   breaker opened and rejected the retry even after the engine was "fixed". *Lesson: a safety mechanism needs a
   rule for when it must not apply.*
5. **Captions differed by operating system.** `write_text` turns `\n` into `\r\n` on Windows, so identical input
   produced different bytes. *Fix:* write bytes explicitly.
6. **QC reported a false A/V drift.** Measuring video length with `-c copy` under-reports by a frame or two.
   *Fix:* measure by decoding.
7. **The cache could evict what it had just stored** (Windows file times tie). *Fix:* never evict the fresh entry.
8. **A subtle supply-chain risk.** Two small libraries were published *hours* before install after years of
   silence. I audited and pinned the older, vetted versions.
9. **Hidden licensing risk.** `espeakng-loader` ships a native DLL with no licence file and no repository link.
   Documented, isolated, and put on the pre-launch backlog.

---

## 6. A guided tour of the code (suggested reading order, ~2 hours)

1. `docs/ARCHITECTURE.md` — the "v2 gateway and MCP servers" section (the diagram).
2. `forge_gateway/client.py` — the tiny interface every provider implements.
3. `forge_gateway/licensing.py` — read `evaluate_license` and `choose_model`.
4. `forge_gateway/registry.py` then `router.py` — the heart; follow `invoke()` line by line.
5. `forge_gateway/circuit.py` (60 lines) — the state machine in the docstring.
6. `config/mcp_servers/forge-audio.yaml` then `forge_gateway/manifest.py`.
7. `forge_gateway/sessions.py` — the hardest file; read the module docstring, then `_run`, `call_tool`, `_teardown`.
8. `forge_servers/common/errors.py` and `forge_servers/audio/server.py` — what a server looks like.
9. `services/orchestrator/graph.py` — `_speak_all`, `_lipsync_all`, `_captions_and_qc` (how the pipeline uses it).
10. `tests/contract/test_mcp_sessions.py` and `tests/e2e/test_mcp_pipeline.py` — the tests are the best specification.

---

## 7. Experiments to try (each takes under a minute)

```powershell
cd "…\ANIMATIONS_BUILDER\animationforge"
.\.venv\Scripts\python.exe scripts\verify_providers.py
```
*Expect:* a table; `forge-audio`/`forge-assembly` healthy; `unity`, `pinoc` blocked with reasons.

```powershell
$env:COMMERCIAL_MODE="false"; .\.venv\Scripts\python.exe scripts\verify_providers.py; Remove-Item Env:COMMERCIAL_MODE
```
*Expect:* `unity`'s blocking reason in the NOTE column **disappears** (the policy now permits it; it is still
off because external engines also need `ENABLE_EXTERNAL_PROVIDERS=true`), while `pinoc` and `threews` **keep**
"freemium/SaaS services are never enabled" (freemium is refused in every mode). **The licence gate is code.**

```powershell
.\.venv\Scripts\python.exe scripts\fetch_models.py --list ; .\.venv\Scripts\python.exe scripts\fetch_models.py --check
```

**Break the audio server on purpose** (the best way to *see* resilience): start the app (`run.bat`), start a
film with voice on, and while it renders find the process and kill it:
```powershell
Get-CimInstance Win32_Process | ? CommandLine -match "forge_servers.audio" | % { Stop-Process -Id $_.ProcessId -Force }
```
*Expect:* the film still completes (OS voice), the status shows a warning, and `/api/v1/providers` shows the
breaker/stats. Watch it live in another window: `curl -N http://127.0.0.1:8000/api/v1/projects/<id>/events`.

**Watch the cache work:** make the same film twice; the second run's voice and music come back instantly
(`GET /api/v1/providers` → `stats.forge-audio.cache_hits`).

**Read a QC report:** open `data/projects/<id>/final/qc_report_v1.json` after any film.

**Change one line, see one shot dirty** (Python):
```python
import sys; sys.path.insert(0, "scripts")
import importlib.util
s = importlib.util.spec_from_file_location("d", "scripts/demo_story.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
from services.story.schemas import coerce_storyboard
from services.ir.from_storyboard import storyboard_to_ir
from services.ir.patching import dirty_shots
sb = coerce_storyboard(m.STORYBOARD, duration=66, brief_text=m.BRIEF)
a = storyboard_to_ir(sb, project_id="demo")
sb2 = sb.model_copy(deep=True); sb2.shots[4].dialogue[0].text = "A different line."
print(dirty_shots(a, storyboard_to_ir(sb2, project_id="demo")))     # → ['s05']
```

---

## 8. What you need to do by hand (checklist)

| # | Task | Why | Required? |
|---|---|---|---|
| 1 | `ollama pull qwen3:4b` (2.5 GB) | The licence-clean default story model; until then `phi4-mini` is used | Recommended |
| 2 | `pip install -e ".[audio]"` and `python scripts/fetch_models.py` | Neural voice + lip-sync (already done on this machine; do it on any new one) | For Kokoro/Rhubarb |
| 3 | Review the **GPL / FFmpeg / H.264** notes in `docs/LICENSING.md` with a lawyer | Needed before shipping to customers | Before launch |
| 4 | Decide whether you want the GPL-free TTS path (`PRODUCT_ROADMAP.md`) | Removes the biggest licensing question | Before launch |
| 5 | **Phase 2 prerequisite — install Blender** (instructions will be given at the start of Phase 2) | The 3D renderer | For Phase 2 |

Nothing else is required of you.

---

## 9. Honest limits (what is *not* done or *not* verified)

- Everything in Phase 1 was exercised on **Windows only**. macOS/Linux paths are untested.
- The visuals are still the MVP's 2D renderer; the 3D leap is Phase 2.
- Lip-sync data is produced but not yet *used* by the 2D renderer (the 3D compiler will use it).
- `streamable_http` / `sse` server transports are accepted by manifests but not implemented.
- Dependencies are partly pinned; a **hash-locked install** is a pre-launch task.
- Kokoro output is not bit-identical between runs (caching makes repeats stable).
- The music generator's seed has little effect for most moods (listed in the roadmap).
- No GPU is used yet (Phase 2+).

---

## 10. How this connects to the product

Phase 0 gave the product **trust** (licences) and a **language** (AnimationIR). Phase 1 gave it a **spine**: a
safe, observable, fault-tolerant way to plug in any engine. Phase 2 plugs Blender into that spine: the same
router, sessions, breaker, cache and sandbox, a new manifest, and a compiler from AnimationIR to 3D. That is why
the foundation was worth the effort: every later engine becomes a YAML file, a server and some tests.
