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

# The skeleton profile is fixed when forge_blender_runtime.rig is first imported (by the routers below), so a value
# from .env must reach the environment first. An explicit FORGE_SKELETON environment variable still wins.
import os  # noqa: E402

from core.config import get_settings as _settings  # noqa: E402

os.environ.setdefault("FORGE_SKELETON", _settings().forge_skeleton)

from apps.api.deps import init_mcp  # noqa: E402
from apps.api.routers import events, health, projects  # noqa: E402
from core.config import get_settings  # noqa: E402
from core.database import _get_engine, init_db  # noqa: E402
from core.logging import configure_logging, get_logger  # noqa: E402
from forge_gateway.loader import build_registry  # noqa: E402,F401  (re-exported: tests and tools import it from here)
from services.orchestrator import runner  # noqa: E402

logger = get_logger(__name__)
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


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
    await registry.aclose()  # stop forge-* MCP server processes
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
    app.include_router(events.router)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("apps.api.main:app", host=s.api_host, port=s.api_port)
