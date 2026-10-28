# Phase 3 guide — how AI concept art joins the pipeline

Read this after `GUIDE_PHASE_2.md`. Phase 3 adds a second heavy engine, ComfyUI, and with it three ideas that every
product built around AI models runs into: **models are files with licences**, **the GPU is a shared resource**, and
**you must never let a caller drive an engine directly**.

---

## 1. What the user sees

At the *Characters* gate, each character now shows **three AI concept pictures** (labelled Option 1–3, each with its
three main colours as dots) and, underneath, the 3D character built in exactly those colours. Pick one: the colours of
that option become the character in every shot. "Request changes" produces three *new* pictures.

```
brief ─► story ─► [AI: 3 concept images ─► read 3 colours from each] ─► 3D (or 2D) preview in those colours ─► you choose
```

The AI never animates anything. It decides what the character should *look like*; our own renderer does everything
that must be consistent (the same character in 12 shots, lip-sync, camera).

## 2. Concepts you should know

**Diffusion.** Stable Diffusion starts from random noise and removes it step by step, guided by your text, until a picture
is left. Everything you can set is a knob on that process:

| Knob | Plain meaning | Our default |
|---|---|---|
| **seed** | Which noise to start from. Same seed + same everything else = the same picture | derived from project+character+version |
| **steps** | How many denoising passes (more = finer, slower, diminishing returns) | 22 |
| **cfg** | How hard to obey the prompt (low = dreamy, high = literal but harsh) | 7 |
| **sampler / scheduler** | The numerical recipe for each step (`dpmpp_2m` + `karras` gives good results in few steps) | dpmpp_2m / karras |
| **width × height** | SD 1.5 was trained at 512×512; far from that it duplicates heads and limbs | 512×512 |

**Prompts for SD 1.5 are tags, not sentences.** `services/orchestrator/concepts.py` builds the *subject* ("a robot, dented
repair robot with a warm amber glow, with apron, glasses"); `forge_servers/comfy/prompts.py` adds framing ("full body,
standing, front view, plain light grey background"), the style words, and a negative prompt ("extra limbs, cropped, text …").
A character's *name* is deliberately left out: the model has never heard of "Pip" and might think of a real person.

**Seeds make AI reproducible.** The three options come from three seeds computed from `(project, character, version)`.
Re-running gives the same pictures (so the result cache works); "request changes" bumps the version, so you get new ones.

**VRAM and fp16.** A 4 GB laptop GPU holds SD 1.5 (about 2 GB in half precision) *or* a Blender render, not both
comfortably. Two mechanisms keep them apart: the gateway's **GPU budget** (below) and ComfyUI's `/free` call, which unloads
the weights after each job on small GPUs.

**A workflow is a graph.** ComfyUI describes generation as nodes (load model → encode text → sample → decode → save).
Our `workflows/*.json` files are such graphs plus metadata. The graph is *data*: you can read `concept_art_sd15.json`
top to bottom and see exactly what runs.

**Why callers never send graphs.** An engine that executes arbitrary graphs can be pointed at any file or model. We expose
only named workflows with typed, bounded parameters (a `seed` is an integer 0–4,294,967,295; a `width` is a multiple of 8
between 256 and 1024; a `sampler` is one of six words). Everything else is rejected before the engine hears about it.

**Model licences are enforced in code.** Each workflow lists its weights; each weight has a licence in `config/models.yaml`.
Stable Diffusion 1.5 is **OpenRAIL-M**: commercial use is allowed, but the licence's use restrictions must be passed on to
users (a launch task for the terms of service). **FLUX.1-dev is non-commercial**: the catalogue contains it *so that the
gate has something real to refuse* — try it, see §4.

**The GPU budget.** Every server declares the VRAM one call needs (`gpu_mb`: Blender 900, ComfyUI 3000). The gateway
(`forge_gateway/gpu.py`) lets calls run only while the total fits 90 % of the card. It is first-come-first-served (a big job
cannot be starved by small ones), cancellation-safe, and an oversized request runs alone instead of waiting forever.

**Palette extraction** is plain image processing, no AI: find the backdrop (the border's median colour), cluster the rest
into dominant colours, merge near-duplicates, and rank by area × saturation. Two refinements matter: near-black (outlines)
is down-weighted, and **skin-like hues are down-weighted** — otherwise a human character's big face-and-arms area would
turn their shirt skin-coloured. Read `extract_palette` and its tests; they are a good example of a heuristic with a
test for each way it can go wrong.

**Seamless textures.** To tile, left and right edges must match. We blend the picture with a copy shifted by half its size
(whose seam is in the middle, and whose edges *are* continuous) — one axis at a time, because doing both at once lets the
shifted copy's seam show through. (This was a real bug: see `PROVIDER_VERIFICATION.md` finding 24.)

## 3. Why a fake ComfyUI in the tests

`tests/fixtures/fake_comfy.py` speaks ComfyUI's real wire protocol (HTTP routes, the 400 validation-error body, the WebSocket
`progress` messages, the history format, `/interrupt`, `/free`). That lets us test the hard parts — timeouts, cancellation,
out-of-memory mid-job, corrupt output, caching, licence refusals — in seconds and on any machine. **It proves our code is
right; it does not prove ComfyUI and Stable Diffusion are.** The tests in `tests/integration/` run against the real engine and skip
themselves when it is absent.

## 4. Things you can run

All from `animationforge/` (Windows: `.\.venv\Scripts\python.exe`).

| Try this | You will see |
|---|---|
| `python scripts/fetch_models.py --list` | What *this* machine gets: tier, NVIDIA driver, and which ComfyUI build was chosen for it |
| `python scripts/verify_providers.py` | `forge-comfy` with its health and governing licence class (`open-rail`) |
| `python -m pytest tests/unit/test_comfy_workflows.py -v` | The catalogue and licence gate, e.g. `test_flux_dev_is_refused_in_commercial_mode…` |
| `python -m pytest tests/e2e/test_comfy_pipeline.py -v` | The character gate flow end to end |
| `COMMERCIAL_MODE=false` in `.env`, then ask `workflow.list` | FLUX's reason changes from "blocked" to "needs tier T3" |

**Experiments worth doing (the real engine is installed on the dev machine)**

1. Generate the same character twice and diff `data/projects/<id>/characters/<cid>/ai_concepts_v1.png`: identical, because the
   seeds are derived, not random. Then press *Request changes* and compare.
2. In `workflows/concept_art_sd15.json` set `cfg` default to 3 and then to 12 and look at the pictures: you will *see*
   what "obey the prompt" means.
3. Look at `data/comfy/comfyui.log` while a concept is generating: the engine's own account of what it loads and when.
4. Run `python scripts/fetch_models.py --list` on a different driver (or read `select_for_install`): why the CUDA 12.6 build
   exists.

## 5. What is honestly not here yet

* **Texture on the 3D character.** `image.texture` produces seamless textures, but they are not yet wrapped onto the
  character's materials (colours are). Applying them changes what a shot's cache key must contain.
* **Consistent turnarounds.** SD 1.5 alone cannot draw the same character from the side; that needs IP-Adapter, which needs
  custom nodes (third-party code inside the engine). The Blender turnaround is the authoritative multi-view.
* **An image-safety filter.** Because the model accepts free text, a product needs one (see `PRODUCT_ROADMAP.md`).
* **Real-engine numbers** are in `PROVIDER_VERIFICATION.md` (*Real-engine results*): about 7 s per 512×512 picture once warm,
  GPU memory handed back after each call, ComfyUI and Blender taking turns. What the real pictures taught us: SD 1.5 is
  good at one character on a plain background and weak at hands, text and following colour words; it draws a second figure
  if the description mentions one. The *colours* are therefore read from the picture, not trusted from the prompt.
* **Never run:** the ControlNet restyle and FLUX workflows (their nodes exist, but the weights are optional/refused).

## 6. Where to read the code (in this order)

1. `services/orchestrator/concepts.py` and the `_ai_concepts` / `generate_characters` functions in `graph.py`
2. `forge_servers/comfy/catalog.py` and `workflows/concept_art_sd15.json`
3. `forge_servers/comfy/server.py` (the tools) → `client.py` (the protocol) → `process.py` (the engine process)
4. `forge_servers/comfy/imaging.py` (palette, tiling) and `prompts.py`
5. `forge_gateway/gpu.py` and where `ManifestProvider.invoke` takes a lease
6. `scripts/fetch_models.py` (`select_for_install`) and `config/models.yaml`
