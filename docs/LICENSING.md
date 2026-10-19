# Licensing

AnimationForge is built to be sold. That means no component enabled by default may forbid commercial use,
and every export must say what went into it. The policy is enforced in code (`forge_gateway/licensing.py`),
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

## Known limitations (read before selling anything)

* **Text classification trusts the licence text the model ships with.** Derivative models can carry
  base-model terms that the shipped text omits (e.g. DeepSeek-R1 distills print an MIT notice but are built
  on Qwen/Llama bases). Only families listed in the verification log are in the default chain.
* **FFmpeg is a GPL-3.0 build** (the one bundled by `imageio-ffmpeg`, with x264/x265). It runs only as a
  separate process, which the policy allows; shipping the binary to customers makes us a GPL distributor
  of it (provide the source offer). H.264 output can also carry **patent** licensing obligations for
  distribution, independent of copyright. Needs legal review before a commercial launch.
* **OS text-to-speech** (SAPI/`say`/espeak-ng) is classed `community`: we do not control the redistribution
  terms of audio generated with a vendor voice. Phase 1 replaces it with Kokoro (Apache-2.0, to be verified)
  as the primary voice.
* This is an engineering control, **not legal advice**.

## Adding a provider

Declare the licence on the class — an undeclared licence is `unknown` and the provider will not enable:

```python
license = LicenseInfo(license_class=LicenseClass.PERMISSIVE, spdx="MIT",
                      engine="Blender GPL-2.0-or-later (external process)",
                      weights_class=LicenseClass.OPEN_RAIL, weights_spdx="OpenRAIL++-M")  # if it loads weights
version = "4.2.3"
```

Then add its row to `docs/PROVIDER_VERIFICATION.md` (see the protocol in the architecture document, §16).
