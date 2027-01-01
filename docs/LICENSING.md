# Licensing

AnimationForge's own code is MIT (see `LICENSE`), and the films it makes should be free to use commercially. That
means no component enabled by default may forbid commercial use, and every export must say what went into it. The policy is enforced in code (`forge_gateway/licensing.py`),
not by convention.

## The gate

Every provider declares a `LicenseInfo` — licence of its code and, separately, of any weights/engine it
drives. The registry computes the **most restrictive** of the two and applies this table:

| Class | Examples | `COMMERCIAL_MODE=true` (default) | `COMMERCIAL_MODE=false` |
|---|---|---|---|
| `permissive` | MIT, Apache-2.0, BSD, CC0 | allowed | allowed |
| `copyleft` | GPL/LGPL/AGPL | allowed **as an external process** (never vendored) | allowed |
| `open-rail` | CreativeML OpenRAIL-M | allowed | allowed |
| `community` | Llama community licences, OS voice terms | allowed **with a notice** (logged, shown in `LICENSES.json`) | allowed |
| `non-commercial` | Qwen Research, CC-BY-NC, CPML | **blocked** | allowed |
| `proprietary` | Unity (revenue thresholds) | **blocked** | allowed |
| `freemium-saas` | PINOC, three.ws, hosted services | **blocked** | **blocked** (zero-cost rule) |
| `unknown` | nothing declared / unrecognised text | **blocked** | **blocked** |

A blocked provider is registered *disabled*, `enabled=True` is overridden, `registry.set_enabled(name, True)`
raises `LicenseViolationError`, and `GET /api/v1/providers` shows `disabled_reason`. Providers whose
`enabled` flag was never set (the external-engine stubs) are simply off.

`proprietary` is an addition to the architecture document's table: Unity needs a class that is neither
"non-commercial" nor SaaS. It is treated like `non-commercial`.

## LLM models

The story model is chosen per call from `OLLAMA_MODEL`, then `OLLAMA_FALLBACK_MODELS`
(default `qwen3:4b` → `phi4-mini` → `mistral:7b`). A model is used only if it is

1. actually pulled (exact tag match — `qwen3:4b` is not satisfied by `qwen3:8b`), and
2. licence-compatible — judged from the **licence text Ollama ships with the weights** (`/api/show`),
   combined with a table of verified families. The stricter answer wins, so a tag that *looks* permissive
   but ships restrictive text is refused.

If nothing qualifies, the router falls back to the deterministic template story and the UI says so.
Skipped candidates and the reason are visible in `GET /health` (`ollama.detail`) and
`python scripts/verify_providers.py`.

Verified families are listed in `docs/PROVIDER_VERIFICATION.md`; anything else is `unknown` until verified.

## What ships with an export

`final/LICENSES.json` (next to the MP4 and manifest) lists every provider that served the run and every
model it loaded, with class, SPDX id, engine note, any notice, and a `violations` array (empty unless
`COMMERCIAL_MODE=false` was used with restricted components). An `ATTRIBUTION.txt` for CC-BY assets will be
added with the asset library (Phase 2); the plan is CC0-only, which needs none.

## MCP servers and copyleft (Phase 1)

Putting each engine behind an MCP server is also a *licensing* boundary: copyleft code can only "infect" the
process it is loaded into, and the gateway talks to servers over a pipe, not by linking.

| Server | What is inside | Class |
|---|---|---|
| `forge-audio` | our code (MIT) + kokoro-onnx (MIT) + Kokoro weights (Apache-2.0) + **phonemizer (GPL-3.0)** and **espeak-ng (GPL-3.0, via espeakng-loader)** loaded *in this process*; Rhubarb (MIT) and FFmpeg (GPL-3.0 build) as child processes | `copyleft` |
| `forge-assembly` | our code (MIT); FFmpeg GPL-3.0 build as a child process | `permissive` (engine noted) |
| `forge-plates` | our code (MIT) + OpenCV (Apache-2.0) in this process; Depth Anything V2 Small (Apache-2.0, the Base, Large and Giant sizes are CC-BY-NC and must not be used) in its own process; FFmpeg GPL-3.0 build as a child process | `permissive` (engine noted) |
| `forge-blender` | our code (MIT); **Blender 5.2.2 LTS (GPL-2.0-or-later) as a child process** — launched with `--factory-startup`, nothing of Blender is imported or linked into our packages. The runtime scripts we run *inside* Blender (`forge_blender_runtime/`) use Blender's Python API and are distributed as our own MIT-licensed files, separate from Blender's binaries | `permissive` (engine noted) |

Consequences: the API process, the orchestrator and every other server are *not* combined with GPL code. Shipping
`forge-audio` to a customer (a container image, an installer) is shipping a GPL-3.0 combined work: include the
GPL text and a written source offer for it. That is easy to comply with — it is our own server plus
unmodified upstream packages — but it is a launch task, not a nicety. Details and the way to remove the GPL
dependency entirely are in `PROVIDER_VERIFICATION.md` (findings 7) and `PRODUCT_ROADMAP.md`.

`scripts/fetch_models.py` applies the same gate to downloads: an entry whose licence the current
`COMMERCIAL_MODE` forbids is refused, every file must match its pinned sha256, and archives are extracted with
zip-slip and zip-bomb checks. `scripts/audit_deps.py` flags copyleft, non-commercial, unlicensed and
suspiciously new Python packages before they are added.

### Assets in a film (Phase 2)

Every film's `LICENSES.json` lists each library asset that went into the pixels (`kind: "asset"`). Today those are
**Poly Haven HDRIs, all CC0-1.0** (lighting/reflections only; no attribution required by the licence). Characters, sets
and props are generated by our own code, so they carry no third-party licence. `scripts/fetch_assets.py` applies the same
gate as `fetch_models.py` to assets: refused if the licence is forbidden by `COMMERCIAL_MODE`, size + publisher md5 checked,
sha256 pinned in `config/assets.lock.json` on first install and enforced afterwards. Quaternius packs (CC0) are
downloaded by the user and verified the same way; **only the free "Standard" tiers are accepted** (the paid "Source"
zips are ignored by name). Blender is distributed as GPL: shipping the pinned build to customers requires the GPL
text and a source offer for Blender (a link to blender.org's source for 5.2.2 satisfies this for an unmodified build).

### Images (Phase 3)

| Component | Licence | How it is used | What it means for a product |
|---|---|---|---|
| ComfyUI | GPL-3.0 | Separate child process, loopback only, never imported | Same position as Blender/FFmpeg: shipping the portable build to customers makes us a GPL distributor of it — include the GPL text and a source offer (a pointer to the pinned v0.39.0 source is enough for an unmodified build). It bundles PyTorch (BSD-3) and NVIDIA CUDA runtime libraries (NVIDIA's redistribution terms) — review before packaging. |
| Stable Diffusion 1.5 weights | CreativeML OpenRAIL-M | Loaded by ComfyUI | **Commercial use is allowed and we do not claim rights in outputs, but the licence's use-based restrictions (Attachment A: e.g. no unlawful content, no harming minors, no disinformation, no discrimination) must be passed on to users, and the licence text must accompany redistribution of the weights.** Put them in the product's terms of service. `LICENSES.json` carries a notice for every film that used them. |
| ControlNet 1.1 Canny | OpenRAIL | Optional, T2 | Same obligations as above. |
| FLUX.1-dev | flux-1-dev non-commercial | **Never** | Refused by `fetch_models.py` and by forge-comfy while `COMMERCIAL_MODE=true`; gated download. |

Open questions that are a lawyer's, not an engineer's: whether purely AI-generated concept images are copyrightable in a
customer's jurisdiction (the **final films are our own 3D renders**; the AI image only chooses a colour scheme), and
whether SD 1.5's training-data provenance is acceptable to enterprise customers (some will ask; offering the Blender-only
path with no AI weights at all is a legitimate product configuration: it is what a CPU-only or `FORGE_SERVERS_ENABLED`
install does).

### Motion (Phase 4)

| Component | Licence | How it is used | What it means for a product |
|---|---|---|---|
| Quaternius Universal Animation Library 1 + 2 (Standard) | CC0-1.0 | Retargeted into our clip library; the clips are inlined in shot specs | No obligations; `LICENSES.json` lists the pack(s) a film's motion came from anyway (provenance). Only the free *Standard* tiers are used; the paid Pro/Source tiers are not needed. |
| MediaPipe 1.1.0 + its dependencies | Apache-2.0 (deps: Apache/BSD/MIT/PSF, certifi MPL-2.0) | Optional `.[motion]` extra, imported inside the forge-motion server only | Apache-2.0: keep the notices when redistributing. opencv-contrib-python bundles FFmpeg/Qt builds — same review as FFmpeg before packaging. |
| BlazePose GHUM 3D pose model | Apache-2.0 (model card) | Loaded by MediaPipe for video-to-motion | No use restrictions beyond Apache-2.0; the card's out-of-scope uses (multi-person, far subjects) are product limitations, enforced as clear errors. |
| MoMask, MDM, HY-Motion (text-to-motion) | non-commercial / territorial community | **Never** | Not installed, not callable. |

Customer videos uploaded for video-to-motion are personal data (a person's body and movement): retention, consent and
deletion belong in the Phase 6 data-handling policy.

### Previs (Phase 5)

| Component | Licence | How it is used | What it means for a product |
|---|---|---|---|
| Godot Engine 4.7.2 | MIT | Separate process (movie render), pinned portable build; our player script is loaded by it | MIT: when redistributing the binary, include the licence text and the third-party notices — the zip holds only the executables, so take `LICENSE.txt` and `COPYRIGHT.txt` from the repository at the pinned tag (4.7.2-stable). No source-offer obligation (unlike Blender/ComfyUI). |
| godot-mcp 0.1.1 | MIT (npm: sdk 0.6.0, axios, fs-extra) | **Not used** by the pipeline | If added later as a studio-mode adapter, ship its Node.js dependencies' notices. |

The animatic shows mannequins and plain boxes: it contains no third-party art. Its captions are the film's own dialogue.

### Kids' Shorts (Shorts phase 1) and the MVP 2 kit

Every file below is downloaded by `scripts/fetch_assets.py` from `config/assets.yaml`, size- and sha256-pinned,
and listed in `ASSET_LIBRARY/manifest.json`. The licence was read on each source page on 2026-11-02.

| Asset | Licence | Credit needed |
|---|---|---|
| Luckiest Guy font (Astigmatic, Google Fonts) | Apache-2.0 | no (keep the licence with redistributed font files) |
| Anton font (Vernon Adams, Google Fonts), the documentary captions | OFL-1.1 | no (keep the licence with redistributed font files) |
| NASA Earth maps (Blue Marble day map, Earth at night), the globe shots in documentaries | NASA media, generally not copyrighted | yes: credit NASA, and never imply NASA endorses the film |
| Kenney: Music Jingles, UI SFX, Interface Sounds, RPG sounds | CC0-1.0 | no |
| Boing (Aeva), Boings + Silly sound effects (EZduzziteh), Air whoosh (pyranostudios), 18 random SFX (bart) | CC0-1.0 | no |
| Children's March Theme (CleytonKauffman), Feel Good Island (HaelDB) | CC0-1.0 | no |
| Free Crowd Cheering Sounds (Gregor Quendel) | CC-BY-4.0 | **yes** |
| Curious Critters, Caketown, Circus Dilemma (Matthew Pablo) | CC-BY-3.0 | **yes** |
| La Spensierata polka loop (Bruno Belotti) | CC-BY-3.0 | **yes** |
| Quaternius Universal Base Characters, Modular Outfits (Fantasy), Universal Animation Library (free tiers) | CC0-1.0 | no |

CC-BY entries carry "CREDIT REQUIRED" and the author in their `engine` text. When a Short uses one, it is listed in that
film's `final/LICENSES.json`: put the credit in the video description (e.g. "Music: 'Caketown' by Matthew Pablo,
CC-BY 3.0, opengameart.org"). Not used, by policy: CC-BY-SA, NC, "free for personal use", Pixabay/YouTube Audio
Library terms (not one of the allowed licences). FreePD closed in 2025.

## Known limitations (read before selling anything)

* **Text classification trusts the licence text the model ships with.** Derivative models can carry
  base-model terms that the shipped text omits (e.g. DeepSeek-R1 distills print an MIT notice but are built
  on Qwen/Llama bases). Only families listed in the verification log are in the default chain.
* **FFmpeg is a GPL-3.0 build** (the one bundled by `imageio-ffmpeg`, with x264/x265). It runs only as a
  separate process, which the policy allows; shipping the binary to customers makes us a GPL distributor
  of it (provide the source offer). H.264 output can also carry **patent** licensing obligations for
  distribution, independent of copyright. Needs legal review before a commercial launch.
* **OS text-to-speech** (SAPI/`say`/espeak-ng) is classed `community`: we do not control the redistribution
  terms of audio generated with a vendor voice. Since Phase 1 the primary voice is **Kokoro-82M** (Apache-2.0
  weights, verified); the OS voice is only the fallback when the audio server is unavailable. A film made with the
  fallback says so in `LICENSES.json` (`local_audio`, class `community`).
* **`espeakng-loader` ships a native espeak-ng library with no licence file and no repository link.** Upstream
  espeak-ng is GPL-3.0-or-later. Isolated in the forge-audio process, but replace it before a commercial launch.
* This is an engineering control, **not legal advice**.

## Our own art (toy characters)

The toy characters, their painted faces, the stickers, the poses and the playground are all drawn or modelled by our own
code (`forge_blender_runtime/toon.py`, `services/render/face_atlas.py`, `services/render/stickers.py`,
`forge_blender_runtime/acting.py`), so they carry no third-party licence. Set props are KayKit by Kay Lousberg (CC0, licence
file read on 2026-11-02, credit welcome but not required). whisper.cpp and its speech model (MIT) are a checking tool and
put nothing into a film. The series name and characters
(`config/series/`) have **not** had a trademark search. Do that before selling them.

OpenMontage (AGPL-3.0) was read for ideas. None of its code or files are in this project, and none may be added: the AGPL
would oblige us to publish our source.

## Acting voices and scene sound

**Chatterbox** by Resemble AI is MIT, code and weights (read on the Hugging Face model card on 2026-11-03). It runs as its own
process from `tools/voice`, with its own Python packages, so none of them load into ours. Every clip it makes carries Resemble's
inaudible PerTh watermark. Each character's reference clip is made from our own Kokoro voices (Apache-2.0), so no real
person's voice is cloned.

**Ambience recordings** are the CC0 set in `config/assets.yaml` (`amb-*`), from `abetusk/noixer`, whose licence file is CC0-1.0 and
whose README says each was chosen as CC0 on Freesound. I relied on that statement and did not check each Freesound page.
A film's `LICENSES.json` lists the ones it used. Room tone, fridge, simmer, clock, wind and every comic effect are synthesised
in our own code and carry no third-party licence.

**Songs and scores** in `assets_library/audio/songs/` are made by ACE-Step 1.5 (MIT, code and weights), run from `tools/music` in its
own Python environment. The lyrics and the prompts are ours. The output is AI-generated music: say so when the film is shared, and
expect that it may not qualify for copyright protection in some countries.

## Cars you install yourself

`assets_library/cars/` is not part of the repository or the shipped asset list. A model there stays under its own licence, and its
`car.json` credit goes into each film's `LICENSES.json`. Those fields are copied as written and nothing checks them, so the
gate does not vouch for them. A CC-BY model still needs its credit shown, and no model licence covers a carmaker's or a show's rights.

## Films with real vehicles and archive footage (Shorts phase 2)

| What | Licence | Credit needed |
|---|---|---|
| Lunar Rover, 3D model by Versal after ferdur (Sketchfab) | CC-BY-4.0 | **yes** |
| Porsche 911 (930) Turbo by Karol Miklas; Porsche 911 by Philipp Busse (Sketchfab) | CC-BY-4.0 | **yes** |
| Benz Patent-Motorwagen by mawejjenikolas (Sketchfab) | CC-BY-4.0 | **yes** |
| Ford Model T by Rob Mikelsons; Ford Model T v2, both by Libau Media (Sketchfab) | CC-BY-4.0 | **yes** |
| Apollo Lunar Module model, landing-site terrain, Apollo photographs and 16 mm film (NASA) | not copyrighted in the US; NASA media guidelines | asked for; must not suggest that NASA endorses the film |
| VSCO 2 Community Edition samples, used by `storyscore.py` | CC0-1.0 | no |

Each model's address, checksum, author and credit line are in `config/models3d.json`, and each archive item's in
`config/archive.json`. The credits go into the upload text by themselves. A model's licence covers the model only: it gives
no right to a carmaker's name, badge or design. The films name the cars to tell their history, say that they are not
connected with the maker, and use no logo. Take advice before using one in an advertisement or on anything for sale.

## Adding a provider

Declare the licence on the class — an undeclared licence is `unknown` and the provider will not enable:

```python
license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT",
                      engine="Blender GPL-2.0-or-later (external process)",
                      weights_class=LicenseClass.OPEN_RAIL, weights_spdx="OpenRAIL++-M")  # if it loads weights
version = "4.2.3"
```

Then add its row to `docs/PROVIDER_VERIFICATION.md` (see the protocol in the architecture document, §16).
