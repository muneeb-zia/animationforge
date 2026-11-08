"""AnimationForge core — configuration via pydantic-settings."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application-wide settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        # MCP servers are spawned with FORGE_NO_DOTENV=1: they get the few non-secret settings they need via
        # their environment and must not be able to read the repo's .env (API keys, DB passwords).
        env_file=None if os.environ.get("FORGE_NO_DOTENV") else str(_REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── API ──────────────────────────────────────────
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "console"
    api_key: str = ""  # when set, every /api request must send X-API-Key
    cors_origins: str = "*"

    # ── Local-first runtime ──────────────────────────
    # Default is zero-infrastructure: SQLite + local disk + in-process jobs.
    # Point these at Postgres / MinIO / Celery for the full stack.
    data_dir: str = str(_REPO_ROOT / "data")
    database_url: str = ""  # empty -> sqlite in data_dir
    database_url_sync: str = ""
    job_runner: Literal["inline", "celery"] = "inline"
    storage_backend: Literal["local", "minio"] = "local"
    max_concurrent_jobs: int = 1
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    max_duration_seconds: int = 120

    # ── Redis ────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ── MinIO ────────────────────────────────────────
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "animationforge"
    minio_secure: bool = False

    # ── Licence policy (architecture §3) ─────────────
    # True (default) blocks every non-commercial / proprietary / unknown-licence provider and model.
    # Set false only for private, non-commercial use of research-licensed weights.
    commercial_mode: bool = True

    # ── Ollama ───────────────────────────────────────
    # Qwen3-4B-Instruct (Apache-2.0) replaces qwen2.5:3b, which ships under the non-commercial Qwen
    # Research Licence. Fallbacks are tried in order and must be pulled *and* licence-compatible.
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    ollama_fallback_models: str = "phi4-mini,mistral:7b"
    ollama_timeout_seconds: float = 240.0

    # ── Who writes the story ─────────────────────────
    # llm: a story model drafts it (Claude if enabled, else the local Ollama model, else the template).
    # director (MVP 2): no model is called. The story gate shows a placeholder and waits for a director — a person or
    # Claude in a coding session — to put the storyboard in (scripts/director.py story <pid> story.json). Object
    # models are then matched by name only (no model chooses among library candidates).
    story_mode: Literal["llm", "director"] = "llm"
    # Which characters animate (MVP 2): toy = the MVP's procedural humanoid; kit = the Quaternius kit characters
    # (scripts/fetch_assets.py installs the free packs from assets/inbox); auto = kit when installed.
    forge_skeleton: Literal["toy", "kit", "toon", "auto"] = "toy"

    # ── Claude (opt-in, paid) ────────────────────────
    # The story writer on Anthropic's API. Off by default: the free install never spends money. Turn it on with
    # CLAUDE_ENABLED=true and ANTHROPIC_API_KEY; Ollama and the template stay behind it as automatic fallbacks.
    # Only the story step uses it; every MCP server stays free and local (and never sees the key).
    claude_enabled: bool = False
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    claude_review_passes: int = 1  # director's notes -> revision rounds after the first draft (0 = draft only)
    claude_timeout_seconds: float = 600.0

    # ── Audio ────────────────────────────────────────
    piper_binary: str = ""  # optional path to piper executable
    piper_model_male: str = ""
    piper_model_female: str = ""

    # ── Model store + MCP servers (Phase 1) ──────────
    config_dir: str = str(_REPO_ROOT / "config")  # mcp_servers/*.yaml, models.yaml
    models_dir: str = str(_REPO_ROOT / "models")  # downloaded weights/binaries (scripts/fetch_models.py)
    rhubarb_binary: str = ""  # optional explicit path; else discovered under models_dir/rhubarb
    kokoro_model: str = "kokoro-v1.0-fp32"  # id in config/models.yaml (fp32: ~10x faster than int8 on CPU)
    # ── 3D (Phase 2) ──
    godot_binary: str = ""  # optional explicit path; else the pinned portable build under models_dir/godot
    blender_binary: str = ""  # optional explicit path; else the pinned portable build under models_dir/blender
    asset_library: str = str(_REPO_ROOT / "assets_library")  # CC0 packs installed by scripts/fetch_assets.py
    # story objects -> real CC0 models searched and installed from Poly Haven (services/assets/objects.py); off = the
    # built-in procedural props only (offline installs, air-gapped tests)
    object_library: bool = True
    blender_max_parallel: int = 2  # concurrent Blender renders per worker (each needs ~0.6-1 GB VRAM)
    # ── Images (Phase 3) ──
    comfyui_dir: str = ""  # ComfyUI install dir; else the pinned portable build under models_dir/comfyui
    comfyui_url: str = ""  # use an already-running ComfyUI instead of managing one (e.g. a GPU box on the LAN)
    comfy_extra_args: str = ""  # extra ComfyUI command-line flags (e.g. "--lowvram"), for tuning on unusual hardware
    comfy_free_after_job: str = "auto"  # unload SD weights after a call: auto = on 4-6 GB GPUs (tier T1), true/false
    # VRAM the gateway lets servers lease concurrently: 0 = 90 % of the detected card, -1 = unlimited.
    gpu_budget_mb: int = 0
    # Spawn the forge-* MCP servers (forge-audio, forge-assembly). When false, or when a server is
    # unavailable, the in-process MVP providers serve every capability.
    forge_servers_enabled: bool = True
    # Hardware tier of this worker (architecture §4): "auto" probes nvidia-smi; or force T0..T3.
    worker_tier: str = "auto"
    # Circuit breaker (per provider): open after N consecutive failures, probe again after the cooldown.
    breaker_failures: int = 3
    breaker_cooldown_seconds: float = 30.0
    result_cache_enabled: bool = True

    # ── MCP Provider URLs (optional external providers) ─
    enable_external_providers: bool = False
    blender_mcp_url: str = "http://localhost:8400"
    comfyui_mcp_url: str = "http://localhost:8188"
    godot_mcp_url: str = "http://localhost:8500"
    unity_mcp_url: str = "http://localhost:8600"
    pinoc_mcp_url: str = "http://localhost:8700"
    threews_mcp_url: str = "http://localhost:8800"

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_path / 'animationforge.db').as_posix()}"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings singleton."""
    return Settings()
