"""AnimationForge API — FastAPI application entry point."""

from __future__ import annotations

import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

# Ensure the repo root is on sys.path so absolute imports resolve
_repo_root = str(Path(__file__).resolve().parent.parent.parent)
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from apps.api.deps import init_mcp  # noqa: E402
from apps.api.routers import health, projects  # noqa: E402
from core.config import get_settings  # noqa: E402
from core.database import _get_engine, init_db  # noqa: E402
from core.logging import configure_logging, get_logger  # noqa: E402
from forge_gateway.providers.blender import BlenderMCPProvider  # noqa: E402
from forge_gateway.providers.builtin import (  # noqa: E402
    FFmpegProvider,
    LocalAudioProvider,
    OllamaStoryProvider,
    ProceduralRenderProvider,
    TemplateStoryProvider,
)
from forge_gateway.providers.comfyui import ComfyUIMCPProvider  # noqa: E402
from forge_gateway.providers.godot import GodotMCPProvider  # noqa: E402
from forge_gateway.providers.pinoc import PINOCMCPProvider  # noqa: E402
from forge_gateway.providers.threews import ThreeWSMCPProvider  # noqa: E402
from forge_gateway.providers.unity import UnityMCPProvider  # noqa: E402
from forge_gateway.registry import MCPRegistry, ProviderScore  # noqa: E402
from forge_gateway.router import MCPRouter  # noqa: E402
from services.orchestrator import runner  # noqa: E402

logger = get_logger(__name__)
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def build_registry() -> MCPRegistry:
    """Create the MCP registry: built-in providers on, external engines opt-in."""
    registry = MCPRegistry()

    # Built-in (zero-install). Ollama outranks the template so a real LLM is used when present;
    # the router falls back to the template automatically when it is not.
    registry.register(OllamaStoryProvider(), score=ProviderScore(
        quality=0.9, speed=0.5, reliability=0.8, consistency=0.6))
    registry.register(TemplateStoryProvider(), score=ProviderScore(
        quality=0.2, speed=1.0, reliability=1.0, consistency=0.3))
    registry.register(ProceduralRenderProvider(), score=ProviderScore(
        quality=0.5, speed=0.9, reliability=0.95, consistency=1.0))
    registry.register(LocalAudioProvider(), score=ProviderScore(
        quality=0.5, speed=0.9, reliability=0.9))
    registry.register(FFmpegProvider(), score=ProviderScore(
        quality=0.9, speed=0.9, reliability=0.95))

    # External MCP engines — opt-in (ENABLE_EXTERNAL_PROVIDERS=true) once their servers run.
    ext = get_settings().enable_external_providers
    registry.register(BlenderMCPProvider(), score=ProviderScore(
        quality=0.95, speed=0.4, reliability=0.8), enabled=ext)
    registry.register(ComfyUIMCPProvider(), score=ProviderScore(
        quality=0.85, speed=0.5, reliability=0.7), enabled=ext)
    registry.register(GodotMCPProvider(), score=ProviderScore(
        quality=0.6, speed=0.8, reliability=0.7), enabled=ext)
    registry.register(UnityMCPProvider(), score=ProviderScore(
        quality=0.85, speed=0.5, reliability=0.6, license=0.7), enabled=ext)
    registry.register(PINOCMCPProvider(), score=ProviderScore(
        quality=0.7, speed=0.6, cost=0.8, reliability=0.5), enabled=ext)
    registry.register(ThreeWSMCPProvider(), score=ProviderScore(
        quality=0.6, speed=0.7, cost=0.8, reliability=0.5), enabled=ext)
    return registry


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    logger.info("app.starting", host=settings.api_host, port=settings.api_port)

    await init_db()
    registry = build_registry()
    init_mcp(registry)
    from apps.api.deps import get_router

    runner.configure(get_router())
    interrupted = await runner.recover_interrupted()
    logger.info("app.ready", providers=len(registry.list_providers()),
                capabilities=len(registry.list_capabilities()), interrupted=interrupted)
    yield
    logger.info("app.shutdown")
    await _get_engine().dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="AnimationForge AI",
        description="AI animation engine — brief to final MP4",
        version="0.2.0",
        lifespan=lifespan,
    )
    origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"],
                       allow_headers=["*"], allow_credentials=origins != ["*"])
    app.include_router(health.router)
    app.include_router(projects.router)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("apps.api.main:app", host=s.api_host, port=s.api_port)
