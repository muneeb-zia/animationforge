# Product roadmap

## Done (v0.2 — local MVP)
Brief → storyboard (local LLM) → characters (3 options, locked identity) → scenes → shot planning with
real speech timing → preview → final MP4 with voice + music; 4 approval gates, edit/reject loops, retries,
resume, versioned checksummed artifacts, provider audit log, API-key auth, web UI, 50+ tests.

## Next (to be market-ready)
1. **Visual quality** — biggest gap vs. the spec's "Pixar-like 3D". Options: Blender provider for
   `render.timeline`; ComfyUI backgrounds/character art; richer 2D rig (more poses, props, visemes).
2. **Voices** — bundle a Piper voice pack + installer step; per-character voice assignment UI.
3. **Packaging** — signed Windows installer / Electron or Tauri wrapper so users never see Python.
4. **Multi-tenant SaaS** — user accounts (OIDC), per-user quotas & concurrent-job limits, Postgres +
   Celery + MinIO verified under load, S3 pre-signed downloads, Alembic migrations, rate limiting,
   usage metering/billing, malware/MIME scanning of uploads (logo upload is not implemented yet).
5. **Observability** — Prometheus `/metrics`, Grafana dashboards, Sentry; provider benchmark dashboard
   on top of `/api/v1/providers/metrics`.
6. **Realtime UX** — WebSocket/SSE progress instead of polling; timeline editor; re-render a single shot.
7. **Content** — logo/brand-asset upload, captions export (SRT), WebM/GIF export, more environments & props.
8. **Safety/compliance** — prompt-injection hardening review, content moderation hook, licence audit
   of any bundled voices/music/fonts.

## Hardening backlog (found while building v2; must precede a commercial launch)

| Item | Why | Found in |
|---|---|---|
| **Hash-locked, reproducible dependency install** (`pip-compile --generate-hashes` or `uv lock`, `--require-hashes`) | `scripts/audit_deps.py` shows a fresh install pulls packages released 0–11 days ago; `requirements.lock.txt` is only a known-good snapshot | Phase 1 |
| **Remove the GPL/opaque-binary TTS dependency**: swap `phonemizer` + `espeakng-loader` for `misaki` G2P (Apache-2.0) with `kokoro.create(..., is_phonemes=True)`, or a system espeak-ng of known provenance | GPL-3.0 combined work in the audio server; unlicensed-looking DLL | Phase 1 |
| **Legal review**: FFmpeg GPL-3 build + H.264 patent licensing; GPL source offer for shipped forge-audio images | See `LICENSING.md` | Phase 0/1 |
| **Music variety**: the MVP composer only consumes its seed for low-density moods, so most films with the same mood and tempo get the *same* backing track; add stems, mood→key, per-scene cues (architecture §6.8) | `tests/contract/test_forge_servers.py::test_music_is_deterministic_for_a_seed` | Phase 1 |
| **Per-shot transitions** in `assemble.film` (today one transition applies to every join) | The IR has per-shot in/out transitions; arrives with the Phase 2 compositor | Phase 1 |
| `search_sfx` and `encode(frames → video)` tools | Need the CC0 asset library (Phase 2) and Blender frame output (Phase 2) | Phase 1 |
| Redis/Valkey pub/sub behind the event hub; `streamable_http` server transport | In-process hub and stdio transport are correct for one machine; remote workers need both (Phase 6/7) | Phase 1 |
| Per-organisation cache namespace | `ResultCache.key(namespace=…)` exists; the API must pass the tenant id (Phase 6) | Phase 1 |

## Known limitations
- Output is stylised 2D, not 3D.
- Duration is a target: shots stretch to fit speech (a 5 s brief may run ~7 s).
- Small LLMs (3B) can write generic stories; the template fallback is intentionally plain.
- Celery/Postgres/MinIO mode and Docker images are provided but unverified.
