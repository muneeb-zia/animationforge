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

## Known limitations
- Output is stylised 2D, not 3D.
- Duration is a target: shots stretch to fit speech (a 5 s brief may run ~7 s).
- Small LLMs (3B) can write generic stories; the template fallback is intentionally plain.
- Celery/Postgres/MinIO mode and Docker images are provided but unverified.
