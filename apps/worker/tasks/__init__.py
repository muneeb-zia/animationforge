"""AnimationForge Worker — pipeline tasks (used when JOB_RUNNER=celery)."""

from __future__ import annotations

import asyncio

from apps.worker.celery_app import celery_app


@celery_app.task(bind=True, name="animationforge.run_pipeline", acks_late=True)
def run_pipeline(self, project_id: str) -> dict:  # noqa: ANN001
    """Advance a project's pipeline until the next approval gate / completion."""
    from apps.api.main import build_registry
    from apps.api.deps import init_mcp, get_router
    from core.database import init_db, reset_engine
    from services.orchestrator import runner

    async def _go() -> None:
        await init_db()
        init_mcp(build_registry())
        runner.configure(get_router())
        try:
            await runner.advance(project_id)
        finally:  # each task has its own event loop; never reuse pooled connections across loops
            await reset_engine()

    asyncio.run(_go())
    return {"project_id": project_id, "status": "advanced"}


@celery_app.task(bind=True, name="animationforge.health_check")
def health_check_task(self) -> dict:  # noqa: ANN001
    return {"status": "healthy", "worker": self.request.hostname}
