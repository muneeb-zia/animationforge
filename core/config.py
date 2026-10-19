"""AnimationForge core — configuration via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application-wide settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT / ".env"),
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

    # ── Audio ────────────────────────────────────────
    piper_binary: str = ""  # optional path to piper executable
    piper_model_male: str = ""
    piper_model_female: str = ""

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
